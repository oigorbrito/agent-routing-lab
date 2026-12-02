# Assembly harness

## Purpose

The harness is the integration shell for the selected native modules. It is not
a new routing algorithm, trainer, evaluator, or benchmark runner.

## Execution paths

### LLM Routing Engine + generic CascadeEngine

`HarnessRuntime.run_lre()` composes:

1. Native LRE `RouterGate` through `LLMRoutingEngineAdapter`.
2. A registered weak or strong model callable through `CallableModel`.
3. Native LRE `VerifierParams` through the same adapter when the router selects
   the weak tier.
4. Generic `CascadeEngine` for invocation, budgets, trace, escalation and
   termination.

The harness receives the embedding function and the exact artifact directories
from its caller. It does not silently select an embedding model or download
weights.

### Native FrugalGPT alternative

`HarnessRuntime.run_frugalgpt()` delegates to the already-loaded native
`LLMCascade` adapter. FrugalGPT retains ownership of its model chain, score
gates, and termination. It is a separate execution path: it is never nested
inside `CascadeEngine`.

## Registration and ownership

- Model IDs are stable registry keys.
- Each model binding supplies one generation callable and an optional
  pre-call cost estimate.
- Provider credentials, SDK initialization, retry policy and connection
  lifecycle belong to the caller/provider implementation.
- Adapter manifests retain upstream project, module, commit and capabilities.
- The harness does not train, download datasets, calibrate thresholds, run
  comparisons, or calculate benchmark metrics.

## Minimal assembly

```python
from cascade.contracts import ModelResponse, RunRequest
from harness import HarnessRuntime, LREBindings, ModelBinding

runtime = HarnessRuntime(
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
)
result = runtime.run_lre(RunRequest(
    task="...",
    weak_model_id="weak-model",
    strong_model_id="strong-model",
    max_calls=2,
    max_depth=2,
    max_cost=0.05,
))
```

The provider callables above are supplied by the deployment; they are not
implemented or mocked by the harness.

## Deliberate exclusions in this phase

- No model/scorer training.
- No dataset loading or benchmark execution.
- No automatic tests or quality tuning.
- No provider credential discovery.
- No FrugalGPT/LRE controller stacking.
- No claim of production readiness.

The harness phase is complete when the runtime composition and ownership
boundaries are present. Training is a separate next phase.
