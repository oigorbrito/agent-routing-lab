# RouterBench Phase 2 deployment bootstrap

[English](PHASE2-DEPLOYMENT.md) | [Português (Brasil)](PHASE2-DEPLOYMENT.pt-BR.md)

This guide turns the validated Phase 2 package into local runtime inputs. It does
not retrain, recalibrate, benchmark, access held-out/test data, or call paid model
providers.

## 1. Obtain the trained package on the deployment machine

The original training package is attached to run `47152552477`. The
required PR verification workflow also mirrors that immutable ZIP into a new artifact
named `routerbench-phase2-trained-artifacts-preserved` with 90-day retention,
so the deployment copy does not depend on the original short-lived artifact.
Find the latest smoke run and download its preserved package directly with
GitHub CLI:

```bash
gh run list --workflow verify.yml \
  --repo oigorbrito/agent-routing-lab --limit 5
gh run download <SMOKE_RUN_ID> \
  --repo oigorbrito/agent-routing-lab \
  --name routerbench-phase2-trained-artifacts-preserved \
  --dir artifacts/phase2-archive
```

The downloaded file is the original immutable ZIP. Extract it into
`artifacts/phase2` before running the validation and provisioning commands
below. The required verification workflow uploads this retained copy after retrieving the
training artifact and before running either native smoke.

Validate before loading any weights:

```bash
PYTHONPATH=. python scripts/validate_phase2_artifacts.py --artifacts-dir artifacts/phase2
```

The validator checks provenance and every package SHA-256. Stop on any failure.

## 2. Provision the native FrugalGPT runtime

Install the same Transformers compatibility profile used by the successful
training run:

```bash
python -m pip install "numpy>=1.26,<3" "transformers==4.45.2" \
  torch accelerate evaluate datasets scikit-learn scipy pandas smart-open \
  huggingface_hub safetensors
```

Convert the two trained scorer directories into the exact leaf-directory
layout expected by the pinned native `LLMCascade.load()`. The conversion
preserves the calibrated model order, budget, thresholds and quantiles. It
also fetches the tokenizer at an immutable Hugging Face revision and records
SHA-256 hashes for the provisioned runtime:

```bash
PYTHONPATH=. python scripts/provision_phase2_frugalgpt.py \
  --package-dir artifacts/phase2 \
  --output-dir artifacts/phase2-frugalgpt \
  --download-tokenizer
```

The resulting layout is:

- `native-cascade/cascade_strategy.json`
- `native-cascade/<weak-service-id>/config.json` and scorer weights
- `native-cascade/<strong-service-id>/config.json` and scorer weights
- `tokenizer/` — pinned DistilBERT tokenizer, outside the cascade tree so
  FrugalGPT does not mistake it for a scorer
- `runtime-manifest.json` — model IDs, calibration values, tokenizer revision,
  and per-file SHA-256 hashes

## 3. Exercise the actual trained scorers without provider credentials

The native smoke script loads the pinned upstream FrugalGPT implementation,
loads both trained classifier heads, and executes the original
`LLMCascade.get_completion()` decision loop. Its provider fixture is synthetic;
there are no external LLM calls and its costs are not billing measurements.

Create a fixture from the generated manifest:

```bash
python - <<'PY'
import json
from pathlib import Path
root = Path("artifacts/phase2-frugalgpt")
manifest = json.loads((root / "runtime-manifest.json").read_text())
fixture = {
    model_id: {
        "answer": "Offline integration smoke response.",
        "cost": 0.001 * (index + 1),
    }
    for index, model_id in enumerate(manifest["model_ids"])
}
(root / "providers.fixture.json").write_text(json.dumps(fixture, indent=2))
(root / "budget.txt").write_text(str(manifest["budget"]))
PY
```

Check out the exact upstream commit and run the smoke:

