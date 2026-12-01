# Agent Routing Lab

A language-agnostic experiment harness for testing modules from independent projects through small adapters. Upstream projects remain separate; this repository does not vendor or fork their runtimes.

## What exists

- A stable Python adapter contract: manifest, declared capabilities, evaluate, close.
- A JSON-over-stdio process bridge that runs each evaluation in a fresh process, without a shell.
- Reusable adapter conformance checks.
- Tests for round-trip execution, protocol validation, and manifest validation.
- A scoped FrugalGPT adapter for the native `LLMChain.predict` policy over precomputed responses; see [the adapter evidence and limitations](docs/FRUGALGpt-LLMCHAIN-ADAPTER.md).
- A scoped LLM Routing Engine adapter for its native MF router and cascade-verifier decision gates over precomputed embeddings; see [the adapter evidence and limitations](docs/LLM-ROUTING-ENGINE-ADAPTER.md).

## Verification

```bash
python scripts/harness.py
python -m unittest discover -s tests -v
```

## Comparative evaluation status

A direct FrugalGPT vs LLM Routing Engine quality/cost ranking is currently blocked on non-equivalent decision inputs and missing FrugalGPT scorer training in the adapter. See [the comparative evaluation gate](docs/COMPARATIVE-EVALUATION.md) for the no-leakage protocol and exact evidence required to reopen it.

## Adapter contract

See [docs/ADAPTER-CONTRACT.md](docs/ADAPTER-CONTRACT.md).

## Adding an upstream module

Implement `adapter_lab.contract.Adapter` or wrap a command with `JsonProcessAdapter`. Pin the upstream revision, declare only tested capabilities, and add a dedicated conformance test. Keep each upstream integration independent so it can be tested, replaced, or removed without changing other adapters.

## Current integration status

The common contract and process bridge are implemented. FrugalGPT's native `LLMChain.predict` is exercised against pinned upstream source in CI. LLM Routing Engine's native `RouterGate.decide` and `VerifierParams.score` are exercised against its pinned source and committed artifacts in a separate CI job. Both adapters accept precomputed inputs and do not call model providers. Neither integration claims to wrap the upstream's full gateway/runtime.
