# Phase 3 comparative evaluator: protocol

**Status:** implementation and synthetic tests only. **No held-out data has been read, no benchmark has been run, and no model ranking is published.** The NO-GO decision in `docs/COMPARATIVE-EVALUATION.md` stands. This evaluator is the tooling that a future, separately authorised evaluation would use once its gate is met.

`benchmark/phase3_evaluator.py` remains the verifier for held-out RouterBench run records. This module (`benchmark/comparative.py`) is independent of it. It works on any task set that satisfies the input contract below.

## What it computes

For one task set and a list of policies, the evaluator runs each policy on the **same task IDs** and reports:

| Metric | Definition |
|---|---|
| `mean_quality` | Mean of the recorded quality of the answer each policy finally returns. |
| `mean_cost` | Mean of the cost charged per task. |
| `strong_fraction` | Share of tasks whose final answer came from the strong tier. |
| `escalation_rate` | Share of tasks where the weak call was followed by a strong call. |
| `calls_per_task` | Mean number of model calls per task. |
| `on_frontier` | Whether a deployable policy is not dominated on (lower cost, higher quality). |

Policies marked `deployable: false` (the oracle) never appear on the frontier.

## Input contract

Records are JSON objects, one per line, with exactly these fields:

```json
{"task_id": "t01", "split": "synthetic",
 "weak":   {"model_id": "w", "quality": 0.9, "cost": 1.0, "cost_kind": "actual"},
 "strong": {"model_id": "s", "quality": 1.0, "cost": 5.0, "cost_kind": "actual"},
 "signals": {"weak_score": 0.9, "router_probability": 0.1}}
```

Rejected, with the whole evaluation refused:

- any unknown or missing field, at any level;
- `split` other than `synthetic`, and any split name containing `test`, `held_out`, `heldout` or `reserved`;
- duplicate `task_id`, or a record whose split differs from the configured one;
- `cost_kind` other than `actual`, and any `estimated_cost` field;
- non-finite, negative or non-numeric costs; qualities or signals outside `[0, 1]`;
- model IDs that do not match the configured weak/strong pair, or identical weak and strong IDs;
- a declared signal that is missing from a record, or an undeclared signal present in a record.

## Preventing leakage

**Decision inputs are separated from outcomes.**

1. A policy receives only a `DecisionView` with the task ID and its declared signals. The view has no quality or cost attribute, and a test checks this.
2. Signal names that look like labels are refused (`quality`, `label`, `observed`, `outcome`, `correct`, `truth`).
3. Every signal needs provenance: a `producer` and the list `trained_on_splits`. A signal trained on the evaluated split, or on any held-out split, is refused.
4. A signal that equals the observed weak quality (or the strong quality) for every task is refused as a copied label.
5. The oracle reads observed quality by design. It is marked `deployable: false` and reported only as an upper bound.

Observed quality and cost are read **after** a decision, to score the outcome and charge the calls that were made.

## Cost accounting

- A weak-only decision is charged the weak cost, one call.
- A strong-only decision is charged the strong cost, one call.
- An escalation is charged the **weak and strong costs together**, two calls. The final answer is the strong answer.
- The oracle picks one tier and is charged only that tier. It never makes a weak call that it does not use, and it does not escalate.
- Only the `cost` field is used. Estimates are not accepted and are never mixed into accounting.

## Policies and baselines

| Type | Role | Decision |
|---|---|---|
| `always_weak` | baseline | Always weak. |
| `always_strong` | baseline | Always strong. |
| `random` | baseline | Strong with probability `strong_probability` (default 0.5). The draw depends only on the seed and the task ID, so it does not depend on input order. |
| `oracle` | **upper bound, not deployable** | Strong if its observed quality is higher, otherwise weak. |
| `threshold_cascade` | **reference decision rule** | Weak first; keep the weak answer if its signal is at least the threshold, otherwise escalate. |
| `route_to_strong` | **reference decision rule** | Strong if its signal is at least the threshold, otherwise weak. |

`threshold_cascade` and `route_to_strong` have the shape of a weak-first cascade and of a pre-generation router. **They are not the native FrugalGPT or LLM Routing Engine algorithms.** Native execution needs the Phase 2 artifacts, which are not validated. Every report carries this note. The thresholds are frozen inputs, and the evaluator never calibrates them.

## Pareto frontier

A deployable policy is on the frontier when no other deployable policy has cost less than or equal to its cost and quality greater than or equal to its quality, with at least one strict inequality. Ties are both kept. The frontier is ordered by cost. The oracle is excluded.

## Reports

`evaluate()` returns a dictionary that `write_reports()` writes as three files, with LF line endings and sorted keys:

- `report.json`: configuration, per-policy metrics, the frontier, per-task outcomes, and hashes.
- `policies.csv`: one row per policy.
- `decisions.csv`: one row per policy and task.

**Hashes in the report:**

| Field | What it binds |
|---|---|
| `records_sha256` | Canonical content of every input record, sorted by task ID. |
| `config_sha256` | The full configuration, including the seed. |
| `signal_provenance_sha256` | The provenance of every decision signal. |
| `artifacts` | Caller-supplied names and SHA-256 digests of artifacts (for example, a Phase 2 package). Each must be a valid digest. |

The report contains no timestamps and no floating-point NaN. The same inputs always produce the same bytes, regardless of input order, and the tests check this.

## Reproducibility

- Same inputs and seed: identical `report.json`, `policies.csv` and `decisions.csv`.
- Reversed input order: identical report.
- The committed example in `examples/comparative/` is regenerated from the synthetic fixtures by `tests/test_comparative_example.py`, byte for byte.

## Running it

```
python scripts/evaluate_comparative.py \
  --records tests/fixtures/comparative/records.jsonl \
  --config tests/fixtures/comparative/config.json \
  --provenance tests/fixtures/comparative/provenance.json \
  --out examples/comparative
```

Exit code 0 on success, 2 when the input is refused.

## Test coverage

| File | Covers |
|---|---|
| `tests/test_comparative_evaluator.py` | Hand-computed metric values, cost accounting, leakage refusal, input validation, the frontier, and reproducibility |
| `tests/test_comparative_example.py` | Byte-identical regeneration of the committed example |

Mutation checks were run on the module. Each of these makes at least one test fail: exposing a label in the decision view, charging only the strong call on escalation, accepting estimated costs, removing the leakage split check, a frontier that ignores dominance, and an unseeded random policy.

**The fixtures are synthetic.** They exist to test arithmetic and refusal paths. Their numbers say nothing about any model, and must never be reported as a result.

## What this evaluator does not do

- It does not read RouterBench or any held-out partition.
- It does not run a model, a provider, a cascade or a training job.
- It does not validate Phase 2 artifacts or calibrate thresholds.
- It does not measure generated-answer quality. Quality is the recorded label of a given answer.
- It does not measure latency.
- It does not publish a ranking, and its output must not be presented as one.

## Gate before real use

Before this evaluator is used on real data, all of the following must hold:

1. Phase 2 RouterBench-specific artifacts pass `scripts/validate_phase2_artifacts.py`.
2. Both policies are executed with their native algorithms, and their decision inputs carry provenance that excludes the evaluated split.
3. The evaluation configuration, seed, thresholds and split are frozen before any held-out data is read.
4. The user has explicitly authorised the held-out evaluation.
5. The comparison gate in `docs/COMPARATIVE-EVALUATION.md` is reopened.