```bash
mkdir -p upstream
git clone https://github.com/stanford-futuredata/FrugalGPT.git upstream/FrugalGPT
git -C upstream/FrugalGPT checkout 2b23e6acbd4b39f71912816640dcc59e45aa4b5e
PYTHONPATH=.:upstream/FrugalGPT/src python scripts/frugalgpt_native_cascade_smoke.py \
  --upstream-src upstream/FrugalGPT/src \
  --artifact-dir artifacts/phase2-frugalgpt/native-cascade \
  --providers-json artifacts/phase2-frugalgpt/providers.fixture.json \
  --budget "$(cat artifacts/phase2-frugalgpt/budget.txt)" \
  --tokenizer-dir artifacts/phase2-frugalgpt/tokenizer \
  --score-max-length 128 \
  --query "Operational smoke test"
```

A passing result proves the trained scorer weights, tokenizer, native strategy,
and upstream cascade can work together with deterministic provider adapters. It
does not prove that a commercial provider account is configured or that
production traffic is ready.

## 4. Provision and execute the native LRE router/verifier

The LRE artifacts require the exact Sentence-Transformers snapshot used during
training. Provision and verify it against the tree hash recorded in the package:

```bash
PYTHONPATH=. python scripts/provision_phase2_embedding.py \
  --package-dir artifacts/phase2 \
  --output-dir artifacts/phase2-lre-embedding
```

Check out the exact upstream implementation and install its CPU runtime:

```bash
git clone https://github.com/mangnit/llm-routing-engine.git upstream/llm-routing-engine
git -C upstream/llm-routing-engine checkout 0e1bf796e1d9599d33776d5ae5d9f91931df5c88
python -m pip install "numpy>=1.26,<2" "pandas>=2.2,<3" \
  "sentence-transformers==3.3.1" "transformers==4.45.2" torch
```

Run the trained native gates end to end with synthetic text. The smoke script
validates the package and embedding tree hash, loads the real router and
verifier weights through `RouterGate.load()` and `VerifierParams.load()`,
encodes inputs with the pinned local embedding snapshot, and executes both
the route and cascade/verifier paths inside the generic `CascadeEngine` and
through the public `HarnessRuntime.run()` entry point. Its model responses and
costs are deterministic fixtures; it does not call model providers:

```bash
mkdir -p upstream
git clone https://github.com/mangnit/llm-routing-engine.git upstream/llm-routing-engine
git -C upstream/llm-routing-engine checkout 0e1bf796e1d9599d33776d5ae5d9f91931df5c88
export PHASE2_PACKAGE="$PWD/artifacts/phase2"
export RUNNER_TEMP="$(mktemp -d)"
PYTHONPATH=.:upstream/llm-routing-engine python scripts/lre_native_gates_smoke.py
```

The script provisions the pinned embedding snapshot into `$RUNNER_TEMP` and
writes `lre-smoke-result.json` there. It requires the validated package
directory in `PHASE2_PACKAGE` and the pinned upstream checkout at the exact
relative path shown above.

The adapter accepts caller-supplied normalized query/answer embeddings. In a
serving integration, use this exact pinned encoder for both query and answer
vectors, then pass the validated `lre-router` and `lre-verifier` directories
through `router_artifact_dir` and `verifier_artifact_dir`. The calibrated
`alpha_cascade_default` and `tau_default` are loaded from the trained
verifier configuration unless an explicit override is supplied.

A passing smoke proves that the trained LRE decision gates and pinned embedding
model execute through the harness with deterministic model fixtures. It does
not prove live provider connectivity, configured credentials, hosted serving,
or production traffic readiness.

## 5. Connect real model providers

Provider calls remain intentionally injected rather than inferred from model
names. For FrugalGPT, provide one callable per exact service ID; each callable
must return `(generated_text, actual_cost_in_the_same_currency_as_the_policy)`.
For LRE, each `ModelBinding.generate` must return a `ModelResponse` with
provider-reported cost and usage. Load API credentials from the deployment
secret manager or environment, never from source control or a committed
configuration file.

The repository ships an operational LRE factory (`deployment.operational_factory:build_run`, described in section 5a). A custom factory follows the same contract, and the operator may write one for another composition,
as an importable function in the deployment's own package, that returns
`(HarnessRuntime, RunRequest)`. The shape below uses the guarded HTTP binding;
it is not shipped here and must be completed by the operator:

