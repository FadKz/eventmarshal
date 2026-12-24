"""Simple self-registration: people sign themselves up for the event.

Admin opens or closes registration, sets an optional limit, up to five short
questions and a consent text. A person fills in the public form at /register;
nothing is created yet. They get an email with a one-time link. Pressing
Continue on that link (in /welcome, like invites) creates their place on the
roster and their participant access, and signs them in with assurance 'email':
the link proves they read that address.

- Only on hosted installs with an event address and mail, and only in Live data
  (Rehearsal sends no email).
- The form always answers the same way, whether or not the address is already
  registered, so it cannot be used to find out who is coming. A registered
  address gets a sign-in email instead of a second place.
- Places come from event_people: with Judging off the event grows; with Judging
  on only open places can be taken.
- Answers are kept in the Live data with the person's place and name, and
  dropped from the export when that place changes hands.

No ticket types, waitlist or approval queue (see the roadmap's "Later" list).
"""
import csv
import hashlib
import io
import json
import threading
import time

import auth_store
import event_mail
import public_origin

SETTINGS = 'signup_settings'
ANSWER = 'signup_answer:'  # one kv row per place: signup_answer:<pair>:<member>
PAGE = '/register'
FORM = '/api/access/signup'
START = '/api/access/signup/start'
PEEK = '/api/access/signup/peek'
CONFIRM = '/api/access/signup/confirm'
ADMIN = '/api/admin/signup'
EXPORT = '/api/admin/signup.csv'
SIGN_IN_PATHS = (START, PEEK, CONFIRM)
CONFIRM_TTL = 72 * 3600
MAX_FIELDS = 5
IP_LIMIT, IP_WINDOW = 10, 15 * 60
EMAIL_LIMIT, EMAIL_WINDOW = 3, 15 * 60
# However many addresses and networks are used, no more than this many new
# places per hour: a script cannot fill or grow the event quickly.
CONFIRM_LIMIT, CONFIRM_WINDOW = 100, 3600
SENT = ('Thanks. Check your email: we sent a link to finish your registration. '
        'It works for 3 days. If it does not arrive, check your spam folder.')
LINK_INVALID = 'This registration link is not valid any more. Fill in the form again to get a new one.'
CLOSED = 'Registration is closed for this event.'
DEFAULTS = {'open': False, 'capacity': 0, 'intro': '', 'consent': '', 'fields': [], 'revision': 0}


class Conflict(ValueError):
    pass


def _db(s):
    """Settings and answers live in the Live dataset."""
    return getattr(getattr(s, 'WORKSPACE', None), 'live', None) or s.DB


def _kv(s, key, default):
    row = _db(s).execute('SELECT v FROM kv WHERE k=?', (key,)).fetchone()
    return json.loads(row['v']) if row else default


def _put(s, key, value):
    db = _db(s)
    with db:
        db.execute('INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v', (key, json.dumps(value)))


def settings(s):
    return dict(DEFAULTS, **_kv(s, SETTINGS, {}))


def answers(s):
    return {row['k'][len(ANSWER):]: json.loads(row['v'])
            for row in _db(s).execute("SELECT k,v FROM kv WHERE k LIKE ?", (ANSWER + '%',))}


def _holder(s, pair, member):
    """The active participant credential holding this place in Live, if any."""
    row = s.event_access.auth_db(s).execute(
        "SELECT c.id FROM account_grants g JOIN access_credentials c ON c.account_id=g.account_id AND c.active=1 "
        "WHERE g.role='participant' AND g.dataset='live' AND g.pair=? AND g.member=?", (pair, member)).fetchone()
    return row['id'] if row else None


def _registered(s):
    """Self-registered people who still hold their place. Answers of people who
    lost their place (removed, moved, replaced) are deleted, not just hidden."""
    if not _live_active(s):
        return {}
    result, stale = {}, []
    for key, item in answers(s).items():
        pair, member = (int(x) for x in key.split(':'))
        if _holder(s, pair, member) == item.get('credential'):
            result[key] = item
        else:
            stale.append(key)
    if stale:
        db = _db(s)
        with db:
            db.executemany('DELETE FROM kv WHERE k=?', [(ANSWER + key,) for key in stale])
    return result


def _live_active(s):
    return s.event_access.active_dataset(s) == 'live'


def availability(s):
    """Why the form cannot be used right now, or ''."""
    if not s.hosted() or not public_origin.configured():
        return 'Self-registration needs a hosted event with its https:// address set (EVENTMARSHAL_PUBLIC_URL).'
    if not event_mail.configured():
        return 'Self-registration sends a confirmation email, so it needs mail to be set up.'
    if not _live_active(s):
        return 'Self-registration works in Live data only. Rehearsal sends no email.'
    return ''


