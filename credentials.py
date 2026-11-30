"""Local credentials and the documented Sign in with ChatGPT flow."""

import json
import os
import secrets
import tempfile
import threading
import time
import uuid
import warnings
import webbrowser
from getpass import GetPassWarning, getpass
from hashlib import sha256
from base64 import urlsafe_b64encode
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import jwt
import requests

AUTH = 'https://auth.openai.com'
RESOURCE = 'https://api.openai.com/v1'
APP = 'Codex Phone Bypass'
SCOPES = 'openid profile email offline_access resource.invoke chatgpt.tokens.use.direct'
REQUIRED = {'resource.invoke', 'chatgpt.tokens.use.direct'}


class Problem(Exception):
    """A short diagnostic safe to show without leaking credentials."""


def request(method, url, **kwargs):
    with requests.Session() as session:
        session.trust_env = False
        return session.request(method, url, allow_redirects=False, **kwargs)


def protect(data, decrypt=False):
    if os.name != 'nt':
        return data
    import win32crypt
    if decrypt:
        return win32crypt.CryptUnprotectData(data, None, None, None, 1)[1]
    return win32crypt.CryptProtectData(data, APP, None, None, None, 1)


class Store:
    def __init__(self, path=None):
        root = Path(os.environ.get('LOCALAPPDATA', Path.home() / '.local/share'))
        self.path = path or root / 'codex-phone-bypass' / 'credentials.dat'
        self.lock = threading.RLock()
        try:
            self.data = json.loads(protect(self.path.read_bytes(), decrypt=True))
        except FileNotFoundError:
            self.data = {'host': f'urn:uuid:{uuid.uuid4()}', 'key': 'local-' + secrets.token_urlsafe(32)}
            self.update()

    def update(self, **entries):
        with self.lock:
            data = {**self.data, **entries}
            if data.get('oauth'):
                client = data['oauth'].get('client')
                if client:
                    data['profiles'] = {**data.get('profiles', {}), client: {
                        'oauth': data['oauth'], 'web': data.get('web'),
                    }}
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.path.parent)
            try:
                with os.fdopen(fd, 'wb') as file:
                    file.write(protect(json.dumps(data).encode()))
                    file.flush()
                    os.fsync(file.fileno())
                os.replace(tmp, self.path)
            finally:
                Path(tmp).unlink(missing_ok=True)
            self.data = data

    def profiles(self):
        with self.lock:
            profiles = self.data.get('profiles', {}).copy()
            oauth = self.data.get('oauth') or {}
            if oauth.get('client'):
                profiles[oauth['client']] = {'oauth': oauth, 'web': self.data.get('web')}
            return profiles

    def activate(self, client):
        with self.lock:
            profiles = self.profiles()
            if client not in profiles:
                raise Problem('Account not found.')
            self.update(profiles=profiles, **profiles[client])

    def save_login(self, record):
        with self.lock:
            profiles = self.profiles()
            previous = profiles.get(record['client']) or {}
            if previous and previous['oauth']['sub'] != record['sub']:
                raise Problem('The returned identity does not match this sign-in.')
            self.update(profiles=profiles, oauth=record, web=previous.get('web'))

    def access(self):
        with self.lock:
            current = self.data.get('oauth') or {}
            if not current.get('access_token'):
                raise Problem('Continue with ChatGPT first.')
            if current['expires'] > time.time() + 90:
                return current['access_token']
            result = exchange(current['client'], grant_type='refresh_token',
                              refresh_token=current['refresh_token'])
            updated = token_record(result, current['client'], current)
            self.update(oauth=updated)
            return updated['access_token']


def exchange(client, **values):
    with request('POST', AUTH + '/api/accounts/oauth/token', timeout=25,
                 data={'client_id': client, 'resource': RESOURCE, **values}) as result:
        if result.status_code != 200:
            raise Problem(f'OAuth HTTP {result.status_code}. Try signing in again if it persists.')
        return result.json()


def token_record(result, client, old):
    scope = result.get('scope', old.get('scope', ''))
    if not REQUIRED.issubset(scope.split()):
        raise Problem('ChatGPT plan usage permission was not granted.')
    access = result.get('access_token')
    refresh = result.get('refresh_token') or old.get('refresh_token')
    if not access or not refresh:
        raise Problem('OAuth response is missing required tokens.')
    return {**old, 'client': client, 'access_token': access, 'refresh_token': refresh,
            'scope': scope, 'expires': time.time() + int(result.get('expires_in', 3600))}


