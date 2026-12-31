# Observability and persistence

[English](OBSERVABILITY.md) | [Português (Brasil)](OBSERVABILITY.pt-BR.md)

**Status:** implemented with offline tests. Storage is local SQLite from the Python standard library. No external service, paid API or credential is required.

## Quick start

```python
from cascade.contracts import RunRequest
from observability import SqliteRunStore, compute_metrics, observed_run

store = SqliteRunStore("traces.sqlite")          # or ":memory:"
result, run_id = observed_run(models, strategy, RunRequest(...), store)
print(store.verify_trace(run_id))                # [] when the trace is consistent
print(compute_metrics(store))
with open("traces.jsonl", "w", encoding="utf-8", newline="\n") as out:
    store.export_jsonl(out)
```

`observed_run` wraps the models and the strategy, runs the unmodified `CascadeEngine`, and persists one trace. The engine's behaviour is unchanged.

## Command line

`scripts/run_harness.py` persists the trace of a run when `--trace-db` names a SQLite file:

```sh
python scripts/run_harness.py --factory examples.offline_cli.factory:build_run \
    --trace-db runs/offline-trace.sqlite
```

The response JSON carries `trace_run_id`, the key of the stored run. The offline factory
in `examples/offline_cli/factory.py` uses only local fixture models: no provider, credential
or cost. Tracing applies to the `lre` and `cascade` paths. The `frugalgpt` path refuses a
trace store, because its native cascade does not emit engine events; its trace stays in the
response only. Without `--trace-db`, no file is created and `trace_run_id` is `null`.

Verify a stored run with `SqliteRunStore(path).verify_trace(run_id)`; the list must be empty.

## Identifiers and correlation

- `run_id`: 32 hex characters (UUID4) by default, or supplied by the caller.
- `call_id`: `"<run_id>:<ordinal>"`, where `ordinal` counts model-call attempts in the run from 1.
- Every event carries `run_id` and `seq`. `seq` is contiguous from 1 within a run.
- `call_started` and `call_returned`/`call_failed` share a `call_id`.

## Event format

Each event is stored as a row and exported as one JSON object:

| Field | Meaning |
|---|---|
| `run_id`, `seq`, `kind`, `ts` | Identity, order within the run, kind, UTC timestamp. |
| `call_id`, `model_id` | Correlation fields, present when the event concerns a call or a model. |
| `payload` | Kind-specific, redacted fields (below). |

| `kind` | Payload |
|---|---|
| `run_started` | `request_id`, `weak_model_id`, `strong_model_id`, `max_calls`, `max_depth`, `max_cost`, `max_elapsed_ms`, `metadata`. The task text is not included. |
| `decision` | `action` (`Call`, `Retry`, `Accept` or `Abort`), `model_id`, `reason`. |
| `retry` | `model_id`, `reason`. Emitted in addition to `decision`. |
| `escalation` | `from_model_id`, `to_model_id`. Emitted when a strong-tier call follows a weak-tier attempt. |
| `call_started` | `ordinal`, `tier`, `estimated_cost`. |
| `call_returned` | `ordinal`, `provider_cost`, `cost_source`, `duration_ms`, `output_preview` (redacted, at most 2000 characters). |
| `call_failed` | `ordinal`, `error_type`, `error_message` (redacted), `duration_ms`. |
| `strategy_failed` | `error_type`, `error_message` (redacted). |
| `run_finished` | `status`. Always the last event of a complete run. |

Engine terminal states are recorded as they are returned by the engine. The `status` field can be `completed` or `budget_exhausted` on the current `main`, or the closed vocabulary `success`, `failed`, `aborted`, `timeout` and `inconclusive` when the runtime-closure change is merged. The metrics accept both `success` and `completed` as success.

## Cost: estimated and provider-reported, kept apart

| Field | Source | When it is null |
|---|---|---|
| `estimated_cost` (per call) | the model's `estimated_cost` before the call | the model has no estimate |
| `provider_cost` (per call) | the `cost` in the model response | the provider reported none |
| `cost_source` | the `cost_source` in the response | never null for a returned call |
| `total_cost` (per run) | the engine's provider-reported total | any call was unknown, or a call failed |
| `estimated_total_cost` (per run) | sum of call estimates | any attempted call lacked an estimate |

A failed or invalid call has **unknown** cost, not zero, because the provider may still have charged. The engine now reports `total_cost = None` for such a run. This was a defect found while building this layer: a failed call used to be reported as a known zero cost.

## Tokens

Tokens come from the model response. The model contract defaults missing counts to `0`, which is indistinguishable from a genuine zero. A call is therefore recorded with tokens only when at least one count is non-zero. Otherwise its tokens are null. A run's totals are recorded only when every returned call has token counts; otherwise they are null. No token value is invented.

