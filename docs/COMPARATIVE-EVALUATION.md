# Comparative evaluation: FrugalGPT vs LLM Routing Engine

**Decision: NO-GO for a head-to-head quality/cost ranking with the adapters as currently integrated.**

This is a methodological gate, not a failure of either adapter. Both native operations execute successfully against pinned upstream revisions, but their current integration contracts expose different decision inputs. Producing a ranking now would require substituting labels for predictions or silently changing what is being measured.

## What is actually integrated

| Dimension | FrugalGPT | LLM Routing Engine |
|---|---|---|
| Pinned upstream | `stanford-futuredata/FrugalGPT@2b23e6acbd4b39f71912816640dcc59e45aa4b5e` | `mangnit/llm-routing-engine@0e1bf796e1d9599d33776d5ae5d9f91931df5c88` |
| Native decision operation | `LLMChain.predict(responses, scores)` | `RouterGate.decide(query_embedding)`; optionally `VerifierParams.score(query_embedding, weak_answer_embedding)` |
| Decision signal | Per-model answer-quality scores, compared through a learned chain policy | Prompt embedding and (for weak-first cascade) prompt/answer embedding features |
| Policy configuration | Ordered model chain and thresholds | Router alpha; cascade alpha and verifier tau |
| Inputs currently supplied to adapter | Cached answer/cost maps and caller-provided scores | Caller-provided embeddings and pinned model artifacts |
| Upstream training included in this adapter | No scorer training or chain optimization | No router/verifier training |
| Provider/model calls | No | No |

These are different decision mechanisms. A common `EvaluationRequest` interface does not make their input semantics equivalent.

## Why a ranking would be invalid today

1. **FrugalGPT scores are predictions, not ground-truth quality labels.** Its upstream `LLMCascade` trains a per-model text scorer (default DistilBERT) on query-plus-answer text and quality labels. `LLMChain.predict` consumes the resulting scores. The current adapter accepts those scores from its caller and does not train or validate their provenance.
2. **RouterBench quality values cannot be passed as FrugalGPT scores.** They are observed outcomes used to score a policy. Substituting them as decision inputs leaks the answer into the policy and turns the comparison into an oracle-assisted result.
3. **The LLM Routing Engine uses a different learned signal.** Its router consumes frozen MiniLM prompt embeddings; its cascade verifier consumes prompt and weak-answer embeddings. The committed artifacts were trained/calibrated using its own train/validation/test pipeline.
4. **A fair comparison needs identical held-out outcomes.** Both policies must be evaluated against the same prompt IDs, weak/strong candidate answers, per-query costs, quality labels, and untouched test split. Cost accounting must charge weak+strong when a weak call is rejected and escalated.
5. **Threshold selection must not touch the test split.** The benchmark must train score models on train, calibrate each policy on validation, freeze configurations, and evaluate once on test. It must report the same quality metric and the same model pair for both policies.

## Upstream evidence (context, not a lab result)

The pinned LLM Routing Engine artifact configs report:
- Router test AUC: `0.5715651121`.
- Verifier test AUC: `0.6664362354`.
- Configured model pair: `mistralai/mistral-7b-chat` and `gpt-4-1106-preview`.
- Recorded split sizes: 26,275 train / 2,924 validation / 7,298 test.

These are values recorded by the upstream project, not independently reproduced by this repository and not directly comparable with FrugalGPT metrics.

The pinned FrugalGPT source confirms that its default scoring path trains a DistilBERT sequence classifier over query-plus-answer text with correctness labels, then uses its predicted scores to drive the chain. The current FrugalGPT adapter deliberately stops at `LLMChain.predict`; it does not claim this training pipeline is integrated.

## Defensible benchmark protocol

Use one frozen RouterBench-derived corpus and one fixed weak/strong model pair. Preserve row IDs and model responses. Construct three disjoint, reproducible partitions:

- **Train:** fit FrugalGPT's per-model answer scorers; fit the LLM Routing Engine router and verifier.
- **Validation:** generate out-of-sample scores/embeddings and calibrate FrugalGPT chain thresholds and LLM Routing Engine's joint (alpha, tau). Do not optimize either policy on test.
- **Test:** generate decision inputs using frozen artifacts, execute both native policies, and score their selected outcomes against the exact same recorded quality/cost labels.

Minimum per-query test record:

- immutable query ID and split;
- prompt text;
- weak and strong recorded answer text;
- weak and strong observed quality and cost (outcomes only);
- FrugalGPT predicted quality score for each candidate, with scorer checkpoint/provenance;
- LLM Routing Engine prompt embedding and weak-answer embedding, with embedding model/revision;
- frozen policy configuration and upstream commit for each adapter.

Report, at minimum, mean quality, mean cost/query, strong-tier fraction, escalation fraction, and the cost-quality Pareto frontier. Report latency separately: cached replay cannot establish provider latency, and any simulated latency must be labeled as modeled rather than measured. Include always-weak, always-strong, random, and pair-oracle baselines. The oracle is an upper bound, never a deployable policy.

## Phase sequencing — mandatory runner boundary

