# FrugalGPT: LLMChain policy adapter

**Status: native policy adapter and native cascade execution wrapper implemented; full upstream bootstrap remains an explicit integration prerequisite.**

## Upstream evidence

The adapter targets Stanford FutureData's `src/FrugalGPT/llmchain.py`, class `LLMChain`, method `predict(responses, scores)`, at upstream commit `2b23e6acbd4b39f71912816640dcc59e45aa4b5e`.

The inspected upstream implementation:
- reads the selected chain from `self.model_ids` and thresholds from `self.thres`;
- expects cached responses keyed by model ID, with `answer` and `cost` dictionaries keyed by query ID;
- expects scores keyed by model ID and query ID;
- returns the response structure augmented with `query_apis`.

This adapter calls that native `predict` method. It does not reproduce the routing algorithm.

## Deliberate scope

This is the inference/policy boundary over precomputed model outputs. It does **not**:
- call model-provider APIs;
- initialize FrugalGPT's `LLMVanilla` engine or SQLite caches;
- train the DistilBERT scorer;
- train the cascade optimizer or select a strategy;
- claim to expose FrugalGPT's complete `LLMCascade`.

The caller supplies an already-selected chain and thresholds. This keeps API cost, scorer training, and strategy training outside this adapter's measured execution.

## Input contract

`EvaluationRequest.input`:

```json
{
  "responses": {
    "cheap-model": {
      "answer": {"q1": "cached response"},
      "cost": {"q1": 0.001}
    },
    "strong-model": {
      "answer": {"q1": "cached stronger response"},
      "cost": {"q1": 0.02}
    }
  },
  "scores": {
    "cheap-model": {"q1": 0.91},
    "strong-model": {"q1": 0.99}
  }
}
```

`EvaluationRequest.options`:

```json
{
  "model_ids": ["cheap-model", "strong-model"],
  "thresholds": [0.2, 1.0],
  "metric": "em"
}
```

The response is FrugalGPT's native `LLMChain.predict` result. Metadata records the exact upstream commit and the intentionally limited semantic scope.

## Full native cascade execution

A second adapter, `adapters/frugalgpt/llmcascade.py`, wraps the pinned
`LLMCascade.get_completion(query, genparams)` method. Unlike the cached
`LLMChain.predict` adapter above, this path invokes the upstream sequential
generation loop: it advances the native chain, calls the native scorer for each
candidate response, and stops according to FrugalGPT's trained thresholds.

The wrapper accepts an upstream `LLMCascade` instance after its genuine
strategy and trained scorer artifacts have been loaded. Its `LLMChain` and
`MyScores` must come from those native artifacts. The upstream `load()` method
does not initialize `prefix` (it is normally assigned by `train()`, whose
default is the empty string); the adapter supplies that exact empty default
when absent so artifact-loaded inference does not require rerunning training. It replaces only `MyLLMEngine` with a narrow provider bridge.
Each provider is keyed by the exact service name in the native strategy and
must return `(generated_text, actual_cost)`. Missing or invalid costs are
rejected rather than silently reported as zero.

This is deliberately not a replacement implementation of FrugalGPT. The
upstream initialization path imports legacy provider, tokenizer, database,
and ML dependencies; those are not imported by the base harness. The remaining
deployment work is to provision the pinned upstream runtime and its trained
strategy/scorer artifacts, construct the native cascade, then inject providers
through this wrapper. The wrapper's unit tests use a controlled native-shaped
test double and prove delegation/normalization only; they are not an upstream
live integration test or a quality benchmark.

### Artifact layout preflight

Before importing the heavyweight ML stack, the opt-in smoke script now checks
the artifact tree against the exact behavior of the pinned upstream
`LLMCascade.loadmodelnames()`: every leaf directory must map one-to-one to a
service ID in the selected strategy, with no missing or unexpected scorer
directories. Each scorer directory must contain a Transformers
`config.json` and either `model.safetensors` or `pytorch_model.bin`.
The selected strategy must also provide one threshold per model in its chain.
The preflight also enforces the exact scorer assumptions in this pinned
upstream implementation: `LLMCascade.load()` constructs `Score()` without a
score-type argument, so the default DistilBERT tokenizer is used, and
`Score.get_score()` reads probability index 1. Therefore the bundle must expose
a DistilBERT config with exactly two labels. Service IDs are checked for
path traversal, and thresholds must be finite numbers.

These checks prevent an expensive load attempt against a structurally
incompatible or incomplete bundle; they do not establish that weights are
semantically compatible or that inference quality is correct. The upstream
default tokenizer may still need to be downloaded from Hugging Face or already
present in the local cache.

Eight fixture tests cover valid layout, extra scorer directories, missing
weights, threshold/model-chain drift, scorer architecture/label assumptions, path traversal, and non-finite thresholds. They run in routine CI without
downloading model artifacts.

## Dependency and verification boundary

