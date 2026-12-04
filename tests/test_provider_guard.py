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

    def test_invalid_limits_are_rejected(self):
        for kwargs in (
            {"max_cost_usd": 0, "max_calls": 1, "timeout_seconds": 1},
            {"max_cost_usd": 1, "max_calls": 0, "timeout_seconds": 1},
            {"max_cost_usd": 1, "max_calls": 1, "timeout_seconds": float("inf")},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                GuardedProvider(lambda task, **kw: self.make_response(), **kwargs)


if __name__ == "__main__":
    unittest.main()
