"""HTTP model adapter tests against the local simulator. No external connection, no credential."""
import json
import threading
import time
import unittest

from adapters.http_model import (
    HttpModel, HttpModelConfig, MalformedResponse, ProviderAuthError, ProviderConfigError,
    ProviderRateLimited, ProviderRejected, ProviderUnavailable, RetryBudgetExceeded,
)
from cascade.guard import CancellationToken, ModelCallCancelled, invoke_guarded
from simulation.provider import Drop, FakeProvider, Hang, Respond, Success

KEY = "sim-key-not-a-secret"


def config(base_url, **overrides):
    values = dict(base_url=base_url, model_id="sim-model", api_key=KEY, attempt_timeout_s=2.0,
                  total_timeout_s=10.0, max_attempts=3, backoff_base_s=0.01, backoff_cap_s=0.05)
    values.update(overrides)
    return HttpModelConfig(**values)


class ConfigurationTests(unittest.TestCase):
    def test_rejects_credentials_embedded_in_url(self):
        with self.assertRaisesRegex(ProviderConfigError, "must not embed credentials"):
            HttpModelConfig(base_url="http://user:pw@127.0.0.1:9", model_id="m")

    def test_rejects_non_http_schemes_and_missing_host(self):
        with self.assertRaises(ProviderConfigError):
            HttpModelConfig(base_url="ftp://127.0.0.1", model_id="m")
        with self.assertRaises(ProviderConfigError):
            HttpModelConfig(base_url="http:///path", model_id="m")

    def test_rejects_query_and_fragment(self):
        with self.assertRaises(ProviderConfigError):
            HttpModelConfig(base_url="http://127.0.0.1:9?key=x", model_id="m")

    def test_requires_key_when_endpoint_requires_auth(self):
        with self.assertRaisesRegex(ProviderConfigError, "requires an api_key"):
            HttpModelConfig(base_url="http://127.0.0.1:9", model_id="m", api_key=None, require_auth=True)

    def test_rejects_keys_with_whitespace_or_control_characters(self):
        for bad in ("bad key", "bad\nkey", "", "tab\tkey"):
            with self.subTest(bad=repr(bad)):
                with self.assertRaises(ProviderConfigError):
                    HttpModelConfig(base_url="http://127.0.0.1:9", model_id="m", api_key=bad)

    def test_rejects_invalid_timeouts_attempts_and_costs(self):
        base = dict(base_url="http://127.0.0.1:9", model_id="m")
        invalid = [
            dict(attempt_timeout_s=0), dict(total_timeout_s=-1), dict(attempt_timeout_s=float("nan")),
            dict(total_timeout_s=1.0, attempt_timeout_s=5.0), dict(max_attempts=0), dict(max_attempts=True),
            dict(max_attempts=11), dict(backoff_base_s=2.0, backoff_cap_s=1.0), dict(estimated_cost=-0.1),
            dict(estimated_cost=float("inf")), dict(model_id="has space"), dict(path="no-slash"),
        ]
        for overrides in invalid:
            with self.subTest(overrides=overrides):
                with self.assertRaises(ProviderConfigError):
                    HttpModelConfig(**{**base, **overrides})

    def test_key_never_appears_in_repr(self):
        model = HttpModel(config("http://127.0.0.1:9"))
        self.assertNotIn(KEY, repr(model))


class ContractTests(unittest.TestCase):
    def test_request_carries_model_prompt_and_bearer_key(self):
        with FakeProvider(expected_authorization=f"Bearer {KEY}") as provider:
            model = HttpModel(config(provider.base_url))
            response = model.generate("hello")
            request = provider.requests()[0]
        self.assertEqual(request.model, "sim-model")
        self.assertEqual(request.body, {"model": "sim-model", "prompt": "hello"})
        self.assertEqual(request.authorization, f"Bearer {KEY}")
        self.assertEqual(response.output, "sim-model-answer")
        self.assertEqual((response.input_tokens, response.output_tokens), (2, 3))
        self.assertEqual(response.cost, 0.01)
        self.assertEqual(response.metadata["attempts"], "1")

    def test_absent_usage_and_cost_stay_unknown_rather_than_invented(self):
        with FakeProvider() as provider:
            provider.script("sim-model", [Respond(200, json.dumps({"output": "x"}).encode())])
            response = HttpModel(config(provider.base_url, api_key=None)).generate("t")
        self.assertIsNone(response.cost)
        self.assertEqual(response.cost_source, "unknown")
        self.assertEqual((response.input_tokens, response.output_tokens), (0, 0))

    def test_authentication_failure_is_not_retried(self):
        with FakeProvider(expected_authorization="Bearer other") as provider:
            with self.assertRaises(ProviderAuthError):
                HttpModel(config(provider.base_url)).generate("t")
            self.assertEqual(len(provider.requests()), 1)

    def test_client_error_other_than_auth_is_a_rejection_and_not_retried(self):
        with FakeProvider() as provider:
            provider.script("sim-model", [Respond(400, b"{}")])
            with self.assertRaises(ProviderRejected):
                HttpModel(config(provider.base_url)).generate("t")
            self.assertEqual(len(provider.requests()), 1)


