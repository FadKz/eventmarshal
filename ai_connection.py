"""The one AI connection every AI feature uses.

It is an OpenAI-compatible address, an optional API key and a model name. The
address can be a server on this computer or network, a gateway, or a provider.
Whoever installs EventMarshal sets it in the environment or in Admin > AI. The
environment wins, and Admin then shows the connection without changing it.

- EVENTMARSHAL_AI_BASE_URL, EVENTMARSHAL_AI_MODEL and EVENTMARSHAL_AI_API_KEY
  (a file in EVENTMARSHAL_SECRETS_DIR, or a variable) describe the connection.
- EVENTMARSHAL_AI_SOCKET sends it through a Unix-socket relay instead.
- EVENTMARSHAL_GATEWAY_ENABLED=0 turns AI off for the whole server.

A key saved in Admin is encrypted with a key made from the session secret and
tied to its address, so it can never be sent to a different one. It is not
returned by any route and is left out of the event backup.
"""
from collections import namedtuple
from contextlib import nullcontext
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import database

KEY = 'ai_connection'
PATH = '/api/admin/ai'
LEGACY_MODEL = 'tier/mid'
CACHE_SECONDS = 10
HEALTH_SECONDS = 60
CHAT_BYTES, MODELS_BYTES = 512 * 1024, 4 * 1024 * 1024
METADATA_V6 = ipaddress.ip_address('fd00:ec2::254')
# Each feature follows its environment variable when set (1 or 0), then the
# switch in Admin. Every one of them only runs when a person asks for it.
FEATURES = {
    'feedback': ('Judge feedback, note tidying and the room debrief', ''),
    'questions': ('Question drafts from a text or transcript', 'EVENTMARSHAL_ENGAGEMENT_AI_ENABLED'),
    'design': ('Room screen designer', 'EVENTMARSHAL_DESIGN_AI_ENABLED'),
    'assistant': ('Event Assistant for Admin and organizers', 'EVENTMARSHAL_ASSISTANT_ENABLED'),
}

Connection = namedtuple('Connection', 'base key model source socket')
_CACHE = {'db': None, 'at': 0.0, 'value': None}
_QUIRKS = {}
_HEALTH = {}
_HEALTH_LOCK = threading.Lock()


class AIError(RuntimeError):
    """A failed call, described for Admin without anything the server replied."""


class Conflict(ValueError):
    pass


# ── settings ───────────────────────────────────────────────────────────

def switched_off():
    return os.environ.get('EVENTMARSHAL_GATEWAY_ENABLED') == '0' or os.environ.get('EVENTMARSHAL_DEMO_ROLE_PASSWORDS') == '1'


def normalize(value):
    """The base address as OpenAI clients use it, normally ending in /v1."""
    problem = 'Enter the address of an OpenAI-compatible server, such as http://localhost:11434/v1 or https://api.openai.com/v1.'
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 300 or re.search(r'[\s\x00-\x1f\x7f]', value.strip()):
        raise ValueError(problem)
    try:
        parts = urlsplit(value.strip())
        port = parts.port
    except ValueError:
        raise ValueError(problem) from None
    if parts.scheme not in ('http', 'https') or not parts.hostname or not parts.hostname.isascii():
        raise ValueError(problem)
    if parts.username is not None or parts.password is not None or parts.query or parts.fragment:
        raise ValueError('Leave keys and options out of the address. Enter the API key in its own field.')
    path = re.sub(r'/(?:chat/completions|models)$', '', parts.path.rstrip('/')).rstrip('/')
    host = '[%s]' % parts.hostname if ':' in parts.hostname else parts.hostname
    return '%s://%s%s%s' % (parts.scheme, host, ':%d' % port if port else '', path or '/v1')


def _clean(value, limit, message):
    value = value.strip() if isinstance(value, str) else None
    if value is None or len(value) > limit or not value.isascii() or not value.isprintable():
        raise ValueError(message)
    return value


def _clean_key(value):
    value = _clean(value, 2000, 'The API key contains characters that keys do not use. Paste it again.')
    if ' ' in value:
        raise ValueError('The API key contains a space. Paste it again.')
    return value


