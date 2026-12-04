"""Comparative evaluator: metric mathematics, cost accounting, leakage refusal and reproducibility.

All data here is synthetic (tests/fixtures/comparative). No RouterBench record,
no held-out partition and no provider output is used.
"""
import copy
import csv
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from benchmark.comparative import (
    DecisionView, EvaluationInputError, RandomSelection, evaluate, parse_tasks,
    pareto_frontier, report_decisions_csv, report_json, report_policies_csv, write_reports,
)

FIXTURES = Path(__file__).parent / "fixtures" / "comparative"


def load(name):
    if name.endswith(".jsonl"):
        return [json.loads(line) for line in (FIXTURES / name).read_text(encoding="utf-8").splitlines()]
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def fixture_inputs():
    return load("records.jsonl"), load("config.json"), load("provenance.json")


def by_name(report):
    return {row["name"]: row for row in report["policies"]}


def outcome(report, policy, task_id):
    """The per-task outcome of one named policy. per_task lists policies in configuration order."""
    names = [row["name"] for row in report["policies"]]
    tasks = report["task_ids"]
    block = report["per_task"][names.index(policy) * len(tasks):(names.index(policy) + 1) * len(tasks)]
    return next(o for o in block if o["task_id"] == task_id)


class MetricMathTests(unittest.TestCase):
    """Expected values were computed by hand from the fixture rows (see docs/PHASE3-COMPARATIVE-EVALUATOR.md)."""

    def setUp(self):
        self.report = evaluate(*fixture_inputs()[:2], fixture_inputs()[2])
        self.rows = by_name(self.report)

    def test_always_weak_quality_and_cost(self):
        # quality: (0.9 + 0.2 + 0.8 + 0.4) / 4 = 0.575 ; cost: 1.0 each
        row = self.rows["always_weak"]
        self.assertAlmostEqual(row["mean_quality"], 0.575)
        self.assertAlmostEqual(row["mean_cost"], 1.0)
        self.assertEqual(row["strong_fraction"], 0.0)
        self.assertEqual(row["escalation_rate"], 0.0)
        self.assertEqual(row["calls_per_task"], 1.0)

    def test_always_strong_quality_and_cost(self):
        # quality: (1.0 + 0.9 + 0.7 + 0.4) / 4 = 0.75 ; cost: 5.0 each
        row = self.rows["always_strong"]
        self.assertAlmostEqual(row["mean_quality"], 0.75)
        self.assertAlmostEqual(row["mean_cost"], 5.0)
        self.assertEqual(row["strong_fraction"], 1.0)

    def test_oracle_is_an_upper_bound_and_is_not_deployable(self):
        # best tier per task: strong, strong, weak (tie-free: 0.8 > 0.7), weak (tie 0.4 = 0.4 -> cheaper)
        # quality: (1.0 + 0.9 + 0.8 + 0.4) / 4 = 0.775 ; cost: (5 + 5 + 1 + 1) / 4 = 3.0
        row = self.rows["oracle_upper_bound"]
        self.assertAlmostEqual(row["mean_quality"], 0.775)
        self.assertAlmostEqual(row["mean_cost"], 3.0)
        self.assertEqual(row["strong_fraction"], 0.5)
        self.assertFalse(row["deployable"])
        self.assertFalse(row["on_frontier"])

    def test_cascade_quality_cost_escalation_and_calls(self):
        # t01 keep weak (q .9, c 1, 1 call); t02 escalate (q .9, c 1+5=6, 2 calls);
        # t03 keep weak (q .8, c 1, 1 call); t04 escalate (q .4, c 6, 2 calls)
        row = self.rows["fixture_cascade"]
        self.assertAlmostEqual(row["mean_quality"], 0.75)
        self.assertAlmostEqual(row["mean_cost"], (1 + 6 + 1 + 6) / 4)  # 3.5
        self.assertEqual(row["escalation_rate"], 0.5)
        self.assertAlmostEqual(row["calls_per_task"], (1 + 2 + 1 + 2) / 4)  # 1.5
        self.assertEqual(row["strong_fraction"], 0.5)

    def test_router_quality_cost_and_frontier_membership(self):
        # route t01 weak, t02 strong, t03 weak, t04 strong
        # quality: (0.9 + 0.9 + 0.8 + 0.4) / 4 = 0.75 ; cost: (1 + 5 + 1 + 5) / 4 = 3.0
        row = self.rows["fixture_router"]
        self.assertAlmostEqual(row["mean_quality"], 0.75)
        self.assertAlmostEqual(row["mean_cost"], 3.0)
        self.assertEqual(row["escalation_rate"], 0.0)
        self.assertEqual(row["calls_per_task"], 1.0)
        self.assertTrue(row["on_frontier"])

    def test_frontier_contains_only_non_dominated_deployable_policies(self):
        # always_strong (5.0, .75) and cascade (3.5, .75) are dominated by router (3.0, .75).
        self.assertEqual(self.report["frontier"], ["always_weak", "fixture_router"])
        self.assertFalse(self.rows["always_strong"]["on_frontier"])
        self.assertFalse(self.rows["fixture_cascade"]["on_frontier"])

    def test_pareto_ties_are_both_kept_when_neither_dominates(self):
        rows = [
            {"name": "a", "deployable": True, "mean_cost": 1.0, "mean_quality": 0.5},
            {"name": "b", "deployable": True, "mean_cost": 1.0, "mean_quality": 0.5},
        ]
        self.assertEqual(pareto_frontier(rows), ["a", "b"])

    def test_means_are_exact_for_a_single_task(self):
        records, config, provenance = fixture_inputs()
        report = evaluate([records[1]], config, provenance)
        row = by_name(report)["fixture_cascade"]
        self.assertEqual(row["escalation_rate"], 1.0)
        self.assertEqual(row["mean_cost"], 6.0)
        self.assertEqual(row["mean_quality"], 0.9)