```python
# operator-owned module, for example mydeploy/build.py (not in this repository)
from cascade.contracts import RunRequest
from deployment.provider_config import load_provider_config
from deployment.provider_factory import build_guarded_http_model_binding

def build_run():
    config = load_provider_config()          # live mode is off unless explicitly enabled
    if not config.enabled:
        raise SystemExit("live provider mode is disabled")
    weak, _ = build_guarded_http_model_binding(
        config, model_id="...", endpoint_url="https://...",
        input_price_per_million=..., output_price_per_million=...)  # operator-supplied rates
    strong, _ = build_guarded_http_model_binding(...)  # same pattern for the strong tier
    # ... assemble HarnessRuntime with the LRE or FrugalGPT bindings and the models ...
    request = RunRequest(task="...", weak_model_id="...", strong_model_id="...")
    return runtime, request
```

No rates are shipped with this repository. Run the operator's factory with:

```bash
PYTHONPATH=.:mydeploy python scripts/run_harness.py --factory mydeploy.build:build_run
```

The CLI prints one normalized JSON response and closes adapter-owned resources.

### 5a. Operational LRE factory with external, secret-free configuration

`deployment.operational_factory:build_run` assembles the guarded LRE runtime and a single run request. Its inputs are:

1. **External JSON file** named by `ARL_OPERATIONAL_CONFIG`, stored outside the repository. Start from `deployment/operational_config.example.json`. It declares the validated Phase 2 package directory, the provisioned embedding snapshot and its manifest, the single task text, and for each tier the frozen model ID, the HTTPS endpoint, and the rate card. Unknown keys are rejected, so credentials cannot be placed in this file. The model pair is frozen to `mistralai/mistral-7b-chat` and `gpt-4-1106-preview`.
2. **Environment** read by `deployment.provider_config`: `ROUTING_LIVE_ENABLED=true`, `ROUTING_PROVIDER=openai-compatible-chat-completions`, `ROUTING_API_KEY_ENV=<NAME>`, where `<NAME>` is set in the environment or secret manager, plus `ROUTING_MAX_COST_USD`, `ROUTING_MAX_CALLS`, `ROUTING_REQUEST_TIMEOUT_SECONDS`, and the required aggregate limits `ROUTING_TOTAL_MAX_COST_USD` and `ROUTING_TOTAL_MAX_CALLS`.

`engine_max_calls` (default 2) caps the engine's model calls for the run. A model different from the frozen Phase 2 pair is accepted only with a complete `substitution` block (`reason`, `approved_by`, `authorization_reference`, and `scope: operational-smoke-only`). Placeholder values such as `REQUIRED_...` are refused. Substitution is recorded in the request metadata.

Before any HTTP binding is created, the factory checks the live opt-in, validates the package with `validate_phase2_artifacts`, checks the package provenance (`held_out_test_access=false`) and the LRE artifact embedding identity, and verifies the embedding snapshot against its manifest by file hash. It loads the pinned embedding with `local_files_only=True`. Building the factory makes no provider call.

```bash
PYTHONPATH=.:upstream/llm-routing-engine ARL_OPERATIONAL_CONFIG=/secure/path/run.json \
  python scripts/run_harness.py --factory deployment.operational_factory:build_run
```

Budget: `ROUTING_TOTAL_MAX_COST_USD` and `ROUTING_TOTAL_MAX_CALLS` are **required** when live mode is enabled and form one aggregate ceiling shared by every model binding of the run. `ROUTING_MAX_COST_USD` and `ROUTING_MAX_CALLS` remain per-model caps. The effective ceiling is the smaller of the two. Rate-card costs are estimates, not invoices. The run may be started only after an explicit authorization. See `docs/LIVE-PROVIDER-TEST-PLAN.md`.

## Operational boundary

- FrugalGPT native scorer/strategy/tokenizer bootstrap is provided here.
- LRE embedding snapshot provisioning and hash verification are provided here.
- The repository does not ship API keys, provider SDK clients, a hosted API
  service, authentication, rate limiting, retries, or deployment secrets.
  Those are environment-specific and must be supplied by the operator.
- The smoke workflow uses synthetic provider responses and costs only. No
  provider billing or user-facing quality claim can be inferred from it.
- Phase 3 and all held-out/test evaluation remain separately gated.