The delivery order is fixed: **Phase 1 harness assembly → Phase 2 training/artifact preparation → Phase 3 comparative benchmark**. Training is not the benchmark, and completing training does not itself authorize the benchmark.

The current `experiments/routerbench_personal_compare.py` combines all of the following in one invocation:
- LRE router and verifier training;
- FrugalGPT per-model scorer training;
- validation-based calibration;
- held-out test policy execution and comparison reporting.

Consequently, this script must **not** be used as the Phase 2 training entry point. Running it would cross into Phase 3 by evaluating and reporting held-out test outcomes. Before Phase 2 begins, refactor it into separate commands or entry points:
1. **Train/artifact preparation:** create and freeze the row/split manifest, train only on training rows, calibrate only on validation rows, write artifacts and provenance, and do not load, score, print, or otherwise expose test outcomes.
2. **Evaluation:** load only frozen artifacts/configuration and the held-out split, execute both policies on identical test IDs, and produce comparison results. This entry point is Phase 3 and requires explicit user authorization.

The train-only boundary must be enforced by code and input separation, not merely by a command-line flag or operator convention. Until this refactor exists, no training run should be started through the combined script.

### Pinned upstream trainer constraint

Inspection of the exact pinned LRE revision found that its CLI wrappers are also unsuitable as Phase 2 commands:

- `scripts/train_router.py` computes test AUC/accuracy, performs a test-split policy sweep, prints test metrics, and writes `test_auc` / `test_acc` into the router artifact config.
- `scripts/train_verifier.py` computes verifier test AUC, evaluates the held-out cascade frontier, prints test results, and writes `test_auc` into the verifier artifact config.

Therefore the train-only implementation must **not invoke either CLI wrapper**. It should call the pinned lower-level training functions (`routing.learned.train_mf` and `routing.verifier.train_verifier_head`) with only train and validation arrays, then save serving weights/config without test-derived fields or sweep outputs. This preserves the upstream learning algorithms while removing the wrappers' Phase 3 behavior.

For FrugalGPT, retain the pinned native `Score.train` implementation. Its internal validation split must be drawn exclusively from the training partition; during Phase 2, scorer inference may be used on validation rows for calibration, but must not be run on test rows. The train-only process must receive only the train and validation partition artifacts—no test partition path or test outcomes.

This constraint is based on source inspection at the pinned commits; no upstream training function was executed.

## Implemented Phase 2 isolation boundary

The repository now provisions three physically separate row files: `routerbench-train.jsonl`, `routerbench-validation.jsonl`, and `routerbench-test.jsonl`. It also writes:
- `routerbench-train-validation-manifest.json`, containing only train/validation row IDs and hashes for those two files;
- `routerbench-test-manifest.json`, containing only the held-out test IDs and test-file hash;
- the complete split manifest for audit only.

The Phase 2 validator accepts exactly the train file, validation file and train/validation-only manifest. It checks file hashes, split labels, row IDs, disjointness and counts; it has no test-path argument or test loader. The pinned source audit found exactly three empty weak-model answers, all in train; the provisioner excludes those immutable query IDs, records them in the full audit manifest, and fails closed if the exclusion set changes. Retained counts are 26,266 train / 2,925 validation / 7,303 test; validation and test rows are unchanged. Both the corpus validator and Phase 2 input validator reject any remaining empty or placeholder candidate answer.
This is an enforced entry-point/input boundary, not an OS sandbox: for a production training run, mount only the train and validation files plus their manifest into the training container. Do not mount the test partition or full audit manifest into that container.

`experiments/routerbench_train_only.py` is the dedicated Phase 2 entry point. It validates the train/validation-only inputs before loading training stacks, calls `routing.learned.train_mf` and `routing.verifier.train_verifier_head` directly, and retains FrugalGPT's native `Score.train`, optimizer and `LLMChain` configuration. FrugalGPT scorer inference is limited to validation rows for calibration. It records artifact provenance without test-derived fields and refuses missing/placeholder candidate answers. The required embedding input is a local snapshot at the pinned MiniLM revision.

The old combined `experiments/routerbench_personal_compare.py` entry point is disabled and exits before loading data or invoking training. A separate Phase 3 evaluator is not yet implemented. **No training, calibration, held-out inference, or benchmark has been run.** Automatic CI is the only validation being used at this stage.

## Gate to reopen the comparison

The NO-GO can become GO only when all of these are true:

- a shared corpus contains both candidate response texts and observed quality/cost labels;
- immutable row IDs and a reproducible, disjoint train/validation/test manifest are frozen;
- FrugalGPT score predictions are generated by a scorer trained without access to validation/test labels for those rows;
- both policy artifacts are trained/calibrated on disjoint train/validation partitions;
- both adapters execute on the exact same held-out query IDs;
- the evaluator charges escalation correctly and rejects any decision input sourced from held-out outcome labels;
- results, split manifest, artifact hashes, and exact upstream commits are stored for reproduction.

Until then, compare integration surfaces and runtime dependencies, not claimed policy quality. The present evidence supports that both modules are technically adaptable behind the contract; it does not establish which routing policy is better.