def _full(s, config):
    if config['capacity'] and len(_registered(s)) >= config['capacity']:
        return True
    import event_people
    return not event_people.growable(s) and event_people.open_slot(s) is None


def _clean(value, limit, label, required=False):
    if value is None:
        value = ''
    if not isinstance(value, str) or len(value.strip()) > limit or (required and not value.strip()):
        raise ValueError('%s must be %s%d characters or fewer.' % (label, 'filled in and ' if required else '', limit))
    return ' '.join(value.split()) if limit <= 200 else value.strip()


def validate(values, current):
    if not isinstance(values, dict):
        raise ValueError('Send the registration settings.')
    unknown = set(values) - {'open', 'capacity', 'intro', 'consent', 'fields'}
    if unknown:
        raise ValueError('Unknown setting: %s.' % ', '.join(sorted(unknown)))
    result = {key: current[key] for key in ('open', 'capacity', 'intro', 'consent', 'fields')}
    if 'open' in values:
        if type(values['open']) is not bool:
            raise ValueError('Choose whether registration is open.')
        result['open'] = values['open']
    if 'capacity' in values:
        if type(values['capacity']) is not int or not 0 <= values['capacity'] <= 1000:
            raise ValueError('The limit must be a whole number from 0 (no limit) to 1000.')
        result['capacity'] = values['capacity']
    if 'intro' in values:
        result['intro'] = _clean(values['intro'], 500, 'The introduction')
    if 'consent' in values:
        result['consent'] = _clean(values['consent'], 1000, 'The consent text')
    if 'fields' in values:
        fields = values['fields']
        if not isinstance(fields, list) or len(fields) > MAX_FIELDS:
            raise ValueError('Add up to %d questions.' % MAX_FIELDS)
        clean, seen = [], set()
        for index, field in enumerate(fields, 1):
            if not isinstance(field, dict) or set(field) - {'id', 'label', 'required'}:
                raise ValueError('Each question needs a label and whether it is required.')
            label = _clean(field.get('label'), 80, 'A question', required=True)
            key = field.get('id') or 'q%d' % index
            if not isinstance(key, str) or not key.isascii() or not key.isalnum() or len(key) > 12 or key in seen:
                raise ValueError('Each question needs its own short id.')
            seen.add(key)
            clean.append({'id': key, 'label': label, 'required': field.get('required') is True})
        result['fields'] = clean
    return result


def save(s, values, revision, actor):
    with s.LOCK:
        current = settings(s)
        if revision != current['revision']:
            raise Conflict('The registration settings changed since you opened them. Reload and try again.')
        result = validate(values, current)
        if result['open'] and not current['open']:
            reason = availability(s)
            if reason:
                raise ValueError(reason)
        result['revision'] = current['revision'] + 1
        _put(s, SETTINGS, result)
        s.audit(actor, 'signup-settings', json.dumps({'open': result['open'], 'capacity': result['capacity'],
                                                     'fields': len(result['fields']), 'revision': result['revision']}))
    return admin_view(s)


def admin_view(s):
    config = settings(s)
    registered = _registered(s) if _live_active(s) else {}
    return {'settings': config, 'available': availability(s), 'registered': len(registered),
            'full': bool(config['open'] and not availability(s) and _full(s, config)),
            'url': (public_origin.configured() or '') + PAGE}


def public_view(s):
    import event_record
    config = settings(s)
    reason = availability(s)
    record = event_record.public(s)
    view = {'event': record['name'], 'date': record['date_text'], 'venue': record['venue'],
            'open': bool(config['open'] and not reason)}
    if view['open']:
        view.update(intro=config['intro'], consent=config['consent'], fields=config['fields'], full=_full(s, config))
    return view


def _answers(config, body):
    raw = body.get('answers') or {}
    if not isinstance(raw, dict) or set(raw) - {f['id'] for f in config['fields']}:
        raise ValueError('Answer the questions on the form.')
    result = {}
    for field in config['fields']:
        result[field['id']] = _clean(raw.get(field['id'], ''), 200, field['label'], required=field['required'])
    return result


