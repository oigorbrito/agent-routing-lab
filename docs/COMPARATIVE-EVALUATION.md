# Comparative evaluation: FrugalGPT vs LLM Routing Engine

**Current decision: NO-GO for publishing a comparative result; conditional GO for a local, non-redistributable prototype once dataset-use rights are clarified.**

The earlier methodological concern has been narrowed. A shared source with prompts, per-model response text, observed quality, and cost does exist: RouterBench 0-shot. The pinned LLM Routing Engine code already reads its weak-model `|model_response` column. The remaining work is no longer to find a common corpus; it is to build the FrugalGPT scorer/calibration path correctly and resolve the dataset's missing licence declaration before treating the benchmark as publishable or redistributing artifacts.

## Evidence and scope

| Item | Evidence |
|---|---|
| Shared corpus | `withmartian/routerbench`, `routerbench_0shot.pkl`; described as 30k+ prompts, responses from 11 models, estimated costs, and performance scores |
| Data fields used by LLM Routing Engine | `routing/data.py` reads `prompt`, model quality columns, and `<model>|total_cost`; `scripts/train_verifier.py::extract_weak_answers` reads `<model>|model_response` |
| FrugalGPT scorer | Pinned `Score` implementation trains DistilBERT on query/answer text and binary labels; default training is 8 epochs, with an internal random train/validation split |
| FrugalGPT chain | `LLMChain.predict` consumes per-model answer maps, costs, and predicted scores; its native optimizer uses loss, cumulative cost, and score-derived distance matrices |
| Dataset rights | RouterBench's Hugging Face card does not declare a licence, and no top-level dataset licence file is listed. The MIT licence of the separate RouterBench *code* repository does not grant rights to the dataset or model responses. |

Sources:
- RouterBench dataset card: https://huggingface.co/datasets/withmartian/routerbench
- RouterBench dataset files: https://huggingface.co/datasets/withmartian/routerbench/tree/main
- RouterBench code repository: https://github.com/withmartian/routerbench
- FrugalGPT pinned source: https://github.com/stanford-futuredata/FrugalGPT/tree/2b23e6acbd4b39f71912816640dcc59e45aa4b5e
- LLM Routing Engine pinned source: https://github.com/mangnit/llm-routing-engine/tree/0e1bf796e1d9599d33776d5ae5d9f91931df5c88

## Corrected technical assessment

The earlier statement that the shared corpus did not contain candidate answers was too broad. RouterBench 0-shot includes per-model response columns; the LLM Routing Engine's own verifier training code extracts them. The dataset therefore appears technically suitable for a shared offline evaluation of a fixed model pair.

The policies still require different *predicted* decision inputs, trained without access to held-out outcomes:

- **FrugalGPT:** train its native DistilBERT scorer on training-partition prompt/response pairs and binary acceptability labels derived from training-partition quality (predeclare the threshold, e.g. quality >= 0.5). Generate predicted probabilities for both candidate responses. On validation only, build the native optimizer matrices: loss = 1 - observed quality, cumulative cost = the actual sequential cost, and distance = 1 - predicted score. Calibrate chain order/thresholds with the pinned native optimizer, then execute the pinned `LLMChain.predict`. Do not call `LLMChain.train` unchanged: its `service.utils.evaluate_batch` expects FrugalGPT's task-specific answer/gold JSON format (including fields such as `answer` and `supporting_facts`), which is not RouterBench's numeric outcome schema.
- **LLM Routing Engine:** train the router and verifier using the same train/validation/test row split. Its native router learns prompt-level preference; its verifier learns whether the weak answer is acceptable from prompt/answer embeddings. Calibrate joint (alpha, tau) on validation only.
- **Evaluator:** evaluate both frozen policies on identical test row IDs and score the selected recorded responses against the same observed quality/cost columns. A cascade that escalates must pay for both weak and strong calls. Never feed observed test quality or cost into either policy's decision inputs.

A common dataset and common outcome metric make the *policy outcomes* comparable; they do not make the learned internal scores interchangeable. FrugalGPT's default scorer is a binary classifier, while the LLM Routing Engine verifier is trained against clipped soft quality targets. Record this distinction and report scorer discrimination/calibration separately from policy quality/cost.

## Required protocol

1. Freeze the RouterBench 0-shot file revision and its SHA-256; record the source row identity and stable row IDs.
2. Select one weak/strong model pair present with complete response, quality, and cost fields.
3. Create one deterministic train/validation/test split, stratified by `eval_name`; publish the split manifest (IDs only) and seed.
4. Train FrugalGPT scorer(s) and LLM Routing Engine router/verifier on train only. Any internal scorer validation must remain inside train.
5. Generate out-of-sample validation predictions and calibrate FrugalGPT chain parameters and LLM Routing Engine's joint gates on validation only.
6. Freeze and hash all checkpoints/configuration. Evaluate once on test.
7. Report mean quality, mean cost/query, strong-tier fraction, escalation fraction, scorer AUC/calibration, and cost-quality Pareto points. Report latency separately; offline replay does not establish provider latency.
8. Include always-weak, always-strong, random, and pair-oracle baselines. Oracle is an upper bound, not a deployable policy.

## Dataset/licensing gate

**Do not commit RouterBench rows, model responses, derived response corpora, or trained scorer weights to this repository while the dataset licence is unresolved.** The public dataset card describes the contents but does not declare a licence. The separate RouterBench code repository's MIT licence is not evidence that the dataset itself is MIT-licensed. A local experiment is technically possible, but this repository should not imply permission to redistribute the data or derived artifacts.

Before a reproducible public benchmark is released, obtain explicit dataset-use/redistribution terms from the dataset owner or replace RouterBench with a corpus whose prompts, responses, and labels have compatible documented licences. If proceeding locally before clarification, keep data and generated artifacts outside Git and clearly label the run as non-redistributable and licence-unverified.

## Remaining implementation gate

A comparison becomes GO only after all of the following are demonstrated:

- the dataset-use rights are documented for the intended use;
- response extraction and quality/cost alignment are verified for every selected row and both models;
- FrugalGPT's scorer is trained only on train rows and its predicted scores are used for decisions;
- both native policies are calibrated on validation and frozen before test;
- both execute on the exact same held-out row IDs;
- the evaluator rejects outcome leakage and charges full cost on escalation;
- split manifest, artifact hashes, upstream commits, environment, and results are reproducible.

Until then, the defensible conclusion is **technical feasibility established, comparative result not yet established**. The current adapters prove the named native decision operations run; they do not establish a winner or production readiness.
