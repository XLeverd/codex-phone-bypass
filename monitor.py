"""Read-only ChatGPT web-session adapter. Never used for inference."""

from urllib.parse import urlsplit

from credentials import Problem, request

WEB = 'https://chatgpt.com'
COOKIE = '__Secure-next-auth.session-token'


def session_cookies(state):
    cookies = {}
    for row in state.get('cookies', []):
        if row.get('domain', '').lstrip('.') != 'chatgpt.com':
            continue
        name = row.get('name', '')
        if name == COOKIE or (name.startswith(COOKIE + '.') and name[len(COOKIE)+1:].isdigit()):
            cookies[name] = row['value']
    if not cookies:
        raise Problem('No ChatGPT session cookie found in the export.')
    return cookies


def web_request(path, **kwargs):
    assert urlsplit(WEB + path).hostname == 'chatgpt.com'
    with request('GET', WEB + path, timeout=15, **kwargs) as response:
        if response.status_code != 200:
            if response.status_code == 401:
                raise Problem('ChatGPT rejected the web session or its access token. Export a fresh session.')
            raise Problem(f'ChatGPT monitoring HTTP {response.status_code}. Check the web session.')
        return response.json()


def usage(email, cookies):
    if not email:
        raise Problem('SIWC did not provide a verified email to match against the web session.')
    session = web_request('/api/auth/session', cookies=cookies)
    if (session.get('user', {}).get('email') or '').casefold() != email.casefold():
        raise Problem('Web session expired or belongs to a different account.')
    account = session.get('account') or {}
    account_id = account.get('id')
    token = session.get('accessToken')
    if not account_id or not token or account.get('structure') not in (None, 'personal'):
        raise Problem('A personal ChatGPT web session with an account ID is required.')
    data = web_request('/backend-api/wham/usage', headers={
        'Authorization': 'Bearer ' + token, 'ChatGPT-Account-Id': account_id,
        'Accept': 'application/json',
    })
    if data.get('email') and data['email'].casefold() != email.casefold():
        raise Problem('ChatGPT usage belongs to a different identity.')
    if data.get('account_id') and data['account_id'] != account_id:
        raise Problem('ChatGPT usage belongs to a different workspace.')
    pools = {}
    for group in ('rate_limit', 'code_review_rate_limit'):
        for window in ('primary_window', 'secondary_window'):
            row = (data.get(group) or {}).get(window) or {}
            if row:
                pools[f'{group}/{window}'] = {k: row.get(k) for k in (
                    'used_percent', 'reset_at', 'limit_window_seconds')}
    return {'source': 'chatgpt_web_usage', 'account_id': account_id, 'plan': data.get('plan_type'),
            'pools': pools, 'usage_url': WEB + '/settings/usage'}
