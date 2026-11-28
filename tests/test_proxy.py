import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from credentials import Problem, Store
from monitor import COOKIE, session_cookies, usage
from proxy import chat_body, make_server, responses_body


class Fixtures:
    def __init__(self, status=200, body=None, events=()):
        self.status_code = status
        self.ok = status == 200
        self.body = body
        self.events = events
        self.headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def json(self):
        return self.body

    def iter_lines(self, **_):
        return iter(b'data: ' + json.dumps(x).encode() for x in self.events)


class ProxyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / 'credentials.dat')
        self.http = make_server(self.store, 0)
        thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.url = f'http://127.0.0.1:{self.http.server_port}'

    def call(self, path, body=None, **headers):
        return requests.request('GET' if body is None else 'POST', self.url + path,
                                headers={'Authorization': 'Bearer ' + self.store.data['key'], **headers},
                                json=body, timeout=5)

    def test_auth_host_and_rotation(self):
        previous = self.store.data['key']
        self.assertEqual(self.call('/account').status_code, 200)
        self.assertEqual(self.call('/account', Authorization='Bearer fake').status_code, 401)
        self.assertEqual(self.call('/account', Host='example.com').status_code, 403)
        self.store.update(key='rotated')
        self.assertEqual(self.call('/account', Authorization='Bearer ' + previous).status_code, 401)
        self.assertEqual(Store(self.store.path).data['key'], 'rotated')

    def test_monitor_never_exposes_secrets(self):
        self.assertEqual(self.call('/limits').status_code, 409)
        self.store.update(oauth={'email': 'user@example.com', 'access_token': 'secret'}, web={'cookie': 'secret'})
        with patch('proxy.usage', return_value={'pools': {'weekly': {'reset_at': 10, 'used_percent': 20}}}):
            self.assertEqual(self.call('/limits').json()['pools']['weekly']['used_percent'], 20)
            self.assertEqual(self.call('/resets').json()['pools']['weekly'], {'reset_at': 10})
        self.assertNotIn('secret', self.call('/account').text)

    def test_inference(self):
        terminal = {'type': 'response.completed', 'response': {'id': 'r1', 'status': 'completed',
                    'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': 'OK'}]}]}}
        with patch.object(self.store, 'access', return_value='mock-access'), patch('proxy.request',
                return_value=Fixtures(events=[{'type': 'response.output_text.delta', 'delta': 'OK'}, terminal])) as req:
            out = self.call('/v1/responses', {'model': 'test', 'input': 'ping'})
            self.assertEqual(out.json()['status'], 'completed')
            self.assertTrue(req.call_args.kwargs['json']['stream'])
            self.assertFalse(req.call_args.kwargs['json']['store'])
            out = self.call('/v1/chat/completions', {'model': 'test', 'stream': True,
                                                     'messages': [{'role': 'user', 'content': 'ping'}]})
            self.assertIn('"content": "OK"', out.text)
            self.assertIn('[DONE]', out.text)

    def test_terminal_failure_is_not_success(self):
        failed = {'type': 'response.failed', 'response': {'error': {'code': 'subscription_sharing_usage_limit_exceeded'}}}
        with patch.object(self.store, 'access', return_value='mock-access'), patch('proxy.request',
                return_value=Fixtures(events=[{'type': 'response.created'}, failed])):
            body = {'model': 'test', 'messages': []}
            self.assertEqual(self.call('/v1/chat/completions', body).status_code, 429)
            stream = self.call('/v1/chat/completions', {**body, 'stream': True}).text
            self.assertIn('subscription_sharing_usage_limit_exceeded', stream)
            self.assertNotIn('[DONE]', stream)


class TranslationTests(unittest.TestCase):
    def test_store_refresh_persists_rotated_token(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'credentials.dat'
            store = Store(path)
            store.update(oauth={'client': 'oaiapp_test', 'access_token': 'expired',
                                'refresh_token': 'old', 'expires': time.time() - 60,
                                'scope': 'resource.invoke chatgpt.tokens.use.direct'})
            with patch('credentials.exchange', return_value={
                    'access_token': 'fresh', 'refresh_token': 'rotated'}) as exchange:
                self.assertEqual(store.access(), 'fresh')
                self.assertEqual(store.access(), 'fresh')
                self.assertEqual(exchange.call_count, 1)
            self.assertEqual(Store(path).data['oauth']['refresh_token'], 'rotated')

    def test_tool_history(self):
        data = chat_body({'messages': [{'role': 'system', 'content': 'test'}, {'role': 'assistant',
            'tool_calls': [{'id': 'c', 'function': {'name': 'f', 'arguments': '{}'}}]},
            {'role': 'tool', 'tool_call_id': 'c', 'content': 'result'}]})
        self.assertEqual(data['input'][0]['role'], 'developer')
        self.assertEqual(data['input'][1]['call_id'], data['input'][2]['call_id'])
        with self.assertRaises(Problem):
            responses_body({'input': [], 'previous_response_id': 'old'})

    def test_monitor_cookie_filter_identity_and_reset(self):
        cookies = session_cookies({'cookies': [{'name': COOKIE, 'domain': 'evil.example', 'value': 'wrong'},
                                              {'name': COOKIE, 'domain': '.chatgpt.com', 'value': 'right'}]})
        self.assertEqual(cookies, {COOKIE: 'right'})
        account = {'user': {'email': 'user@example.com'}, 'account': {'id': 'id', 'structure': 'personal'},
                   'accessToken': 'fake'}
        with patch('monitor.web_request', return_value=account) as req:
            with self.assertRaises(Problem):
                usage('other@example.com', cookies)
            self.assertEqual(req.call_count, 1)
        with patch('monitor.web_request', side_effect=[account, {'plan_type': 'plus',
                'rate_limit': {'primary_window': {'used_percent': 27, 'reset_at': 100}}}]):
            self.assertEqual(usage('user@example.com', cookies)['pools']['rate_limit/primary_window']['reset_at'], 100)


if __name__ == '__main__':
    unittest.main()
