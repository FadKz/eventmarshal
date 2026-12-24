"""The event record: what the event is, when and where it runs, and which
modules it uses.

One record per install, kept in the shared (Live) database so Live and
Rehearsal always describe the same event. Existing installs that have never
saved a record read as a Pitch competition with every module on, so nothing
changes for them until an Admin edits the event.

Modules are switches. A module that is off hides its dashboards, refuses its
API routes and agent commands, and drops out of the room screen. Turning a
module off never deletes its data; turning it back on brings everything back.
"""
import hashlib
import json
import re
import time
from copy import deepcopy

import database

KEY = 'event_record'
MODULES = ('judging', 'quiz', 'engagement')
MODULE_LABELS = {'judging': 'Judging', 'quiz': 'Quiz', 'engagement': 'Audience engagement'}

TEMPLATES = {
    'pitch_competition': {
        'label': 'Pitch competition',
        'description': 'Teams pitch to judges in timed rounds, with scores, a Final and awards.',
        'modules': {'judging': True, 'quiz': True, 'engagement': True},
    },
    'general': {
        'label': 'General event',
        'description': 'A workshop, meetup, single-track conference or internal event. No judging.',
        'modules': {'judging': False, 'quiz': False, 'engagement': True},
        'agenda': [
            {'time': '09:00', 'min': 30, 'title': 'Arrival and registration', 'line': 'Collect your badge',
             'who': 'Event team', 'do': ['Check in at the desk.', 'Find a seat.'], 'scene': 'info'},
            {'time': '09:30', 'min': 15, 'title': 'Welcome', 'line': 'What today is about',
             'who': 'Host', 'do': ['Replace this with your welcome notes.'], 'scene': 'info'},
            {'time': '09:45', 'min': 60, 'title': 'First session', 'line': 'Replace with the session title',
             'who': 'Speaker', 'do': ['Replace this with what attendees do.'], 'scene': 'info'},
            {'time': '10:45', 'min': 15, 'title': 'Break', 'line': 'Coffee and conversation',
             'who': 'Event team', 'do': ['Back in the room at 11:00.'], 'scene': 'message'},
            {'time': '11:00', 'min': 60, 'title': 'Second session', 'line': 'Replace with the session title',
             'who': 'Speaker', 'do': ['Replace this with what attendees do.'], 'scene': 'info'},
            {'time': '12:00', 'min': 15, 'title': 'Close and next steps', 'line': 'Thank you for coming',
             'who': 'Host', 'do': ['Share what happens next.'], 'scene': 'info'},
        ],
    },
}

# Display scenes that only make sense with Judging. With Judging off they are
# not offered, cannot be saved, and fall back to the information scene.
JUDGING_SCENES = ('prep', 'pitch', 'scores', 'final', 'awards')

# HTTP routes owned by each module. Exact paths, or prefixes ending in '/'.
ROUTES = {
    'judging': (
        '/api/stations', '/api/state', '/api/sync', '/api/submit', '/api/session',
        '/api/ai/feedback', '/api/ai/tidy', '/api/board',
        '/api/desk/scores', '/api/desk/sheets', '/api/desk/sheet', '/api/desk/calib',
        '/api/desk/export.csv', '/api/desk/clock', '/api/desk/mode', '/api/desk/reveal',
        '/api/desk/final', '/api/desk/ai-summary', '/api/desk/public', '/api/desk/cards',
        '/api/desk/invites',
    ),
    'quiz': ('/api/desk/quiz', '/api/desk/quiz/', '/api/participant/quiz', '/api/participant/quiz/'),
    'engagement': ('/api/desk/audience', '/api/desk/audience/', '/api/participant/audience',
                   '/api/participant/audience/'),
    # The Engagement Hub runs quizzes (Quiz) as well as polls, surveys, session
    # ratings and audience questions (Audience engagement). Its routes stay open
    # while either module is on; each hub action then checks its own module.
    'hub': ('/api/desk/engagement', '/api/desk/engagement/', '/api/desk/engagement-ai', '/api/admin/engagement-settings',
            '/api/participant/engagement', '/api/engagement/'),
}
# Gates that are open while any of their modules is on.
SHARED = {'hub': ('quiz', 'engagement')}
# Pages owned by a module (served HTML). The page itself explains the module is off.
PAGES = {'judging': ('/judge', '/judge/', '/board', '/scoring')}

