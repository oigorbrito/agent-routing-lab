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


if __name__ == "__main__":
    unittest.main()