def _environment_key(name):
    path = Path(os.environ.get('EVENTMARSHAL_SECRETS_DIR', '/run/secrets'), name)
    try:
        return path.read_text(encoding='utf-8').strip()
    except OSError:
        return os.environ.get(name, '').strip()


def _from_environment():
    """(connection, problem) from the environment, or (None, '') when it sets none."""
    raw, name = os.environ.get('EVENTMARSHAL_AI_BASE_URL', '').strip(), 'EVENTMARSHAL_AI_API_KEY'
    older = not raw
    if older:
        # The names question drafting used before there was one connection.
        raw, name = os.environ.get('TM_LLM_GATEWAY_URL', '').strip(), 'TM_LLM_GATEWAY_KEY'
    if not raw:
        return None, ''
    relay = '' if older else os.environ.get('EVENTMARSHAL_AI_SOCKET', '')
    model = os.environ.get('EVENTMARSHAL_AI_MODEL', '').strip()
    if not model and (older or relay or os.environ.get('EVENTMARSHAL_GATEWAY_ENABLED') == '1'):
        model = LEGACY_MODEL
    try:
        base, key = normalize(raw), _clean_key(_environment_key(name))
        model = _clean(model, 200, 'EVENTMARSHAL_AI_MODEL is not a usable model name.')
    except ValueError as error:
        return None, 'The AI settings in the server environment cannot be used. ' + str(error)
    if not model:
        return None, 'EVENTMARSHAL_AI_BASE_URL is set, but EVENTMARSHAL_AI_MODEL is not. Set it to the model to use.'
    return Connection(base, key, model, 'environment', relay), ''


def _db(s):
    return s.AUTH_DB or s.DB


def _stored(s, fresh=False):
    db = _db(s)
    if fresh or _CACHE['db'] is not db or time.monotonic() - _CACHE['at'] >= CACHE_SECONDS:
        with s.LOCK:
            row = db.execute('SELECT v FROM kv WHERE k=?', (KEY,)).fetchone()
        _CACHE.update(db=db, at=time.monotonic(), value=json.loads(row['v']) if row else {})
    return _CACHE['value']


def _cipher(s):
    return AESGCM(hmac.digest(s.CFG['secret'].encode(), b'eventmarshal:ai-connection:v1', 'sha256'))


def _seal(s, key, base):
    nonce = secrets.token_bytes(12)
    return (nonce + _cipher(s).encrypt(nonce, key.encode(), base.encode())).hex() if key else ''


def _unseal(s, stored):
    """The saved key, or None when it can no longer be read."""
    if not stored.get('key'):
        return ''
    box = bytes.fromhex(stored['key'])
    try:
        return _cipher(s).decrypt(box[:12], box[12:], stored['base'].encode()).decode()
    except InvalidTag:
        return None


def current(s):
    """The connection in use, or None."""
    if switched_off():
        return None
    found, problem = _from_environment()
    if found or problem:
        return found
    stored = _stored(s)
    if not stored.get('base'):
        return None
    key = _unseal(s, stored)
    return None if key is None else Connection(stored['base'], key, stored['model'], 'admin', '')


def feature(s, name):
    """True when this feature is switched on and there is a connection for it."""
    flag = os.environ.get(FEATURES[name][1]) if FEATURES[name][1] else None
    wanted = flag == '1' if flag in ('0', '1') else _stored(s).get('features', {}).get(name, True)
    return bool(wanted) and current(s) is not None


# ── transport ──────────────────────────────────────────────────────────

def _addresses(host, port, secure):
    """Resolve and check the server's addresses. The call then connects to exactly these."""
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise AIError('The address could not be found. Check the server name.') from None
    for *_, target in found:
        ip = ipaddress.ip_address(target[0].split('%')[0])
        ip = getattr(ip, 'ipv4_mapped', None) or ip
        # Cloud machines hand out their own credentials on these addresses.
        if ip.is_multicast or ip.is_unspecified or ip == METADATA_V6 or (ip.version == 4 and ip.is_link_local):
            raise AIError('This address cannot be used for AI.')
        if not secure and ip.is_global:
            raise AIError('Use https:// for a server on the internet. Plain http:// only works on this computer or a private network.')
    return found