# Agent commands and resources owned by each module, by name or 'prefix.'.
COMMANDS = {
    'judging': ('final.', 'scoring.', 'calibration.', 'assignments.', 'event.clock', 'event.mode',
                'display.reveal', 'display.mode'),
    'quiz': ('quiz.',),
    'engagement': ('audience.',),
    'hub': ('engagement.',),
}
# Dashboards that belong to a module. Their grants are kept but not offered.
ROLES = {'judge': 'judging', 'scoring': 'judging', 'operator': 'hub'}

NAME_LENGTH = 120
VENUE_LENGTH = 160
DATE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
ZONE = re.compile(r'^(UTC|[A-Za-z][A-Za-z0-9_+-]*(/[A-Za-z0-9_+-]+){1,2})$')


class Conflict(Exception):
    """The record changed since it was read, or a module holds live data."""
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _db(s):
    live = getattr(getattr(s, 'WORKSPACE', None), 'live', None)
    return live or getattr(s, 'AUTH_DB', None) or s.DB


def _server_zone():
    import os
    name = os.environ.get('TZ', '').lstrip(':')
    return name if ZONE.match(name) and '/' in name else 'UTC'


def _default(s):
    details = (getattr(s, 'CONTENT', None) or {}).get('event') or {}
    template = TEMPLATES['pitch_competition']
    return {'name': str(details.get('name') or 'EventMarshal')[:NAME_LENGTH],
            'venue': str(details.get('venue') or '')[:VENUE_LENGTH],
            'start_date': '', 'end_date': '', 'timezone': _server_zone(),
            'type': 'pitch_competition', 'modules': dict(template['modules']),
            'revision': 0, 'updated': None, 'saved': False}


def get(s):
    db = _db(s)
    with s.LOCK:
        row = db.execute('SELECT v FROM kv WHERE k=?', (KEY,)).fetchone()
    if not row:
        return _default(s)
    stored = json.loads(row['v'] if hasattr(row, 'keys') else row[0])
    record = _default(s)
    record.update({key: stored[key] for key in record if key in stored})
    record['modules'] = {name: bool(stored.get('modules', {}).get(name, True)) for name in MODULES}
    record['saved'] = True
    return record


def enabled(s, module):
    switches = get(s)['modules']
    if module in SHARED:
        return any(switches.get(name, True) for name in SHARED[module])
    return switches.get(module, True)


def modules(s):
    return dict(get(s)['modules'])


def details(s):
    """Name, dates and venue for screens and agents."""
    record = get(s)
    return {key: record[key] for key in ('name', 'venue', 'start_date', 'end_date', 'timezone', 'type')}


MONTHS = ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
          'September', 'October', 'November', 'December')


def date_text(s, record=None):
    """'14 March 2027', '14 to 16 March 2027', or the free text the content
    carried before the event had dates."""
    record = record or get(s)
    start, end = record['start_date'], record['end_date'] or record['start_date']
    if not start:
        return str(((getattr(s, 'CONTENT', None) or {}).get('event') or {}).get('date', ''))
    def parts(value):
        y, m, d = (int(x) for x in value.split('-'))
        return d, MONTHS[m - 1], y
    (d1, m1, y1), (d2, m2, y2) = parts(start), parts(end)
    if start == end:
        return '%d %s %d' % (d1, m1, y1)
    if (m1, y1) == (m2, y2):
        return '%d to %d %s %d' % (d1, d2, m1, y1)
    if y1 == y2:
        return '%d %s to %d %s %d' % (d1, m1, d2, m2, y1)
    return '%d %s %d to %d %s %d' % (d1, m1, y1, d2, m2, y2)


def public(s):
    """What every signed-in screen may know: the event and its switches."""
    record = get(s)
    out = {key: record[key] for key in ('name', 'venue', 'start_date', 'end_date', 'timezone', 'type')}
    out['type_label'] = TEMPLATES[record['type']]['label']
    out['date_text'] = date_text(s, record)
    out['modules'] = dict(record['modules'])
    return out


