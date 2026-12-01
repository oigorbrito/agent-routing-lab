# Independent Module Adapter Contract v1

## Purpose

Expose one module from an external project for isolated experiments. An adapter is not a fork, a replacement runtime, or an endorsement of the whole upstream project.

## Boundary

Each adapter owns the translation between this contract and exactly one upstream module. The lab owns experiment inputs, execution limits, result collection, and cross-adapter comparison. Upstream code remains independently versioned; adapters must record the upstream project, module, version/commit, and capabilities they actually expose.

## Contract

The Python contract is `adapter_lab.contract.Adapter`:

- `manifest`: stable adapter ID, upstream project, module, version, protocol version, and declared capabilities.
- `evaluate(request)`: one input plus options and request ID; returns structured output, elapsed time, usage, and metadata.
- `close()`: releases adapter-owned resources; safe to call after evaluation.

The process bridge uses one JSON request on stdin and one JSON response on stdout. The child must not write logs to stdout; diagnostics belong on stderr. Commands are argv arrays and run without a shell. Each evaluation is a fresh process, preventing state leakage between test cases.

## Capability honesty

Capabilities are declarations, not inferred features. An adapter must expose only operations it has implemented and tested. Unsupported features must remain absent rather than being simulated. Record upstream version/commit and any semantic loss in adapter metadata.

## Isolation and failure semantics

- A process adapter has a finite timeout and no persistent child process.
- Non-zero exit, invalid JSON, protocol mismatch, malformed output, and timeout are failures; they are never converted into successful empty results.
- The adapter does not silently retry, alter inputs, or normalize away upstream errors.
- Credentials must be supplied explicitly through the caller's environment configuration; never commit secrets or place them in manifests.

## Conformance

Every adapter must pass `adapter_lab.conformance.assert_adapter_conforms` and its own upstream-specific contract tests. Run:

```bash
python -m unittest discover -s tests -v
```

A passing local conformance test proves only the adapter contract exercised by that test. It does not prove upstream quality, semantic equivalence, production readiness, or untested capabilities.

## Adding an adapter

1. Create one adapter directory/module per upstream project and module.
2. Pin the upstream version or commit in its manifest.
3. Declare only verified capabilities.
4. Implement the common `Adapter` contract or use `JsonProcessAdapter` for a JSON-over-stdio shim.
5. Add upstream-specific fixtures and conformance tests.
6. Run each adapter separately, then run the same experiment input across adapters and compare structured results.
7. Do not modify upstream code unless a documented incompatibility makes a minimal patch unavoidable; prefer an external shim.

## Initial scope

This commit establishes the contract, process isolation, and reusable conformance checks. It intentionally does not claim that FrugalGPT, LLM Routing Engine, Pi, Qwen Code, or Aider has been integrated. Each integration is a separate adapter task requiring inspection of the exact upstream module/API and a passing real execution test.
