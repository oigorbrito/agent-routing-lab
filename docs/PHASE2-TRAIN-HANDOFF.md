# Phase 2 train-only handoff and artifact loader

**Status:** implemented with synthetic-fixture tests. No training, calibration, held-out access or benchmark has been run by this change.

This covers two independent pieces of the Phase 2 preparation roadmap:

1. A portable train-only handoff bundle for an external, budget-approved executor.
2. A loader that turns a *validated* artifact package into `LREBindings` and calibrated values for the harness.

## 1. Handoff bundle

`scripts/build_phase2_handoff.py build` copies exactly three files by name from a provisioned corpus directory:

- `routerbench-train.jsonl`
- `routerbench-validation.jsonl`
- `routerbench-train-validation-manifest.json`

Each file is validated by `benchmark.phase2_inputs.validate_training_inputs` before the bundle is written. The builder never lists, globs or opens the test partition, the full split manifest, the test manifest or the normalized corpus. The output directory must be new or empty.

The bundle contains `handoff.json` with:

- SHA-256 and size of each copied file, plus row counts and partition hashes;
- pins: dataset, model pair, LRE commit, FrugalGPT commit, embedding model and revision;
- the names of the excluded inputs and the training command template;
- `held_out_test_access: false`.

Model weights and the embedding snapshot are not copied. To record the snapshot requirement, pass `--embed-manifest` and `--embed-snapshot` together. The snapshot is validated and recorded by hash only.

`scripts/build_phase2_handoff.py verify --handoff-dir <dir>` re-checks the file set, every hash and size, and the train/validation validation on the copies. Run it on the receiving side before starting training.

The bundle is an input package only. Repository CI must not use it to trigger training.

## 2. Artifact loader

`harness/artifacts.py`:

- `load_phase2_package(dir)` runs `validate_phase2_artifacts` fail-closed, then returns the validated paths and calibrated values.
- `lre_bindings(package, query_embedding=..., answer_embedder=...)` returns `LREBindings` for the joint LRE cascade path, with the frozen weak/strong model IDs.

The validator now also requires that each native config matches the calibrated provenance: `alpha_default` for the router, and `tau_default` and `alpha_cascade_default` for the verifier. Without this check, a config could silently disagree with the values recorded as calibrated.

**Calibration caveat:** the native `LRE` strategy takes one `alpha` for both route and cascade decisions. The harness path is the joint cascade, so `lre_cascade_alpha` is wired in. `lre_router_alpha` is recorded but not used on that path.

FrugalGPT paths are exposed on `Phase2Package` (policy, strategy and scorer directories). Building its native `LLMCascade` remains a separate deployment step, because it requires the pinned upstream and provider bindings.


## 3. Bounded native scorer training and acceptance gate

The CPU workflow now uses an explicit FrugalGPT Score training profile rather than inheriting the upstream method's expensive defaults:

- pinned native DistilBERT architecture and tokenizer remain unchanged;
- native IMDbDataset, Hugging Face Trainer, internal train-only validation split, and native Score.save/prediction interfaces remain in use;
- 1 epoch, batch size 32, maximum sequence length 128, warmup ratio 0.1, weight decay 0.01, deterministic seed 2024;
- best checkpoint selection remains eval_accuracy, with evaluation and checkpoint saves at each epoch;
- the configuration, trainer throughput/loss, internal validation accuracy, and external validation metrics are recorded in artifact provenance;
- the validated Phase 2 package exposes the scorer max-length value, and harness.artifacts.configure_frugalgpt_score_context_limit applies it to a native Score tokenizer before inference. The FrugalGPT execution adapter still accepts an already initialized native cascade; bootstrap remains explicit rather than silently constructing scorer objects.

This is an explicit resource-bounded training profile, not a claim that it reproduces the upstream default 8-epoch/batch-8/512-token training run. Any resulting model-quality claim must be based on the recorded validation evidence.

### Fail-closed quality checks

Artifact production stops rather than silently selecting a best-effort fallback when:
- no LRE router or cascade operating point meets the configured validation quality-retention floor;
- either FrugalGPT scorer fails to beat chance discrimination (ROC AUC > 0.5) or the prevalence-only Brier baseline (positive Brier skill);
- no FrugalGPT native optimizer policy meets the configured validation quality-retention floor; or
- the selected policy's expected cost exceeds its calibrated budget.

The artifact validator independently checks the recorded training profile, both scorer validation results, all LRE quality floors, the FrugalGPT quality floor/budget, and the package file hashes. The manual training workflow also creates a GitHub/Sigstore artifact attestation over the finalized `provenance.json`; before trusting a downloaded package, verify that file with `gh attestation verify provenance.json --repo oigorbrito/agent-routing-lab`. The attestation is stored by GitHub outside the package, so the package's internal hash map is not treated as proof of provenance authenticity. These are validation-set gates only. They do not authorize or inspect held-out test rows and do not constitute Phase 3 evaluation.

## Live execution status — 2026-12-03

The Phase 2 train-only workflow completed successfully in [Run #5](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47152552477). It produced a RouterBench-specific LRE/FrugalGPT artifact package, calibrated on validation only, and the fail-closed validator returned `status=valid` with all 12 internal file hashes verified and `held_out_test_access=false`.

See [Phase 2 Run #5 results](PHASE2-RUN-5-RESULTS.md) for metrics, provenance, artifact ID/digest, attestation and retention deadline.

The loader still exposes validated paths/calibrated values rather than loading weights or running inference. The current loader tests use synthetic fixtures; a real-package loader/integration smoke test and explicit deployment bootstrap remain outstanding. The MiniLM snapshot is not embedded in the final package and must be supplied at its exact pinned revision by the deployment environment.

Phase 3 evaluation remains gated and requires a frozen protocol and separate explicit user authorization. Do not use held-out/test rows for training, calibration, tuning or development feedback.


### Additional findings from inspection of the real Run #5 package

The real ZIP is hash-verified, but its FrugalGPT portion is not directly consumable by the pinned upstream `LLMCascade.load()`: scorer folders are nested under candidate placeholders rather than the service-ID leaf paths referenced by the strategy, and the strategy filename differs from the native loader's required `cascade_strategy.json`. The upstream loader enumerates leaf directories as scorer IDs, so a conversion/bootstrap step must map the two frozen model IDs to the corresponding trained scorer directories and emit the native strategy filename without changing thresholds or model order.

The scorer model files also omit tokenizer assets. The pinned upstream `Score()` constructor downloads/initializes `distilbert-base-uncased` without a revision pin, while `Score.load()` restores only model weights. Deployment therefore needs an explicit, revision-pinned tokenizer snapshot and integrity checks. Until both gaps are closed and the resulting package is exercised through the real pinned `LLMCascade.load()`, FrugalGPT deployment integration is not complete.
