"""Local-only tests for the OpenAI-compatible HTTP adapter."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import unittest

from deployment.http_chat_adapter import (
    ChatCompletionsError,
    ChatCompletionsHTTPAdapter,
)


class _Handler(BaseHTTPRequestHandler):
    requests = []
    response_body = {
        "choices": [{"message": {"content": "local fixture answer"}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }
    status = 200

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length))
        type(self).requests.append({
            "path": self.path,
            "authorization": self.headers.get("Authorization"),
            "body": body,
        })
        raw = json.dumps(type(self).response_body).encode()
        self.send_response(type(self).status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *_args):
        pass


class ChatCompletionsHTTPAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.endpoint = f"http://127.0.0.1:{cls.server.server_port}/v1/chat/completions"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def setUp(self):
        _Handler.requests.clear()
        _Handler.response_body = {
            "choices": [{"message": {"content": "local fixture answer"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }
        _Handler.status = 200

    def make_adapter(self, **kwargs):
        settings = dict(
            endpoint_url=self.endpoint,
            model="fixture-model",
            input_price_per_million=1.0,
            output_price_per_million=2.0,
            max_output_tokens=20,
            api_key="fixture-secret",
        )
        settings.update(kwargs)
        return ChatCompletionsHTTPAdapter(**settings)

    def test_posts_chat_payload_and_normalizes_usage(self):
        adapter = self.make_adapter()
        response = adapter(
            "hello", timeout_seconds=2, max_cost_usd=0.001
        )
        self.assertEqual(response.output, "local fixture answer")
        self.assertEqual((response.input_tokens, response.output_tokens), (10, 5))
        self.assertAlmostEqual(response.cost, 0.00002)
        self.assertEqual(response.cost_source, "configured_rate_card_estimate")
        sent = _Handler.requests[0]
        self.assertEqual(sent["authorization"], "Bearer fixture-secret")
        self.assertEqual(sent["body"]["model"], "fixture-model")
        self.assertEqual(sent["body"]["messages"][-1]["content"], "hello")
        self.assertEqual(sent["body"]["max_tokens"], 20)

    def test_rejects_estimated_cost_before_network_request(self):
        adapter = self.make_adapter(max_output_tokens=1000)
        with self.assertRaisesRegex(ChatCompletionsError, "exceeds remaining budget"):
            adapter("hello", timeout_seconds=2, max_cost_usd=0.0001)
        self.assertEqual(_Handler.requests, [])

    def test_rejects_missing_usage(self):
        _Handler.response_body = {
            "choices": [{"message": {"content": "answer"}}]
        }
        with self.assertRaisesRegex(ChatCompletionsError, "token usage"):
            self.make_adapter()("hello", timeout_seconds=2, max_cost_usd=0.001)

    def test_rejects_malformed_completion(self):
        _Handler.response_body = {"choices": [] , "usage": {}}
        with self.assertRaises(ChatCompletionsError):
            self.make_adapter()("hello", timeout_seconds=2, max_cost_usd=0.001)

    def test_http_error_does_not_expose_authorization_or_untrusted_body(self):
        _Handler.status = 401
        _Handler.response_body = {"error": "credential fixture-secret was rejected"}
        with self.assertRaises(ChatCompletionsError) as caught:
            self.make_adapter()("hello", timeout_seconds=2, max_cost_usd=0.001)
        self.assertNotIn("fixture-secret", str(caught.exception))
        self.assertNotIn("credential", str(caught.exception))
        self.assertIn("HTTP 401", str(caught.exception))

    def test_preflight_estimate_includes_system_prompt(self):
        adapter = self.make_adapter(max_output_tokens=20)
        # This budget covers the old task-only estimate but not the system
        # prompt plus task; rejection must happen before the HTTP request.
        with self.assertRaisesRegex(ChatCompletionsError, "exceeds remaining budget"):
            adapter("x", timeout_seconds=2, max_cost_usd=0.000045)
        self.assertEqual(_Handler.requests, [])

    def test_non_local_http_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            self.make_adapter(endpoint_url="http://example.com/v1/chat/completions")

    def test_invalid_rate_card_and_token_limit_are_rejected(self):
        with self.assertRaises(ValueError):
            self.make_adapter(input_price_per_million=float("inf"))
        with self.assertRaises(ValueError):
            self.make_adapter(max_output_tokens=0)


if __name__ == "__main__":
    unittest.main()