class CostAccountingTests(unittest.TestCase):
    def test_escalation_charges_both_calls_and_final_answer_is_strong(self):
        records, config, provenance = fixture_inputs()
        report = evaluate([records[1]], config, provenance)  # t02: weak score 0.2 -> escalate
        escalated = outcome(report, "fixture_cascade", "t02")
        self.assertEqual(escalated["action"], "escalate")
        self.assertEqual(escalated["calls"], 2)
        self.assertEqual(escalated["cost"], 1.0 + 5.0)
        self.assertEqual(escalated["final_tier"], "strong")

    def test_oracle_pays_only_for_the_one_tier_it_uses(self):
        records, config, provenance = fixture_inputs()
        report = evaluate([records[1]], config, provenance)  # t02: strong is better
        chosen = outcome(report, "oracle_upper_bound", "t02")
        self.assertEqual(chosen["action"], "strong")
        self.assertEqual(chosen["calls"], 1)
        self.assertEqual(chosen["cost"], 5.0)

    def test_only_actual_costs_are_accepted(self):
        records, config, provenance = fixture_inputs()
        bad = copy.deepcopy(records)
        bad[0]["weak"]["cost_kind"] = "estimate"
        with self.assertRaisesRegex(EvaluationInputError, "must be 'actual'"):
            evaluate(bad, config, provenance)

    def test_estimated_cost_field_cannot_slip_into_accounting(self):
        records, config, provenance = fixture_inputs()
        bad = copy.deepcopy(records)
        bad[0]["weak"]["estimated_cost"] = 0.01
        with self.assertRaisesRegex(EvaluationInputError, "unexpected fields"):
            evaluate(bad, config, provenance)

    def test_non_finite_or_negative_costs_are_refused(self):
        records, config, provenance = fixture_inputs()
        for value in (float("nan"), float("inf"), -1.0, "1.0", True):
            with self.subTest(value=value):
                bad = copy.deepcopy(records)
                bad[0]["strong"]["cost"] = value
                with self.assertRaises(EvaluationInputError):
                    evaluate(bad, config, provenance)


