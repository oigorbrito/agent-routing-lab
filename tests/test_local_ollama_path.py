"""Local-only tests for the real-model path on a loopback server (for example Ollama).

A fake OpenAI-compatible and Ollama-API server runs on 127.0.0.1. No real model,
network beyond loopback, credential or cost is involved.
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import threading
import unittest
from contextlib import redirect_stdout
from importlib import util
from pathlib import Path

from deployment.http_chat_adapter import ChatCompletionsHTTPAdapter, is_loopback_endpoint
from deployment.provider_config import ProviderConfigurationError, ProviderRuntimeConfig, load_provider_config
from deployment.provider_factory import build_guarded_http_model_binding
from examples.ollama_cli.factory import build_run, chat_completions_url

ROOT = Path(__file__).resolve().parents[1]


def _load_preflight():
    spec = util.spec_from_file_location("arl_ollama_preflight", ROOT / "scripts" / "ollama_preflight.py")
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _FakeOllama(BaseHTTPRequestHandler):
    answers = {"weak-m": "41", "strong-m": "The answer is 42."}
    pulled = {"weak-m", "strong-m"}
    capabilities = {"weak-m": ["completion"], "strong-m": ["completion", "tools"]}
    requests: list = []

    def _send(self, body: dict, status: int = 200) -> None:
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/api/version":
            self._send({"version": "0.0-fake"})
        elif self.path == "/api/tags":
            self._send({"models": [{"name": f"{m}:latest", "model": f"{m}:latest"} for m in sorted(self.pulled)]})
        else:
            self._send({"error": "not found"}, 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
        type(self).requests.append({"path": self.path, "authorization": self.headers.get("Authorization"),
                                    "model": body.get("model")})
        if self.path == "/api/show":
            self._send({"capabilities": self.capabilities.get(body["model"], [])})
        elif self.path == "/v1/chat/completions":
            self._send({"choices": [{"message": {"content": self.answers[body["model"]]}}],
                        "usage": {"prompt_tokens": 12, "completion_tokens": 3}})
        else:
            self._send({"error": "not found"}, 404)

    def log_message(self, *_args):
        pass


class LoopbackServerTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeOllama)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def setUp(self):
        _FakeOllama.requests.clear()

    def env(self, **extra):
        env = {
            "ROUTING_LIVE_ENABLED": "1",
            "ROUTING_PROVIDER": "openai-compatible-chat-completions",
            "ROUTING_KEYLESS_LOOPBACK": "1",
            "ROUTING_TOTAL_MAX_COST_USD": "0.01",
            "ROUTING_TOTAL_MAX_CALLS": "2",
            "ARL_OLLAMA_URL": self.base,
            "ARL_WEAK_MODEL": "weak-m",
            "ARL_STRONG_MODEL": "strong-m",
        }
        env.update(extra)
        return env


class ZeroRateCardTests(unittest.TestCase):
    def adapter(self, url, price):
        return ChatCompletionsHTTPAdapter(endpoint_url=url, model="m",
                                          input_price_per_million=price, output_price_per_million=price)

    def test_loopback_hosts_are_recognized_and_private_addresses_are_not(self):
        for url in ("http://localhost:11434", "http://127.0.0.1:1/x", "http://[::1]:11434/v1"):
            self.assertTrue(is_loopback_endpoint(url), url)
        for url in ("http://172.29.0.1:11434", "https://api.example.invalid/v1", "http://localhost.evil.invalid"):
            self.assertFalse(is_loopback_endpoint(url), url)

    def test_zero_price_is_accepted_for_a_loopback_endpoint(self):
        self.adapter("http://127.0.0.1:11434/v1/chat/completions", 0.0)
        self.adapter("http://localhost:11434/v1/chat/completions", 0)

    def test_zero_price_is_refused_for_a_remote_endpoint(self):
        with self.assertRaisesRegex(ValueError, "zero only for a loopback endpoint"):
            self.adapter("https://provider.example.invalid/v1/chat/completions", 0.0)

    def test_negative_infinite_and_boolean_prices_are_refused(self):
        for price in (-0.1, float("inf"), float("nan"), True):
            with self.assertRaisesRegex(ValueError, "finite and non-negative"):
                self.adapter("http://127.0.0.1:11434/v1/chat/completions", price)

    def test_plain_http_to_a_private_address_is_still_refused(self):
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            self.adapter("http://172.29.0.1:11434/v1/chat/completions", 1.0)


class KeylessLoopbackConfigTests(unittest.TestCase):
    BASE = {"ROUTING_LIVE_ENABLED": "1", "ROUTING_PROVIDER": "openai-compatible-chat-completions",
            "ROUTING_TOTAL_MAX_COST_USD": "0.01", "ROUTING_TOTAL_MAX_CALLS": "2"}

    def test_keyless_opt_in_loads_without_a_credential(self):
        config = load_provider_config({**self.BASE, "ROUTING_KEYLESS_LOOPBACK": "1"})
        self.assertTrue(config.keyless_loopback)
        self.assertIsNone(config.api_key)
        self.assertIsNone(config.api_key_env)

    def test_missing_key_without_opt_in_is_still_refused_with_a_hint(self):
        with self.assertRaisesRegex(ProviderConfigurationError, "ROUTING_KEYLESS_LOOPBACK"):
            load_provider_config(dict(self.BASE))

    def test_key_and_keyless_together_are_refused(self):
        with self.assertRaisesRegex(ProviderConfigurationError, "not both"):
            load_provider_config({**self.BASE, "ROUTING_KEYLESS_LOOPBACK": "1",
                                  "ROUTING_API_KEY_ENV": "FIXTURE_KEY", "FIXTURE_KEY": "x"})

    def test_keyless_config_refuses_a_remote_endpoint_in_the_factory(self):
        config = load_provider_config({**self.BASE, "ROUTING_KEYLESS_LOOPBACK": "1"})
        with self.assertRaisesRegex(ValueError, "only loopback endpoints"):
            build_guarded_http_model_binding(
                config, model_id="m", endpoint_url="https://provider.example.invalid/v1/chat/completions",
                input_price_per_million=1.0, output_price_per_million=1.0,
            )

    def test_a_hand_built_config_without_key_or_opt_in_is_refused(self):
        config = ProviderRuntimeConfig(True, "openai-compatible-chat-completions", None, None, 0.01, 2, 30.0)
        with self.assertRaisesRegex(ValueError, "no credential"):
            build_guarded_http_model_binding(
                config, model_id="m", endpoint_url="http://127.0.0.1:11434/v1/chat/completions",
                input_price_per_million=0.0, output_price_per_million=0.0,
            )


class OllamaFactoryTests(LoopbackServerTestCase):
    def test_cascade_escalates_from_weak_to_strong_and_costs_zero(self):
        runtime, request = build_run(self.env())
        try:
            response = runtime.run(request)
        finally:
            runtime.close()
        self.assertEqual(response.status, "success")
        self.assertIn("42", response.final_answer)
        self.assertEqual([c["model_id"] for c in response.model_calls], ["weak-m", "strong-m"])
        self.assertEqual(response.total_cost, 0.0)
        self.assertEqual({c["cost_source"] for c in response.model_calls}, {"local_zero_rate_card"})
        chat = [r for r in _FakeOllama.requests if r["path"] == "/v1/chat/completions"]
        self.assertEqual(len(chat), 2)
        self.assertTrue(all(r["authorization"] is None for r in chat), "no credential header is sent")

    def test_disabled_live_mode_is_refused_before_any_request(self):
        with self.assertRaisesRegex(ValueError, "disabled"):
            build_run({"ARL_OLLAMA_URL": self.base})
        self.assertEqual(_FakeOllama.requests, [])

    def test_non_loopback_url_and_identical_models_are_refused(self):
        with self.assertRaisesRegex(ValueError, "loopback"):
            build_run(self.env(ARL_OLLAMA_URL="http://172.29.0.1:11434"))
        with self.assertRaisesRegex(ValueError, "two different"):
            build_run(self.env(ARL_STRONG_MODEL="weak-m"))

    def test_url_helper_appends_the_openai_compatible_path(self):
        self.assertEqual(chat_completions_url("http://127.0.0.1:11434/"),
                         "http://127.0.0.1:11434/v1/chat/completions")


class OllamaPreflightTests(LoopbackServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.preflight = _load_preflight()

    def test_all_checks_pass_and_tool_capability_is_reported(self):
        lines = self.preflight.run_checks(self.base, ["weak-m", "strong-m"], chat_probe=True, timeout=5)
        statuses = [s for s, _ in lines]
        self.assertNotIn("MISSING", statuses)
        text = "\n".join(m for _, m in lines)
        self.assertIn("weak-m capabilities: completion; tool calling: no", text)
        self.assertIn("strong-m capabilities: completion, tools; tool calling: yes", text)
        self.assertEqual(text.count("content and token usage returned"), 2)

    def test_a_model_that_is_not_pulled_is_missing_and_nothing_is_downloaded(self):
        lines = self.preflight.run_checks(self.base, ["weak-m", "absent-m"], chat_probe=False, timeout=5)
        self.assertIn(("MISSING", "model absent-m is not pulled (run: ollama pull absent-m)"), lines)
        self.assertFalse(any(r["path"] == "/api/pull" for r in _FakeOllama.requests))

    def test_non_loopback_and_unreachable_servers_are_missing(self):
        lines = self.preflight.run_checks("http://172.29.0.1:11434", ["weak-m"], chat_probe=False, timeout=5)
        self.assertEqual(lines[0][0], "MISSING")
        closed = ThreadingHTTPServer(("127.0.0.1", 0), _FakeOllama)
        port = closed.server_port
        closed.server_close()
        lines = self.preflight.run_checks(f"http://127.0.0.1:{port}", ["weak-m"], chat_probe=False, timeout=2)
        self.assertEqual(lines[-1][0], "MISSING")

    def test_main_exit_code_follows_missing_checks(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"ARL_OLLAMA_URL": self.base, "ARL_WEAK_MODEL": "weak-m",
                                          "ARL_STRONG_MODEL": "strong-m"}), redirect_stdout(io.StringIO()):
            self.assertEqual(self.preflight.main(["--no-chat-probe"]), 0)
        with mock.patch.dict(os.environ, {"ARL_OLLAMA_URL": self.base, "ARL_WEAK_MODEL": "weak-m",
                                          "ARL_STRONG_MODEL": "absent-m"}), redirect_stdout(io.StringIO()):
            self.assertEqual(self.preflight.main(["--no-chat-probe"]), 1)


if __name__ == "__main__":
    unittest.main()
