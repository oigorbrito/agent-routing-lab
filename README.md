# Agent Routing Lab

[English](README.md) | [Português (Brasil)](README.pt-BR.md)

Agent Routing Lab is a **model-cascade harness**. It runs a request through several models in order: a cheap model first, then a decision (accept, retry or escalate) under explicit budget, call and time limits. Every decision and model call is recorded in an ordered trace.

The project provides the harness, a provider-neutral HTTP boundary with budget guards, and two adapters for existing routing projects: the native **LLM Routing Engine** path and the native **FrugalGPT** path. Provider accounts, credentials and trained artifacts are not included.

**Version 0.0.1. Read the [limitations](#known-limitations) before using the results.**

## Requirements

- Python 3.11 or newer.
- Git, if you run from a source checkout.
- No third-party packages for the core harness and the offline example.
- Optional extras, only for the native paths and the offline benchmark utilities (see [Optional extras](#optional-extras)).

## Install

From the release wheel:

```bash
python -m pip install agent_routing_lab-0.0.1-py3-none-any.whl
```

From a source checkout (editable install, recommended for running the scripts):

```bash
git clone https://github.com/oigorbrito/agent-routing-lab.git
cd agent-routing-lab
git checkout v0.0.1
python -m pip install -e .
```

Check the installation:

```bash
python -c "import harness, cascade, deployment, adapters; print('ok')"
```

The command-line entry point `scripts/run_harness.py` and the test runner live in the source checkout, not in the wheel. Run them from the repository root.

## Quick start (offline, no account, no cost)

From the repository root:

```bash
python examples/end_to_end/run_example.py --workdir runs/e2e
```

This runs two sessions with local simulated models on 127.0.0.1. It writes memory, traces and metrics under `runs/e2e`. It exits with code 0 only if every check prints `[PASS]`. No provider, credential or cost is involved.

Verify the whole project on your machine:

```bash
python scripts/harness.py
python -m unittest discover -s tests -v
```

## Running with a local model (Ollama, no account, no cost)

A real model on your own machine, through the same guarded HTTP path as a paid provider. See [docs/LOCAL-MODELS.md](docs/LOCAL-MODELS.md) for the commands, the `ROUTING_KEYLESS_LOOPBACK` opt-in, the zero rate card rule and WSL2 networking.

## Running with a real provider (optional, paid)

Live calls are **disabled by default**. They need explicit configuration and a credential that you provide. The harness never reads credentials from files or discovers them.

### 1. Write the external configuration

Create a JSON file **outside the repository** (for example `D:\run\config.json`). It must not contain credentials. Unknown keys are refused.

```json
{
  "schema": "arl-operational-config-v1",
  "phase2_package_dir": "PATH/TO/validated/phase2-package",
  "embedding_dir": "PATH/TO/provisioned/embedding-snapshot",
  "embedding_manifest": "PATH/TO/routerbench-embedding-manifest.json",
  "task": "The single task text for this run",
  "request_id": "run-0001",
  "engine_max_calls": 1,
  "substitution": {
    "reason": "why a model other than the frozen pair is used",
    "approved_by": "the person who approves the run",
    "authorization_reference": "your authorization reference",
    "scope": "operational-smoke-only"
  },
  "weak":   {"model_id": "MODEL-ID", "endpoint_url": "https://PROVIDER/v1/chat/completions", "input_price_per_million": 0.0, "output_price_per_million": 0.0, "max_output_tokens": 256},
  "strong": {"model_id": "MODEL-ID", "endpoint_url": "https://PROVIDER/v1/chat/completions", "input_price_per_million": 0.0, "output_price_per_million": 0.0, "max_output_tokens": 256}
}
```

Rules enforced by the code:

- The `substitution` block is **required** when a model differs from the frozen Phase 2 pair (`mistralai/mistral-7b-chat` and `gpt-4-1106-preview`). Its `scope` must be `operational-smoke-only`. Placeholder values (`REQUIRED…`, `PENDING…`, `TODO…`) are refused.
- `endpoint_url` must use HTTPS, except for loopback addresses.
- `engine_max_calls` defaults to 2.

### 2. Set the environment

| Variable | Meaning | Required |
|---|---|---|
| `ARL_OPERATIONAL_CONFIG` | Path to the external configuration file | yes |
| `ROUTING_LIVE_ENABLED` | Must be `true` to enable live calls | yes |
| `ROUTING_PROVIDER` | `openai-compatible-chat-completions` (the only supported protocol) | yes |
| `ROUTING_API_KEY_ENV` | **Name** of the variable that holds the key, for example `ARL_PROVIDER_API_KEY` | yes |
| `ROUTING_TOTAL_MAX_COST_USD` | Aggregate cost ceiling across all models of the run | yes |
| `ROUTING_TOTAL_MAX_CALLS` | Aggregate call ceiling across all models of the run | yes |
| `ROUTING_MAX_COST_USD` | Per-model cost ceiling (default 0.01) | no |
| `ROUTING_MAX_CALLS` | Per-model call ceiling (default 2) | no |
| `ROUTING_REQUEST_TIMEOUT_SECONDS` | Per-request timeout (default 30) | no |

The effective ceiling is the smaller of the aggregate and the per-model values. Set the key only in the session that runs the command. Do not write it to a file or commit it. Remove it afterwards.

### 3. Run once

```bash
export ARL_OPERATIONAL_CONFIG=/secure/path/config.json
export ROUTING_LIVE_ENABLED=true
export ROUTING_PROVIDER=openai-compatible-chat-completions
export ROUTING_API_KEY_ENV=ARL_PROVIDER_API_KEY
export ROUTING_TOTAL_MAX_COST_USD=0.01
export ROUTING_TOTAL_MAX_CALLS=1
read -rs ARL_PROVIDER_API_KEY && export ARL_PROVIDER_API_KEY
PYTHONPATH=.:upstream/llm-routing-engine python scripts/run_harness.py \
  --factory deployment.operational_factory:build_run
unset ARL_PROVIDER_API_KEY
```

The native LRE path needs the pinned upstream checkout at `upstream/llm-routing-engine` (commit `0e1bf796e1d9599d33776d5ae5d9f91931df5c88`), the trained artifacts and the pinned embedding snapshot. See [Phase 2 deployment guide](docs/PHASE2-DEPLOYMENT.md). These are **not** in the package. Their recovery is described in [RELEASE-ARTIFACTS](docs/RELEASE-ARTIFACTS.md).

The factory validates the configuration, the artifact hashes and the embedding snapshot before it builds any provider binding. Construction makes no provider call.

## Reading the result

`scripts/run_harness.py` prints one JSON object. Its fields:

| Field | Meaning |
|---|---|
| `status` | Terminal status. The vocabulary is closed: `success`, `failed`, `aborted`, `timeout`, `inconclusive`. The CLI exits with 0 only for `success`. |
| `final_answer` | The answer that was accepted, or `null` |
| `total_cost` | Sum of the per-call costs. See `cost_source` below |
| `elapsed_ms` | Engine time for the run |
| `reason` | Why the run reached its terminal status |
| `model_calls[].model_id` | The model actually called. Each call is listed once |
| `model_calls[].input_tokens`, `output_tokens` | Token counts reported or estimated for that call |
| `model_calls[].cost` and `cost_source` | Cost of the call and its origin |
| `model_calls[].duration_ms` | Latency of the provider call |
| `trace` | Ordered events: `decision`, `model_call`, `terminal`. No credentials |
| `trace_scope` | What the trace covers. For the LRE path: `engine_decisions_and_model_calls` |

**Cost is an estimate unless the source says otherwise.** `cost_source: configured_rate_card_estimate` means the cost was computed from the tariff you configured, multiplied by the tokens. It is not a provider invoice. Reconcile against the provider's billing for the actual charge.

For a substitution run, the request metadata records `model_pair_frozen=false` and the substitution scope. Treat such a run as an operational smoke test (see limitations).

## Known limitations

**Scientific.** This release makes no claim of scientific validity.

- The trained artifacts (LRE router and verifier, FrugalGPT scorers and policy) were calibrated on the original models `mistralai/mistral-7b-chat` and `gpt-4-1106-preview`. Both are unavailable from their providers, as checked on 2026-12-04. Their calibration does not transfer to other models. Any run with another model is an operational smoke test.
- The harness does not evaluate answer correctness. A verifier decision is a calibrated signal, not a quality measurement.
- No comparative benchmark result exists. The held-out benchmark was not run.
- Two audit items for the Phase 2 training (`calibration.validation_only`, `training.train_only`) remain `NOT_VERIFIABLE`, because no retained record identifies the rows read at runtime. They are not promoted.
- The memory prototype (`memory/`) is opt-in. Its fixture results describe the fixtures only.

**Operational.**

- Synchronous provider calls cannot be interrupted in flight. The guard enforces timeouts and budgets after and before calls, and the adapter enforces the timeout at the request layer.
- Budget checks use the configured rate card before the call. A provider may bill differently. Verify with its invoice.
- A refused request still consumes its call slot. Retries are not automatic.
- Hosted serving, authentication, rate limiting, retries, monitoring and SLOs are outside the scope of this release.

## Optional extras

```bash
python -m pip install -e ".[benchmark]"   # numpy, pandas: offline benchmark utilities
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install -e ".[lre]"         # native LRE path: sentence-transformers, transformers
```

The FrugalGPT native path has additional dependencies. See [docs/PHASE2-DEPLOYMENT.md](docs/PHASE2-DEPLOYMENT.md).

## Documentation

- [Architecture](docs/ARCHITECTURE.md) and [harness assembly](docs/HARNESS.md)
- [Cascade engine](docs/CASCADE-ENGINE.md) and [adapter contract](docs/ADAPTER-CONTRACT.md)
- [Phase 2 deployment guide](docs/PHASE2-DEPLOYMENT.md)
- [Runtime configuration](docs/RUNTIME-CONFIGURATION.md), [provider configuration](docs/PROVIDER-CONFIGURATION.md), and [offline smoke troubleshooting](docs/SMOKE-TESTING.md)
- [Operator roadmap](docs/ROADMAP-OPERATOR.md) and [documentation language policy](docs/LOCALIZATION.md)
- [Live-provider run record](docs/BLOCO2-RUN01-RESULT.md)
- [Observability and persistence](docs/OBSERVABILITY.md) and [production readiness checklist](docs/PRODUCTION-CHECKLIST.md)
- [Scientific closure and limitations](docs/BLOCO3-SCIENTIFIC-CLOSURE.md)
- [Release artifacts, recovery and backup](docs/RELEASE-ARTIFACTS.md)
- [Changelog](CHANGELOG.md)
- [Roadmap](docs/ROADMAP.md) and [post-release backlog](docs/BACKLOG-POST-RELEASE.md)

## Development

- Run the tests with `python -m unittest discover -s tests -v`.
- Run the repository harness with `python scripts/harness.py`.
- Contributions are welcome through pull requests with passing CI. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Apache License 2.0. See [LICENSE](LICENSE), [NOTICE](NOTICE) and [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

## Security

To report a vulnerability, see [SECURITY.md](SECURITY.md).
