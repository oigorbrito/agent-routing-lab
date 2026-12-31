# Operator roadmap

[English](ROADMAP-OPERATOR.md) | [Português (Brasil)](ROADMAP-OPERATOR.pt-BR.md)

This is an operator-facing guide to the project's delivery sequence. The full planning record, including evidence and historical status snapshots, is maintained in [ROADMAP.md](ROADMAP.md) and is currently English-only; see the [localization policy](LOCALIZATION.md).

## Delivery sequence

1. **Phase 1 — harness assembly:** complete for the initial supported scope. The runtime provides the generic cascade path and separate native LRE and FrugalGPT paths. See [Harness Assembly](HARNESS.md), [Architecture](ARCHITECTURE.md), and [Runtime Configuration](RUNTIME-CONFIGURATION.md).
2. **Phase 2 — training/artifact preparation:** prepare, validate, provision and preserve trained artifacts with provenance. Use the [Phase 2 deployment guide](PHASE2-DEPLOYMENT.md) only with the validated package and pinned upstream revisions. Training and artifact provenance records remain in their original evidence files.
3. **Phase 3 — comparative evaluation:** separately gated. Do not access held-out inputs, run inference on them, calculate benchmark metrics, or claim a comparison until the required Phase 2 artifacts and evaluation configuration are validated/frozen and explicit authorization is given. See [Comparative Evaluation](COMPARATIVE-EVALUATION.md) and [Benchmark Preparation](BENCHMARK-PREPARATION.md).

## Operator guardrails

- A successful install or smoke check proves only the behavior covered by that check. It does not prove model quality or production readiness.
- Keep real provider calls disabled unless deliberately configured and explicitly authorized for the selected provider and budget. Consult [Provider Configuration](PROVIDER-CONFIGURATION.md) and [Live Provider Test Plan](LIVE-PROVIDER-TEST-PLAN.md).
- Treat unknown or stale evidence as unknown. Do not promote `NOT_VERIFIABLE` or other unresolved findings to a pass.
- Preserve upstream algorithms, technical identifiers, artifacts, data partitions, hashes and evidence records.
- The full roadmap is the source for detailed status and historical evidence. This guide summarizes the operational sequence and does not replace that record.
