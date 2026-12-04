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

## Optional live-provider configuration boundary

The repository includes `deployment.provider_config.load_provider_config()`
as a provider-neutral, fail-closed configuration boundary. Live mode is disabled
unless `ROUTING_LIVE_ENABLED=true` (or an equivalent explicit true value) is
set. When enabled, configuration must name `ROUTING_PROVIDER` and
`ROUTING_API_KEY_ENV`; the latter points to an externally injected environment
variable. The module validates `ROUTING_MAX_COST_USD`,
`ROUTING_MAX_CALLS`, and `ROUTING_REQUEST_TIMEOUT_SECONDS` and does not log
or persist credential values.

Example deployment environment (use a secret manager in hosted environments):

```bash
ROUTING_LIVE_ENABLED=false
ROUTING_PROVIDER=
ROUTING_API_KEY_ENV=
ROUTING_MAX_COST_USD=0.01
ROUTING_MAX_CALLS=2
ROUTING_REQUEST_TIMEOUT_SECONDS=30
```

This is configuration validation, **not a complete spend-control guarantee**.
The provider guard validates cumulative calls and returned cost; a concrete
adapter must enforce request-level limits and timeouts at the transport/provider
layer. No live calls are made by the configuration module.

## Provider execution guard

`deployment.provider_guard.GuardedProvider` supplies a provider-neutral
execution boundary. It serializes invocations, reserves each call slot before
invoking the adapter, passes the remaining cumulative USD budget and request
timeout into every call, rejects unknown provider cost, validates reported cost
using decimal-safe cumulative accounting, and refuses further calls after a
limit is reached.

The guard can detect a timeout only after a callback returns; it cannot
forcibly cancel an arbitrary Python call or reverse a charge already incurred.
The live adapter must return a `cascade.ModelResponse` with a known cost and
non-`unknown` cost source. This is post-call validation plus an adapter
contract, not proof of a hard remote-side spend cap.

## OpenAI-compatible Chat Completions HTTP adapter

`deployment.http_chat_adapter.ChatCompletionsHTTPAdapter` implements a small
provider-neutral HTTP transport for endpoints that accept the Chat Completions
request/response shape. It uses only the Python standard library, requires an
explicit endpoint and model, accepts an API key only as an injected constructor
argument, and performs no work at import time. Plain HTTP is accepted only for
loopback test servers; non-local endpoints require HTTPS.

The adapter applies the configured request timeout, caps generated tokens,
requires token usage in the response, and normalizes the completion into
`cascade.ModelResponse`. A caller-supplied per-million-token rate card is used
to estimate cost from returned usage. A character-based input estimate includes
both system and user messages, plus the configured output-token ceiling, for a
preflight budget check; tokenization and provider billing can still differ.
HTTP error bodies are deliberately discarded so an endpoint cannot reflect
prompts or credentials into exception text. **This is an estimate, not an
invoice and not a hard remote spend cap.** The outer `GuardedProvider` still
validates cumulative returned estimates and blocks subsequent calls when its
budget is exhausted.

The adapter tests use only a local loopback fake HTTP server. They cover request
shape, bearer header injection, token/cost normalization, budget preflight,
malformed/missing usage, HTTP errors, HTTPS enforcement, and invalid settings.
No provider SDK, real credential, external endpoint, or paid inference is used.


## Explicit guarded HTTP provider assembly

For the supported Chat Completions-compatible transport, the repository now
provides `deployment.provider_factory.build_guarded_http_model_binding()`.
It accepts a previously loaded `ProviderRuntimeConfig`, refuses disabled mode
and unsupported provider identifiers, and returns both a `ModelBinding` and
its `GuardedProvider` so cumulative usage remains inspectable. It does not
read environment variables itself, select an endpoint, or make a request while
being constructed.

Example (the endpoint and rate card below are operator-supplied; do not copy
placeholder rates into a real deployment):

```python
from deployment.provider_config import load_provider_config
from deployment.provider_factory import build_guarded_http_model_binding

config = load_provider_config()  # ROUTING_LIVE_ENABLED must be explicitly true
model_binding, provider_guard = build_guarded_http_model_binding(
    config,
    model_id="your-model-id",
    endpoint_url="https://your-provider.example/v1/chat/completions",
    input_price_per_million=YOUR_INPUT_RATE,
    output_price_per_million=YOUR_OUTPUT_RATE,
    max_output_tokens=256,
)
# Inject model_binding into HarnessRuntime.models.
# Inspect provider_guard.usage for cumulative calls and estimated spend.
```

The factory is assembly glue, not a hosted serving service. Its HTTP adapter
uses a configured rate-card estimate, not invoice data; the deployment operator
must verify the provider's actual pricing and limits before enabling live mode.
Factory tests replace the HTTP transport with an in-memory fake, while the
adapter/guard integration tests use loopback only. No external provider is
called by CI.

## Deployment entry point

Create an importable Python factory that constructs the runtime with explicit
provider clients, embeddings, artifacts, and `execution_path`, then returns
`(runtime, request)`. Run it with:

```bash
PYTHONPATH=.:mydeploy python scripts/run_harness.py --factory mydeploy.build:build_run
```

The CLI emits one JSON `HarnessResponse` and closes adapter-owned resources.
The factory owns provider initialization and secrets. The CLI performs no
credential discovery, training, artifact download, or benchmark execution.


## Premise verification and change-scope gate

Before a repository-changing action, identify factual premises that materially justify it and cite inspectable primary evidence (repository files, test output, command output, or authoritative platform responses). A user assertion or agent-generated summary is not proof of a repository fact. If evidence refutes a premise, conflicts, or is insufficient, stop the dependent write and report the contradiction or evidence gap. Never modify unrelated files merely to make an incorrect premise become true.

`harness.evidence_gate` provides a deterministic, fail-closed record of this review. Each material premise must have uniquely identified evidence with a source, excerpt, and relation (`supports`, `refutes`, or `insufficient`). Any refuting or insufficient item blocks authorization; conflicting evidence is not averaged away. This is a contract validator, not a semantic fact checker: the reviewer remains responsible for accurately classifying and preserving the cited evidence.

Before finalizing a change, compare actual changed paths with explicitly authorized paths. Directory allowances end in `/`; otherwise an allowance is for one exact file. Report out-of-scope changes (including configuration changes such as `pyproject.toml`) and do not silently retain them. Both premise verification and scope checks must pass before the dependent repository write is authorized. Tests use synthetic evidence and do not access held-out data or external providers.
