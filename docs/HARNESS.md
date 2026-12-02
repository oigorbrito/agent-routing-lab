# Assembly harness

## Purpose

The harness is the integration shell for the selected native modules. It is not
a new routing algorithm, trainer, evaluator, or benchmark runner.

## Explicit execution paths

Configure one selected path on `HarnessRuntime`:

- `execution_path="lre"`: the generic engine owns model invocation, budgets,
  trace, escalation and termination. Native LRE RouterGate and VerifierParams
  supply routing/verifier decisions.
- `execution_path="frugalgpt"`: the native FrugalGPT LLMCascade owns its
  sequential chain, Score gates and stopping behavior. It is not nested in
  CascadeEngine.

The runtime may be provisioned with both sets of bindings, but the selected
path is explicit. Calling the unified `run()` method without a selected path
fails closed rather than inferring a policy from whichever dependencies happen
to be present.

## Registration and ownership

- Model IDs are stable registry keys in the LRE path.
- Each model binding supplies one generation callable and an optional pre-call
  cost estimate.
- LRE query/answer embedding functions and matching router/verifier artifact
  directories are injected by the caller.
- The FrugalGPT binding receives an already-loaded native cascade adapter and
  its native generation parameters.
- Provider credentials, SDK initialization, request-level timeouts and
  connection lifecycle remain caller/provider responsibilities.
- The runtime closes adapter-owned resources; it does not close caller-owned
  provider clients.

## LRE assembly

```python
from cascade.contracts import ModelResponse, RunRequest
from harness import HarnessRuntime, LREBindings, ModelBinding

with HarnessRuntime(
    execution_path="lre",
    models={
        "weak-model": ModelBinding(
            model_id="weak-model",
            generate=weak_provider_call,
            estimated_cost=0.001,
        ),
        "strong-model": ModelBinding(
            model_id="strong-model",
            generate=strong_provider_call,
            estimated_cost=0.02,
        ),
    },
    lre=LREBindings(
        query_embedding=tuple(query_embedding),
        answer_embedder=embed_answer,
        router_artifact_dir="/artifacts/lre/router",
        verifier_artifact_dir="/artifacts/lre/verifier",
        weak_model_id="weak-model",
        strong_model_id="strong-model",
    ),
) as runtime:
    result = runtime.run(RunRequest(
        task="...",
        weak_model_id="weak-model",
        strong_model_id="strong-model",
        max_calls=2,
        max_depth=2,
        max_cost=0.05,
    ))
```

The LRE path returns the generic `RunResult`, including ordered model calls,
decisions, terminal status and trace.

## FrugalGPT assembly

Construct the pinned native FrugalGPT `LLMCascade`, load its genuine strategy
and scorer artifacts, and wrap it in `FrugalGPTLLMCascadeAdapter` with provider
callables keyed by the exact native service names. Inject that adapter through
`NativeFrugalGPTBinding` and select `execution_path="frugalgpt"`.

The FrugalGPT adapter returns the native normalized `EvaluationResult`.
The current upstream call surface does not expose the same per-call event trace
as the generic engine; the harness does not invent one or claim equivalent
trace depth across the two native paths.

## Deliberate exclusions in this phase

- No model/scorer training or threshold calibration.
- No dataset evaluation or benchmark execution.
- No metric tuning or component optimization.
- No implicit provider credential discovery or artifact downloads.
- No FrugalGPT/LRE controller stacking.
- No claim of production readiness.

The remaining harness gate is a consistent request/response/trace envelope and
a runnable deployment entry point that preserves the native FrugalGPT trace
limitation honestly. Training is a separate next phase.
