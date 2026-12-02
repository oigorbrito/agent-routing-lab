# Agent Routing Lab

**Agent Routing Lab is a model-cascade harness.** Its purpose is to execute and evaluate multi-model inference strategies: start with an economical model, inspect the result, and decide whether to accept it, retry, or escalate to a stronger model under explicit quality, cost, latency, and budget constraints.

Adapters are replaceable integration boundaries. They connect model providers and routing strategies to the harness; they are not the product and must not define its architecture.

## Product responsibilities

The harness owns cascade orchestration, model invocation contracts, strategy decisions, execution budgets, retries and stop conditions, complete traces, and end-to-end evaluation.

## Architecture and roadmap

See [the architecture](docs/ARCHITECTURE.md) and [the project roadmap](docs/ROADMAP.md).

## Current implementation status

The repository is an early integration foundation. It has a language-neutral adapter contract, a JSON-over-stdio process bridge, conformance checks, and scoped FrugalGPT and LLM Routing Engine strategy integrations. These integrations operate at specific native decision boundaries using precomputed inputs; they do not constitute a complete cascade runtime.

The first product milestone is a working offline cascade using deterministic fake models and a built-in policy. A provider-neutral model interface, central orchestration loop, budgets, traces, and end-to-end evaluation remain roadmap work.

## Existing adapter foundation

- Common Python adapter contract: manifest, declared capabilities, evaluate, close.
- JSON-over-stdio process bridge with a fresh process per evaluation.
- Reusable adapter conformance checks.
- Scoped FrugalGPT integration around native `LLMChain.predict`; see [adapter evidence and limitations](docs/FRUGALGpt-LLMCHAIN-ADAPTER.md).
- Scoped LLM Routing Engine integration around native router/verifier gates; see [adapter evidence and limitations](docs/LLM-ROUTING-ENGINE-ADAPTER.md).
- Local RouterBench comparison runner at [experiments/routerbench_personal_compare.py](experiments/routerbench_personal_compare.py). It is opt-in and excluded from normal CI; no benchmark result is implied by the runner's existence. See the [comparative evaluation protocol](docs/COMPARATIVE-EVALUATION.md).

## Development

```bash
python scripts/harness.py
python -m unittest discover -s tests -v
```

## Adapter principles

- Model adapters invoke a model and return a normalized result; they do not own cascade control flow.
- Strategy adapters decide or recommend the next action; they do not invoke providers or own the run lifecycle.
- The core engine validates decisions, enforces budgets, records traces, and handles failures.
- Preserve upstream algorithms and native semantics; adapters translate interfaces and manage lifecycle only.
- Keep upstream integrations optional and independently replaceable.
