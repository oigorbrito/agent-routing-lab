# Backlog after v0.0.1

Items here do not block the project, and none is required for v0.0.1. Each one needs its own decision and, where noted, a separate authorization. Nothing in this list is a claim of current capability.

## Scientific track

| Item | Why it is deferred | Needs |
|---|---|---|
| Calibration for a substitute model pair | The original pair is unavailable. A valid calibration needs new labelled outcomes for the substitutes, which are not in the repository | Cost estimate for the outcome inference; training compute; separate authorization (Option C of `BLOCO3-METHODOLOGICAL-DECISION.md`) |
| Comparative benchmark (Phase 3) | Cannot run with the frozen pair; a substitute benchmark would be invalid | A frozen pair served by a provider, or a new Phase 2; a frozen protocol signed before any held-out row is read; authorization with a budget |
| Closing `calibration.validation_only` and `training.train_only` | Needs row-level identity that no retained record contains | Either an archived train/validation-only corpus with per-row manifests (a documented, isolated extraction), or a future training run that logs row identities |
| Answer-quality evaluation | The harness does not judge answers; the one live answer had a factual imprecision | A specified, reproducible evaluator with its own fixtures and a judge policy |

## Experimental track (synthetic, optional)

| Item | Current state | Note |
|---|---|---|
| Verifier-gated specialist-first cascade (PR #42, issue #38) | Open, not merged, synthetic experiment | Optional. Merge only if the experiment is wanted. It does not affect v0.0.1 |
| EKV memory prototype | Merged and tested. Not used by the runtime by default | Migration needs a comparison against a baseline that the repository does not yet have |
| Phase 3 evaluator | Merged and tested on synthetic fixtures | Its first use on real data belongs to the benchmark item above |

## Operational track

| Item | Note |
|---|---|
| Off-host backup of the Phase 2 package | Was a delivery risk before v0.0.1, listed in `BLOCO3-SCIENTIFIC-CLOSURE.md` section 9. Resolved for v0.0.1 by an off-host copy confirmed by the owner |
| Hosted serving, authentication, rate limits, retries, monitoring, SLOs | Explicitly outside the harness scope; deployment-specific |
| Additional provider adapters | The adapter is provider-neutral for OpenAI-compatible Chat Completions. Other protocols would be new work |
| Billed-cost reconciliation automation | The estimate is a rate-card calculation. Reading provider usage would be a new feature |
| Remove the `upstream/` requirement for the LRE path | Needs the pinned upstream checkout today |

## Maintenance

| Item | Note |
|---|---|
| Re-check provider availability and prices | Model availability changed during this project. Re-check before any live use |
| Refresh the preserved Actions package before 2027-03-04 | Each PR verification run refreshes it. If runs stop, use the off-host copy |
| Corpus artifact `15573244069` expires on 2026-12-16 | Affects only a future re-run of the train-only workflow |
| Windows line-endings guard | `.gitattributes` covers the pinned files. Extend it if new hash-pinned files are added |
