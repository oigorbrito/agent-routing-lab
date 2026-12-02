"""Offline tests for converting native harness traces to evaluator records."""
from types import SimpleNamespace
import unittest

from benchmark.phase2_inputs import EXPECTED_MODEL_PAIR
from benchmark.run_records import RunRecordError, to_evaluator_run_record


class RunRecordNormalizationTests(unittest.TestCase):
    query_id = "a" * 64

    def response(self, **overrides):
        values = {
            "status": "completed",
            "final_answer": "answer",
            "trace_scope": "engine_decisions_and_model_calls",
            "model_calls": (
                {
                    "model_id": EXPECTED_MODEL_PAIR["weak"],
                    "cost": 0.012,
                    "cost_source": "provider-reported",
                },
                {
                    "model_id": EXPECTED_MODEL_PAIR["strong"],
                    "cost": 0.034,
                    "cost_source": "provider-reported",
                },
            ),
        }
        values.update(overrides)
        return SimpleNamespace(**values)

    def test_normalizes_native_calls_and_uses_last_call_as_answer_source(self):
        result = to_evaluator_run_record(self.query_id, self.response())
        self.assertEqual(result, {
            "query_id": self.query_id,
            "status": "completed",
            "calls": [
                {"model_id": EXPECTED_MODEL_PAIR["weak"], "actual_cost": 0.012},
                {"model_id": EXPECTED_MODEL_PAIR["strong"], "actual_cost": 0.034},
            ],
            "answer_model_id": EXPECTED_MODEL_PAIR["strong"],
        })

    def test_accepts_frugalgpt_native_model_call_trace_scope(self):
        response = self.response(trace_scope="native_model_calls_only")
        self.assertEqual(
            to_evaluator_run_record(self.query_id, response)["answer_model_id"],
            EXPECTED_MODEL_PAIR["strong"],
        )

    def test_rejects_non_provider_reported_cost(self):
        calls = list(self.response().model_calls)
        calls[0] = dict(calls[0], cost_source="estimated")
        with self.assertRaisesRegex(RunRecordError, "provider-reported"):
            to_evaluator_run_record(self.query_id, self.response(model_calls=tuple(calls)))

    def test_rejects_missing_or_invalid_actual_cost(self):
        for invalid in (None, -0.1, float("nan"), True, "0.01"):
            with self.subTest(invalid=invalid):
                calls = list(self.response().model_calls)
                calls[0] = dict(calls[0], cost=invalid)
                with self.assertRaises(RunRecordError):
                    to_evaluator_run_record(self.query_id, self.response(model_calls=tuple(calls)))

    def test_rejects_failed_run_and_unknown_model(self):
        with self.assertRaisesRegex(RunRecordError, "completed"):
            to_evaluator_run_record(self.query_id, self.response(status="failed"))
        calls = list(self.response().model_calls)
        calls[0] = dict(calls[0], model_id="unfrozen-model")
        with self.assertRaisesRegex(RunRecordError, "frozen pair"):
            to_evaluator_run_record(self.query_id, self.response(model_calls=tuple(calls)))

    def test_rejects_missing_trace_and_bad_query_id(self):
        with self.assertRaisesRegex(RunRecordError, "no model-call trace"):
            to_evaluator_run_record(self.query_id, self.response(model_calls=()))
        with self.assertRaisesRegex(RunRecordError, "SHA-256"):
            to_evaluator_run_record("not-an-id", self.response())


if __name__ == "__main__":
    unittest.main()
