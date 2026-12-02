# Adapter Foundation Decision

## Decision

Use the **Haystack Component contract and integration packaging conventions** as the adapter foundation. Do not adopt Haystack as the cascade runtime, and do not create a competing adapter framework.

- Core contract: a component declares typed inputs and outputs and exposes `run(...)` returning a named output mapping.
- Packaging convention: each upstream integration is isolated, installable, versioned, and documents dependencies and source/license provenance.
- Composition: the existing minimal cascade engine remains the orchestrator. It invokes components through role-specific ports; Haystack's full Pipeline scheduler is not required.

References:
- Haystack custom component contract: https://docs.haystack.deepset.ai/docs/custom-components
- Component API and sockets: https://github.com/deepset-ai/haystack/tree/main/haystack/core/component
- Integration ecosystem and packaging conventions: https://github.com/deepset-ai/haystack-integrations
- Haystack license: Apache-2.0.

## Why this foundation

Haystack already solves the generic adapter problem we need: components have explicit typed input/output sockets, a common execution method, validation, and a mature integration ecosystem. This fits wrappers around heterogeneous routers, agents, verifiers, cascade policies, and caches better than a provider-only adapter layer.

LiteLLM is useful for normalizing **model-provider calls**, but its provider adapter contract is too narrow to be the universal contract for router/agent/verifier/cascade modules. LangChain Runnable is a viable generic invocation abstraction, but its simple input-to-output Runnable contract is less expressive for components with multiple named inputs/outputs and role-specific ports.

## Boundary: adapter vs runtime

- Adapter: translates the generic component input into the upstream module's native API, calls the original implementation, and maps its native result back to named outputs.
- Adapter MUST NOT reimplement, tune, score, benchmark, or replace the upstream algorithm.
- Adapter MUST NOT own retries, escalation, budgets, or cascade control flow.
- Runtime: connects adapters and owns execution order, retries, budgets, tracing, and terminal state.
- Preserve upstream code, weights, thresholds, model artifacts, dependency versions, license, commit SHA, and benchmark provenance.

## Initial role ports

| Port | Input | Output |
|---|---|---|
| Router | task + model catalog + context | selected model/tier + reason |
| Agent/model | messages/task + model config | candidate answer + usage |
| Verifier | candidate + task/context | score/verdict + explanation |
| Cascade policy | current state + available candidates + budgets | accept/escalate/retry/abort |
| Cache (optional) | normalized request + cache policy | hit/miss + cached result |

The role ports are a thin harness-facing envelope. They must not alter the upstream algorithm's semantics. If an upstream module combines multiple roles (for example, router and verifier), expose its original combined behavior as one composite component rather than splitting it and inventing internal interfaces.

## Implementation rule

Start from the Haystack component shape and package layout, but keep the adapter layer small. Do not import the whole Haystack pipeline engine unless a concrete upstream module requires it. Do not benchmark adapters; compatibility checks only verify that inputs/outputs and lifecycle mapping work. The only performance benchmark is the later end-to-end comparison of the assembled cascade, after integration is complete and explicitly approved.
