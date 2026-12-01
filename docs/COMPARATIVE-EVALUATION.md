# Comparative evaluation: FrugalGPT vs LLM Routing Engine

**Current decision: local personal benchmark runner implemented; end-to-end execution pending. No comparative result has been produced yet.**

The user has authorized use of RouterBench for personal, local experimentation. This is an operational choice for this experiment, not a statement about the dataset's legal licence. Keep the dataset, checkpoints, embeddings, split manifest, and result files local; do not commit or redistribute them.

## Shared dataset and pinned inputs

RouterBench 0-shot contains prompts, response text for 11 models, observed quality scores, and estimated per-response costs. The pinned file is:

- Dataset: `withmartian/routerbench/routerbench_0shot.pkl`
- Dataset revision: `a5cc682e4a49d53186b0e3a89ba1d2b629d4f250`
- File SHA-256: `ba4f77f19517610a707c374e99322d7750c30fc4ae7ff5527888595a1e65d36d`
- File size: approximately 99.6 MB compressed; pandas may expand it substantially in memory.

Pinned upstream code:
- FrugalGPT: `stanford-futuredata/FrugalGPT@2b23e6acbd4b39f71912816640dcc59e45aa4b5e`
- LLM Routing Engine: `mangnit/llm-routing-engine@0e1bf796e1d9599d33776d5ae5d9f91931df5c88`

The LLM Routing Engine's own verifier training code reads the weak model's `|model_response` column. The dataset is therefore suitable for a shared offline replay of a fixed pair, subject to successful local schema and row-alignment checks.

## What the local runner does

`experiments/routerbench_personal_compare.py` is an opt-in, local-only experiment. It is not part of ordinary CI and does not commit data or artifacts.

1. Verifies the dataset SHA-256 before unpickling the known RouterBench file, then validates the selected model pair and response columns before launching expensive upstream training. Invalid hints fail early instead of triggering LRE's silent fallback pair.
2. Uses the pinned LRE data loader and pair filtering semantics; retains only the two selected response columns to reduce memory use.
3. Reproduces the LRE's deterministic two-stage split stratified by `eval_name`, using the same seed for both upstream trainers. It writes row IDs to a local split manifest.
4. Trains one native FrugalGPT DistilBERT `Score` classifier per candidate using only training rows. Its internal validation split is carved out of training rows. The acceptability target is fixed at observed quality >= 0.5, matching LRE's verifier binarization.
5. Trains the pinned LRE router and verifier using their own upstream training scripts on the same split.
6. Calibrates FrugalGPT's native optimizer on validation outcomes, using predicted scores as decision inputs. It then executes native `LLMChain.predict` on validation and test.
7. Executes LRE's native router/verifier artifacts and cascade evaluator on the exact same held-out test row IDs.
8. Reports mean quality, mean cost/query, strong-tier fraction, escalation fraction, always-weak/always-strong baselines, a random 50/50 mixture, and a pair-oracle upper bound.

FrugalGPT's upstream trainer writes to relative `scorer_location/` and `logs/` paths; the runner changes into a separate per-scorer run directory during training so these outputs do not pollute the repository or collide between candidates.

The runner constrains FrugalGPT to the weak-then-strong chain order so that it is comparable to LRE's weak-first cascade. It does not claim to benchmark FrugalGPT's full permutation search or provider latency. FrugalGPT's task-specific `LLMChain.train` helper is not called unchanged because its evaluator expects task-specific QA gold JSON (including supporting-facts fields), not RouterBench's numeric outcome schema. Instead, the runner constructs the native optimizer's reward, cumulative-cost, and score-distance matrices from RouterBench, then uses the native optimizer and native chain prediction operation.

## Running locally

Use dedicated Python 3.11 environments with dependencies compatible with both pinned upstreams. The training run is compute-intensive: it trains two DistilBERT scorers plus the LRE router/verifier and may download model weights for Transformers and Sentence Transformers.

Install the Hugging Face CLI if needed, create the local checkout directory, and download the exact dataset revision:

```bash
python -m pip install -U huggingface_hub
mkdir -p upstream
```

```bash
hf download withmartian/routerbench routerbench_0shot.pkl \
  --repo-type dataset \
  --revision a5cc682e4a49d53186b0e3a89ba1d2b629d4f250 \
  --local-dir data
```

Check out the pinned upstream sources:

```bash
git clone https://github.com/stanford-futuredata/FrugalGPT upstream/FrugalGPT
git -C upstream/FrugalGPT checkout 2b23e6acbd4b39f71912816640dcc59e45aa4b5e

git clone https://github.com/mangnit/llm-routing-engine upstream/llm-routing-engine
git -C upstream/llm-routing-engine checkout 0e1bf796e1d9599d33776d5ae5d9f91931df5c88
```

Install the upstream dependencies in a compatible environment, then run from the repository root:

```bash
python experiments/routerbench_personal_compare.py \
  --data-dir data \
  --frugalgpt-src upstream/FrugalGPT/src \
  --lre-root upstream/llm-routing-engine \
  --weak mistral-7b \
  --strong gpt-4
```

Outputs are written under `runs/routerbench-personal/`; data, runs, artifacts, and caches are git-ignored. The dataset must match the pinned SHA-256 or the script stops before unpickling. Only use the official pinned dataset file: pickle deserialization is unsafe for arbitrary files.

## Methodological safeguards and limitations

- Observed quality/cost outcomes are never passed to either policy as decision inputs for validation/test rows.
- FrugalGPT scorers are trained only on train rows; its scorer's internal validation is also drawn only from train.
- Both policies use the same train/validation/test IDs. Thresholds are selected on validation; test is reserved for final evaluation.
- A weak-first escalation charges weak plus strong cost. The LRE cascade evaluator explicitly accounts for this; FrugalGPT's native chain cost accumulation does as well.
- FrugalGPT's default scorer is a binary classifier, while LRE's verifier is trained against clipped soft quality targets. These internal scores are not directly comparable; compare final policy outcomes, not raw score values.
- Random 50/50 is an expectation for a query-independent mixture. Pair-oracle uses test outcomes to select the better response and is an unattainable upper bound.
- Cached replay does not measure provider latency or live service reliability.
- The script's full training path has not yet been executed in this hosted environment because the dataset download endpoint is not reachable from the runner. The pinned file hash and source schema are documented, but the first successful local run must still verify runtime compatibility, memory, and output integrity before any result is accepted.

## Decision gate

A comparative result is acceptable only if the local run completes and records:

- exact dataset hash, upstream commits, selected model IDs, and split manifest;
- successful scorer/router/verifier training with no train/test overlap;
- frozen validation-selected policies;
- matching held-out row IDs and finite outcomes;
- correctly accounted escalation costs;
- local result JSON and checkpoint files.

Until that run completes, the status remains **benchmark implemented, result pending**. No winner is claimed.