The base test suite does not install FrugalGPT or its heavyweight ML stack. It uses a controlled test double to verify argument validation and result mapping. A separate GitHub Actions job checks out the exact upstream commit and installs only the dependencies needed by the policy path (`numpy`, `scipy`, and `smart-open`). It then runs a deterministic fixture through the real `LLMChain.predict` implementation, without provider credentials or model API calls.

The live smoke test verifies the adapter against the upstream policy code path. It does not validate cascade training, scorer training, provider integrations, or end-to-end `LLMCascade.get_completion`.


## Opt-in native artifact smoke harness

The repository now includes `scripts/frugalgpt_native_cascade_smoke.py`. It
accepts an already provisioned artifact directory and a JSON provider-fixture
map; it does not download the large strategy bundle, train scorers, or call
external model APIs. It imports the pinned upstream source, invokes the native
`LLMCascade.load()`, and then runs the adapter against the native
`LLMCascade.get_completion()` loop with the actual loaded `LLMChain` and
`Score` objects.

Before importing upstream code, the script verifies the checkout's Git HEAD against the pinned FrugalGPT commit and checks that the requested budget exists in the artifact strategy. It bypasses `LLMCascade.__init__` because that constructor eagerly initializes
FrugalGPT's legacy `LLMVanilla` provider and SQLite stack. It also supplies an
inert `GenerationParameter` data carrier before importing `llmcascade.py`,
avoiding `service.modelservice` module-level provider SDK/API-key setup and its
unrelated GPT-2 tokenizer download. The injected provider bridge does not
consume that carrier. The upstream `load()` method, `Score` implementation,
`LLMChain`, and `get_completion()` remain unmodified; the fixture bridge is
injected through the adapter. Thus it exercises native
strategy/scorer artifact loading and native inference, but not the legacy
provider stack or API billing. Fixture costs are synthetic and must never be
reported as real spend or benchmark metrics.

Example (after provisioning the pinned upstream checkout, model/tokenizer
runtime dependencies, and a compatible trained strategy/scorer directory):

```bash
python scripts/frugalgpt_native_cascade_smoke.py \
  --upstream-src upstream/FrugalGPT/src \
  --artifact-dir /data/frugalgpt/HEADLINES \
  --providers-json /data/frugalgpt/providers.fixture.json \
  --budget 0.01 \
  --query "A question from the artifact's task"
```

The fixture JSON must contain every service ID in the selected native strategy:

```json
{
  "provider/model-cheap": {"answer": "deterministic fixture answer", "cost": 0.001},
  "provider/model-strong": {"answer": "deterministic fallback answer", "cost": 0.02}
}
```

This is an executable opt-in gate, not yet a passing integration result: the
large trained artifact bundle and its compatible model/tokenizer runtime have
not been provisioned in CI. The normal workflow therefore continues to avoid
downloading or fabricating those artifacts.


### Reproducible artifact provisioning

The pinned upstream README explicitly instructs users to download `HEADLINES.zip` from the official `lchen001/DataHolder` release `v0.0.1` and extract it under `strategy/`. The release metadata identifies the asset as **988,008,509 bytes**: [official release asset](https://github.com/lchen001/DataHolder/releases/download/v0.0.1/HEADLINES.zip).

The repository now provides `scripts/provision_frugalgpt_artifact.py` to perform that exact opt-in provisioning. It checks the published byte size, ZIP CRCs, safe member paths, absence of symlinks, and the presence of exactly one native `cascade_strategy.json`; it refuses to overwrite an existing artifact directory. It does not silently choose the newer 2024 bundles, which are different release artifacts and have not been established as compatible with this pinned source revision.

**Integrity limitation:** GitHub's release metadata publishes no SHA-256 digest for this asset. The provisioner therefore verifies size and ZIP integrity, not cryptographic authenticity. The original bundle is about 942 MiB and is deliberately not downloaded in routine CI.

```bash
python scripts/provision_frugalgpt_artifact.py --output-dir strategy
# Then pass strategy/HEADLINES (or the printed artifact path) to the native smoke script.
```

A fixture test covers safe extraction and overwrite refusal without downloading the upstream bundle. A successful provisioning run is still not the real-scorer gate: that gate requires running the native smoke script with the downloaded artifact and compatible Transformers/PyTorch/tokenizer runtime.


### Manual GitHub Actions gate

The opt-in workflow `.github/workflows/frugalgpt-original-artifact-gate.yml`
runs only through **Actions → FrugalGPT original artifact gate → Run workflow**.
It checks out the pinned upstream source, downloads and validates the official
988 MB HEADLINES archive, installs the CPU PyTorch/Transformers runtime,
discovers a budget and service chain from the original strategy, and invokes
the smoke harness. The harness calls the original `LLMCascade.load()`, loads
the original DistilBERT scorer weights, and executes the original
`LLMCascade.get_completion()` control flow.

Boundary: the scorer weights and tokenizer/model architecture are original;
provider responses and costs are deterministic fixtures, not live model
generation or billing. This gate validates artifact loading and scorer-driven
cascade execution, not answer quality, provider integration, or comparative
performance. It is deliberately manual and is not a benchmark.