def describe(s):
    """The Admin view: the record, the templates, and what each switch locks."""
    record = get(s)
    return {'event': record, 'templates': [
                {'id': key, 'label': value['label'], 'description': value['description'],
                 'modules': dict(value['modules']), 'starter_agenda': bool(value.get('agenda'))}
                for key, value in TEMPLATES.items()],
            'modules': [{'id': name, 'label': MODULE_LABELS[name], 'enabled': record['modules'][name],
                         'locked': lock_reason(s, name) if record['modules'][name] else ''}
                        for name in MODULES],
            # Items that would need another scene if Judging were (or stays) off.
            'agenda_conflicts': agenda_conflicts(s, {'judging': False})}


def _text(value, label, limit, required=False):
    if not isinstance(value, str):
        raise ValueError('%s must be text.' % label)
    value = ' '.join(value.split())
    if any('\ud800' <= c <= '\udfff' for c in value):
        raise ValueError('%s has characters that cannot be shown.' % label)
    if required and not value:
        raise ValueError('Enter the %s.' % label.lower())
    if len(value) > limit:
        raise ValueError('%s must be at most %d characters.' % (label, limit))
    return value


def _date(value, label):
    if value in (None, ''):
        return ''
    if not isinstance(value, str) or not DATE.match(value):
        raise ValueError('%s must be a date like 2027-03-14.' % label)
    try:
        time.strptime(value, '%Y-%m-%d')
    except ValueError:
        raise ValueError('%s is not a real date.' % label) from None
    return value


def _zone(value):
    if not isinstance(value, str) or not ZONE.match(value):
        raise ValueError('Choose a time zone such as Europe/London or Asia/Dubai.')
    try:
        import zoneinfo
        known = zoneinfo.available_timezones()
    except ImportError:
        known = set()
    # Slim containers can ship without the time zone database. Then the
    # format check above is all that can be verified here.
    if known and value not in known and value != 'UTC':
        raise ValueError('Choose a time zone such as Europe/London or Asia/Dubai.')
    return value


def validate(s, values, current=None):
    if not isinstance(values, dict):
        raise ValueError('Send the event details.')
    current = current or get(s)
    kind = values.get('type', current['type'])
    if kind not in TEMPLATES:
        raise ValueError('Choose Pitch competition or General event.')
    chosen = values.get('modules')
    if chosen is None:
        chosen = TEMPLATES[kind]['modules'] if kind != current['type'] else current['modules']
    if not isinstance(chosen, dict) or set(chosen) - set(MODULES) or any(type(v) is not bool for v in chosen.values()):
        raise ValueError('Turn each module on or off.')
    record = {
        'name': _text(values.get('name', current['name']), 'Event name', NAME_LENGTH, required=True),
        'venue': _text(values.get('venue', current['venue']), 'Venue', VENUE_LENGTH),
        'start_date': _date(values.get('start_date', current['start_date']), 'Start date'),
        'end_date': _date(values.get('end_date', current['end_date']), 'End date'),
        'timezone': _zone(values.get('timezone', current['timezone'])),
        'type': kind,
        'modules': {name: chosen.get(name, current['modules'][name]) for name in MODULES},
    }
    if record['end_date'] and not record['start_date']:
        raise ValueError('Add a start date before the end date.')
    if record['start_date'] and record['end_date'] and record['end_date'] < record['start_date']:
        raise ValueError('The end date must be on or after the start date.')
    return record


def lock_reason(s, module):
    """Why a module that is on cannot be turned off right now ('' when it can).

    Only Live data counts: Rehearsal is practice data and can be reset."""
    db = _db(s)
    with s.LOCK:
        def kv(key):
            row = db.execute('SELECT v FROM kv WHERE k=?', (key,)).fetchone()
            return json.loads(row['v'] if hasattr(row, 'keys') else row[0]) if row else None
        if module == 'judging':
            final = kv('final') or {}
            if final.get('active') or final.get('status') not in (None, '', 'idle', 'prepared'):
                return 'The Final has started. Judging stays on to keep the panel and results.'
            if database.table_exists(db, 'sheets') and db.execute(
                    "SELECT 1 FROM sheets WHERE kind IN ('round','final') AND voided=0 LIMIT 1").fetchone():
                return 'Live has score sheets. Judging stays on to keep them visible and correctable.'
            clocks = [kv('clock') or {}] + [json.loads(r[0]) for r in db.execute("SELECT v FROM kv WHERE k LIKE 'sclock:%'")]
            if any(c.get('running') for c in clocks):
                return 'Pause the pitch clocks before turning Judging off.'
        if module == 'quiz':
            quiz = kv('event_quiz_v1') or {}
            at = time.time()
            if any(isinstance(r, dict) and r.get('status') == 'open' and (r.get('end') is None or r['end'] > at)
                   for r in quiz.get('runs', [])):
                return 'Close the open quiz question before turning the quiz off.'
            if _hub_live(kv, ('quiz',)):
                return 'Close the open Engagement Hub quiz question before turning the quiz off.'
        if module == 'engagement':
            audience = kv('audience_questions_v1') or {}
            at = int(time.time() * 1000)
            if any(p.get('status') == 'live' and (p.get('closesAt') is None or at < p['closesAt'])
                   for p in audience.get('packs', []) if isinstance(p, dict)):
                return 'Close the live audience questions before turning audience engagement off.'
            if _hub_live(kv, ('poll', 'survey')):
                return 'Close the open poll or survey before turning audience engagement off.'
    return ''