class MalformedResponseTests(unittest.TestCase):
    def assertMalformed(self, body: bytes):
        with FakeProvider() as provider:
            provider.script("sim-model", [Respond(200, body)])
            with self.assertRaises(MalformedResponse):
                HttpModel(config(provider.base_url)).generate("t")
            self.assertEqual(len(provider.requests()), 1)

    def test_not_json(self):
        self.assertMalformed(b"<html>oops</html>")

    def test_not_utf8(self):
        self.assertMalformed(b"\xff\xfe\x00")

    def test_not_an_object(self):
        self.assertMalformed(b"[1,2,3]")

    def test_missing_or_non_string_output(self):
        self.assertMalformed(json.dumps({"cost": 0.1}).encode())
        self.assertMalformed(json.dumps({"output": 42}).encode())

    def test_negative_or_non_integer_tokens(self):
        self.assertMalformed(json.dumps({"output": "x", "usage": {"input_tokens": -1}}).encode())
        self.assertMalformed(json.dumps({"output": "x", "usage": {"output_tokens": 1.5}}).encode())
        self.assertMalformed(json.dumps({"output": "x", "usage": "many"}).encode())

    def test_cost_must_be_null_or_finite_non_negative_number(self):
        self.assertMalformed(json.dumps({"output": "x", "cost": "free"}).encode())
        self.assertMalformed(json.dumps({"output": "x", "cost": -0.5}).encode())
        self.assertMalformed(json.dumps({"output": "x", "cost": True}).encode())

    def test_empty_cost_source_is_malformed(self):
        self.assertMalformed(json.dumps({"output": "x", "cost": 0.1, "cost_source": " "}).encode())


class RetryAndStatusTests(unittest.TestCase):
    def test_rate_limit_is_retried_then_succeeds_and_cost_becomes_unknown(self):
        with FakeProvider() as provider:
            provider.script("sim-model", [Respond(429, b"{}", (("Retry-After", "0"),)), Success(cost=0.02)])
            response = HttpModel(config(provider.base_url)).generate("t")
            self.assertEqual(len(provider.requests()), 2)
        self.assertEqual(response.metadata["attempts"], "2")
        self.assertEqual(response.metadata["failed_attempts"], "1")
        self.assertIsNone(response.cost)
        self.assertEqual(response.cost_source, "unknown-after-failed-attempts")

    def test_server_error_exhausts_the_attempt_limit(self):
        with FakeProvider() as provider:
            provider.script("sim-model", [Respond(500)] * 5)
            with self.assertRaisesRegex(RetryBudgetExceeded, "3 attempts failed; last error: unavailable"):
                HttpModel(config(provider.base_url, max_attempts=3)).generate("t")
            self.assertEqual(len(provider.requests()), 3)

    def test_persistent_rate_limit_reports_its_kind(self):
        with FakeProvider() as provider:
            provider.script("sim-model", [Respond(429, b"{}", (("Retry-After", "0"),))] * 3)
            with self.assertRaisesRegex(RetryBudgetExceeded, "rate_limited"):
                HttpModel(config(provider.base_url)).generate("t")

    def test_connection_dropped_on_every_attempt_is_unavailable_and_bounded(self):
        with FakeProvider() as provider:
            provider.script("sim-model", [Drop(), Drop(), Drop()])
            with self.assertRaisesRegex(RetryBudgetExceeded, "unavailable"):
                HttpModel(config(provider.base_url)).generate("t")
            self.assertEqual(len(provider.requests()), 3)

    def test_retry_after_larger_than_backoff_cap_is_capped(self):
        model = HttpModel(config("http://127.0.0.1:9", backoff_cap_s=0.05))
        self.assertEqual(model._backoff(1, retry_after=3600.0), 0.05)

    def test_backoff_is_exponential_and_capped_without_retry_after(self):
        model = HttpModel(config("http://127.0.0.1:9", backoff_base_s=0.1, backoff_cap_s=0.4))
        self.assertEqual([model._backoff(n, None) for n in (1, 2, 3, 4)], [0.1, 0.2, 0.4, 0.4])

    def test_retry_that_would_exceed_total_deadline_is_not_attempted(self):
        with FakeProvider() as provider:
            provider.script("sim-model", [Respond(500)] * 3)
            model = HttpModel(config(provider.base_url, attempt_timeout_s=0.5, total_timeout_s=0.5,
                                     backoff_base_s=5.0, backoff_cap_s=5.0))
            with self.assertRaisesRegex(RetryBudgetExceeded, "would exceed the total timeout"):
                model.generate("t")
            self.assertEqual(len(provider.requests()), 1)


