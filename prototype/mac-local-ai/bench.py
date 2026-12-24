"""Measure a local MLX model through EventMarshal's real AI code paths.

Uses the repository's synthetic test event, never real data. Starts and stops
its own `mlx_lm.server`; pass a Hugging Face model id or a local folder.

    python prototype/mac-local-ai/bench.py --model mlx-community/<model> --out results.json
"""
import argparse
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import uuid
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT), str(ROOT / 'tests')]
os.chdir(ROOT)

import bridge  # noqa: E402
import test_assistant  # noqa: E402
import event_assistant  # noqa: E402

SERVER = test_assistant.S

def longer_first_section(change, minutes):
    first = event_assistant.event_commands.read(SERVER, 'schedule.items', {}, {})
    first = (first.get('items') if isinstance(first, dict) else first)[0]
    return change.get('id') == first['id'] and change.get('duration_minutes') == first['min'] + minutes and 'start_time' not in change


# (role, question, expected command or None, check on the proposed arguments)
QUESTIONS = [
    ('admin', 'Put a message on the room screen only: Lunch is served in the foyer', 'program.announce',
     lambda a: a.get('channel') == 'room' and 'lunch' in a.get('text', '').lower()),
    ('admin', 'Tell everyone, on phones and in the room, that we restart at 14:00. Mark it important.', 'program.announce',
     lambda a: a.get('important') is True and '14:00' in a.get('text', '') and a.get('channel', 'both') == 'both'),
    ('admin', 'Switch the big screen to the awards scene', 'program.scene', lambda a: a.get('scene') == 'awards'),
    ('admin', 'Hide the leaderboard scores', 'display.mode', lambda a: a.get('mode') == 'off'),
    ('admin', 'Make the programme follow the clock instead of manual control', 'program.mode', lambda a: a.get('mode') == 'clock'),
    ('admin', 'Move on to the next agenda item', 'program.select', lambda a: a.get('action') == 'next'),
    ('admin', 'Clear the announcement that is showing', 'program.announce', lambda a: a.get('text') == ''),
    ('admin', 'Draft an audience poll called Room pulse with one 1 to 5 rating question about confidence', 'audience.control',
     lambda a: a.get('action') == 'save' and a['pack']['questions'][0]['type'] == 'rating'),
    ('admin', 'Make the first agenda section five minutes longer and move the later sections too', 'schedule.retime',
     lambda a: a['shift_following'] is True and longer_first_section(a['change'], 5)),
    ('admin', 'In two sentences, what is a good way to welcome guests who arrive late?', None, None),
]
# Written before any model saw them, to check that fixes made after the first round also help elsewhere.
FRESH = [
    ('admin', 'Send this to phones only: Please return your badges at the desk', 'program.announce',
     lambda a: a.get('channel') == 'phones' and 'badges' in a.get('text', '').lower()),
    ('admin', 'Take down the current announcement please', 'program.announce', lambda a: a.get('text') == ''),
    ('admin', 'Show the scores scene on the audience screen', 'program.scene', lambda a: a.get('scene') == 'scores'),
    ('admin', 'Let the audience screen follow the programme automatically', 'program.scene', lambda a: a.get('scene') == 'auto'),
    ('admin', 'Turn the live leaderboard scores back on', 'display.mode', lambda a: a.get('mode') == 'live'),
    ('admin', 'I want to control the programme by hand from now on', 'program.mode', lambda a: a.get('mode') == 'manual'),
    ('admin', 'Create a draft feedback pack titled Closing thoughts with one open text question asking what to improve', 'audience.control',
     lambda a: a.get('action') == 'save' and a['pack']['questions'][0]['type'] == 'text'),
    ('admin', 'Make the first agenda section ten minutes longer and push the later sections back too', 'schedule.retime',
     lambda a: a['shift_following'] is True and longer_first_section(a['change'], 10)),
    ('admin', 'Give me one tip for keeping a speaker on time. Do not change anything.', None, None),
]
SETS = {'first': QUESTIONS, 'fresh': FRESH, 'all': QUESTIONS + FRESH}
NOTES = 'gd opening - named the customer problem. [Solve 6:12] demo froze, stayed calm. forgot price!! both spoke. asked nothing abt budget'


