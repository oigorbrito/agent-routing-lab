# Benchmark preparation — RouterBench 0-shot

**Status: preparation only. No local benchmark has been run.**

## Dataset selection

Use the official RouterBench **0-shot** artifact as the common candidate corpus:

- Dataset: [withmartian/routerbench](https://huggingface.co/datasets/withmartian/routerbench)
- Dataset commit: `a4dcf98b60f1faf85c572ee5f20cc0069ca0501a`
- File: `routerbench_0shot.pkl`
- Size: 99,567,659 bytes
- SHA-256: `ba4f77f19517610a707c374e99322d7750c30fc4ae7ff5527888595a1e65d36d`
- Source rows with complete numeric outcomes for the pinned model pair: 36,497
- Complete candidate-response rows retained after the pinned data-quality exclusions: 36,494
- Candidate pair, matching the pinned LRE artifacts: weak `mistralai/mistral-7b-chat`; strong `gpt-4-1106-preview`

The dataset card describes prompts, 11 model responses, estimated response costs, and per-response performance scores. The 0-shot file is materially smaller than the raw 1.2 GB or 5-shot 171 MB variants. Do not silently switch dataset variants.

**Security:** this artifact is a pandas pickle. Pickle deserialization can execute code. Download it only from the pinned official dataset revision, verify SHA-256 before loading, and deserialize only inside a disposable isolated environment with no credentials. Do not commit the pickle or its extracted responses.

## Split reproduction

Reuse the pinned LRE split algorithm, not a newly invented random split:

1. Group by `eval_name`.
2. Seed 42; hold out 20% per group for test.
3. From the remaining rows, seed 43; hold out 10% per group for validation.
4. The original split before duplicate-prompt co-location produced 26,275 train; 2,924 validation; 7,298 test. Duplicate-prompt grouping moves six rows to keep identical prompts in one partition, yielding 26,269 train; 2,925 validation; 7,303 test before response-quality exclusions.
5. The pinned artifact contains exactly three empty weak-model responses, all in train. Exclude those three rows from the normalized paired corpus (do not fabricate answers); retain all validation/test rows unchanged. The final complete corpus is train 26,266; validation 2,925; test 7,303. The provisioner pins the exact excluded query IDs and fails closed if the exclusion set or split changes.

Generate and persist immutable row IDs from the dataset SHA-256, original row index, and prompt hash. Persist the exact row IDs for each split. Reject duplicate normalized prompts crossing splits; if found, deduplicate/group before splitting and **retrain LRE** rather than reusing weights trained on a different partition.

The LRE source/config records the model ID but not a model revision or row-ID manifest. For this experiment, pin `sentence-transformers/all-MiniLM-L6-v2` to Hugging Face revision `119db08db89d1ebea18d6ca349f22ef21052e0d5`. This is a reproducibility pin for the new experiment, **not** proof that it is the exact snapshot used to train the already-committed LRE weights. Counts alone do not prove split identity. Regenerate LRE router/verifier artifacts on the frozen partitions with this pinned snapshot, or independently prove the old artifact's exact row and model-revision provenance before reuse.

## Policy training without leakage

**LLM Routing Engine**
- Train RouterGate on train rows only.
- Train VerifierParams on train rows only.
- Calibrate joint `alpha` and `tau` on validation only.
- Freeze weights, embedder revision, alpha/tau, and artifact hashes before test evaluation.

**FrugalGPT**
- Train a native `Score` model per candidate model using only train prompts + that model's recorded answer. The upstream `Score` is a two-class classifier, so binarize its training target as `quality >= 0.5`; keep the original continuous quality values for policy optimization.
- Generate predicted scores for validation/test; never pass observed quality/cost values as scorer inputs.
- Do not use native `LLMChain.train()` for this corpus: its upstream data-construction path derives quality through exact-match/F1 evaluation against reference-answer labels, while RouterBench supplies precomputed graded quality values. Instead, the thin adapter builds the native optimizer matrices from validation outcomes: `L_mat = observed quality`, `C_mat = cumulative observed cost`, and `d_mat = 1 - predicted score`.
- Enumerate the two-model chain orders as upstream `LLMChain.train()` does, but call the **unchanged native** `FrugalGPT.optimizer.optimize()` for each order/budget. Persist the selected order and thresholds in the native `LLMChain` strategy format.
- Evaluate with native `LLMChain.predict(responses, scores)` on test rows.
- Do **not** call `LLMCascade.train()` for this offline comparison: its upstream path invokes model providers to regenerate answers and performs its own random split. The common corpus already contains the recorded answers and outcomes.
- Do not reuse the HEADLINES-trained FrugalGPT scorers/strategy for RouterBench. They are task/model-pool-specific and would not be a fair RouterBench policy artifact.

The matrix adapter is implemented in `benchmark/frugalgpt_training.py` and covered by unit tests. It uses the native FrugalGPT scorer, optimizer, and prediction path; the adapter only translates RouterBench's precomputed continuous outcomes into the optimizer's input matrices. It is distinct from the already-passed HEADLINES `LLMCascade.get_completion()` artifact/inference smoke gate. Scorer training and validation calibration have **not** yet been run.

## Phase 2 artifact output gate

After the external Jules train-only schedule completes, validate the complete output directory before wiring any weights into the harness:

```bash
python scripts/validate_phase2_artifacts.py --artifacts-dir /path/to/routerbench-phase2-artifacts
```

The gate verifies the exact dataset/model pair and upstream/embedding pins, train/validation-only provenance, row counts, LRE router/verifier configuration, native FrugalGPT policy/strategy agreement, required scorer/model files, and the SHA-256 of every artifact file. It rejects missing, changed, unexpected, or path-traversing files and any test-partition metadata. It does not load model weights, run inference, train, calibrate, or benchmark. A successful result is an artifact-integrity/provenance gate only; Phase 3 still requires separate authorization.

## Common test protocol

Both policies must receive the same immutable test query IDs, prompt, weak/strong candidate answers, and observed costs/quality labels. Decision features are kept in a separate object from outcomes:

- FrugalGPT: predicted weak/strong answer-quality scores from train-only scorers.
- LRE: query and weak-answer embeddings from one pinned embedding model.

The new validator `scripts/validate_benchmark_corpus.py` enforces this normalized shape, non-empty candidate answers, model-pair consistency, finite score/cost/quality values, vector dimensions, unique IDs, prompt split isolation, and train/validation provenance declarations. It is a structural guard; it cannot prove that a feature was honestly generated, so artifact hashes and training logs remain required.

Report at minimum:
- mean quality and cost per query;
- strong-tier selection and escalation fractions;
- always-weak, always-strong, random, and pair-oracle (upper-bound-only) baselines;
- cost-quality Pareto frontier;
- latency only as measured or explicitly modeled, never conflated.

Charge weak + strong cost whenever a policy escalates after the weak call. Do not compare FrugalGPT's HEADLINES results with LRE's RouterBench results as if they shared a workload.

## Gates before benchmark execution

- [x] Common dataset variant, immutable revision, byte size, and SHA-256 selected.
- [x] Common model pair selected from pinned LRE artifacts.
- [x] Native policy training/calibration path identified without provider calls.
- [x] Normalized corpus validator and leakage checks added.
- [x] Isolated dataset download, SHA verification, and safe deserialization completed (Actions run 46798514201).
- [x] Row IDs and exact train/validation/test manifests generated with duplicate prompt groups co-located (before response-quality exclusions: train 26,269; validation 2,925; test 7,303).
- [x] Three empty weak-model answers identified in train, excluded by immutable query ID, and recorded in the full audit manifest; no validation/test rows excluded (final: train 26,266; validation 2,925; test 7,303).
- [x] Candidate MiniLM snapshot pinned for this experiment: `119db08db89d1ebea18d6ca349f22ef21052e0d5`.
- [x] LRE artifacts regenerated with that snapshot. Evidence: CI run 47152552477 trained both LRE artifacts with the pinned snapshot; `docs/phase2-audit/run-47152552477.json` checks `embedding.revision` (PASS) and `calibration.lre_consistency` (PASS). The LRE training log is not in the repository.
- [ ] FrugalGPT train-only scorers trained and validation-only chain calibrated. Status: scorers trained, with per-candidate metrics recorded in provenance (`training.scorer_config_recorded` PASS). Validation-only calibration and train-only row identity are `NOT_VERIFIABLE` from the package: they rest on code review of `experiments/routerbench_train_only.py` and on the CI step that receives only train and validation paths. Stays open until the training log is archived as evidence.
- [ ] Both frozen policies produce features for the same held-out test IDs.
- [ ] Validator passes on the real normalized corpus and all artifact hashes are recorded. Status: artifact hashes are recorded and `scripts/validate_phase2_artifacts.py` passes on run 47152552477. The normalized-corpus validator (`scripts/validate_benchmark_corpus.py`) reads the complete corpus, including the test partition, so it was **not run** by design. Re-scoping this gate to a train/validation-only check is a decision for the user.

**Decision:** benchmark is still **NO-GO**. Three gates remain open: the FrugalGPT calibration evidence, the corpus-validator gate (which needs re-scoping), and the Phase 3 feature gate, which is blocked by design. The repository contains the validator, pinned provisioning pipeline, and split protocol. The provisioner now emits physically separate `routerbench-train.jsonl`, `routerbench-validation.jsonl`, and `routerbench-test.jsonl` files, each with a SHA-256 recorded in the corresponding manifests. Phase 2 receives only the train and validation paths plus `routerbench-train-validation-manifest.json`; that manifest contains no test row IDs, test file path or test outcomes. The test-only manifest is reserved for the future evaluator.

The train-only validator checks the two file hashes, row IDs, split labels, disjointness and counts. The corpus provisioner excludes only the three pinned train rows with empty weak-model answers; it fails closed if any other missing/placeholder response appears or if the exclusions move outside train. The full audit manifest records each excluded ID and reason, while the train/validation manifest contains only retained train/validation rows. `experiments/routerbench_train_only.py` calls the pinned lower-level LRE trainers and native FrugalGPT scorer/optimizer interfaces; it refuses missing candidate answers and does not accept a test path. The former combined runner is disabled.

The full split manifest and partition files are retained as provisioning artifacts (not committed to Git). The three excluded training rows remain listed in the full audit manifest, not in any training or evaluation partition. RouterBench-trained FrugalGPT scorers, regenerated LRE artifacts and comparative results do not yet exist. No training, calibration or test evaluation has been run.


## Independent implementation while training is pending

RouterBench-specific LRE training, FrugalGPT scorer training, and validation calibration remain `PENDING_EXTERNAL` until the user-selected external schedule supplies the artifacts. This is not a reason to pause evaluator implementation or other independent engineering work.

The Phase 3 evaluator may be implemented, reviewed, and tested using small synthetic fixtures that are not derived from the held-out partition. Its input schema, metric calculations, cost accounting, baseline definitions, trace format, and report serialization can all be validated offline.

**Still prohibited until real Phase 2 artifacts are validated and frozen:** loading the held-out test manifest/data for a benchmark run, held-out inference, producing RouterBench comparative metrics, or claiming model quality/cost improvements. No synthetic fixture result may be represented as a RouterBench benchmark result.

Ordinary CI must stay offline. Paid APIs, Jules execution, model training, and provider-backed inference must not be prerequisites for required CI checks.
