"""Regression tests: one aggregate call and cost ceiling shared by several model guards."""
import threading
import unittest

from cascade.contracts import ModelResponse
from deployment.provider_guard import (
    BudgetLedger,
    GuardedProvider,
    ProviderGuardError,
    RequestNotSentError,
)


def response(cost):
    return ModelResponse(
        output="ok", input_tokens=2, output_tokens=1,
        cost=cost, cost_source="provider_usage", duration_ms=1,
    )


def fixed(cost):
    def call(task, *, timeout_seconds, max_cost_usd):
        return response(cost)
    return call


class AggregateBudgetTests(unittest.TestCase):
    def guards(self, ledger, call_a, call_b):
        a = GuardedProvider(call_a, timeout_seconds=5, ledger=ledger)
        b = GuardedProvider(call_b, timeout_seconds=5, ledger=ledger)
        return a, b

    def test_call_ceiling_is_shared_across_models(self):
        ledger = BudgetLedger(max_cost_usd=10, max_calls=2)
        a, b = self.guards(ledger, fixed(0.01), fixed(0.01))
        a.generate("first")
        b.generate("second")
        with self.assertRaisesRegex(ProviderGuardError, "call count"):
            a.generate("third")
        with self.assertRaisesRegex(ProviderGuardError, "call count"):
            b.generate("fourth")
        self.assertEqual(a.usage.calls, 2)
        self.assertEqual(b.usage.calls, 2)  # usage is the aggregate when the ledger is shared

    def test_cost_ceiling_is_shared_and_the_remaining_aggregate_is_forwarded(self):
        ledger = BudgetLedger(max_cost_usd=0.10, max_calls=10)
        seen = []

        def second(task, *, timeout_seconds, max_cost_usd):
            seen.append(max_cost_usd)
            return response(0.04)

        a, b = self.guards(ledger, fixed(0.07), second)
        a.generate("first")
        with self.assertRaisesRegex(ProviderGuardError, "remaining cost"):
            b.generate("second")  # 0.07 + 0.04 exceeds the aggregate ceiling
        self.assertAlmostEqual(seen[0], 0.03, places=9)  # the second model saw only the aggregate remainder
        with self.assertRaisesRegex(ProviderGuardError, "budget exhausted"):
            a.generate("third")

    def test_unknown_cost_on_one_model_blocks_every_model(self):
        ledger = BudgetLedger(max_cost_usd=10, max_calls=10)

        def failing(task, *, timeout_seconds, max_cost_usd):
            raise ConnectionError("reset after send")

        a, b = self.guards(ledger, failing, fixed(0.01))
        with self.assertRaises(ConnectionError):
            a.generate("first")
        with self.assertRaisesRegex(ProviderGuardError, "unknown cost"):
            b.generate("second")

    def test_request_not_sent_consumes_a_slot_but_no_money(self):
        ledger = BudgetLedger(max_cost_usd=10, max_calls=2)

        def refused(task, *, timeout_seconds, max_cost_usd):
            raise RequestNotSentError("estimate exceeds remaining budget")

        a, b = self.guards(ledger, refused, fixed(0.02))
        with self.assertRaises(RequestNotSentError):
            a.generate("first")
        self.assertEqual(b.usage.spent_cost_usd, 0.0)
        b.generate("second")
        with self.assertRaisesRegex(ProviderGuardError, "call count"):
            b.generate("third")

    def test_separate_ledgers_keep_per_model_ceilings(self):
        a = GuardedProvider(fixed(0.01), timeout_seconds=5, max_cost_usd=0.05, max_calls=1)
        b = GuardedProvider(fixed(0.01), timeout_seconds=5, max_cost_usd=0.05, max_calls=1)
        a.generate("first")
        b.generate("second")  # independent ceilings: both allowed
        self.assertIsNot(a.ledger, b.ledger)

    def test_concurrent_guards_cannot_both_reserve_the_last_slot(self):
        ledger = BudgetLedger(max_cost_usd=10, max_calls=1)
        barrier = threading.Barrier(2)
        outcomes = []

        def racer(guard):
            barrier.wait()
            try:
                guard.generate("race")
                outcomes.append("ok")
            except ProviderGuardError:
                outcomes.append("refused")

        a, b = self.guards(ledger, fixed(0.01), fixed(0.01))
        threads = [threading.Thread(target=racer, args=(g,)) for g in (a, b)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(outcomes), ["ok", "refused"])

    def test_ledger_rejects_invalid_ceilings(self):
        for kwargs in (
            {"max_cost_usd": 0, "max_calls": 1},
            {"max_cost_usd": float("nan"), "max_calls": 1},
            {"max_cost_usd": 1, "max_calls": 0},
            {"max_cost_usd": 1, "max_calls": True},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                BudgetLedger(**kwargs)


if __name__ == "__main__":
    unittest.main()
