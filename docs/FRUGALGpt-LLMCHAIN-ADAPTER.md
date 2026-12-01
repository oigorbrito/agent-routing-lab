# FrugalGPT: LLMChain policy adapter

**Status: adapter implementation added; upstream runtime execution still requires a pinned FrugalGPT installation.**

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

## Dependency and verification boundary

Install FrugalGPT from the pinned upstream commit in an isolated adapter environment, including its own dependencies. The lab's base test suite does not install FrugalGPT or its heavyweight ML stack. The adapter tests currently verify argument validation, invocation of the native method boundary, and result mapping with a controlled test double; they are not evidence of a live upstream runtime execution.

A live integration gate remains: run this adapter against the pinned upstream package with a deterministic cached-response fixture and record the environment and result before treating FrugalGPT as runtime-verified.