class _Direct(http.client.HTTPConnection):
    def __init__(self, host, port, timeout, secure):
        super().__init__(host, port, timeout=timeout)
        self.secure = secure
        self.default_port = 443 if secure else 80

    def connect(self):
        failure = None
        for family, kind, protocol, _, target in _addresses(self.host, self.port, self.secure):
            sock = socket.socket(family, kind, protocol)
            try:
                sock.settimeout(self.timeout)
                sock.connect(target)
                self.sock = ssl.create_default_context().wrap_socket(sock, server_hostname=self.host) if self.secure else sock
                return
            except OSError as error:
                sock.close()
                failure = error
        raise failure or OSError('no address')


class _Relay(http.client.HTTPConnection):
    def __init__(self, path, timeout):
        super().__init__('localhost', timeout=timeout)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


def request(connection, method, path, body=None, timeout=60):
    """One call to the server. Redirects are not followed. Returns (status, JSON value or None)."""
    parts = urlsplit(connection.base)
    secure = parts.scheme == 'https'
    client = (_Relay(connection.socket, timeout) if connection.socket else
              _Direct(parts.hostname, parts.port or (443 if secure else 80), timeout, secure))
    limit = MODELS_BYTES if path == '/models' else CHAT_BYTES
    headers = {'Accept': 'application/json', 'User-Agent': 'EventMarshal'}
    if connection.key:
        headers['Authorization'] = 'Bearer ' + connection.key
    if body is not None:
        headers['Content-Type'] = 'application/json'
    try:
        client.request(method, parts.path + path, None if body is None else json.dumps(body).encode(), headers)
        response = client.getresponse()
        raw = response.read(limit + 1)
    except TimeoutError:
        raise AIError('The AI server took too long to answer.') from None
    except ssl.SSLError:
        raise AIError('A secure connection could not be made. Check the address and the server certificate.') from None
    except (OSError, http.client.HTTPException):
        raise AIError('The AI server could not be reached. Check that it is running and that this server can reach it.') from None
    finally:
        client.close()
    if len(raw) > limit:
        raise AIError('The AI server sent an answer that is too large.')
    try:
        return response.status, json.loads(raw)
    except ValueError:
        return response.status, None


def _refusal(status):
    if status in (401, 403):
        return 'The AI server refused the API key.'
    if status == 404:
        return 'The AI server does not know this address or model.'
    if status == 429:
        return 'The AI server is busy or its usage limit is reached.'
    if 300 <= status < 400:
        return 'The AI server sent a redirect. Enter its final address.'
    return 'The AI server answered with an error (HTTP %d).' % status


def models(connection, timeout=10):
    status, value = request(connection, 'GET', '/models', timeout=timeout)
    if status != 200:
        raise AIError(_refusal(status))
    rows = value.get('data') if isinstance(value, dict) else None
    if not isinstance(rows, list):
        raise AIError('The AI server did not return a list of models. Enter the model name yourself.')
    names = {row['id'] for row in rows if isinstance(row, dict) and isinstance(row.get('id'), str) and 0 < len(row['id']) <= 200}
    return sorted(names)[:1000]


def _adapt(quirks, value):
    """Servers differ in the options they take. Learn from a refusal; False when it names none of them."""
    text = json.dumps(value).lower() if value is not None else ''
    if 'max_completion_tokens' in text and not quirks.get('completion_tokens'):
        quirks['completion_tokens'] = True
    elif 'reasoning' in text and quirks.get('effort', 'none') is not None:
        quirks['effort'] = 'low' if quirks.get('effort', 'none') == 'none' else None
    elif 'temperature' in text and not quirks.get('no_temperature'):
        quirks['no_temperature'] = True
    else:
        return False
    return True


