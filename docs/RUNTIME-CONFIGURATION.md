# Runtime configuration

[English](RUNTIME-CONFIGURATION.md) | [Português (Brasil)](RUNTIME-CONFIGURATION.pt-BR.md)

This document describes how to assemble and run the harness. It covers only what the repository executes and tests today. Real providers are documented separately in `docs/PROVIDER-CONFIGURATION.md` and are **not active by default**.

## Components and defaults

| Component | Where it is configured | Default | Active by default? |
|---|---|---|---|
| Cascade engine | `RunRequest`, `CascadeEngine(models, strategy)` | no timeout, no budget beyond `max_calls=2`, `max_depth=2` | Yes, when you build it |
| Per-call and run time limits | `RunRequest.call_timeout_ms`, `RunRequest.max_elapsed_ms` | `None` (no limit) | No |
| Cost limit | `RunRequest.max_cost` | `None` (no limit). Requires a model estimate to be enforced. | No |
| Cancellation | `CancellationToken`, passed to `run(request, cancel=...)` | not cancelled | No |
| HTTP model adapter | `adapters.http_model.HttpModelConfig` | timeouts 5 s per attempt, 20 s total, 3 attempts | Only when you construct it |
| Trace persistence | `observability.SqliteRunStore`, `observed_run(...)` | not recorded | No |
| Metrics | `observability.compute_metrics(store)` | not computed | No |
| Governed memory | `memory.SQLiteEkvMemory`, `memory.LexicalRetriever` | not used | **No. Opt-in only.** |
| Native FrugalGPT path | `harness.runtime.HarnessRuntime`, `NativeFrugalGPTBinding` | not configured | No |
| LRE path | `HarnessRuntime`, `LREBindings` | not configured | No |

## Request limits

`RunRequest` validates its own fields when it is built. A negative or non-finite limit is refused.

| Field | Meaning | Enforcement |
|---|---|---|
| `max_calls` | Model calls, including retries and escalations | Before each call |
| `max_depth` | Cascade depth | Before each call |
| `max_cost` | Total cost, against the model estimate before a call and the reported cost after it | Before and after each call. An unknown reported cost ends the run as `inconclusive`. |
| `max_elapsed_ms` | Whole-run time | Between calls, and as a bound on each call |
| `call_timeout_ms` | Each model call | During each call. A late result is discarded. |

Terminal states are `success`, `failed`, `aborted`, `timeout` and `inconclusive`. Their meanings are in `docs/RUNTIME-CLOSURE.md`.

## Minimal assembly

```python
from cascade.contracts import RunRequest
from cascade.engine import CascadeEngine
from cascade.strategies import WeakFirstStrategy
from observability import SqliteRunStore, observed_run

models = {"weak-id": weak_model, "strong-id": strong_model}    # any object with model_id, estimated_cost, generate()
strategy = WeakFirstStrategy(verifier=lambda task, answer: is_acceptable(answer))
request = RunRequest(task="...", weak_model_id="weak-id", strong_model_id="strong-id",
                     max_calls=4, max_depth=2, max_cost=0.50, max_elapsed_ms=30_000, call_timeout_ms=10_000)

store = SqliteRunStore("traces.sqlite")      # use a new file per workload; a reused run_id raises an integrity error
result, run_id = observed_run(models, strategy, request, store)
store.close()
```

`verifier` is the caller's acceptance rule. The harness does not judge answers, and a verifier that always accepts makes every run `success` on the first call.

## Scope of the guarantees

- Limits and terminal states are guarantees of the cascade engine against the model objects it calls. They are tested against simulators, not against real services.
- Trace persistence and integrity are guarantees of `SqliteRunStore` and `observed_run`. The store is local and single-writer.
- The memory module is a separate, opt-in component. Nothing in the runtime imports it. A test checks that the runtime and engine do not import `memory`.

## What is not configurable here

- Provider credentials, endpoints and pricing. These belong in the caller's deployment configuration; see `docs/PROVIDER-CONFIGURATION.md`.
- Retry policy for the native FrugalGPT and LRE paths. Those paths are owned by their upstream projects.
- Log destinations, retention and rotation. The trace store keeps whatever is written to its file.
