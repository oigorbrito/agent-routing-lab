# External trained-artifact reuse decision

**Status: audit decision; no training, calibration, held-out inference, or benchmark executed by this change.**

## Current Jules availability (2026-12-02)

Google's official [Jules Turndown announcement](https://jules.google/docs/changelog/2026-10-29) states that Jules became read-only on 2026-11-11 and will wind down on 2026-12-31. The repository's API smoke check authenticated successfully but did not find `oigorbrito/agent-routing-lab` among connected sources ([Actions run 46901491699](https://github.com/oigorbrito/agent-routing-lab/actions/runs/46901491699)). The [Sources API](https://jules.google/docs/api/reference/sources/) only lists/reads sources; repositories are connected through the Jules web interface.

Therefore, the previously selected Jules schedule is **not a currently verified or viable path for new training work**. Do not assume that a pre-existing scheduled task will still execute; inspect its status and outputs directly if one exists. The user has now authorized a second, fresh-training track alongside the artifact-reuse audit. Do not silently incur paid compute or provider inference costs without an explicit budget/provider confirmation. Phase 2 remains pending until compatible artifacts are delivered and validated.


## Parallel artifact-reuse and training tracks (user-approved, 2026-12-02)

The user has authorized **both** tracks to proceed in parallel:

1. **Reuse audit:** search for existing trained artifacts and accept them only after exact task, model-pair, upstream revision, input-feature, embedding revision, train/validation split, configuration and hash compatibility is proven.
2. **Fresh training:** prepare and execute a separate train-only workflow for any missing RouterBench-specific artifacts, using only the frozen train/validation partitions and manifest. Preserve native upstream training APIs and emit complete provenance and hashes.

The initial public-artifact search found candidates, but none is currently cleared for reuse:
- The pinned LRE upstream bundle is integration-compatible, but its recorded split counts differ from the frozen project split and its embedding config lacks the immutable revision used by this project; classify as integration-only.
- Public RouteLLM pretrained routers are trained for the GPT-4-1106-preview / Mixtral-8x7B pair, not this frozen model pair; classify as integration/reference only.
- Public LLMRouterBench reproduction results use a different benchmark workload and model pool; they are methodological references, not RouterBench Phase 2 artifacts.

Jules is read-only during its announced sunset period and is not the fresh-training execution route. The user has authorized the second track, but has not selected a paid provider or spending limit. Prepare a portable, reproducible train-only handoff and keep execution within already available, non-paid resources until a concrete execution environment is available. Do not start paid compute, provider inference, or training that incurs charges without an explicit budget/provider confirmation. Never use test rows for training or calibration. Phase 3 held-out evaluation remains separately gated.

## Decision order

1. Prefer an already-trained external artifact when its task, model pair, upstream revision, input features, embedding revision, training data/split provenance, configuration, and hashes are compatible with the frozen RouterBench workload.
2. If provenance is incomplete or any compatibility dimension differs, do not silently reuse it as a RouterBench-trained policy. Keep it as an integration/reference artifact.
3. The user's previously selected Jules (Google) workflow is currently unavailable for new work during the service's read-only sunset period. Do not silently select a paid provider or incur compute/inference charges. The user has authorized the fresh-training track in parallel with reuse auditing. Use the train-only entry point for missing artifacts in an available non-paid environment where feasible; explicit provider and budget confirmation is still required before paid compute or provider inference. The repository must accept externally produced artifacts with provenance and must not trigger paid training itself.
4. Phase 3 evaluation remains separate and requires explicit authorization.

## Audited artifacts

### LLM Routing Engine

The pinned upstream revision is `mangnit/llm-routing-engine@0e1bf796e1d9599d33776d5ae5d9f91931df5c88`. Its committed router/verifier weights are already used by the harness integration and CI composition path. This proves native loading/decision compatibility for that upstream artifact set.

**Reuse classification for the frozen RouterBench Phase 2 workload: NOT COMPATIBLE / INTEGRATION-ONLY.** The pinned upstream configs record 26,275 train / 2,924 validation / 7,298 test rows, while this repository's frozen, prompt-grouped corpus after the three invalid train-row exclusions is 26,266 / 2,925 / 7,303. The upstream training scripts use their own stratified split and do not emit immutable row-ID manifests. The configs identify `sentence-transformers/all-MiniLM-L6-v2` but record no immutable model revision; this experiment pins `119db08db89d1ebea18d6ca349f22ef21052e0d5`. These are concrete provenance mismatches, not merely missing paperwork. Keep the upstream weights for integration/CI only; do not reuse them as RouterBench Phase 2 artifacts. Regenerate RouterBench-specific LRE weights on the frozen train/validation partitions and pinned MiniLM snapshot through the already-authorized fresh train-only track, using a currently available non-paid execution environment where feasible. Paid compute requires explicit provider and budget confirmation. Jules is read-only during its announced sunset period.

### FrugalGPT

The official Stanford FrugalGPT upstream pin is `2b23e6acbd4b39f71912816640dcc59e45aa4b5e`. The official DataHolder `HEADLINES` v0.0.1 scorer/strategy bundle was provisioned and loaded by the native `LLMCascade.load()` / `get_completion()` gate (Actions run `46788839266`), with deterministic provider fixtures.

**Reuse classification for RouterBench Phase 2: NOT COMPATIBLE.** The pinned official upstream repository inventory contains task-specific data/config bundles for AGNEWS, COQA, HEADLINES, OVERRULING and SCIQ, but no RouterBench task/model-pool artifact. The provisioned DataHolder `HEADLINES` v0.0.1 bundle is task- and model-pool-specific to HEADLINES. It proves original-artifact bootstrap and native inference compatibility, but it is not a RouterBench scorer/strategy and must not be substituted for one. The upstream inventory audit is complete; producing a RouterBench-specific scorer/chain requires a separately approved external train-only workflow. The previously selected Jules workflow is currently unavailable for new work.

## Jules handoff contract

The repository-side train-only handoff contract applies to the fresh-training track the user has authorized. Use an available non-paid execution environment where feasible; confirm provider and budget before any paid compute. Jules was the user's prior selection, but it is currently read-only and unavailable for new work. The contract is:

- Use only the frozen train and validation partitions plus `routerbench-train-validation-manifest.json`; mount no test partition or full audit manifest.
- Use the dedicated `experiments/routerbench_train_only.py` entry point, pinned upstream commits, and pinned local MiniLM snapshot.
- Write artifacts to a fresh output directory and retain `provenance.json`, per-artifact hashes, source commits, dataset/split manifest hashes, model pair, embedding revision, seed and training/calibration configuration.
- Record whether each output was reused or newly produced. Never label upstream defaults or integration fixtures as RouterBench-trained weights.
- Do not run the legacy combined runner. Do not perform held-out inference or benchmark as part of the Jules training schedule.

The training schedule itself is not invoked by repository CI or by this documentation. Do not assume Jules will produce new artifacts during its read-only sunset period. Once compatible external artifacts are actually delivered, validate provenance and compatibility before wiring them into harness configuration. Phase 3 remains a separate gate.
