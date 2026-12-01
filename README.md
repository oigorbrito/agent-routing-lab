# Agent Routing Lab

A language-agnostic experiment harness for testing modules from independent projects through small adapters. Upstream projects remain separate; this repository does not vendor or fork their runtimes.

## What exists

- A stable Python adapter contract: manifest, declared capabilities, evaluate, close.
- A JSON-over-stdio process bridge that runs each evaluation in a fresh process, without a shell.
- Reusable adapter conformance checks.
- Tests for round-trip execution, protocol validation, and manifest validation.
- A scoped FrugalGPT adapter for the native `LLMChain.predict` policy over precomputed responses; see [the adapter evidence and limitations](docs/FRUGALGpt-LLMCHAIN-ADAPTER.md).

## Verification

```bash
python scripts/harness.py
python -m unittest discover -s tests -v
```

## Adapter contract

See [docs/ADAPTER-CONTRACT.md](docs/ADAPTER-CONTRACT.md).

## Adding an upstream module

Implement `adapter_lab.contract.Adapter` or wrap a command with `JsonProcessAdapter`. Pin the upstream revision, declare only tested capabilities, and add a dedicated conformance test. Keep each upstream integration independent so it can be tested, replaced, or removed without changing other adapters.

## Current integration status

The contract and process bridge are implemented. A first upstream adapter now targets FrugalGPT `LLMChain.predict` at a pinned commit, with explicit cached-response-only scope. Its base unit tests use a controlled test double, and a separate CI job runs a deterministic fixture against the actual pinned FrugalGPT `LLMChain.predict` implementation. LLM Routing Engine, Pi, Qwen Code, and Aider are not integrated.
