# RouterBench Phase 2 — Run #5 results

**Status:** training, validation-only calibration, artifact packaging and fail-closed artifact validation completed successfully on 2026-12-03. This is not a Phase 3 benchmark and does not establish generated-answer quality.

## Execution

- Workflow: [RouterBench Phase 2 train-only artifact build](https://github.com/oigorbrito/agent-routing-lab/actions/workflows/routerbench-phase2-train-only.yml)
- Run: [#5 — 47152552477](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47152552477)
- Commit: `10136fd5e423c2b7e247e928b684c9cd675da6f6`
- Result: `completed / success`; the single `train` job and all 14 steps succeeded.
- Runner: `ubuntu-latest`, CPU-only; no paid GPU or provider inference.
- Duration: approximately 2 h 53 min.
- Inputs: seed 42; quality-retention target 0.95.
- Train/validation rows: 26,266 / 2,925. The workflow selectively extracted 16 allowlisted files and explicitly reported that the test partition was not extracted.

## Trained models and validation evidence

### Native LRE

- Router: rank 64; best epoch 4; validation AUC 0.5685705; calibrated alpha 0.45305.
- Cascade verifier: hidden size 256; best epoch 12; validation AUC 0.6678344; calibrated tau 0.432541 and cascade alpha 0.676471.
- Reference quality: 0.7879316; 95% quality floor: 0.7485350.
- Router validation quality: 0.7579658, above its floor by 0.0094308.
- Cascade validation quality: 0.7587350, above its floor by 0.0102000.

### Native FrugalGPT

Both native DistilBERT scorers trained for one epoch with batch size 32, sequence length 128, warmup ratio 0.1 and seed 2024. Each completed 657 steps.

| Candidate | Validation ROC AUC | Brier score | Brier skill vs prevalence | Internal validation accuracy |
|---|---:|---:|---:|---:|
| mistralai/mistral-7b-chat | 0.6493948 | 0.1920197 | 0.0957711 | 0.7325847 |
| gpt-4-1106-preview | 0.7213088 | 0.1152827 | 0.1079189 | 0.8517320 |

Both scorers beat the validation discrimination and Brier baselines required by the gate.

The calibrated FrugalGPT policy achieved objective quality 0.7879316 against a quality floor of 0.7485350. Expected cost was 0.0033265993 against a budget of 0.0033277515 (within budget, with a narrow margin). This is validation-only policy calibration, not a held-out cost/quality result.

## Artifact integrity and provenance

- Artifact: `routerbench-phase2-trained-artifacts`
- Artifact ID: `15764298228`
- Size: 494,928,813 bytes (about 495 MB)
- ZIP SHA-256: `e6de2225849de3dc26e0e2019090284de91308aa462481a8501b0bc5f6a6c0c2`
- Internal package: 12 hashed files plus `provenance.json`; all 12 file hashes independently recomputed from the downloaded ZIP and matched.
- Validator output: `status=valid`, schema `routerbench-phase2-artifacts-v2`, 12 artifact files, `artifact_hashes_verified=true`, `held_out_test_access=false`.
- Pinned upstreams: FrugalGPT `2b23e6acbd4b39f71912816640dcc59e45aa4b5e`; LRE `0e1bf796e1d9599d33776d5ae5d9f91931df5c88`.
- Embedding: `sentence-transformers/all-MiniLM-L6-v2`, revision `119db08db89d1ebea18d6ca349f22ef21052e0d5`.
- GitHub/Sigstore build-provenance attestation: [attestation #75977158](https://github.com/oigorbrito/agent-routing-lab/attestations/75977158); Sigstore transparency-log entry [4233982433](https://search.sigstore.dev/?logIndex=4233982433).

Status update (2026-12-04): the original Actions artifact `15764298228` expired at `2026-12-04T19:29:18Z` and now returns HTTP 404. The package remains recoverable from `routerbench-phase2-trained-artifacts-preserved` (90-day retention, mirrored by PR verification runs) and is verified by the attestation and SHA-256 anchors in [PHASE2-TRAINING-EVIDENCE.md](PHASE2-TRAINING-EVIDENCE.md).

## Remaining integration boundary

The training workflow's validator proves package structure, provenance, calibration gates and file hashes. It does not load model weights or run inference. `harness.artifacts.load_phase2_package` likewise validates the package and exposes paths/calibrated values; its current tests use synthetic fixtures. FrugalGPT native-cascade bootstrap and provider bindings remain explicit deployment work.

The final artifact does not include the MiniLM snapshot itself. The LRE configs record the pinned model ID/revision and a runner-local snapshot path; deployment must supply the exact pinned embedding snapshot and inject the query/answer embedders explicitly. Do not treat the package as a fully self-contained deployment bundle.

Accordingly, Phase 2 training/calibration and artifact production are complete and validated. The real-package loader/integration smoke test and deployment bootstrap remain outstanding. Phase 3 remains blocked until its protocol is frozen and the user separately authorizes held-out evaluation. No held-out/test data was used for training, calibration, tuning or this validation.


### Concrete native FrugalGPT packaging gaps found during ZIP inspection

A subsequent inspection of the actual 494,928,813-byte ZIP (SHA-256 verified against the recorded digest) confirmed two additional deployment blockers:

- The package stores scorers under `frugalgpt-scorers/candidate-0/model` and `candidate-1/model`, while `frugalgpt-strategy.json` refers to the frozen service IDs `mistralai/mistral-7b-chat` and `gpt-4-1106-preview`. The pinned upstream `LLMCascade.load()` reads `cascade_strategy.json`, enumerates every leaf directory below its load root as a scorer ID, and loads each leaf. The current package is therefore not directly loadable by that API without an explicit, validated packaging/bootstrap transformation.
- Each scorer directory contains model config and weights, but no tokenizer files. The pinned upstream `Score()` constructor initializes `DistilBertTokenizerFast.from_pretrained("distilbert-base-uncased")` without a revision pin; `Score.load()` loads only the sequence-classification model. A reproducible offline deployment must explicitly provide and pin the matching tokenizer snapshot (and verify its files) rather than relying on an implicit mutable upstream default.

These are deployment-format/reproducibility gaps, not training or package-integrity failures. No model provider was called and no held-out/test data was accessed during this inspection. Status update (2026-12-04): these gaps were addressed by PR #35. `scripts/provision_phase2_frugalgpt.py` produces the leaf-directory layout, and the tokenizer is provisioned at a pinned revision. The native smoke runs the pinned upstream `LLMCascade.load() -> get_completion()` path in CI. See [PHASE2-DEPLOYMENT.md](PHASE2-DEPLOYMENT.md). The statements above are retained as the historical record of Run #5.
