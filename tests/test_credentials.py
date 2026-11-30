import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlencode, urlsplit

from credentials import Problem, Store, callback_query, login, protect


class CredentialTests(unittest.TestCase):
    def test_legacy_account_is_kept_and_sessions_follow_active_account(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'credentials.dat'
            first = {'client': 'oaiapp_first', 'sub': 'first'}
            second = {'client': 'oaiapp_second', 'sub': 'second'}
            path.write_bytes(protect(json.dumps({
                'host': 'host', 'key': 'local-key', 'oauth': first, 'web': {'cookie': 'first'},
            }).encode()))
            store = Store(path)
            store.save_login(second)
            self.assertIsNone(store.data['web'])
            store.update(web={'cookie': 'second'})
            store.activate(first['client'])
            store = Store(path)
            self.assertEqual(store.data['oauth'], first)
            self.assertEqual(store.data['web'], {'cookie': 'first'})
            self.assertEqual(store.data['key'], 'local-key')
            store.activate(second['client'])
            self.assertEqual(store.data['web'], {'cookie': 'second'})
            store.save_login({**second, 'access_token': 'new'})
            self.assertEqual(store.data['web'], {'cookie': 'second'})
            with self.assertRaises(Problem):
                store.save_login({**second, 'sub': 'different'})

    def test_callback_rejects_other_origin_paths_and_states(self):
        callback = 'http://127.0.0.1:1234/auth/callback'
        query = '?code=abc&state=match'
        self.assertEqual(callback_query(callback + query, callback, 'match')['code'], 'abc')
        for url in (callback.replace('1234', '1235') + query,
                    callback.replace('127.0.0.1', 'localhost') + query,
                    callback + '/other' + query,
                    callback + query + '#fragment',
                    callback + query + '&state=match',
                    callback + '?code=abc&state=wrong'):
            with self.subTest(url=url), self.assertRaises(Problem):
                callback_query(url, callback, 'match')

    def test_manual_login_exchanges_valid_callback_without_opening_browser(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / 'credentials.dat')
            def paste(_):
                params = parse_qs(urlsplit(output.call_args_list[0].args[1]).query)
                self.assertEqual(params['code_challenge_method'], ['S256'])
                return params['redirect_uri'][0] + '?' + urlencode({
                    'code': 'fixture', 'state': params['state'][0], 'client_id': 'oaiapp_test',
                })
            def verify(*args, **kwargs):
                params = parse_qs(urlsplit(output.call_args_list[0].args[1]).query)
                return {'nonce': params['nonce'][0], 'sub': 'test', 'email': 'test@example.com'}
            with patch('builtins.print') as output, patch('credentials.getpass', side_effect=paste), \
                    patch('credentials.webbrowser.open') as browser, \
                    patch('credentials.jwt.PyJWKClient', return_value=Mock()), \
                    patch('credentials.jwt.decode', side_effect=verify), \
                    patch('credentials.exchange', return_value={
                        'scope': 'resource.invoke chatgpt.tokens.use.direct', 'access_token': 'access',
                        'refresh_token': 'refresh', 'id_token': 'id',
                    }) as exchange:
                login(store, manual=True)
            browser.assert_not_called()
            self.assertEqual(exchange.call_args.args, ('oaiapp_test',))
            self.assertEqual(exchange.call_args.kwargs['code'], 'fixture')
            self.assertEqual(store.data['oauth']['email'], 'test@example.com')