def chat(connection, messages, *, max_tokens=1024, temperature=0.3, timeout=90):
    """The model's text for these messages."""
    slot, ends = (connection.base, connection.model), time.monotonic() + timeout
    quirks = dict(_QUIRKS.get(slot, {}))
    while True:
        effort = quirks.get('effort', 'none')
        body = {'model': connection.model, 'messages': messages}
        if effort:
            body['reasoning_effort'] = effort
        # A model that insists on thinking spends part of its allowance on that.
        body['max_completion_tokens' if quirks.get('completion_tokens') else 'max_tokens'] = max_tokens + (0 if effort == 'none' else 4000)
        if not quirks.get('no_temperature'):
            body['temperature'] = temperature
        left = ends - time.monotonic()
        if left <= 0:
            raise AIError('The AI server took too long to answer.')
        status, value = request(connection, 'POST', '/chat/completions', body, timeout=left)
        if status == 200:
            break
        if status not in (400, 422) or not _adapt(quirks, value):
            raise AIError(_refusal(status))
    _QUIRKS[slot] = quirks
    try:
        choice = value['choices'][0]
        text = choice['message'].get('content') or ''
        text = re.sub(r'^\s*<think>.*?</think>', '', text, flags=re.S).strip()
    except (AttributeError, IndexError, KeyError, TypeError):
        raise AIError('The AI server sent an answer in an unknown format.') from None
    if not text:
        raise AIError('The model ran out of room before it answered. Choose one that thinks less.' if choice.get('finish_reason') == 'length'
                      else 'The model sent an empty answer.')
    return text


def complete(s, system, user, **options):
    """Ask the connected model. A slow model never holds up other requests, so
    the caller must check its session and workspace again before it saves anything."""
    connection = current(s)
    if connection is None:
        raise AIError('AI is not connected.')
    with s.WORKSPACE.guard.released() if s.WORKSPACE else nullcontext():
        text = chat(connection, [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}], **options)
    _note(connection, True)
    return text


def _slot(connection):
    return hashlib.sha256(repr(connection).encode()).hexdigest()


def _note(connection, ok):
    with _HEALTH_LOCK:
        slot = _slot(connection)
        for old in [key for key in _HEALTH if key != slot]:
            del _HEALTH[old]
        _HEALTH[slot] = (time.monotonic(), ok)


def ready(s):
    """Whether the server answered lately. Checked in the background: event pages never wait for it."""
    connection = current(s)
    if connection is None:
        return False
    with _HEALTH_LOCK:
        at, ok = _HEALTH.get(_slot(connection), (None, True))
        if at is not None and time.monotonic() - at < HEALTH_SECONDS:
            return ok
        _HEALTH[_slot(connection)] = (time.monotonic(), ok)
    threading.Thread(target=_probe, args=(connection,), daemon=True, name='ai-health').start()
    return ok


def _probe(connection):
    try:
        status, _ = request(connection, 'GET', '/models', timeout=5)
        # Not every server lists its models, so only a refusal or a fault counts.
        _note(connection, status not in (401, 403) and status < 500)
    except AIError:
        _note(connection, False)


# ── Admin route ────────────────────────────────────────────────────────

def describe(s):
    """Everything Admin sees. The key itself is never part of it."""
    stored = _stored(s, fresh=True)
    found, problem = _from_environment()
    off = switched_off()
    managed = 'off' if off else 'environment' if found or problem else 'admin'
    shown = found if managed == 'environment' else None
    if managed == 'admin' and stored.get('base') and _unseal(s, stored) is None:
        problem = 'The saved API key can no longer be read, because the server secret changed. Enter it again.'
    return {'managed_by': managed, 'connected': current(s) is not None, 'problem': '' if off else problem,
            'revision': stored.get('revision', 0),
            'base_url': shown.base if shown else stored.get('base', '') if managed == 'admin' else '',
            'model': shown.model if shown else stored.get('model', '') if managed == 'admin' else '',
            'has_key': bool(shown.key) if shown else bool(stored.get('key')) if managed == 'admin' else False,
            'features': [{'id': name, 'label': label, 'on': os.environ[flag] == '1' if fixed else stored.get('features', {}).get(name, True),
                          'fixed': fixed}
                         for name, (label, flag) in FEATURES.items()
                         for fixed in [bool(flag) and os.environ.get(flag) in ('0', '1')]]}


def _proposed(s, body, need_model=True):
    """The connection in a request. A blank key means the saved one, but only for the address it was saved with."""
    base = normalize(body.get('base_url'))
    key = _clean_key(body.get('api_key') or '')
    model = _clean(body.get('model') or '', 200, 'Enter the model name as the AI server lists it.')
    if need_model and not model:
        raise ValueError('Choose a model, or enter its name.')
    stored = _stored(s, fresh=True)
    if not key and stored.get('key') and body.get('clear_key') is not True:
        if stored['base'] != base:
            raise ValueError('The address changed. Enter the API key again, or tick "No key needed".')
        key = _unseal(s, stored)
        if key is None:
            raise ValueError('The saved API key can no longer be read. Enter it again.')
    return Connection(base, key, model, 'admin', '')