def _hub_live(kv, kinds):
    """An Engagement Hub run of these kinds is collecting answers right now."""
    at = time.time()
    for run in (kv('engagement_catalog_v1') or {}).get('runs', []):
        if not isinstance(run, dict) or run.get('status') != 'open' or (run.get('snapshot') or {}).get('kind') not in kinds:
            continue
        if run['snapshot']['kind'] == 'survey' or run.get('test'):
            if run.get('closes_at') is None or run['closes_at'] > at:
                return True
            continue
        pilot = run.get('autopilot') or {}
        if pilot.get('status') in {'running', 'paused'} and any(
                pilot['status'] == 'paused' or step['ends_at'] > at for step in pilot.get('queue', [])):
            return True
        delivery = run.get('delivery') or {}
        if delivery.get('status') == 'paused' or (delivery.get('status') == 'open'
                                                    and (delivery.get('ends_at') is None or delivery['ends_at'] > at)):
            return True
    return False


def agenda_conflicts(s, chosen):
    """Agenda items whose scene needs a module that is (or will be) off."""
    if chosen.get('judging', True):
        return []
    agenda = (getattr(s, 'CONTENT', None) or {}).get('agenda', [])
    return [{'time': item.get('time', ''), 'title': item.get('title', ''), 'scene': item.get('scene')}
            for item in agenda if item.get('scene') in JUDGING_SCENES]


def _judge_counts(s):
    """Judge counts in every dataset the switch applies to (Live and Rehearsal)."""
    workspace = getattr(s, 'WORKSPACE', None)
    dbs = [_db(s), getattr(workspace, 'rehearsal', None), s.DB]
    counts = []
    for db in dbs:
        if db is None or any(db is seen for seen, _ in counts):
            continue
        row = db.execute("SELECT v FROM kv WHERE k='event_configuration'").fetchone()
        if row:
            counts.append((db, json.loads(row['v'] if hasattr(row, 'keys') else row[0]).get('judge_count', 1)))
    return [count for _, count in counts]


def save(s, values, revision, actor, starter_agenda=False):
    if type(revision) is not int:
        raise ValueError('Reload the event details before saving.')
    db = _db(s)
    # One process at a time (LOCK), one instance at a time (named lock on a
    # shared database): the revision check, the module locks and the write
    # happen together.
    with s.LOCK, database.named_lock(db, 'event-record'):
        current = get(s)
        if revision != current['revision']:
            raise Conflict('event_changed', 'The event details changed since you opened them. Reload and try again.')
        record = validate(s, values, current)
        for name in MODULES:
            if current['modules'][name] and not record['modules'][name]:
                reason = lock_reason(s, name)
                if reason:
                    raise Conflict('module_locked', reason)
        if record['modules']['judging'] and not current['modules']['judging']:
            if any(count < 1 for count in _judge_counts(s)):
                raise ValueError('Set the number of judges to at least 1 in Event size, in Live and Rehearsal, before turning Judging on.')
        template = TEMPLATES[record['type']]
        if starter_agenda and not template.get('agenda'):
            raise ValueError('This template has no starter agenda.')
        conflicts = [] if starter_agenda else agenda_conflicts(s, record['modules'])
        if conflicts:
            raise ValueError('Judging is off, so these agenda items need another scene: %s. '
                             'Change them in the agenda, or start from the template agenda.'
                             % ', '.join('%s %s' % (c['time'], c['title']) for c in conflicts[:5]))
        if starter_agenda:
            # The agenda goes first: if it cannot be saved, the record is unchanged.
            apply_starter_agenda(s, record['type'], actor)
        stored = dict(record, revision=current['revision'] + 1, updated=time.time())
        with db:
            db.execute('INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v',
                       (KEY, json.dumps(stored)))
        changed = {key: [current[key], record[key]] for key in record if current[key] != record[key]}
        s.audit(actor, 'event-record', json.dumps({'revision': stored['revision'], 'changed': changed,
                                                  'starter_agenda': bool(starter_agenda)}, sort_keys=True))
    if hasattr(s, 'LIVE'):
        s.LIVE.clear()
    return describe(s)


