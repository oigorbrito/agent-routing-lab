# External trained-artifact reuse decision

**Status: audit decision; no training, calibration, held-out inference, or benchmark executed by this change.**

## Decision order

1. Prefer an already-trained external artifact when its task, model pair, upstream revision, input features, embedding revision, training data/split provenance, configuration, and hashes are compatible with the frozen RouterBench workload.
2. If provenance is incomplete or any compatibility dimension differs, do not silently reuse it as a RouterBench-trained policy. Keep it as an integration/reference artifact.
3. Only the missing RouterBench-specific artifacts may be produced by the user's externally scheduled Jules (Google) workflow. The repository must expose the train-only entry point and accept externally produced artifacts with provenance; it must not trigger training itself.
4. Phase 3 evaluation remains separate and requires explicit authorization.

## Audited artifacts

### LLM Routing Engine

The pinned upstream revision is `mangnit/llm-routing-engine@0e1bf796e1d9599d33776d5ae5d9f91931df5c88`. Its committed router/verifier weights are already used by the harness integration and CI composition path. This proves native loading/decision compatibility for that upstream artifact set.

**Reuse classification for the frozen RouterBench Phase 2 workload: NOT COMPATIBLE / INTEGRATION-ONLY.** The pinned upstream configs record 26,275 train / 2,924 validation / 7,298 test rows, while this repository's frozen, prompt-grouped corpus after the three invalid train-row exclusions is 26,266 / 2,925 / 7,303. The upstream training scripts use their own stratified split and do not emit immutable row-ID manifests. The configs identify `sentence-transformers/all-MiniLM-L6-v2` but record no immutable model revision; this experiment pins `119db08db89d1ebea18d6ca349f22ef21052e0d5`. These are concrete provenance mismatches, not merely missing paperwork. Keep the upstream weights for integration/CI only; do not reuse them as RouterBench Phase 2 artifacts. Regenerate RouterBench-specific LRE weights on the frozen train/validation partitions and pinned MiniLM snapshot through the user-selected external Jules schedule.

### FrugalGPT

The official Stanford FrugalGPT upstream pin is `2b23e6acbd4b39f71912816640dcc59e45aa4b5e`. The official DataHolder `HEADLINES` v0.0.1 scorer/strategy bundle was provisioned and loaded by the native `LLMCascade.load()` / `get_completion()` gate (Actions run `46788839266`), with deterministic provider fixtures.

**Reuse classification for RouterBench Phase 2: NOT COMPATIBLE.** The pinned official upstream repository inventory contains task-specific data/config bundles for AGNEWS, COQA, HEADLINES, OVERRULING and SCIQ, but no RouterBench task/model-pool artifact. The provisioned DataHolder `HEADLINES` v0.0.1 bundle is task- and model-pool-specific to HEADLINES. It proves original-artifact bootstrap and native inference compatibility, but it is not a RouterBench scorer/strategy and must not be substituted for one. The upstream inventory audit is complete; producing a RouterBench-specific scorer/chain still requires the user-selected external Jules train-only workflow.

## Jules handoff contract

The Jules schedule is the external execution mechanism selected by the user. The repository-side contract is:

- Use only the frozen train and validation partitions plus `routerbench-train-validation-manifest.json`; mount no test partition or full audit manifest.
- Use the dedicated `experiments/routerbench_train_only.py` entry point, pinned upstream commits, and pinned local MiniLM snapshot.
- Write artifacts to a fresh output directory and retain `provenance.json`, per-artifact hashes, source commits, dataset/split manifest hashes, model pair, embedding revision, seed and training/calibration configuration.
- Record whether each output was reused or newly produced. Never label upstream defaults or integration fixtures as RouterBench-trained weights.
- Do not run the legacy combined runner. Do not perform held-out inference or benchmark as part of the Jules training schedule.

The training schedule itself is not invoked by repository CI or by this documentation. Once Jules has produced artifacts, validate provenance and compatibility before wiring them into harness configuration. Phase 3 remains a separate gate.
