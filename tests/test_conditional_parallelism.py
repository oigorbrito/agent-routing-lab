import unittest

from harness.parallelism import choose_execution_mode


class ConditionalParallelismTests(unittest.TestCase):
    def test_parallel_when_ratio_strictly_exceeds_alpha(self):
        decision = choose_execution_mode(
            serial_seconds=12,
            parallel_critical_path_seconds=3,
            coordination_seconds=1,
            contention_penalty_seconds=0,
            alpha=2,
        )
        self.assertTrue(decision.parallel)
        self.assertEqual(decision.estimated_ratio, 3)
        self.assertEqual(decision.reason, "estimated_benefit_exceeds_margin")

    def test_equal_to_alpha_falls_back_to_serial(self):
        decision = choose_execution_mode(
            serial_seconds=8,
            parallel_critical_path_seconds=3,
            coordination_seconds=1,
            contention_penalty_seconds=0,
            alpha=2,
        )
        self.assertFalse(decision.parallel)
        self.assertEqual(decision.estimated_ratio, 2)

    def test_below_alpha_falls_back_to_serial(self):
        decision = choose_execution_mode(
            serial_seconds=6,
            parallel_critical_path_seconds=3,
            coordination_seconds=1,
            contention_penalty_seconds=0,
            alpha=2,
        )
        self.assertFalse(decision.parallel)

    def test_contention_and_recovery_penalty_reduce_parallel_benefit(self):
        decision = choose_execution_mode(
            serial_seconds=10,
            parallel_critical_path_seconds=2,
            coordination_seconds=1,
            contention_penalty_seconds=2,
            alpha=2,
        )
        self.assertFalse(decision.parallel)
        self.assertAlmostEqual(decision.estimated_ratio, 2)

    def test_missing_estimate_falls_back_to_serial(self):
        decision = choose_execution_mode(
            serial_seconds=10,
            parallel_critical_path_seconds=2,
            coordination_seconds=None,
            contention_penalty_seconds=0,
            alpha=1.5,
        )
        self.assertFalse(decision.parallel)
        self.assertIsNone(decision.estimated_ratio)
        self.assertIn("coordination_seconds", decision.reason)

    def test_rejects_non_positive_alpha(self):
        for alpha in (1, 0, -1, float("nan"), float("inf")):
            with self.subTest(alpha=alpha), self.assertRaises(ValueError):
                choose_execution_mode(
                    serial_seconds=10,
                    parallel_critical_path_seconds=2,
                    coordination_seconds=1,
                    contention_penalty_seconds=0,
                    alpha=alpha,
                )

    def test_rejects_negative_or_non_finite_estimates(self):
        for field, value in (
            ("serial_seconds", -1),
            ("parallel_critical_path_seconds", float("inf")),
            ("coordination_seconds", float("nan")),
            ("contention_penalty_seconds", -0.1),
        ):
            values = {
                "serial_seconds": 10,
                "parallel_critical_path_seconds": 2,
                "coordination_seconds": 1,
                "contention_penalty_seconds": 0,
                "alpha": 1.5,
            }
            values[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                choose_execution_mode(**values)

    def test_rejects_overflowed_parallel_cost_sum(self):
        with self.assertRaises(ValueError):
            choose_execution_mode(
                serial_seconds=10,
                parallel_critical_path_seconds=1e308,
                coordination_seconds=1e308,
                contention_penalty_seconds=0,
                alpha=1.5,
            )

    def test_rejects_zero_serial_or_parallel_time(self):
        for field, value in (
            ("serial_seconds", 0),
            ("parallel_critical_path_seconds", 0),
        ):
            values = {
                "serial_seconds": 10,
                "parallel_critical_path_seconds": 2,
                "coordination_seconds": 1,
                "contention_penalty_seconds": 0,
                "alpha": 1.5,
            }
            values[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                choose_execution_mode(**values)



    def test_independent_work_units_pass_dependency_and_resource_gate(self):
        from harness.parallelism import (
            ParallelWorkUnit, assess_parallel_work_units,
        )
        assessment = assess_parallel_work_units((
            ParallelWorkUnit("docs", reads=("src/api.py",), writes=("docs/api.md",)),
            ParallelWorkUnit("tests", reads=("src/core.py",), writes=("tests/test_core.py",)),
        ))
        self.assertTrue(assessment.parallel_safe)
        self.assertEqual(assessment.reason, "independent_ready_work_units")

    def test_read_read_sharing_is_safe(self):
        from harness.parallelism import (
            ParallelWorkUnit, assess_parallel_work_units,
        )
        assessment = assess_parallel_work_units((
            ParallelWorkUnit("a", reads=("manifest.json",)),
            ParallelWorkUnit("b", reads=("manifest.json",)),
        ))
        self.assertTrue(assessment.parallel_safe)

    def test_write_read_and_write_write_conflicts_fail_closed(self):
        from harness.parallelism import (
            ParallelWorkUnit, assess_parallel_work_units,
        )
        for left, right in (
            (ParallelWorkUnit("a", writes=("shared",)),
             ParallelWorkUnit("b", reads=("shared",))),
            (ParallelWorkUnit("a", writes=("shared",)),
             ParallelWorkUnit("b", writes=("shared",))),
        ):
            with self.subTest(left=left, right=right):
                assessment = assess_parallel_work_units((left, right))
                self.assertFalse(assessment.parallel_safe)
                self.assertIn("resource_conflict", assessment.conflicts[0])

    def test_dependency_inside_candidate_layer_fails_closed(self):
        from harness.parallelism import (
            ParallelWorkUnit, assess_parallel_work_units,
        )
        assessment = assess_parallel_work_units((
            ParallelWorkUnit("build"),
            ParallelWorkUnit("test", depends_on=("build",)),
        ))
        self.assertFalse(assessment.parallel_safe)
        self.assertIn("dependency_within_layer", assessment.conflicts[0])

    def test_unfinished_external_dependency_fails_closed(self):
        from harness.parallelism import (
            ParallelWorkUnit, assess_parallel_work_units,
        )
        units = (
            ParallelWorkUnit("a", depends_on=("prepare",)),
            ParallelWorkUnit("b"),
        )
        self.assertFalse(assess_parallel_work_units(units).parallel_safe)
        self.assertTrue(assess_parallel_work_units(
            units, completed_dependencies=("prepare",)
        ).parallel_safe)

    def test_duplicate_ids_and_single_unit_are_not_parallelizable(self):
        from harness.parallelism import (
            ParallelWorkUnit, assess_parallel_work_units,
        )
        self.assertEqual(
            assess_parallel_work_units((ParallelWorkUnit("a"),)).reason,
            "fewer_than_two_work_units",
        )
        duplicate = assess_parallel_work_units((
            ParallelWorkUnit("a"), ParallelWorkUnit("a"),
        ))
        self.assertFalse(duplicate.parallel_safe)
        self.assertEqual(duplicate.reason, "duplicate_work_unit_id")

    def test_layer_decision_requires_both_safety_and_speedup(self):
        from harness.parallelism import (
            ParallelWorkUnit, choose_layer_execution_mode,
        )
        estimates = dict(
            serial_seconds=12,
            parallel_critical_path_seconds=3,
            coordination_seconds=1,
            contention_penalty_seconds=0,
            alpha=2,
        )
        unsafe = choose_layer_execution_mode(
            work_units=(
                ParallelWorkUnit("a", writes=("shared",)),
                ParallelWorkUnit("b", reads=("shared",)),
            ),
            **estimates,
        )
        self.assertFalse(unsafe.parallel)
        self.assertEqual(unsafe.estimated_ratio, 3)
        safe = choose_layer_execution_mode(
            work_units=(ParallelWorkUnit("a"), ParallelWorkUnit("b")),
            **estimates,
        )
        self.assertTrue(safe.parallel)

    def test_invalid_work_unit_metadata_is_rejected(self):
        from harness.parallelism import (
            ParallelWorkUnit, assess_parallel_work_units,
        )
        with self.assertRaises(ValueError):
            assess_parallel_work_units((
                ParallelWorkUnit("a", reads=("shared", "shared")),
                ParallelWorkUnit("b"),
            ))
        with self.assertRaises(ValueError):
            assess_parallel_work_units((
                ParallelWorkUnit("a", writes=("",)),
                ParallelWorkUnit("b"),
            ))


if __name__ == "__main__":
    unittest.main()
