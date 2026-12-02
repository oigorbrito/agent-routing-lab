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

## Dependency and verification boundary

The base test suite does not install FrugalGPT or its heavyweight ML stack. It uses a controlled test double to verify argument validation and result mapping. A separate GitHub Actions job checks out the exact upstream commit and installs only the dependencies needed by the policy path (`numpy`, `scipy`, and `smart-open`). It then runs a deterministic fixture through the real `LLMChain.predict` implementation, without provider credentials or model API calls.

The live smoke test verifies the adapter against the upstream policy code path. It does not validate cascade training, scorer training, provider integrations, or end-to-end `LLMCascade.get_completion`.
