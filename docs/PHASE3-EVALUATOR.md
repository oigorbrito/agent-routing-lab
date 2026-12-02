# Phase 3 evaluator contract

The offline evaluator is implemented in `benchmark/phase3_evaluator.py`. It does not invoke models, providers, training, calibration, or Jules. It consumes three inputs only when Phase 3 execution is authorized and the Phase 2 artifact package is available:

1. A Phase 2 artifact directory that passes `validate_phase2_artifacts`.
2. The test-only manifest and the exact held-out partition it hashes.
3. One completed run record per immutable test query ID, containing the ordered call trace (each entry has `model_id` and finite non-negative `actual_cost`) and the model that supplied the final answer.

The evaluator verifies dataset/model/source pins, test-only scope, partition hash, exact query-ID coverage, and linkage to the validated Phase 2 training inputs. It computes observed cumulative provider-call cost and strong-model call rate from the completed trace. It also reports a **historical candidate reference-quality proxy**: the recorded RouterBench quality outcome for the selected model tier on that query. This is not a measurement of the generated answer from the Phase 3 run. The run record contains no generated answer or quality judgment, so generated-answer quality is explicitly reported as `not_measured`. Reference-quality retention and cost comparison are named to make their historical-baseline nature explicit.

`benchmark.run_records.to_evaluator_run_record(query_id, response)` converts a completed `HarnessResponse` into the exact run-record schema. The query ID must be taken from the frozen RouterBench row. It accepts the LRE engine trace and FrugalGPT native provider-call trace, but only when every call has an explicit `provider-reported` cost source and a finite non-negative cost. It rejects estimated/unknown costs, failed runs, unsupported trace scopes, and model IDs outside the frozen pair. The answer source is the last call: `CascadeEngine` accepts the latest call output, and the pinned FrugalGPT `LLMCascade.get_completion` returns the response from its final provider invocation.

A command-line entry point is available as `scripts/evaluate_phase3.py`. It reads one JSON run record per line and requires the explicit `--confirm-held-out-evaluation` flag before joining records to the held-out partition. Example (only after the Phase 2 artifact gate and separate benchmark authorization are satisfied):

```bash
python scripts/evaluate_phase3.py \\
  --artifacts-dir path/to/phase2-artifacts \\
  --test-manifest path/to/routerbench-test-manifest.json \\
  --run-records path/to/completed-runs.jsonl \\
  --confirm-held-out-evaluation
```

The command is offline: it does not call model providers, train, calibrate, or schedule Jules. The confirmation flag is an execution guard, not a substitute for the project-level authorization and artifact gates.

The evaluator does not execute a cascade or infer missing trace decisions. A run must be completed, every call must identify a model in the frozen pair and its actual cost, the answer source must have been called, and every held-out query must appear exactly once. Observed cost is summed from per-call trace costs. Historical candidate quality is reported only as a reference proxy; it must not be described as quality measured from the generated Phase 3 answer. Unknown/missing values fail closed.

Tests use tiny synthetic fixtures only. They verify aggregation and rejection paths; they are not RouterBench benchmark evidence and must never be reported as empirical model-performance results.

**Execution gate:** implementation and synthetic tests may proceed independently. Real held-out inference and metric generation remain blocked until RouterBench-specific Phase 2 LRE/FrugalGPT artifacts pass the validator and the run configuration is frozen. No live provider API is part of required CI.