class TimeoutAndCancellationTests(unittest.TestCase):
    def test_hung_provider_times_out_within_the_total_deadline(self):
        release = threading.Event()
        try:
            with FakeProvider() as provider:
                provider.script("sim-model", [Hang(release)] * 3)
                model = HttpModel(config(provider.base_url, attempt_timeout_s=0.2, total_timeout_s=0.5,
                                         backoff_base_s=0.01, backoff_cap_s=0.01))
                started = time.monotonic()
                with self.assertRaises(RetryBudgetExceeded):
                    model.generate("t")
                self.assertLess(time.monotonic() - started, 5.0)
        finally:
            release.set()

    def test_no_request_is_sent_after_the_guard_abandons_the_call(self):
        # The engine-level guard abandons the call; the adapter must not start another attempt.
        release = threading.Event()
        try:
            with FakeProvider() as provider:
                provider.script("sim-model", [Hang(release), Respond(500), Respond(500)])
                model = HttpModel(config(provider.base_url, attempt_timeout_s=5.0, total_timeout_s=10.0,
                                         backoff_base_s=0.01, backoff_cap_s=0.01))
                outcome = invoke_guarded(lambda: model.generate("t"), timeout_ms=150, token=None)
                self.assertEqual(outcome.kind, "timeout")
                release.set()  # let the hung request end; the abandoned worker must stop here
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline and len(provider.requests()) < 1:
                    time.sleep(0.01)
                time.sleep(0.3)
                self.assertEqual(len(provider.requests()), 1)
        finally:
            release.set()

    def test_cancellation_during_backoff_stops_the_retry_loop(self):
        token = CancellationToken()
        with FakeProvider() as provider:
            provider.script("sim-model", [Respond(500), Respond(500), Respond(500)])
            # A long backoff guarantees the retry is still waiting when the token is cancelled.
            model = HttpModel(config(provider.base_url, backoff_base_s=5.0, backoff_cap_s=5.0))
            timer = threading.Timer(0.2, token.cancel)
            timer.start()
            try:
                outcome = invoke_guarded(lambda: model.generate("t"), timeout_ms=None, token=token)
            finally:
                timer.cancel()
            self.assertEqual(outcome.kind, "cancelled")
            # Only the first attempt was sent; no retry was issued after cancellation.
            self.assertEqual(len(provider.requests()), 1)


class AbandonmentWindowTests(unittest.TestCase):
    def test_abandonment_after_backoff_but_before_next_attempt_sends_nothing(self):
        # The guard may abandon the call in the instant between a finished backoff and the next attempt.
        # That window is forced here by abandoning the call inside the backoff wait, which then returns normally.
        from cascade.guard import abandonment_token, invoke_guarded as guard
        with FakeProvider() as provider:
            provider.script("sim-model", [Respond(500), Respond(500), Respond(500)])
            model = HttpModel(config(provider.base_url, backoff_base_s=0.01, backoff_cap_s=0.01))

            def wait_then_abandon(delay):
                abandonment_token().cancel()  # abandoned while waiting; wait returns without raising

            model._wait = wait_then_abandon
            outcome = guard(lambda: model.generate("t"), timeout_ms=None, token=None)
            self.assertEqual(outcome.kind, "error")
            self.assertIsInstance(outcome.error, ModelCallCancelled)
            self.assertEqual(len(provider.requests()), 1)


if __name__ == "__main__":
    unittest.main()
