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

## Gates that remain pending

- The Phase 2 training/calibration run has not produced a validated package.
- Phase 3 evaluation remains gated and requires explicit authorization.
