"""Composition tests for GuardedProvider + local HTTP Chat Completions adapter."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import unittest

from deployment.http_chat_adapter import ChatCompletionsHTTPAdapter
from deployment.provider_guard import GuardedProvider, ProviderGuardError


class _FixtureHandler(BaseHTTPRequestHandler):
    requests = 0

    def do_POST(self):
        type(self).requests += 1
        length = int(self.headers.get("Content-Length", "0"))
        json.loads(self.rfile.read(length))
        body = {
            "choices": [{"message": {"content": "guarded fixture response"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }
        raw = json.dumps(body).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *_args):
        pass


class GuardedHTTPAdapterIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _FixtureHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.endpoint = f"http://127.0.0.1:{cls.server.server_port}/v1/chat/completions"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def setUp(self):
        _FixtureHandler.requests = 0

    def test_guard_wraps_http_adapter_and_accounts_rate_card_cost(self):
        adapter = ChatCompletionsHTTPAdapter(
            endpoint_url=self.endpoint,
            model="local-fixture",
            input_price_per_million=1.0,
            output_price_per_million=2.0,
            max_output_tokens=20,
            timeout_seconds=3,
        )
        guarded = GuardedProvider(
            adapter,
            max_cost_usd=0.0001,
            max_calls=1,
            timeout_seconds=2,
        )

        response = guarded.generate("integration task")

        self.assertEqual(response.output, "guarded fixture response")
        self.assertEqual(response.cost_source, "configured_rate_card_estimate")
        self.assertAlmostEqual(response.cost, 0.00002)
        self.assertEqual(guarded.usage.calls, 1)
        self.assertAlmostEqual(guarded.usage.spent_cost_usd, 0.00002)
        self.assertEqual(_FixtureHandler.requests, 1)

        with self.assertRaisesRegex(ProviderGuardError, "call count"):
            guarded.generate("must not be sent")
        self.assertEqual(_FixtureHandler.requests, 1)

    def test_guard_remaining_budget_is_forwarded_as_adapter_preflight(self):
        adapter = ChatCompletionsHTTPAdapter(
            endpoint_url=self.endpoint,
            model="local-fixture",
            input_price_per_million=1.0,
            output_price_per_million=2.0,
            max_output_tokens=20,
            timeout_seconds=3,
        )
        # The estimated maximum is slightly above this budget. The HTTP
        # adapter must reject before sending. Nothing was sent, so nothing was
        # billed: the guard must stay usable and keep refusing for the same reason.
        guarded = GuardedProvider(
            adapter,
            max_cost_usd=0.00001,
            max_calls=2,
            timeout_seconds=2,
        )
        with self.assertRaisesRegex(RuntimeError, "estimated request cost"):
            guarded.generate("preflight")
        self.assertEqual(_FixtureHandler.requests, 0)
        with self.assertRaisesRegex(RuntimeError, "estimated request cost"):
            guarded.generate("second attempt")
        self.assertEqual(_FixtureHandler.requests, 0)
        self.assertEqual(guarded.usage.spent_cost_usd, 0.0)


if __name__ == "__main__":
    unittest.main()
