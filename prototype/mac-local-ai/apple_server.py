"""Prototype: Apple's on-device model behind the one chat endpoint the bridge uses.

Uses Apple's supported Python SDK (`apple-fm-sdk`), which needs Xcode. Nothing
leaves the Mac: the SDK has no Private Cloud Compute access.
"""
import argparse
import asyncio
import http.server
import json
import threading

import apple_fm_sdk as fm

LOCK = threading.Lock()


async def respond(model, body):
    system = '\n\n'.join(m['content'] for m in body['messages'] if m['role'] == 'system')
    turns = [m for m in body['messages'] if m['role'] != 'system']
    prompt = turns[-1]['content'] if len(turns) == 1 else '\n'.join('%s: %s' % (m['role'], m['content']) for m in turns)
    session = fm.LanguageModelSession(model=model, instructions=system or None)
    options = fm.GenerationOptions(temperature=body.get('temperature'), maximum_response_tokens=body.get('max_tokens'))
    schema = ((body.get('response_format') or {}).get('json_schema') or {}).get('schema')
    if schema:
        text = (await session.respond(prompt, json_schema=schema, options=options)).to_json()
        text = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False)
    else:
        text = await session.respond(prompt, options=options)
    used = {}
    try:
        used = {'prompt_tokens': await model.token_count(instructions=system or ' ') + await model.token_count(prompt),
                'completion_tokens': await model.token_count(text or ' ')}
    except Exception as error:  # Counting is only for the report; older systems lack it.
        print('token count unavailable:', type(error).__name__, flush=True)
    return {'choices': [{'message': {'role': 'assistant', 'content': text}}], 'usage': used}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8099)
    options = parser.parse_args()
    model = fm.SystemLanguageModel()
    available, reason = model.is_available()
    if not available:
        raise SystemExit('Apple on-device model unavailable: %s' % reason)
    print('variant:', getattr(model.variant, 'display_name', None), 'context:', model.context_size, flush=True)
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))))
            try:
                with LOCK:
                    reply, status = asyncio.run_coroutine_threadsafe(respond(model, body), loop).result(110), 200
            except Exception as error:
                reply, status = {'error': '%s: %s' % (type(error).__name__, error)}, 500
                print(reply['error'], flush=True)
            raw = json.dumps(reply).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    http.server.ThreadingHTTPServer(('127.0.0.1', options.port), Handler).serve_forever()


if __name__ == '__main__':
    main()
