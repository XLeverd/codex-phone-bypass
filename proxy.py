"""Loopback-only OpenAI-compatible HTTP surface."""

import hmac
import json
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import requests

from credentials import Problem, RESOURCE, request
from monitor import usage


def responses_body(body):
    body = body.copy()
    if body.get('previous_response_id') or body.get('conversation') or body.get('background'):
        raise Problem('Send full history in input; stored conversations and background mode are unsupported.')
    if isinstance(body.get('input'), str):
        body['input'] = [{'role': 'user', 'content': body['input']}]
    if not isinstance(body.get('input'), list):
        raise Problem('input must be a string or an array.')
    body['input'] = [dict(x, role='developer') if isinstance(x, dict) and x.get('role') == 'system'
                     else x for x in body['input']]
    body.update(store=False, stream=True)
    return body


def chat_body(body):
    messages = body.get('messages')
    if not isinstance(messages, list) or body.get('n', 1) != 1:
        raise Problem('Expected a messages array and n=1.')
    items = []
    for msg in messages:
        role, content = msg['role'], msg.get('content')
        if role == 'tool' and isinstance(content, str):
            items.append(dict(type='function_call_output', call_id=msg['tool_call_id'], output=content))
            continue
        if role not in ('system', 'developer', 'user', 'assistant'):
            raise Problem('Unsupported message role or tool output.')
        if isinstance(content, list):
            parts = []
            for part in content:
                if part['type'] == 'text':
                    parts.append({'type': 'output_text' if role == 'assistant' else 'input_text',
                                  'text': part['text']})
                elif part['type'] == 'image_url' and role == 'user':
                    parts.append(dict(type='input_image', image_url=part['image_url']['url'],
                                      detail=part['image_url'].get('detail', 'auto')))
                else:
                    raise Problem('Unsupported content part.')
            content = parts
        if content is not None:
            items.append(dict(role=role, content=content))
        for call in msg.get('tool_calls', []):
            items.append(dict(type='function_call', call_id=call['id'], **call['function']))
    out = {'model': body.get('model'), 'input': items}
    tools = body.get('tools', [])
    if tools:
        if any(t['type'] != 'function' for t in tools):
            raise Problem('Only function tools are supported on Chat Completions.')
        out['tools'] = [dict(type='function', **t['function']) for t in tools]
    if 'tool_choice' in body:
        choice = body['tool_choice']
        out['tool_choice'] = dict(type='function', **choice['function']) if isinstance(choice, dict) else choice
    for key in ('temperature', 'top_p', 'parallel_tool_calls'):
        if key in body:
            out[key] = body[key]
    cap = body.get('max_completion_tokens', body.get('max_tokens'))
    if cap is not None:
        out['max_output_tokens'] = cap
    if 'reasoning_effort' in body:
        out['reasoning'] = {'effort': body['reasoning_effort']}
    if any(k in body for k in ('response_format', 'stop', 'logprobs', 'functions', 'function_call')):
        raise Problem('This Chat Completions option is unsupported; use Responses directly.')
    return responses_body(out)


def sse_events(response):
    # requests.iter_lines reads forward in small blocks; this keeps SSE interactive.
    for line in response.iter_lines(chunk_size=256):
        if line.startswith(b'data:') and line[5:].strip() != b'[DONE]':
            yield json.loads(line[5:])


def chat_message(result):
    text, tools = [], []
    for item in result.get('output', []):
        if item.get('type') == 'message':
            text.extend(p['text'] for p in item['content'] if p['type'] == 'output_text')
        elif item.get('type') == 'function_call':
            tools.append(dict(id=item['call_id'], type='function', function={
                'name': item['name'], 'arguments': item['arguments']}))
    msg = {'role': 'assistant', 'content': ''.join(text) or None}
    if tools:
        msg['tool_calls'] = tools
    finish = 'length' if result.get('status') == 'incomplete' else 'tool_calls' if tools else 'stop'
    return msg, finish


