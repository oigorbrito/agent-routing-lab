import time
import unittest

from cascade.contracts import ModelResponse
from deployment.provider_guard import GuardedProvider, ProviderGuardError


class ProviderGuardTests(unittest.TestCase):
    def make_response(self, cost=0.02):
        return ModelResponse(
            output="ok", input_tokens=2, output_tokens=1,
            cost=cost, cost_source="provider_usage", duration_ms=1,
        )

    def test_passes_remaining_budget_and_timeout_to_adapter(self):
        seen = []
        def call(task, *, timeout_seconds, max_cost_usd):
            seen.append((task, timeout_seconds, max_cost_usd))
            return self.make_response(0.02)
        guarded = GuardedProvider(
            call, max_cost_usd=0.05, max_calls=2, timeout_seconds=3,
        )
        guarded.generate("first")
        guarded.generate("second")
        self.assertEqual([item[:2] for item in seen], [
            ("first", 3),
            ("second", 3),
        ])
        self.assertAlmostEqual(seen[0][2], 0.05)
        self.assertAlmostEqual(seen[1][2], 0.03)
        self.assertEqual(guarded.usage.calls, 2)
        self.assertAlmostEqual(guarded.usage.spent_cost_usd, 0.04)

    def test_call_limit_is_checked_before_invocation(self):
        invocations = []
        guarded = GuardedProvider(
            lambda task, **kwargs: (invocations.append(task) or self.make_response()),
            max_cost_usd=1, max_calls=1, timeout_seconds=2,
        )
        guarded.generate("one")
        with self.assertRaisesRegex(ProviderGuardError, "call count"):
            guarded.generate("two")
        self.assertEqual(invocations, ["one"])

    def test_unknown_cost_fails_closed(self):
        guarded = GuardedProvider(
            lambda task, **kwargs: ModelResponse(output="ok"),
            max_cost_usd=1, max_calls=1, timeout_seconds=2,
        )
        with self.assertRaisesRegex(ProviderGuardError, "known cost"):
            guarded.generate("one")
        with self.assertRaisesRegex(ProviderGuardError, "unknown cost"):
            guarded.generate("two")

    def test_reported_cost_cannot_exceed_remaining_budget(self):
        guarded = GuardedProvider(
            lambda task, **kwargs: self.make_response(0.2),
            max_cost_usd=0.1, max_calls=2, timeout_seconds=2,
        )
        with self.assertRaisesRegex(ProviderGuardError, "remaining cost"):
            guarded.generate("one")
        self.assertAlmostEqual(guarded.usage.spent_cost_usd, 0.2)

    def test_slow_adapter_is_rejected_after_return(self):
        def slow(task, **kwargs):
            time.sleep(0.02)
            return self.make_response(0.01)
        guarded = GuardedProvider(
            slow, max_cost_usd=1, max_calls=1, timeout_seconds=0.001,
        )
        with self.assertRaisesRegex(ProviderGuardError, "after timeout"):
            guarded.generate("one")
        self.assertAlmostEqual(guarded.usage.spent_cost_usd, 0.01)

    def test_decimal_accounting_does_not_false_reject_exact_budget(self):
        guarded = GuardedProvider(
            lambda task, **kwargs: self.make_response(0.1),
            max_cost_usd=0.3, max_calls=4, timeout_seconds=2,
        )
        guarded.generate("one")
        guarded.generate("two")
        guarded.generate("three")
        self.assertAlmostEqual(guarded.usage.spent_cost_usd, 0.3)
        with self.assertRaisesRegex(ProviderGuardError, "budget exhausted"):
            guarded.generate("four")

    def test_adapter_exception_fails_closed_for_unknown_billing(self):
        calls = []
        def failing(task, **kwargs):
            calls.append(task)
            raise TimeoutError("transport ended without usage evidence")
        guarded = GuardedProvider(
            failing, max_cost_usd=1, max_calls=3, timeout_seconds=2,
        )
        with self.assertRaises(TimeoutError):
            guarded.generate("first")
        with self.assertRaisesRegex(ProviderGuardError, "unknown cost"):
            guarded.generate("second")
        self.assertEqual(calls, ["first"])

    def test_concurrent_invocations_are_serialized(self):
        import threading
        import time
        active = 0
        max_active = 0
        lock = threading.Lock()
        def call(task, **kwargs):
            nonlocal active, max_active
            with lock:
                active += 1
                max_active = max(max_active, active)
            time.sleep(0.01)
            with lock:
                active -= 1
            return self.make_response(0.01)
        guarded = GuardedProvider(
            call, max_cost_usd=1, max_calls=2, timeout_seconds=2,
        )
        errors = []
        threads = [
            threading.Thread(target=lambda n=n: self._capture(errors, guarded, str(n)))
            for n in range(2)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(guarded.usage.calls, 2)
        self.assertEqual(max_active, 1)

    @staticmethod
    def _capture(errors, guarded, task):
        try:
            guarded.generate(task)
        except Exception as exc:
            errors.append(exc)

    def test_invalid_limits_are_rejected(self):
        for kwargs in (
            {"max_cost_usd": 0, "max_calls": 1, "timeout_seconds": 1},
            {"max_cost_usd": 1, "max_calls": 0, "timeout_seconds": 1},
            {"max_cost_usd": 1, "max_calls": 1, "timeout_seconds": float("inf")},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                GuardedProvider(lambda task, **kw: self.make_response(), **kwargs)


class PreSendRefusalTests(unittest.TestCase):
    def test_refusal_before_sending_keeps_cost_known_and_guard_usable(self):
        from deployment.provider_guard import RequestNotSentError
        responses = iter([None, ModelResponse(output="ok", cost=0.001, cost_source="test")])

        def call(task, **kwargs):
            value = next(responses)
            if value is None:
                raise RequestNotSentError("refused before sending")
            return value

        guarded = GuardedProvider(call, max_cost_usd=1, max_calls=5, timeout_seconds=2)
        with self.assertRaises(RequestNotSentError):
            guarded.generate("first")
        response = guarded.generate("second")
        self.assertEqual(response.output, "ok")
        self.assertEqual(guarded.usage.spent_cost_usd, 0.001)

    def test_an_ordinary_transport_failure_still_makes_cost_unknown(self):
        def call(task, **kwargs):
            raise ConnectionError("reset after send")

        guarded = GuardedProvider(call, max_cost_usd=1, max_calls=5, timeout_seconds=2)
        with self.assertRaises(ConnectionError):
            guarded.generate("first")
        with self.assertRaisesRegex(ProviderGuardError, "unknown cost"):
            guarded.generate("second")


if __name__ == "__main__":
    unittest.main()
