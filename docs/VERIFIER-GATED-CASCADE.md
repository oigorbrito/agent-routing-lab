# Verifier-gated specialist-first cascade

## Policy

`cascade.VerifierGatedSpecialistStrategy` introduces explicit independent verifier outcomes:

- `accept`: return the specialist candidate with its verifier decision.
- `reject`: escalate to the full harness tier.
- `inconclusive`: escalate to the full harness tier.
- Invalid verifier output fails closed.
- The harness result is independently verified too; rejection or inconclusive verification aborts rather than silently accepting it.

The harness tier is eligible only when the caller explicitly declares demonstrated tool-use capability and supplies a non-empty evidence reference. This is a caller assertion backed by an evidence reference, not an automatic capability benchmark. Base models without demonstrated tool-use capability must not be marked eligible.

## Controlled synthetic comparison

Run:

```bash
python experiments/verifier_gated_synthetic.py
```

The script compares specialist-only, harness-only, and verifier-gated cascade on the same four deterministic synthetic cases. It reports exact-match task quality, escalation rate, observed elapsed latency, and estimated cost using fixed fixture rates. These fixtures validate routing mechanics and metric reporting only; they are not evidence of production task quality or provider performance.

## Safety and evaluation boundary

- No provider/network calls or paid inference.
- No held-out RouterBench data or test outcomes.
- No model capability is inferred from model size or role name.
- The full harness is eligible only with explicit tool-use qualification evidence.
- Production conclusions require a separately authorized evaluation with qualified models, independent verifier calibration, representative public development tasks, and measured provider-reported cost. Held-out evaluation remains separately gated.

## Limitations

The independent verifier is injected by the caller. The policy guarantees routing behavior for its declared outcomes, but does not establish verifier accuracy or truth. The synthetic comparison uses exact-match labels and fixed costs; it is a plumbing test, not a general benchmark.