def start(s, h, body):
    """Check the form and email a link. The answer never says whether the address is known."""
    from account_links import _over, email_signin_message
    if not isinstance(body, dict) or set(body) - {'name', 'email', 'organisation', 'answers', 'consent', 'website'}:
        raise ValueError('Fill in the registration form.')
    config = settings(s)
    if not config['open'] or availability(s):
        raise Conflict(CLOSED)
    if body.get('website'):
        # A field people never see: only robots fill it in. Answer as if it worked.
        h.send(200, {'ok': True, 'message': SENT})
        return
    name = _clean(body.get('name'), 80, 'Your name', required=True)
    organisation = _clean(body.get('organisation'), 80, 'Organisation')
    email = auth_store.normalize_email(body.get('email'))
    if not email:
        raise ValueError(auth_store.EMAIL_ERROR)
    given = _answers(config, body)
    if config['consent'] and body.get('consent') is not True:
        raise ValueError('Tick the box to agree before registering.')
    if _full(s, config):
        raise Conflict('Registration is full.')
    db = s.event_access.auth_db(s)
    message = subject = None
    with s.LOCK, db:
        ip, _ = s.event_access.client_location(s, h)
        busy = _over(s, db, 'signup-ip:' + ip, IP_LIMIT, IP_WINDOW)
        busy = _over(s, db, 'signup-address:' + email, EMAIL_LIMIT, EMAIL_WINDOW) or busy
        if busy:
            h.send(429, {'error': 'Too many registrations from here. Wait a few minutes.'})
            return
        account = db.execute('SELECT * FROM person_accounts WHERE email=? AND active=1', (email,)).fetchone()
        if account:
            # Already registered (or staff): send a sign-in email, never a second place.
            message = email_signin_message(s, db, account, 'You are already registered for this event.')
            subject = 'Sign in to the event'
        else:
            payload = {'name': name, 'email': email, 'organisation': organisation, 'answers': given,
                       'consent': hashlib.sha256(config['consent'].encode()).hexdigest() if config['consent'] else '',
                       'created': time.time()}
            token = auth_store.issue_challenge(s, db, 'signup.confirm', payload, CONFIRM_TTL)
            # The form's text never goes into the email: anyone can type any address.
            message = '\n'.join([
                'Finish your registration', '',
                'Someone, hopefully you, registered this address for an event. Open this link and press Continue to confirm the place:',
                public_origin.configured() + '/welcome#signup=' + token, '',
                'The link works once and expires in 3 days. After that you can sign in any time with this email address.',
                'If you did not register, ignore this email.'])
            subject = 'Confirm your registration'
    if message:
        threading.Thread(target=event_mail.send_system, args=(s, email, subject, message), daemon=True).start()
    h.send(200, {'ok': True, 'message': SENT})


def _pending(s, db, token):
    if not isinstance(token, str) or len(token) != 43:
        return None
    return auth_store.peek_challenge(s, db, 'signup.confirm', token)


def peek(s, h, body):
    from account_links import _ip_limited, PEEK_LIMIT, PEEK_WINDOW
    if not isinstance(body, dict) or set(body) != {'token'}:
        raise ValueError('Send the registration link.')
    db = s.event_access.auth_db(s)
    with s.LOCK, db:
        if _ip_limited(s, h, db, 'signup-peek', PEEK_LIMIT, PEEK_WINDOW):
            h.send(429, {'error': 'Too many tries. Wait a minute.'})
            return
        payload = _pending(s, db, body['token'])
    if not payload:
        h.send(404, {'error': LINK_INVALID})
        return
    import event_record
    h.send(200, {'name': payload['name'], 'event': event_record.public(s)['name']})


def confirm(s, h, body):
    """Use the link: take a place, create participant access and sign in."""
    import account_links
    import event_commands
    import registration_desk
    if not isinstance(body, dict) or set(body) != {'token'}:
        raise ValueError('Send the registration link.')
    ip, _ = s.event_access.client_location(s, h)
    if s.throttled(ip):
        h.send(429, {'error': 'Too many tries. Wait a minute.'})
        return
    access = s.event_access
    db = access.auth_db(s)
    with s.LOCK:
        config = settings(s)
        if not config['open'] or availability(s):
            raise Conflict(CLOSED)
        with db:
            payload = _pending(s, db, body['token'])
            if not payload:
                s.throttled(ip, True)
                h.send(403, {'error': LINK_INVALID})
                return
            expected = hashlib.sha256(config['consent'].encode()).hexdigest() if config['consent'] else ''
            if payload['consent'] != expected:
                raise Conflict('The event changed its registration terms. Fill in the form again to agree to the new ones.')
            known = db.execute('SELECT 1 FROM person_accounts WHERE email=? AND active=1', (payload['email'],)).fetchone()
            if known:
                # Used up (and committed) before refusing, so the link stops working.
                auth_store.consume_challenge(s, db, 'signup.confirm', body['token'])
            elif _full(s, config):
                raise Conflict('Sorry, registration is full.')
            elif _over_confirm(s, db):
                raise Conflict('Registration is very busy. Try your link again in a few minutes.')
            # Use the link up in its own committed step before taking a place: of two
            # presses of one link, on any instance, only one gets past here.
            elif not auth_store.consume_challenge(s, db, 'signup.confirm', body['token']):
                h.send(403, {'error': LINK_INVALID})
                return
        if known:
            raise Conflict('This email address is already registered. Sign in with your email instead.')
        # The roster lives in the event data, access in the sign-in database: take the place first.
        try:
            pair, member = registration_desk.walk_in(
                s, {'name': payload['name'], 'company': payload['organisation'], 'checked_in': False}, 'self-registration')
        except registration_desk.Conflict as error:
            raise Conflict(str(error) + ' Fill in the form again to get a new link.') from None
        try:
            with db:
                created = access.create_credential(s, 'participant', payload['name'], pair, member)['credential']
                credential = db.execute('SELECT * FROM access_credentials WHERE id=?', (created['id'],)).fetchone()
                db.execute('UPDATE person_accounts SET email=? WHERE id=?', (payload['email'], credential['account_id']))
                token, ttl = account_links._sign_in(s, h, db, credential, 'email')
        except BaseException:
            _release_place(s, pair, member, payload['name'])
            raise
        # The person is registered and signed in; what follows only adds detail.
        try:
            _put(s, ANSWER + '%d:%d' % (pair, member),
                 {'name': payload['name'], 'email': payload['email'], 'credential': credential['id'],
                  'organisation': payload['organisation'], 'answers': payload['answers'],
                  'consent': bool(payload['consent']), 'registered': time.time()})
            event_commands._update_participant(s, {'pair': pair, 'member': member, 'email': payload['email']},
                                               'self-registration', {})
        except Exception as error:  # noqa: BLE001
            s.audit('self-registration', 'signup-details-failed', type(error).__name__)
        s.audit('self-registration', 'signup-confirmed', json.dumps({'pair': pair, 'member': member}))
    account_links._signed_in_response(s, h, token, ttl, credential, 'signup')