def callback_query(url, callback, state):
    try:
        parts = urlsplit(url)
        expected = urlsplit(callback)
        if (parts.scheme, parts.netloc, parts.path, parts.fragment) != (
                expected.scheme, expected.netloc, expected.path, ''):
            raise ValueError
        values = parse_qs(parts.query, keep_blank_values=True, max_num_fields=32)
        if any(len(value) != 1 for value in values.values()):
            raise ValueError
        query = {key: value[0] for key, value in values.items()}
        if not secrets.compare_digest(query.get('state', '').encode(), state.encode()):
            raise ValueError
        if not (query.get('code') or query.get('error')):
            raise ValueError
        return query
    except ValueError:
        raise Problem('Invalid callback URL or sign-in state. Use the URL from this attempt.') from None


def login(store, new_account=False, manual=False):
    old = {} if new_account else store.data.get('oauth') or {}
    client = old.get('client', 'dynamic_agent_client')
    state, nonce, verifier = (secrets.token_urlsafe(48) for _ in range(3))
    challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip('=')
    received = {}

    class Callback(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(4)

        def log_message(self, *_):
            pass

        def do_GET(self):
            try:
                if self.headers.get('Host') != f'127.0.0.1:{self.server.server_port}':
                    raise Problem('Invalid host.')
                query = callback_query(f'http://127.0.0.1:{self.server.server_port}' + self.path,
                                       callback, state)
            except Problem:
                self.send_error(400)
                return
            received.update(query)
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(b'Return to the console to see whether sign-in succeeded.')

    with HTTPServer(('127.0.0.1', 0), Callback) as server:
        server.timeout = 0.5
        callback = f'http://127.0.0.1:{server.server_port}/auth/callback'
        params = dict(client_id=client, ext_agent_host_id=store.data['host'],
                      response_type='code', redirect_uri=callback, scope=SCOPES,
                      resource=RESOURCE, state=state, nonce=nonce,
                      code_challenge_method='S256', code_challenge=challenge)
        if client == 'dynamic_agent_client':
            params['agent_name_hint'] = APP
        elif old.get('id_token') and not manual:
            params['id_token_hint'] = old['id_token']
        url = AUTH + '/api/accounts/authorize?' + urlencode(params)
        deadline = time.monotonic() + 180
        if manual:
            print('Open this private sign-in link in a browser on your other device:', url)
            print('After consent, the browser may show a connection error. Copy its full address.')
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter('error', GetPassWarning)
                    pasted = getpass('Paste the callback URL here within 3 minutes (hidden; Enter cancels): ').strip()
            except (EOFError, KeyboardInterrupt):
                raise Problem('Sign-in cancelled.') from None
            except GetPassWarning:
                raise Problem('Use an interactive terminal that supports hidden input.') from None
            if not pasted:
                raise Problem('Sign-in cancelled.')
            if time.monotonic() >= deadline:
                raise Problem('Sign-in timed out. Start a new attempt.')
            received.update(callback_query(pasted, callback, state))
        else:
            if not webbrowser.open(url):
                print('Open this private sign-in link on this computer:', url)
            print('Waiting up to 3 minutes for browser consent…')
            while not received and time.monotonic() < deadline:
                server.handle_request()
    if not received.get('code') or 'error' in received:
        raise Problem('Sign-in timed out or consent was not granted.')
    issued = received.get('client_id') or old.get('client') or ''
    if not issued.startswith('oaiapp_') or (old and issued != client):
        raise Problem('Unexpected OAuth client registration.')
    result = exchange(issued, grant_type='authorization_code', code=received['code'],
                      code_verifier=verifier, redirect_uri=callback)
    record = token_record(result, issued, {})
    token = result.get('id_token', '')
    keys = jwt.PyJWKClient(AUTH + '/.well-known/jwks.json', timeout=15)
    claims = jwt.decode(token, keys.get_signing_key_from_jwt(token).key, algorithms=['RS256'],
                        issuer=AUTH, audience=issued, options={'require': ['exp', 'sub', 'nonce']})
    if claims['nonce'] != nonce or not claims['sub'] or (old and claims['sub'] != old['sub']):
        raise Problem('The returned identity does not match this sign-in.')
    email = claims.get('email')
    if claims.get('email_verified') is False:
        email = None
    record.update(sub=claims['sub'], email=email, id_token=token)
    store.save_login(record)