def gigabytes(pid):
    """Memory macOS charges to the process, which includes the model held by the GPU."""
    if sys.platform != 'darwin':
        return None
    text = subprocess.run(['footprint', '-p', str(pid), '--format', 'bytes'], capture_output=True, text=True).stdout
    values = [int(word) for line in text.splitlines() if 'Footprint:' in line for word in line.split() if word.isdigit() and int(word) > 10**6]
    return round(max(values) / 1e9, 2) if values else None


class Peak(threading.Thread):
    def __init__(self, pid):
        super().__init__(daemon=True)
        self.pid, self.value, self.running = pid, None, True

    def run(self):
        while self.running:
            now = gigabytes(self.pid)
            if now:
                self.value = max(self.value or 0, now)
            time.sleep(2)


def summary(results):
    rows = results['assistant']
    changes = [r for r in rows if r['expected']]
    return {'assistant_median_seconds': statistics.median(r['seconds'] for r in rows),
            'assistant_slowest_seconds': max(r['seconds'] for r in rows),
            'valid_json': '%d/%d' % (sum(bool(r['valid_json']) for r in rows), len(rows)),
            'usable_proposals': '%d/%d' % (sum(r['card'] for r in changes), len(changes)),
            'correct_proposals': '%d/%d' % (sum(r['correct'] for r in changes), len(changes)),
            'wrong_cards': [r['question'] for r in rows if r['card'] and not r['correct']],
            'fresh_correct': '%d/%d' % (sum(r['correct'] for r in changes if r['fresh']), sum(r['fresh'] for r in changes)),
            'feedback_seconds': [r['seconds'] for r in results['feedback']], 'tidy_seconds': results['tidy']['seconds'],
            'peak_memory_gb': results['peak_memory_gb']}


class Bench(test_assistant.Assistant):
    def runTest(self):
        options, results = self.options, self.results
        # macOS limits Unix socket paths to 104 bytes, so keep this one short.
        folder = tempfile.TemporaryDirectory(prefix='em', dir='/tmp')
        self.addCleanup(folder.cleanup)
        socket_path = folder.name + '/ai.sock'
        Path(folder.name, 'EVENTMARSHAL_ASSISTANT_CALLER_TOKEN').write_text('local-prototype')
        link = bridge.Bridge(socket_path, options.port, two_step=options.two_step)
        SERVER.CFG['ai_api_key'] = 'local-prototype'
        SERVER.GATEWAY_HEALTH['t'] = float('-inf')
        env = {'EVENTMARSHAL_GATEWAY_ENABLED': '1', 'EVENTMARSHAL_ASSISTANT_ENABLED': '1',
               'EVENTMARSHAL_ASSISTANT_SOCKET': socket_path, 'EVENTMARSHAL_SECRETS_DIR': folder.name}
        with patch.dict('os.environ', env), patch.object(SERVER, 'GATEWAY_SOCKET', socket_path), \
                patch.object(SERVER, 'GATEWAY_URL', 'https://local-ai'):
            self.assertTrue(SERVER.gateway_ready())
            results['feedback'] = [self.timed(lambda: SERVER.ai_feedback(sheet)) for sheet in self.sheets()]
            results['tidy'] = self.timed(lambda: SERVER.ai_tidy(NOTES))
            for question in SETS[options.questions]:
                results['assistant'].append(self.ask(link, *question))
        results['calls'] = [{k: v for k, v in call.items() if k != 'text'} for call in link.calls]

    @staticmethod
    def sheets():
        for ticks in ([1, 1, 1, 0, 1, 0, 1, 1, 0, 0], [1, 0, 0, 0, 1, 0, 0, 0, 0, 1]):
            yield {'ticks': ticks, 'scenario': 'S1', 'asked': [], 'notes': NOTES}

    @staticmethod
    def timed(call):
        started = time.monotonic()
        text = call()
        return {'seconds': round(time.monotonic() - started, 2), 'text': text}

    def ask(self, link, role, question, expected, check):
        conn = event_assistant.db(SERVER)
        with conn:  # The app allows four questions a minute; age the earlier ones instead of waiting.
            conn.execute('UPDATE assistant_jobs SET created=created-61')
        self.post('/api/assistant/reset', {}, cookie=self.admin)
        before = len(link.calls)
        started = time.monotonic()
        self.post('/api/assistant/message', {'message': question, 'operation_id': str(uuid.uuid4())}, cookie=self.admin)
        while True:
            time.sleep(.25)
            view, _ = self.get('/api/assistant', cookie=self.admin)
            message = view['thread']['messages'][-1]
            if message['status'] in event_assistant.TERMINAL:
                break
        seconds = round(time.monotonic() - started, 2)
        calls = link.calls[before:]
        card = message.get('proposal') or {}
        correct = False
        if expected and card.get('command') == expected:
            try:
                correct = bool(check(card['arguments']))
            except (KeyError, IndexError, TypeError):
                correct = False
        return {'question': question, 'fresh': any(question == row[1] for row in FRESH), 'seconds': seconds, 'status': message['status'], 'expected': expected,
                'command': card.get('command'), 'arguments': card.get('arguments'), 'card': bool(card),
                'correct': correct, 'valid_json': bool(calls) and calls[-1].get('valid_json', False), 'answer': message['text'],
                'raw': [call['text'] for call in calls]}


