#!/usr/bin/env python3
"""Offline synthetic comparison for specialist-only, harness-only and gated cascade.

No provider SDK, network, paid inference, or held-out benchmark data is used.
Quality is exact-match against synthetic expected outputs; it is not a proxy
for general task quality.
"""
from __future__ import annotations

import json

from cascade import (
    Accept, Call, CascadeEngine, RunRequest,
    VerifierGatedSpecialistStrategy, VerifierOutcome,
)
from cascade.testing import FakeModel


CASES = (
    {"task": "sum-2-2", "expected": "4", "specialist": "4", "harness": "4"},
    {"task": "sort-list", "expected": "[1, 2, 3]", "specialist": "[3, 2, 1]", "harness": "[1, 2, 3]"},
    {"task": "explain-loop", "expected": "loop explanation", "specialist": "uncertain", "harness": "loop explanation"},
    {"task": "parse-date", "expected": "2026-12-04", "specialist": "wrong date", "harness": "2026-12-04"},
)
ESTIMATED_COST = {"specialist": 0.01, "harness": 0.10}


class FixedTierStrategy:
    def __init__(self, model_id: str):
        self.model_id = model_id

    def decide(self, context):
        if not context.history:
            return Call(self.model_id, f"{self.model_id} baseline")
        return Accept(f"{self.model_id} baseline completed")


def run_one(case, policy):
    specialist = FakeModel("specialist", [case["specialist"]], estimated_cost=ESTIMATED_COST["specialist"])
    harness = FakeModel("harness", [case["harness"]], estimated_cost=ESTIMATED_COST["harness"])
    models = {"specialist": specialist, "harness": harness}

    if policy == "specialist_only":
        strategy = FixedTierStrategy("specialist")
    elif policy == "harness_only":
        strategy = FixedTierStrategy("harness")
    else:
        def verify(task, answer):
            if answer == case["expected"]:
                return VerifierOutcome.ACCEPT
            if answer == "uncertain":
                return VerifierOutcome.INCONCLUSIVE
            return VerifierOutcome.REJECT
        strategy = VerifierGatedSpecialistStrategy(
            verify,
            harness_tool_use_capable=True,
            tool_use_evidence="synthetic-qualification-fixture:tool-use-v1",
        )

    result = CascadeEngine(models, strategy).run(
        RunRequest(case["task"], "specialist", "harness", request_id=case["task"])
    )
    quality = float(result.status == "completed" and result.final_answer == case["expected"])
    estimated_cost = sum(ESTIMATED_COST[call.model_id] for call in result.calls)
    escalated = any(call.model_id == "harness" for call in result.calls)
    return {
        "quality": quality,
        "estimated_cost": estimated_cost,
        "latency_ms": result.elapsed_ms,
        "escalated": escalated,
        "status": result.status,
    }


def main():
    report = {"evidence_scope": "synthetic_development_fixtures_only", "cases": len(CASES), "policies": {}}
    for policy in ("specialist_only", "harness_only", "verifier_gated_cascade"):
        rows = [run_one(case, policy) for case in CASES]
        count = len(rows)
        report["policies"][policy] = {
            "task_quality_exact_match": sum(row["quality"] for row in rows) / count,
            "escalation_rate": sum(row["escalated"] for row in rows) / count,
            "mean_latency_ms": sum(row["latency_ms"] for row in rows) / count,
            "mean_estimated_cost": sum(row["estimated_cost"] for row in rows) / count,
            "completed_runs": sum(row["status"] == "completed" for row in rows),
        }
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