class LeakageTests(unittest.TestCase):
    def setUp(self):
        self.records, self.config, self.provenance = fixture_inputs()

    def test_policies_receive_no_quality_or_cost_attributes(self):
        view = DecisionView("t01", {"weak_score": 0.9})
        self.assertFalse(hasattr(view, "quality"))
        self.assertFalse(hasattr(view, "cost"))
        self.assertFalse(hasattr(view, "strong"))

    def test_signal_named_like_a_label_is_refused(self):
        records = copy.deepcopy(self.records)
        for record in records:
            record["signals"]["observed_quality"] = 0.5
        config = copy.deepcopy(self.config)
        config["policies"].append({"name": "leaky", "type": "threshold_cascade",
                                   "signal": "observed_quality", "threshold": 0.5})
        provenance = copy.deepcopy(self.provenance)
        provenance["signal_sources"]["observed_quality"] = {"producer": "x", "trained_on_splits": ["train"]}
        with self.assertRaisesRegex(EvaluationInputError, "looks like a label"):
            evaluate(records, config, provenance)

    def test_signal_trained_on_the_evaluated_split_is_refused(self):
        provenance = copy.deepcopy(self.provenance)
        provenance["signal_sources"]["weak_score"]["trained_on_splits"] = ["train", "synthetic"]
        with self.assertRaisesRegex(EvaluationInputError, "evaluated split"):
            evaluate(self.records, self.config, provenance)

    def test_signal_trained_on_a_held_out_split_is_refused(self):
        provenance = copy.deepcopy(self.provenance)
        provenance["signal_sources"]["router_probability"]["trained_on_splits"] = ["train", "test"]
        with self.assertRaisesRegex(EvaluationInputError, "held-out"):
            evaluate(self.records, self.config, provenance)

    def test_signal_without_declared_training_splits_is_refused(self):
        provenance = copy.deepcopy(self.provenance)
        del provenance["signal_sources"]["weak_score"]["trained_on_splits"]
        with self.assertRaisesRegex(EvaluationInputError, "trained_on_splits"):
            evaluate(self.records, self.config, provenance)

    def test_signal_that_copies_the_observed_weak_quality_is_refused(self):
        records = copy.deepcopy(self.records)
        for record in records:
            record["signals"]["weak_score"] = record["weak"]["quality"]
        with self.assertRaisesRegex(EvaluationInputError, "label copied"):
            evaluate(records, self.config, self.provenance)

    def test_held_out_split_name_is_refused(self):
        config = copy.deepcopy(self.config)
        config["split"] = "test"
        records = copy.deepcopy(self.records)
        for record in records:
            record["split"] = "test"
        with self.assertRaisesRegex(EvaluationInputError, "split must be one of|held-out"):
            evaluate(records, config, self.provenance)

    def test_record_from_another_split_is_refused(self):
        records = copy.deepcopy(self.records)
        records[0]["split"] = "validation"
        with self.assertRaisesRegex(EvaluationInputError, "belongs to split"):
            evaluate(records, self.config, self.provenance)

    def test_duplicate_task_ids_are_refused(self):
        records = copy.deepcopy(self.records)
        records[1]["task_id"] = records[0]["task_id"]
        with self.assertRaisesRegex(EvaluationInputError, "duplicate task_id"):
            evaluate(records, self.config, self.provenance)

    def test_undeclared_signal_on_a_record_is_refused(self):
        records = copy.deepcopy(self.records)
        records[0]["signals"]["extra"] = 0.1
        with self.assertRaisesRegex(EvaluationInputError, "undeclared signals"):
            evaluate(records, self.config, self.provenance)

    def test_missing_signal_is_refused(self):
        records = copy.deepcopy(self.records)
        del records[0]["signals"]["weak_score"]
        with self.assertRaisesRegex(EvaluationInputError, "missing signals"):
            evaluate(records, self.config, self.provenance)

    def test_quality_and_signal_ranges_are_enforced(self):
        records = copy.deepcopy(self.records)
        records[0]["weak"]["quality"] = 1.5
        with self.assertRaisesRegex(EvaluationInputError, "quality"):
            evaluate(records, self.config, self.provenance)
        records = copy.deepcopy(self.records)
        records[0]["signals"]["weak_score"] = float("nan")
        with self.assertRaisesRegex(EvaluationInputError, "finite"):
            evaluate(records, self.config, self.provenance)

    def test_model_ids_must_match_the_configured_pair(self):
        records = copy.deepcopy(self.records)
        records[0]["strong"]["model_id"] = "other"
        with self.assertRaisesRegex(EvaluationInputError, "model ids"):
            evaluate(records, self.config, self.provenance)

    def test_unknown_policy_type_and_bad_hash_are_refused(self):
        config = copy.deepcopy(self.config)
        config["policies"].append({"name": "x", "type": "neural_magic"})
        with self.assertRaisesRegex(EvaluationInputError, "unknown policy type"):
            evaluate(self.records, config, self.provenance)
        with self.assertRaisesRegex(EvaluationInputError, "SHA-256"):
            evaluate(self.records, self.config, self.provenance, artifact_hashes={"cfg": "not-a-hash"})

    def test_empty_input_is_refused(self):
        with self.assertRaises(EvaluationInputError):
            evaluate([], self.config, self.provenance)

    def test_random_policy_uses_only_the_decision_view(self):
        policy = RandomSelection(seed=3)
        decision = policy.decide(DecisionView("t01", {}))
        self.assertIn(decision.action, ("weak", "strong"))