def make_server(store, port=8787):
    class Handler(BaseHTTPRequestHandler):
        @property
        def store(self):
            return self.server.store

        def setup(self):
            super().setup()
            self.connection.settimeout(30)

        def log_message(self, *_):
            pass

        def start(self, status, content='application/json', retry=None):
            self.send_response(status)
            self.send_header('Content-Type', content)
            self.send_header('Cache-Control', 'no-store')
            if retry and retry.isascii() and retry.isdecimal():
                self.send_header('Retry-After', retry)
            self.end_headers()
            self.started = True

        def send(self, status, data, retry=None):
            self.start(status, retry=retry)
            self.wfile.write(json.dumps(data, ensure_ascii=True).encode())

        def event(self, data, event=None):
            payload = b'[DONE]' if data is None else json.dumps(data).encode()
            prefix = f'event: {event}\n'.encode() if event else b''
            self.wfile.write(prefix + b'data: ' + payload + b'\n\n')
            self.wfile.flush()

        def error(self, status, message, code=None, retry=None):
            data = {'error': {'message': message, 'type': 'proxy_error', 'code': code}}
            if getattr(self, 'started', False):
                self.event(data, self.error_event)
            else:
                self.send(status, data, retry=retry)

        def dispatch(self):
            self.error_event = None
            host = self.server.server_port
            if self.headers.get('Host') not in (f'127.0.0.1:{host}', f'localhost:{host}'):
                return self.error(403, 'Use the local proxy address.')
            auth = self.headers.get('Authorization', '').encode('utf-8')
            if not hmac.compare_digest(auth, ('Bearer ' + self.store.data['key']).encode()):
                return self.error(401, 'A valid local proxy key is required.')
            if self.command == 'GET':
                return self.get_route()
            if self.path not in ('/v1/responses', '/v1/chat/completions'):
                return self.error(404, 'Unknown route.')
            if self.headers.get('Transfer-Encoding'):
                return self.error(400, 'Use a Content-Length request body.')
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 16 * 1024 * 1024:
                return self.error(413, 'Invalid body size (maximum 16 MiB).')
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict) or not isinstance(body.get('model'), str):
                return self.error(400, 'Specify a model in a JSON object.')
            return self.infer(body, self.path.endswith('/completions'))

        def get_route(self):
            data = self.store.data
            oauth = data.get('oauth') or {}
            if self.path == '/account':
                return self.send(200, {'connected': bool(oauth.get('access_token')),
                                       'email': oauth.get('email'), 'monitor_connected': bool(data.get('web'))})
            if self.path in ('/limits', '/resets'):
                if not data.get('web'):
                    return self.error(409, 'Connect a ChatGPT browser session in the menu.')
                snapshot = usage(oauth.get('email'), data['web'])
                if self.path == '/resets':
                    snapshot['pools'] = {name: {'reset_at': row['reset_at']}
                                         for name, row in snapshot['pools'].items()}
                return self.send(200, snapshot)
            if self.path != '/v1/models':
                return self.error(404, 'Unknown route.')
            token = self.store.access()
            with request('GET', RESOURCE + '/models', timeout=20,
                         headers={'Authorization': 'Bearer ' + token}) as res:
                if not res.ok:
                    return self.error(res.status_code, 'Could not retrieve SIWC models.')
                models = res.json().get('models', [])
                return self.send(200, {'object': 'list', 'data': [
                    {'id': m['slug'], 'object': 'model', 'owned_by': 'openai', 'name': m['display_name']}
                    for m in models if m.get('visibility') == 'list']})

        def infer(self, body, chat):
            outgoing = chat_body(body) if chat else responses_body(body)
            stream = body.get('stream') is True
            token = self.store.access()
            with request('POST', RESOURCE + '/responses', json=outgoing, stream=True,
                         timeout=(10, 180), headers={'Authorization': 'Bearer ' + token,
                                                    'Accept': 'text/event-stream'}) as res:
                if res.status_code != 200:
                    detail = res.json().get('error') or {}
                    code = detail.get('code') if isinstance(detail, dict) else None
                    return self.error(res.status_code if 400 <= res.status_code < 600 else 502,
                                      f'SIWC inference HTTP {res.status_code}.', code, res.headers.get('Retry-After'))
                self.consume(sse_events(res), body['model'], stream, chat)

        def consume(self, events, model, stream, chat):
            common = {'id': 'chatcmpl-' + uuid.uuid4().hex, 'created': int(time.time()), 'model': model}
            tools = {}

            def chunk(delta, finish=None):
                self.event({**common, 'object': 'chat.completion.chunk',
                            'choices': [{'index': 0, 'delta': delta, 'finish_reason': finish}]})

            for event in events:
                kind = event.get('type')
                result = event.get('response') or {}
                if not getattr(self, 'started', False) and kind in ('response.failed', 'error'):
                    code = (result.get('error') or event).get('code')
                    return self.error(429 if code == 'subscription_sharing_usage_limit_exceeded' else 502,
                                      'SIWC inference failed. See ChatGPT Usage for plan limits.', code)
                if stream:
                    if not getattr(self, 'started', False):
                        self.error_event = None if chat else 'error'
                        self.start(200, 'text/event-stream')
                        if chat:
                            chunk({'role': 'assistant'})
                    if not chat:
                        self.event(event, kind)
                    elif kind == 'response.output_text.delta':
                        chunk({'content': event['delta']})
                    elif kind == 'response.output_item.added' and event['item']['type'] == 'function_call':
                        item, index = event['item'], len(tools)
                        tools[event['output_index']] = index
                        chunk({'tool_calls': [dict(index=index, id=item['call_id'], type='function',
                                                   function={'name': item['name'], 'arguments': ''})]})
                    elif kind == 'response.function_call_arguments.delta' and event['output_index'] in tools:
                        chunk({'tool_calls': [dict(index=tools[event['output_index']],
                                                   function={'arguments': event['delta']})]})
                if kind in ('response.failed', 'error'):
                    if chat:
                        self.error(502, 'SIWC stream failed.', (result.get('error') or event).get('code'))
                    return
                if kind in ('response.completed', 'response.incomplete'):
                    if not chat:
                        if not stream:
                            self.send(200, result)
                    else:
                        msg, finish = chat_message(result)
                        if stream:
                            chunk({}, finish)
                            self.event(None)
                        else:
                            self.send(200, {**common, 'object': 'chat.completion', 'choices': [
                                {'index': 0, 'message': msg, 'finish_reason': finish}]})
                    return
            self.error(502, 'SIWC stream ended without a terminal event.')

        def handle_route(self):
            try:
                try:
                    self.dispatch()
                except Problem as e:
                    self.error(400, str(e))
                except requests.RequestException:
                    self.error(502, 'OpenAI upstream unavailable or timed out.')
                except (ValueError, TypeError, AttributeError, KeyError):
                    self.error(400 if not getattr(self, 'started', False) else 502, 'Invalid request or upstream response.')
            except (ConnectionError, TimeoutError):
                pass

        do_POST = do_GET = handle_route

    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    server.store = store
    return server
