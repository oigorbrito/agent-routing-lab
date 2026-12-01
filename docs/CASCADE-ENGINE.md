# Native cascade engine

This document describes the first runnable native vertical slice. The implementation is in the cascade package and does not require either upstream routing integration.

## Execution contract

A RunRequest identifies one task, a weak/strong model pair, and limits. The model registry maps stable model IDs to implementations of the Model protocol. Each model call returns a ModelResponse containing output, token usage, duration, cost, and cost provenance.

A Strategy receives a DecisionContext and returns exactly one typed action:

- Call(model_id, reason): invoke a registered tier.
- Retry(model_id, reason): invoke a registered tier again; retries count as calls but do not increase cascade depth when the same tier is reused.
- Accept(reason): finish with the most recent model output.
- Abort(reason): stop without accepting an answer.

The engine alone invokes models, validates decisions, enforces limits, records trace events, and finalizes the run. A strategy cannot call a provider through the engine contract.

## Built-in weak-first policy

WeakFirstStrategy calls the weak tier first. Its verifier accepts the latest answer when the supplied decision-time verifier returns true. If the weak answer is rejected, it calls the strong tier. If the strong answer is also rejected, the policy aborts. The verifier is injected by the caller; this initial implementation does not prescribe a model-based verifier.

## Budget behavior

- max_calls counts every invocation, including retries.
- max_depth counts tier transitions. Repeating the same model does not increase depth.
- max_cost requires a non-null estimated_cost for every model that may be called. The engine checks the estimate before invocation and reconciles the actual returned cost afterward.
- If actual cost is missing or exceeds the configured maximum, the run terminates as budget_exhausted. The provider call has already happened; an estimate cannot guarantee the final charge.
- max_elapsed_ms is a best-effort run limit for synchronous model implementations. The engine checks before and after calls, but cannot interrupt a blocking call. Provider implementations must enforce their own request timeout until cancellable execution is added.

RunResult includes status, final answer, calls, total cost (null when incomplete/unknown), elapsed time, reason, and an ordered trace. Trace events include model outputs; callers should redact or avoid persisting sensitive task/output content unless their data policy permits it.

## Minimal usage shape

Construct a CascadeEngine with a mapping of model IDs to Model implementations and a WeakFirstStrategy with a verifier callback. Call run with a RunRequest containing the task, weak and strong model IDs, and limits. The deterministic FakeModel in cascade.testing supports offline tests and fixtures only; it is not a production model.

## Deliberate limitations

This milestone does not include live provider clients, hard cancellation, per-call timeout enforcement, dataset evaluation, aggregate quality metrics, RouterBench ingestion, or a CLI. Those remain separate roadmap deliverables.