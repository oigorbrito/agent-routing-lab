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

The LRE path includes full normalized model-call details (tokens, cost provenance and duration) plus engine decisions in the trace.

## FrugalGPT assembly

Construct the pinned native FrugalGPT `LLMCascade`, load its genuine strategy
and scorer artifacts, and wrap it in `FrugalGPTLLMCascadeAdapter` with provider
callables keyed by the exact native service names. Inject that adapter through
`NativeFrugalGPTBinding` and select `execution_path="frugalgpt"`.

The unified `run()` method returns a `HarnessResponse` for both paths. The
FrugalGPT adapter records provider/model invocations (service ID, elapsed time
and provider-reported cost), but the current upstream call surface does not
expose native score-gate decisions. Its `trace_scope` is therefore
`native_model_calls_only`; the LRE path reports
`engine_decisions_and_model_calls`. The harness does not invent missing native
decision events or claim equivalent trace depth across the two paths.

## Deliberate exclusions in this phase

- No model/scorer training or threshold calibration.
- No dataset evaluation or benchmark execution.
- No metric tuning or component optimization.
- No implicit provider credential discovery or artifact downloads.
- No FrugalGPT/LRE controller stacking.
- No claim of production readiness.

The Phase 1 assembly surface is in place: explicit path selection, injected
bindings, managed adapter lifecycle, common response envelope, deployment CLI,
and path-specific trace scope. FrugalGPT's internal score/stop decisions remain
opaque in the pinned upstream API; the adapter records provider/model calls
only and does not fabricate decision events. Deeper native decision tracing is
deferred unless it can be added without changing upstream semantics.
Training is a separate next phase.

## Deployment entry point

Create an importable Python factory that constructs the runtime with explicit
provider clients, embeddings, artifacts, and `execution_path`, then returns
`(runtime, request)`. Run it with:

```bash
PYTHONPATH=.:./deployment python scripts/run_harness.py --factory deployment.config:build_run
```

The CLI emits one JSON `HarnessResponse` and closes adapter-owned resources.
The factory owns provider initialization and secrets. The CLI performs no
credential discovery, training, artifact download, or benchmark execution.


## Premise verification and change-scope gate

Before a repository-changing action, identify factual premises that materially justify it and cite inspectable primary evidence (repository files, test output, command output, or authoritative platform responses). A user assertion or agent-generated summary is not proof of a repository fact. If evidence refutes a premise, conflicts, or is insufficient, stop the dependent write and report the contradiction or evidence gap. Never modify unrelated files merely to make an incorrect premise become true.

`harness.evidence_gate` provides a deterministic, fail-closed record of this review. Each material premise must have uniquely identified evidence with a source, excerpt, and relation (`supports`, `refutes`, or `insufficient`). Any refuting or insufficient item blocks authorization; conflicting evidence is not averaged away. This is a contract validator, not a semantic fact checker: the reviewer remains responsible for accurately classifying and preserving the cited evidence.

Before finalizing a change, compare actual changed paths with explicitly authorized paths. Directory allowances end in `/`; otherwise an allowance is for one exact file. Report out-of-scope changes (including configuration changes such as `pyproject.toml`) and do not silently retain them. Both premise verification and scope checks must pass before the dependent repository write is authorized. Tests use synthetic evidence and do not access held-out data or external providers.
