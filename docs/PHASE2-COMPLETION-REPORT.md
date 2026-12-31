# Phase 2 completion report: artifact preparation and training

**Date:** 2026-12-04 (audit of run 47152552477).
**Scope:** technical status of the RouterBench-specific LRE and FrugalGPT artifacts, and of each dependency for the benchmark. This report does not evaluate any model and does not start Phase 3.

## Verdict

- **Artifact package:** produced by CI run [47152552477](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47152552477) on `main` `10136fd`, and **validated**. `scripts/validate_phase2_artifacts.py` passes, with 12 files and every hash verified.
- **Read-only audit:** `docs/phase2-audit/run-47152552477.json`. Verdict **INCOMPLETE**: 15 checks PASS, 0 FAIL, 2 NOT_VERIFIABLE.
- **Benchmark:** still **NO-GO**. Phase 3 has not been authorized, and no held-out data has been read for this report.

A successful workflow was not treated as completion. The package was downloaded and checked on its own terms.

## Status of each dependency

| Dependency | Status | Evidence |
|---|---|---|
| Dataset identity and SHA-256 | Verified in an earlier stage | Corpus gate run 46901600809 checked the pinned dataset's size and SHA-256. |
| Train/validation manifest identity | **PASS** | Hash `55a91f3a…` in the artifact equals the corpus gate manifest. Audit `inputs.manifest_pin`. |
| Partition identity | **PASS** | Train `4fd05ea7…` and validation `b0cad73c…` equal the gate manifest. Audit `inputs.partition_pins`. |
| Row counts | **PASS** | 26,266 train and 2,925 validation, as frozen. Audit `inputs.row_counts`. |
| Upstream pins | **PASS** | LRE `0e1bf796…` and FrugalGPT `2b23e6ac…`. Audit `upstream.commits`. |
| LRE artifacts with pinned embedding | **PASS** | Both LRE configs and the provenance use revision `119db08d…`. Audit `embedding.revision`. |
| LRE calibration consistency | **PASS** | Served alpha and tau equal the recorded calibration values. Audit `calibration.lre_consistency`. |
| FrugalGPT scorers | Generated; metrics recorded | Per-candidate configuration and metrics are in provenance. Audit `training.scorer_config_recorded`. |
| Provenance and file hashes | **PASS** | Validator verifies 12 files. The provenance is attested: `https://github.com/oigorbrito/agent-routing-lab/attestations/75977158`. |
| No test keys in provenance | **PASS** | The only key containing `test` is `held_out_test_access`, which is `false`. Audit `isolation.provenance_keys`. |
| Training code does not reference test inputs | **PASS** | Static scan of the entry point, the validator and the workflow. Audit `isolation.*`. |
| Train-only extraction | **PASS** | The workflow extracts an explicit allowlist that excludes the test partition. |
| Train-only row identity at runtime | **NOT_VERIFIABLE** | The package does not record which rows training read. Code review shows that the training functions receive train arrays only, but no runtime log is archived. |
| Validation-only calibration at runtime | **NOT_VERIFIABLE** | Code review shows that calibration reads the validation arrays only. The same gap as above applies. |
| Reproducibility | Reproducible in principle, not re-executed | Pins, seed 42, allowlisted inputs and a CI workflow. A local rerun of about 2 h 50 min of CPU training was not authorized, so it was not run. |
| Corpus validator on the full normalized corpus | **Not run, by design** | It reads the test partition. Decision needed (see below). |
| Phase 3 features for held-out IDs | **Blocked** | Requires explicit authorization. |

## Open items, objectively

1. **Archive the training log as evidence.** Downloading the GitHub Actions log of run 47152552477 into the repository (or into an archive outside it) would close the two `NOT_VERIFIABLE` items in the audit. This is an engineering task for the user, because log retention is set by GitHub.
2. **Decide the corpus-validator gate.** The validator in `scripts/validate_benchmark_corpus.py` requires the complete corpus and therefore reads test rows. Re-scoping the gate to a train/validation-only check is the proposed option. It needs the user's decision.
3. **Phase 3 remains blocked.** Requires explicit authorization, a frozen evaluation protocol, and the gate in `docs/COMPARATIVE-EVALUATION.md`.

## Residual isolation exposure: disclosed

Two facts about test-partition bytes need to be stated explicitly.

- **In CI.** The train-only workflow downloads the complete corpus archive to the runner. That archive contains the test partition. The workflow extracts only an allowlist and does not read the test partition, but the bytes are present in the runner's temporary storage during the job. Mitigation: publish a train/validation-only archive.
- **Locally, earlier in this project.** To check the manifest hash, I downloaded the full corpus-gate artifact (run 46901600809) into a local directory. That artifact includes the test partition file, so the file was present on local disk for a short time. I did not open or parse it. I read only the train/validation manifest, and I deleted the directory afterwards.

Neither fact changes the results of this audit, because the audit reads no test partition. Both are recorded here for transparency.

## What this report does not establish

- It does not establish that the FrugalGPT or LRE policies are good. No model has been evaluated.
- It does not establish the runtime row identity of the training. That is `NOT_VERIFIABLE`.
- It does not establish the statistical validity of the scorers. Their metrics are recorded, but not analysed here.
- It does not establish that the RouterBench benchmark can run. The benchmark gate stays NO-GO.