def apply_starter_agenda(s, kind, actor):
    """Replace the agenda with the template's starter agenda. The previous
    agenda stays in content history and can be restored."""
    import event_commands
    template = TEMPLATES[kind]
    items = []
    for index, item in enumerate(template['agenda'], 1):
        # Agenda IDs are 32 hex characters, like every other agenda item.
        key = hashlib.sha256(('starter:%s:%d' % (kind, index)).encode()).hexdigest()[:32]
        items.append(dict(deepcopy(item), id=key))
    program = s.program_now()
    if program.get('mode') == 'clock':
        program['mode'] = 'manual'
        s.kv_set('program', program)
    return event_commands._save_agenda(s, items, 'Starter agenda: %s' % template['label'], actor,
                                       active_item_id=items[0]['id'])


# ── gates ──────────────────────────────────────────────────────────────

def _matches(path, routes):
    return any(path == r or (r.endswith('/') and path.startswith(r)) for r in routes)


def route_module(path):
    for name, routes in ROUTES.items():
        if _matches(path, routes):
            return name
    return None


def page_module(path):
    for name, routes in PAGES.items():
        if path in routes or (name == 'judging' and path.startswith('/judge/')):
            return name
    return None


def command_module(name):
    for module, names in COMMANDS.items():
        if any(name == n or (n.endswith('.') and name.startswith(n)) for n in names):
            return module
    return None


def off_message(module):
    if module in SHARED:
        return '%s are turned off for this event. An Admin can turn one on in Event basics.' % (
            ' and '.join(MODULE_LABELS[name] for name in SHARED[module]))
    return '%s is turned off for this event. An Admin can turn it on in Event basics.' % MODULE_LABELS[module]


def guard(s, h, path):
    """Refuse API routes of a module that is off. True when a reply was sent."""
    module = route_module(path)
    if module and not enabled(s, module):
        h.send(404, {'code': 'module_off', 'module': module, 'error': off_message(module)})
        return True
    return False


def role_enabled(s, role, current=None):
    """Whether a dashboard role belongs to a module that is on. Pass the
    switches read once per request so every check sees the same answer."""
    module = ROLES.get(role)
    current = current or modules(s)
    if module in SHARED:
        return any(current.get(name, True) for name in SHARED[module])
    return not module or current.get(module, True)


def scene_allowed(s, scene, current=None):
    return scene not in JUDGING_SCENES or (current or modules(s)).get('judging', True)


# ── Admin route ────────────────────────────────────────────────────────

PATH = '/api/admin/event'


def handle_get(s, h, path):
    if path != PATH:
        return False
    import event_config
    if event_config._admin(s, h):
        h.send(200, describe(s))
    return True


def handle_post(s, h, path, body):
    if path != PATH:
        return False
    import event_config
    if not event_config._admin(s, h):
        return True
    ident = s.event_access.session(s, h.headers) if hasattr(s, 'event_access') else None
    if ident and ident.get('impersonation'):
        h.send(403, {'error': 'Return to your own Admin profile to change the event.'})
        return True
    try:
        if not isinstance(body, dict):
            raise ValueError('Send the event details.')
        values = {k: v for k, v in body.items() if k not in ('revision', 'starter_agenda')}
        h.send(200, save(s, values, body.get('revision'), 'admin', starter_agenda=body.get('starter_agenda') is True))
    except Conflict as error:
        h.send(409, {'code': error.code, 'error': str(error)})
    except ValueError as error:
        h.send(400, {'error': str(error)})
    return True
