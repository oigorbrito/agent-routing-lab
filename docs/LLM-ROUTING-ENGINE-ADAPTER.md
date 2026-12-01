# LLM Routing Engine adapter

## Verified upstream boundary

- Repository: [mangnit/llm-routing-engine](https://github.com/mangnit/llm-routing-engine)
- Pinned commit: `0e1bf796e1d9599d33776d5ae5d9f91931df5c88`
- Native router operation: `gateway.router.RouterGate.decide(v_q)`
- Native verifier operation: `routing.verifier.VerifierParams.score(v_q, v_a)`

The adapter uses the upstream's committed router and verifier artifacts. It accepts precomputed query/answer embeddings, so CI can execute the real decision modules and weights without downloading an embedding model or contacting an LLM provider. In cascade mode it preserves the upstream gateway's threshold precedence: an explicit request alpha wins; otherwise the verifier artifact's `alpha_cascade_default` is used instead of the router-only `alpha_default`.

## Supported operations

- `route`: run the native MF router and return the selected tier/model and (P(\text{strong}\succ\text{weak}\mid q)).
- `cascade`: run the same router; if it selects the weak tier, run the native verifier and apply the upstream threshold rule (g(q,a)\ge\tau). A failed verifier escalates to the strong tier.

Example request shape:

```python
EvaluationRequest(
    input={
        "query_embedding": [...],
        "answer_embedding": [...],  # required only when cascade routes weak
    },
    options={
        "operation": "cascade",
        "router_artifact_dir": "upstream/llm-routing-engine/artifacts/router",
        "verifier_artifact_dir": "upstream/llm-routing-engine/artifacts/verifier",
    },
)
```

## Explicit exclusions

This is a decision-gate adapter, not an adapter for the full gateway. It does not run text embeddings, model generation, provider SDKs, FastAPI, Redis/FAISS semantic cache, telemetry, training, or RouterBench evaluation. Embeddings and artifact paths are supplied by the caller. The adapter's cascade branch composes the two native gates but does not execute either model call.

## Evidence

The dedicated CI job checks out the exact upstream commit and executes both native modules with the upstream's committed model weights. The route test constructs normalized vectors in the positive and negative direction of the committed MF weight vector to cross the real routing boundary. The cascade test executes the committed verifier weights and tests acceptance at its observed score and rejection just above it. It also checks the joint-alpha default against the verifier artifact configuration. No mocks are used in this live integration test.

The upstream README reports test-set AUC values for the router and verifier; those are upstream-reported benchmark metrics, not results independently reproduced by this adapter test.
