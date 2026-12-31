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

WeakFirstStrategy calls the weak tier first. Its verifier accepts the latest answer when the supplied decision-time verifier returns true. If the weak answer is rejected, it calls the strong tier. If the strong answer is also rejected, the policy aborts. The verifier is injected by the caller; this initial implementation does not prescribe a model-based verifier. It shares `VerifiedEscalationStrategy` with the tri-state `VerifierGatedSpecialistStrategy` (see `VERIFIER-GATED-CASCADE.md`), so its verifier also runs under the run's time limits; a verifier that runs out of time escalates the weak answer and aborts on the strong one.

A strategy may set `Call(model_id, reason, task=prompt)` to send that one call a different prompt, such as a rejected answer to repair. The default `task=None` sends `RunRequest.task`.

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

## Native LLM Routing Engine composition

`LLMRoutingEngineStrategy` composes the pinned upstream `RouterGate` and
`VerifierParams` through `LLMRoutingEngineAdapter` while leaving model
invocation, budgets, trace, and termination under `CascadeEngine`.

Execution:
1. The strategy asks the native RouterGate to choose the weak or strong tier
   using a caller-supplied query embedding.
2. The engine invokes the selected model through its registered `Model`.
3. If the weak tier ran, the strategy obtains an answer embedding through the
   injected `answer_embedder` and asks the native LRE cascade gate to score it.
4. A rejected weak answer causes the engine to invoke the strong tier; an
   accepted weak answer terminates. A strong answer terminates without a second
   verifier decision.

This is now exercised in CI against the pinned LRE source and committed router
and verifier weights. The test uses deterministic fake model calls (no provider
API spend) but real native routing/verifier implementations and weights. It
covers both acceptance and escalation, and checks final answer, call order,
and accumulated cost.

The embedding functions remain injected deliberately: production must use the
same embedding model and dimensions used to train the upstream artifacts. The
strategy pins the upstream joint-cascade alpha for both the initial route and
the verifier pass; otherwise the adapter's route-only and cascade defaults
could silently disagree. This
composition does not combine FrugalGPT's independent cascade controller; that
remains an alternative cascade owner pending its large task-specific artifact
bootstrap. Avoid stacking two controllers over the same decision boundary.
