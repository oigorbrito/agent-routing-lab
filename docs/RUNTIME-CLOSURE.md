# Runtime closure: timeouts, cancellation, budgets and terminal states

**Status:** implemented with deterministic offline tests. No live provider call, no paid API, no held-out data and no credential is used.

## Terminal states

Every run returns exactly one status from `cascade.contracts.TERMINAL_STATUSES`:

| Status | Meaning |
|---|---|
| `success` | A strategy accepted an answer produced by a model call. |
| `failed` | A strategy, adapter, model or response-contract error occurred, or an invalid estimate was supplied. |
| `aborted` | A strategy policy aborted the run, or the caller cancelled it. |
| `timeout` | A per-call timeout or the run's elapsed-time budget expired while a call was in flight. |
| `inconclusive` | A budget limit stopped the run before an answer was accepted, or a cost could not be verified against the budget. |

The former `completed` and `budget_exhausted` values are replaced by `success` and `inconclusive`. Trace event names such as `budget_exhausted` are unchanged; they describe the stop, not the terminal state.

## Time limits

- `RunRequest.call_timeout_ms` bounds each model call. It must be positive when set.
- `RunRequest.max_elapsed_ms` bounds the whole run. It is enforced in two ways:
  - between calls, when the budget is already spent, the run stops as `inconclusive`;
  - during a call, the call is bounded by the remaining time and ends as `timeout`.
- The effective timeout of a call is the smaller of the two limits. If neither is set, the call has no time limit.
- A retry or escalation is a new call and receives its own timeout. It cannot extend the run's elapsed budget.

A result that arrives after its deadline is discarded. A call that finished in time is never reported as timed out.

## Cancellation

`CascadeEngine.run(request, cancel=token)` accepts a `cancel_token` (`cascade.guard.CancellationToken`). The engine checks it:

- before each strategy decision, and so before any model call;
- while a model call is in flight. The engine stops waiting at once and returns `aborted`.

After cancellation, no further model call starts and no further strategy decision is made. The FrugalGPT path applies the same token to its provider calls.

## Budgets

| Limit | Enforced |
|---|---|
| `max_calls` | Before each call. Retries count as calls. |
| `max_depth` | Before each call, based on the cascade depth. |
| `max_cost` | Before each call, against the model's estimate. After each call, against the actual cost. An unknown actual cost is treated as a violation. |
| `max_elapsed_ms` | Before each call and during each call (see Time limits). |

Budget state is local to each run. Concurrent runs on one engine do not share state. The tests run 16 concurrent runs and check that none exceeds its cost or call limit, and that the exact boundary is allowed while one more call is refused.

## Failures

Exceptions from a model, a strategy or an adapter are caught at the boundary and reported as `failed` with the exception type and message. The engine also catches an internal error and finishes with `failed`, so every run reaches a terminal state. Programming and configuration errors are still raised before a run starts: unregistered models, invalid request fields and invalid `call_timeout_ms`.

On the harness boundary, `HarnessRuntime.run` returns a `HarnessResponse` for both execution paths. The FrugalGPT path maps `ModelCallTimeout` to `timeout`, `ModelCallCancelled` to `aborted`, and other exceptions to `failed`. Type errors in the request are raised before dispatch.

## Resource release

Each model call runs in a daemon worker thread. When a call times out or is cancelled, the worker is marked abandoned. When it eventually returns, its result is discarded. The tests confirm that abandoned workers terminate once the blocked call is released.

## Limitations that remain

- **Python threads cannot be stopped.** An abandoned provider request may still complete in the background. Its cost is then unknown, so `total_cost` is reported as `None`. Cancellation stops new work; it does not undo a request already sent.
- **The cost of an in-flight call is unknown.** When a call is interrupted, the engine cannot know whether it was charged.
- **Estimated and actual cost can differ.** The pre-call check uses the model's estimate. If the actual cost is higher, the call has already been made and the run ends as `inconclusive`. Prevention requires a trustworthy upper bound, which this module does not provide.
- **Budgets are per run.** There is no shared budget across runs or processes. Callers that need a global cap must enforce it outside the engine.
- **FrugalGPT timeouts apply at the provider boundary.** The native `LLMCascade` loop is not modified. The adapter's provider bridge enforces timeouts and cancellation. Whether the upstream loop catches a timeout exception internally could not be verified locally, because the pinned upstream is fetched only in CI. The live FrugalGPT integration tests should confirm this.
- **The LRE path can only time out or cancel its model calls.** Its routing and verifier decisions are native, synchronous computations and are not interrupted.
- **`BaseException` is not converted.** Interpreter-level signals such as `KeyboardInterrupt` propagate.
- **Run records use the new vocabulary.** Any stored record with status `completed` is rejected by the Phase 3 evaluator. No such record exists in this repository.