def save(s, body, actor):
    revision = body.get('revision')
    if type(revision) is not int:
        raise ValueError('Reload the AI settings before changing them.')
    features = body.get('features', {})
    if not isinstance(features, dict) or set(features) - set(FEATURES) or any(type(on) is not bool for on in features.values()):
        raise ValueError('Choose which features may use AI.')
    db = _db(s)
    with s.LOCK, database.named_lock(db, 'ai-connection'):
        stored = _stored(s, fresh=True)
        if revision != stored.get('revision', 0):
            raise Conflict('The AI settings changed since you opened this page. Reload and try again.')
        value = {'features': {**stored.get('features', {}), **features}, 'revision': revision + 1}
        if body.get('action') == 'save':
            if describe(s)['managed_by'] == 'admin':
                chosen = _proposed(s, body)
                value.update(base=chosen.base, model=chosen.model, key=_seal(s, chosen.key, chosen.base))
            else:
                value.update({name: stored[name] for name in ('base', 'model', 'key') if name in stored})
        with db:
            db.execute('INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v', (KEY, json.dumps(value)))
        _CACHE['db'] = None
        s.audit(actor, 'ai-connection', json.dumps({'action': body['action'], 'host': urlsplit(value.get('base', '')).hostname or '',
                                                    'model': value.get('model', ''), 'features': value['features']}))
    return describe(s)


def test(s, body):
    """Ask the server for its models, and the chosen model for one word."""
    managed = describe(s)['managed_by']
    if managed == 'environment':
        connection, problem = _from_environment()
        if not connection:
            raise ValueError(problem)
    else:
        connection = _proposed(s, body, need_model=False)
    result = {'ok': False, 'models': [], 'message': '', 'seconds': None}
    with s.WORKSPACE.guard.released() if s.WORKSPACE else nullcontext():
        listing = ''
        try:
            result['models'] = models(connection)
        except AIError as error:
            listing = str(error)
        if not connection.model:
            result.update(ok=not listing, message=listing or '%d models found. Choose one.' % len(result['models']))
            return result
        started = time.monotonic()
        try:
            chat(connection, [{'role': 'user', 'content': 'Reply with the single word: ready'}], max_tokens=64, timeout=60)
        except AIError as error:
            result['message'] = str(error)
            if result['models'] and connection.model not in result['models']:
                result['message'] += ' The server does not list this model.'
            return result
    result.update(ok=True, seconds=round(time.monotonic() - started, 1))
    result['message'] = '%s answered in %s seconds.' % (connection.model, result['seconds'])
    return result


def _admin(s, h):
    import event_config
    if not event_config._admin(s, h):
        return False
    ident = s.event_access.session(s, h.headers) if s.hosted() else None
    if ident and ident.get('impersonation'):
        h.send(403, {'error': 'Return to your own Admin profile to manage AI.'})
        return False
    return True


def handle_get(s, h, path):
    if path != PATH:
        return False
    if _admin(s, h):
        h.send(200, describe(s))
    return True


def handle_post(s, h, path, body):
    if path != PATH:
        return False
    if not _admin(s, h):
        return True
    action = body.get('action') if isinstance(body, dict) else None
    try:
        if action not in ('save', 'test', 'remove'):
            raise ValueError('Choose to save, test or remove the AI connection.')
        if switched_off():
            h.send(409, {'code': 'ai_off', 'error': 'AI is switched off for this server.'})
        elif action != 'test':
            h.send(200, save(s, body, 'admin'))
        elif not s.AI_SLOTS.acquire(blocking=False):
            h.send(503, {'error': 'AI is busy with other requests. Try again in a minute.'})
        else:
            try:
                h.send(200, test(s, body))
            finally:
                s.AI_SLOTS.release()
    except Conflict as error:
        h.send(409, {'code': 'ai_changed', 'error': str(error)})
    except ValueError as error:
        h.send(400, {'error': str(error)})
    return True