def _over_confirm(s, db):
    from account_links import _over
    return _over(s, db, 'signup-confirm-all', CONFIRM_LIMIT, CONFIRM_WINDOW)


def _release_place(s, pair, member, name):
    """Undo the place taken for a registration that could not finish."""
    import event_config
    row = event_config.roster_row(s, pair)
    # Leave the place alone if it now belongs to someone with access.
    if not row or row['members'][member - 1]['name'] != name or _holder(s, pair, member):
        return
    row['members'][member - 1]['name'] = ''
    rows = [r for r in event_config.list_roster(s) if r['pair'] != pair]
    event_config.save_roster(s, sorted([*rows, row], key=lambda r: r['pair']), allow_empty=True)


def export_csv(s):
    config = settings(s)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(['name', 'email', 'organisation', *[f['label'] for f in config['fields']], 'consent', 'registered_utc'])
    for item in sorted(_registered(s).values(), key=lambda x: x['registered']):
        row = [item['name'], item['email'], item['organisation'],
               *[item['answers'].get(f['id'], '') for f in config['fields']], 'yes' if item['consent'] else '',
               time.strftime('%Y-%m-%d %H:%M', time.gmtime(item['registered']))]
        # Spreadsheet apps run cells that start with these characters as formulas.
        writer.writerow(["'" + cell if isinstance(cell, str) and cell[:1] in ('=', '+', '-', '@', '\t', '\r') else cell for cell in row])
    return out.getvalue()


# ── routes ────────────────────────────────────────────────────────────

def handle_get(s, h, path):
    if path == PAGE:
        h.page('register.html')
        return True
    if path == FORM:
        if not s.hosted():
            h.send(404, {'error': 'not found'})
            return True
        with s.LOCK:
            h.send(200, public_view(s))
        return True
    if path in (ADMIN, EXPORT):
        import event_config
        if not event_config._admin(s, h):
            return True
        with s.LOCK:
            if path == ADMIN:
                h.send(200, admin_view(s))
            else:
                h.send(200, export_csv(s), 'text/csv; charset=utf-8',
                       {'Content-Disposition': 'attachment; filename=eventmarshal-registrations.csv'})
        return True
    return False


def handle_post(s, h, path, body):
    if path == ADMIN:
        import event_config
        if not event_config._admin(s, h):
            return True
        ident = s.event_access.session(s, h.headers)
        if ident and ident.get('impersonation'):
            h.send(403, {'error': 'Return to your own Admin profile to change registration.'})
            return True
        try:
            if not isinstance(body, dict):
                raise ValueError('Send the registration settings.')
            values = {k: v for k, v in body.items() if k != 'revision'}
            h.send(200, save(s, values, body.get('revision'), 'admin'))
        except Conflict as error:
            h.send(409, {'error': str(error)})
        except ValueError as error:
            h.send(400, {'error': str(error)})
        return True
    if path not in SIGN_IN_PATHS:
        return False
    if not s.hosted():
        h.send(404, {'error': 'not found'})
        return True
    try:
        {START: start, PEEK: peek, CONFIRM: confirm}[path](s, h, body)
    except Conflict as error:
        h.send(409, {'error': str(error)})
    except ValueError as error:
        h.send(400, {'error': str(error)})
    return True