def wait_ready(port, process, minutes):
    deadline = time.time() + minutes * 60
    body = json.dumps({'model': 'default_model', 'max_tokens': 1, 'messages': [{'role': 'user', 'content': 'hi'}]}).encode()
    while time.time() < deadline:
        if process.poll() is not None:
            raise SystemExit('The model server stopped. See its log.')
        try:
            request = urllib.request.Request('http://127.0.0.1:%d/v1/chat/completions' % port, body, {'Content-Type': 'application/json'})
            urllib.request.urlopen(request, timeout=300).read()
            return
        except urllib.error.HTTPError as error:
            raise SystemExit('The model server refused the first request: %s' % error.read()[:300])
        except OSError:
            time.sleep(2)
    raise SystemExit('The model server was not ready in time.')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--backend', choices=('mlx', 'apple'), default='mlx')
    parser.add_argument('--model', help='required for the mlx backend')
    parser.add_argument('--questions', choices=sorted(SETS), default='all')
    parser.add_argument('--two-step', action='store_true', help='send command schemas only when needed')
    parser.add_argument('--port', type=int, default=8099)
    parser.add_argument('--out', default='results.json')
    parser.add_argument('--log', default='mlx-server.log')
    parser.add_argument('--template-args', default='{"enable_thinking": false}')
    options = parser.parse_args()
    if options.backend == 'mlx' and not options.model:
        parser.error('--model is required for the mlx backend')
    command = ([sys.executable, str(Path(bridge.__file__).with_name('apple_server.py')), '--port', str(options.port)]
               if options.backend == 'apple' else
               [sys.executable, '-m', 'mlx_lm', 'server', '--model', options.model, '--port', str(options.port),
                '--chat-template-args', options.template_args])
    out, log = Path(options.out).resolve(), Path(options.log).resolve()
    results = {'model': options.model or 'Apple on-device', 'two_step': options.two_step, 'machine': platform.platform(), 'assistant': []}
    with open(log, 'w', encoding='utf-8') as sink:
        process = subprocess.Popen(command, stdout=sink, stderr=sink)
        peak = Peak(process.pid)
        try:
            wait_ready(options.port, process, 10)
            if options.backend == 'mlx':  # Apple's model runs in a system process, not in ours.
                peak.start()
            Bench.options, Bench.results = options, results
            outcome = unittest.TextTestRunner(verbosity=0).run(Bench())
        finally:
            peak.running = False
            process.terminate()
            process.wait(timeout=20)
    results['peak_memory_gb'] = peak.value
    if outcome.wasSuccessful():
        results['summary'] = summary(results)
        print(json.dumps(results['summary'], indent=2))
    out.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding='utf-8')
    return 0 if outcome.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