## Latency

- `duration_ms` per call: measured by the recorder around `generate()`, with the injected monotonic clock.
- Run latency (`elapsed_ms`): measured by the recorder around `engine.run()`, with the same clock. It is not taken from the engine's own timer, so fixtures are reproducible.

## Redaction

All text is redacted before it is stored, both by the recorder and again by the store. The patterns cover:

- private key blocks;
- `api_key`, `secret`, `token`, `password`, `passwd`, `pwd` and `access_key` assignments, in both `=` and `:` forms;
- `Bearer` tokens, `sk-`, `AKIA` and `ghp_` style keys, and JWTs;
- e-mail addresses, Brazilian CPF numbers and payment-card-like numbers.

Mapping keys whose names look like credentials (`api_key`, `authorization`, `password`, `private_key`, and similar) have their values replaced regardless of content. The task text is never stored, only its SHA-256 digest and length. Redaction is conservative: it removes recognisable formats, not arbitrary text. Callers with other sensitive formats can pass extra patterns to `redact_text`.

## Persistence and recovery

- `SqliteRunStore` appends each event in its own transaction. A crash leaves a readable partial trace.
- A run's `trace_state` is `open` while it is being recorded, `complete` once finalized, and `interrupted` only after an explicit `recover_interrupted()` call. Open runs are never reclassified automatically, because another live process may still own them.
- Events cannot be appended to a complete or interrupted run.
- `verify_trace(run_id)` returns the integrity problems found: non-contiguous sequence, call records that do not match `call_started` events, a complete run without `run_finished`, or an open or interrupted run.
- The schema version is checked on open. A database with an unknown version is refused.
- The store is behind a small interface (`begin_run`, `append_event`, `record_call`, `finish_run`, `runs`, `events`, `calls`, `export_jsonl`). Another backend can replace it without changing the recorder.

## Late results

A model call may finish after the run has been finalized, for example when a timeout abandons it. Its result is discarded and counted in `late_events_discarded`. It never appears in the trace. The ledger keeps such a call as `not_returned`.

## Export

`export_jsonl` writes one JSON object per line, in this order: a `run` record, then that run's `call` records, then its `event` records. Keys are sorted and the output uses UTF-8 and LF. The same store always exports the same bytes, including after the database is reopened.

Each line has a `type` field: `run`, `call` or `event`.

## Metrics

`compute_metrics(store)` uses complete runs for every rate and average:

| Metric | Definition |
|---|---|
| `total_runs` | Complete runs. `open_runs` and `interrupted_runs` are reported separately. |
| `success_rate`, `failure_rate` | Share of complete runs whose status is a success or a failure. |
| `escalation_rate` | Share of complete runs with at least one escalation. |
| `attempted_calls_per_run` | Mean number of model-call attempts per run, including calls that never returned. |
| `provider_cost_per_run` | Mean provider-reported total, over runs where it is known (`provider_cost_known_runs`). |
| `estimated_cost_per_run` | Mean estimated total, over runs where it is known (`estimated_cost_known_runs`). |
| `tokens_per_run` | Mean input plus output tokens, over runs where both are known (`tokens_known_runs`). |
| `mean_run_latency_ms` | Mean run latency, over runs where it is known (`latency_known_runs`). |
| `per_model` | For each model: attempts, returned calls, timed calls and mean call duration. |

A rate with no complete runs is `null`, not zero.

## Example

`examples/observability/` contains a reproducible sample:

- `generate_sample.py` builds three runs with fixed identifiers and clocks: an escalated success, a provider error whose message contains a credential, and a budget stop.
- `sample_trace.jsonl` is its export.
- `sample_metrics.json` is its metrics.

`tests/test_observability_example.py` regenerates both files and compares them byte for byte. It also checks that the sample contains no raw secret or personal data.

Regenerate with:

```
python examples/observability/generate_sample.py
```

## Limitations

- **No cancelled or timed-out calls on `main`.** Those outcomes come from the runtime-closure change. The `not_returned` path is tested directly on the ledger. Its end-to-end behaviour needs the runtime change to be merged.
- **Redaction is pattern-based.** Unusual secret formats are not detected. Treat the trace as sensitive even after redaction.
- **Tokens are ambiguous at zero.** A genuine zero is recorded as unknown.
- **Cost overshoot is not detected before the call.** The trace shows actual costs after each call.
- **Concurrent recorders on the same run are not supported.** Concurrency across different runs has not been tested.
- **No retention policy.** The store grows without bound. Deleting or archiving old runs is left to the operator.
- **The FrugalGPT native path is not traced.** Its internal decisions are not observable through the engine. The runtime's own trace scope already documents this.
