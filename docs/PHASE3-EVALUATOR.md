# Phase 3 evaluator contract

The offline evaluator is implemented in `benchmark/phase3_evaluator.py`. It does not invoke models, providers, training, calibration, or Jules. It consumes three inputs only when Phase 3 execution is authorized and the Phase 2 artifact package is available:

1. A Phase 2 artifact directory that passes `validate_phase2_artifacts`.
2. The test-only manifest and the exact held-out partition it hashes.
3. One completed run record per immutable test query ID, containing the ordered call trace (each entry has `model_id` and finite non-negative `actual_cost`) and the model that supplied the final answer.

The evaluator verifies dataset/model/source pins, test-only scope, partition hash, exact query-ID coverage, and the linkage between the test manifest and the train/validation manifest recorded in Phase 2 provenance. It then joins the already-completed run trace to the recorded RouterBench weak/strong outcomes and computes mean quality, mean cumulative cost, strong-model call rate, weak-only and strong-only baselines, quality retention, and cost savings.

The evaluator does not execute a cascade or infer missing trace decisions. A run must be completed, every call must identify a model in the frozen pair and its actual cost, the answer source must have been called, and every held-out query must appear exactly once. Observed cost is summed from per-call trace costs, not estimated by multiplying the corpus's one-shot baseline costs. Unknown/missing values fail closed.

Tests use tiny synthetic fixtures only. They verify aggregation and rejection paths; they are not RouterBench benchmark evidence and must never be reported as empirical model-performance results.

**Execution gate:** implementation and synthetic tests may proceed independently. Real held-out inference and metric generation remain blocked until RouterBench-specific Phase 2 LRE/FrugalGPT artifacts pass the validator and the run configuration is frozen. No live provider API is part of required CI.
