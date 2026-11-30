"""Interactive console entry point; there is no background service."""

import json
import secrets
import threading
import webbrowser
from pathlib import Path

import jwt
import requests

from credentials import APP, Problem, Store, login
from monitor import session_cookies, usage
from proxy import make_server

VERSION = '1.2.0'
URL = 'http://127.0.0.1:8787'


def switch_account(store):
    profiles = list(store.profiles().items())
    if not profiles:
        raise Problem('No saved accounts. Sign in first.')
    active = (store.data.get('oauth') or {}).get('client')
    for index, (client, profile) in enumerate(profiles, 1):
        oauth = profile['oauth']
        label = oauth.get('email') or 'Account without a verified email'
        marker = ' [active]' if client == active else ''
        print(f'  {index}  {label}{marker}')
    choice = input('Account number (Enter cancels): ').strip()
    if not choice:
        return
    if not choice.isascii() or not choice.isdecimal() or len(choice) > len(str(len(profiles))):
        raise Problem('Invalid account number.')
    index = int(choice)
    if not 1 <= index <= len(profiles):
        raise Problem('Invalid account number.')
    store.activate(profiles[index - 1][0])
    print('Active account switched. The local proxy key is unchanged.')


def menu(store):
    while True:
        account = store.data.get('oauth') or {}
        web = store.data.get('web')
        print(f'\n{APP} {VERSION}  |  {URL}/v1')
        print(f"SIWC: {account.get('email') or ('signed in' if account else 'not connected')}"
              f"  |  Web monitoring: {'configured' if web else 'not connected'}\n")
        print('  1  Continue with ChatGPT / reconnect')
        print('  2  Connect browser session from a local JSON file')
        print('  3  Show live account limits and reset times')
        print('  4  Show local agent key and server address')
        print('  5  Generate a new local agent key')
        print('  6  Remove browser session from this app')
        print('  7  Add another ChatGPT account in this browser')
        print('  8  Open ChatGPT Usage in browser')
        print('  9  Sign in on another device / paste callback URL')
        print(' 10  List saved accounts and switch active account')
        print('  0  Exit and stop proxy')
        try:
            choice = input('\n> ').strip()
            if choice == '0':
                return
            if choice in ('1', '7'):
                login(store, new_account=choice == '7')
                print('ChatGPT plan usage connected.')
            elif choice == '9':
                mode = input('Reconnect the active account or add another? [R/a] ').strip().lower() if account else 'a'
                if mode not in ('', 'r', 'a'):
                    raise Problem('Choose R to reconnect or A to add another account.')
                login(store, new_account=mode == 'a', manual=True)
                print('ChatGPT plan usage connected.')
            elif choice == '10':
                switch_account(store)
            elif choice == '2':
                if not account.get('email'):
                    raise Problem('Sign in with ChatGPT before attaching a browser session.')
                path = Path(input('Path to local browser storage-state JSON: ').strip().strip('"')).expanduser()
                with path.open('rb') as file:
                    raw = file.read(8 * 1024 * 1024 + 1)
                if len(raw) > 8 * 1024 * 1024:
                    raise Problem('Browser export is larger than 8 MiB.')
                cookies = session_cookies(json.loads(raw))
                snapshot = usage(account['email'], cookies)
                store.update(web=cookies)
                print('Web monitoring connected. Plan:', snapshot['plan'] or 'unknown')
            elif choice == '3':
                if not web:
                    raise Problem('Connect a web session first.')
                print(json.dumps(usage(account.get('email'), web), indent=2))
            elif choice == '4':
                print(f"Base URL: {URL}/v1\nLocal key (keep private): {store.data['key']}")
            elif choice == '5' and input('Invalidate the current local key? [y/N] ').lower() == 'y':
                store.update(key='local-' + secrets.token_urlsafe(32))
                print('Local key replaced. Use option 4 to copy the new key.')
            elif choice == '6':
                store.update(web=None)
                print('Saved session removed from this app; browser session unchanged.')
            elif choice == '8':
                webbrowser.open('https://chatgpt.com/settings/usage')
            elif choice not in ('', '5'):
                print('Unknown option.')
        except Problem as error:
            print(error)
        except jwt.PyJWTError:
            print('Could not validate the ChatGPT identity token.')
        except (requests.RequestException, OSError, ValueError, KeyError, TypeError, AttributeError):
            print('Could not complete the operation. Check the file, session and connection.')


def main():
    try:
        with make_server(None) as listener:
            address = listener.server_address
            store = Store()
            listener.store = store
            worker = threading.Thread(target=listener.serve_forever, daemon=True)
            worker.start()
            try:
                print(f'Proxy listening on http://{address[0]}:{address[1]}')
                menu(store)
            except (KeyboardInterrupt, EOFError):
                pass
            finally:
                listener.shutdown()
                worker.join()
    except Exception:
        print('Could not start. Check that port 8787 is free and the local credential store is accessible.')
        try:
            input('Press Enter to close…')
        except (EOFError, KeyboardInterrupt):
            pass
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
