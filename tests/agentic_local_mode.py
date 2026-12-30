"""Local (loopback, keyless) model mode: config validation and a real OpenAI SDK round trip.

A fake OpenAI-compatible server runs on 127.0.0.1 inside the network-disabled container.
"""
import asyncio
import json
import threading
from decimal import Decimal as D
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from harness.agentic_mvp.agent import build_agent
from harness.agentic_mvp.budget import ReservationLedger
from harness.agentic_mvp.budget_model import ReservedModel
from harness.agentic_mvp.operational import build_from_config, local_models
from harness.agentic_mvp.policy import TrajectoryPolicy

SEEN = []


class FakeOpenAI(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        SEEN.append({'path': self.path, 'model': body['model'], 'auth': self.headers.get('Authorization'),
                     'tools': [t['function']['name'] for t in body.get('tools', [])]})
        has_tool_result = any(m.get('role') == 'tool' for m in body['messages'])
        if has_tool_result:
            message = {'role': 'assistant', 'content': 'LOCAL_DONE'}
            finish = 'stop'
        else:
            message = {'role': 'assistant', 'content': None, 'tool_calls': [
                {'id': 'call_1', 'type': 'function', 'function': {'name': 'probe', 'arguments': '{}'}}]}
            finish = 'tool_calls'
        raw = json.dumps({'id': 'x', 'object': 'chat.completion', 'created': 0, 'model': body['model'],
                          'choices': [{'index': 0, 'finish_reason': finish, 'message': message}],
                          'usage': {'prompt_tokens': 5, 'completion_tokens': 1, 'total_tokens': 6}}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


def config(**extra):
    base = {'mode': 'local', 'image': 'python:3.12-slim', 'max_weak_steps': 2,
            'base_url': 'http://127.0.0.1:11434', 'weak_model': 'gemma3:1b', 'strong_model': 'qwen3:4b'}
    base.update(extra)
    return base


def refused(cfg, text):
    try:
        build_from_config(cfg)
    except ValueError as exc:
        assert text in str(exc), (text, str(exc))
    else:
        raise AssertionError(f'accepted: {cfg}')


async def main():
    refused(config(base_url='https://api.example.invalid'), 'loopback')
    refused(config(base_url='http://172.29.0.1:11434'), 'loopback')
    refused(config(base_url='http://127.0.0.1:11434/v1'), 'scheme://host:port only')
    refused(config(strong_model='gemma3:1b'), 'two different')
    refused(config(api_key='x'), 'Expected exactly these keys')
    refused({'mode': 'remote', 'image': 'python:3.12-slim', 'max_weak_steps': 2}, 'not authorized')

    server = ThreadingHTTPServer(('127.0.0.1', 0), FakeOpenAI)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        weak, strong = local_models(config(base_url=f'http://127.0.0.1:{server.server_port}'))
        agent = build_agent(weak, strong, policy=TrajectoryPolicy(max_weak_steps=2))

        @agent.tool_plain
        def probe() -> str:
            return 'ok'

        result = await agent.run('use the probe tool, then finish')
        assert result.output == 'LOCAL_DONE', result.output
        assert [s['model'] for s in SEEN] == ['gemma3:1b', 'gemma3:1b'], SEEN
        assert all(s['path'] == '/v1/chat/completions' and 'probe' in s['tools'] for s in SEEN), SEEN
    finally:
        server.shutdown()
        server.server_close()

    # Real transport failure: a closed loopback port. The OpenAI SDK raises APIConnectionError
    # caused by httpx.ConnectError; the reservation must come back and the ledger stay usable.
    probe_socket = ThreadingHTTPServer(('127.0.0.1', 0), FakeOpenAI)
    closed_port = probe_socket.server_port
    probe_socket.server_close()
    ledger = ReservationLedger(D('1'))
    weak, strong = local_models(config(base_url=f'http://127.0.0.1:{closed_port}'))
    agent = build_agent(ReservedModel(weak, ledger=ledger, upper=D('0.5'), price=lambda r: D('0')),
                        ReservedModel(strong, ledger=ledger, upper=D('0.5'), price=lambda r: D('0')))
    try:
        await agent.run('probe')
    except Exception as exc:
        assert 'budget' not in type(exc).__name__.lower(), type(exc)
        print('closed port raised', type(exc).__name__)
    else:
        raise AssertionError('a closed port must fail')
    assert ledger.snapshot() == (D('0'), D('0'), False), ledger.snapshot()
    print('ARL_LOCAL_MODE_PASS')


if __name__ == '__main__':
    asyncio.run(main())