class ReproducibilityTests(unittest.TestCase):
    def test_same_inputs_produce_identical_json_and_csv_bytes(self):
        records, config, provenance = fixture_inputs()
        first = evaluate(records, config, provenance)
        second = evaluate(records, config, provenance)
        self.assertEqual(report_json(first), report_json(second))
        self.assertEqual(report_policies_csv(first), report_policies_csv(second))
        self.assertEqual(report_decisions_csv(first), report_decisions_csv(second))

    def test_input_order_does_not_change_the_report(self):
        records, config, provenance = fixture_inputs()
        forward = evaluate(records, config, provenance)
        backward = evaluate(list(reversed(records)), config, provenance)
        self.assertEqual(report_json(forward), report_json(backward))

    def test_random_selection_is_seeded_and_order_independent(self):
        records, config, provenance = fixture_inputs()
        config = copy.deepcopy(config)
        config["policies"].append({"name": "random_baseline", "type": "random", "strong_probability": 0.5})
        a = evaluate(records, config, provenance)
        b = evaluate(list(reversed(records)), config, provenance)
        self.assertEqual(outcome(a, "random_baseline", "t01"), outcome(b, "random_baseline", "t01"))
        self.assertEqual(by_name(a)["random_baseline"]["mean_cost"], by_name(b)["random_baseline"]["mean_cost"])

    def test_different_seeds_change_random_decisions(self):
        decisions = [(RandomSelection(7).decide(DecisionView(f"id{i}", {})).action,
                      RandomSelection(8).decide(DecisionView(f"id{i}", {})).action) for i in range(50)]
        self.assertTrue(any(a != b for a, b in decisions))

    def test_report_hashes_bind_inputs_configuration_and_provenance(self):
        records, config, provenance = fixture_inputs()
        report = evaluate(records, config, provenance, artifact_hashes={"lre_router": "a" * 64})
        expected_config = hashlib.sha256(json.dumps(config, sort_keys=True, separators=(",", ":"),
                                                    allow_nan=False).encode("utf-8")).hexdigest()
        self.assertEqual(report["hashes"]["config_sha256"], expected_config)
        self.assertEqual(report["hashes"]["artifacts"], {"lre_router": "a" * 64})
        changed = copy.deepcopy(config)
        changed["seed"] = 99
        self.assertNotEqual(evaluate(records, changed, provenance)["hashes"]["config_sha256"],
                            report["hashes"]["config_sha256"])

    def test_written_reports_are_byte_identical_across_runs(self):
        records, config, provenance = fixture_inputs()
        report = evaluate(records, config, provenance)
        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
            digests_one = write_reports(report, one)
            digests_two = write_reports(report, two)
            self.assertEqual(digests_one, digests_two)
            self.assertEqual(sorted(p.name for p in Path(one).iterdir()),
                             ["decisions.csv", "policies.csv", "report.json"])

    def test_csv_outputs_have_the_expected_shape(self):
        records, config, provenance = fixture_inputs()
        report = evaluate(records, config, provenance)
        rows = list(csv.DictReader(io.StringIO(report_policies_csv(report))))
        self.assertEqual(len(rows), len(config["policies"]))
        decisions = list(csv.DictReader(io.StringIO(report_decisions_csv(report))))
        self.assertEqual(len(decisions), len(config["policies"]) * len(records))
        self.assertEqual({d["policy"] for d in decisions}, {r["name"] for r in rows})

    def test_report_contains_no_timestamps_and_no_nan(self):
        records, config, provenance = fixture_inputs()
        text = report_json(evaluate(records, config, provenance))
        self.assertNotIn("timestamp", text.lower())
        self.assertNotIn("NaN", text)


if __name__ == "__main__":
    unittest.main()
