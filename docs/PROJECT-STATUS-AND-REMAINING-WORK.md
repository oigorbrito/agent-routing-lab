# Project status and remaining work

**Snapshot:** 2026-12-02  
**Repository:** `oigorbrito/agent-routing-lab`  
**Purpose:** durable status record supporting the canonical [project roadmap](ROADMAP.md).

This document distinguishes code that exists, code proposed on open pull requests, work awaiting trained artifacts, empirical evaluation, and production readiness. These are different acceptance gates and must not be conflated.

## Executive status

| Area | Status | What this means |
|---|---|---|
| Phase 1 — harness assembly | **Complete for initial supported scope** | The generic harness and the selected native LRE and FrugalGPT paths are assembled. This is not a performance claim. |
| Phase 2 — RouterBench training/artifacts | **In progress; artifacts not yet validated** | A train/calibration workflow is running. No validated artifact package is confirmed in this snapshot. |
| Phase 3 — comparative benchmark | **Not started; gated** | Held-out evaluation requires validated Phase 2 artifacts and explicit user authorization. |
| Reliability / recovery | **Design baselined; implementation PRs open** | Pure decision/classification primitives are proposed, not yet merged or proven operational. |
| Post-MVP | **Incomplete** | Generated-answer quality, orchestration, recovery execution, fault injection and broader observability remain. |
| Production readiness | **Not complete** | Security, deployment, monitoring, cost controls and runbooks remain to be implemented and exercised. |

## What is already in the harness

The supported initial scope includes:
- Common adapter contract, generic CascadeEngine, registry/configuration and CLI.
- LLM Routing Engine native strategy integration, preserving its RouterGate and VerifierGate decision modules.
- FrugalGPT native cascade integration as a separate execution path, preserving its native chain/scoring policy.
- Normalized request/response envelope, explicit dependency injection and lifecycle ownership.
- Offline evaluator and HarnessResponse run-record normalization, with synthetic tests in merged PR #12. The evaluator distinguishes observed provider-call cost from historical candidate reference quality and explicitly does **not** measure generated-answer quality.
- Pinned upstream versions and integration boundaries documented in the module freeze.

The integrations are selective. They do not mean that entire upstream repositories or every feature have been ported. RouteLLM remains a deferred challenger; RouterBench and LLMRouterBench are data/evidence sources, not runtime adapters; Haystack is a contract-design reference only.

## Phase 2 — training and artifact preparation

The training boundary is deliberately train/validation-only:
- Immutable train, validation and test partitions and SHA-256 manifests are provisioned separately.
- The train-only entry point does not accept a test path and validates inputs before importing training stacks.
- The legacy combined runner is disabled and fails closed.
- The pinned corpus audit excluded three incomplete weak-model-answer rows from train by immutable ID; validation and test rows were unchanged.
- Existing public artifacts reviewed so far are not proven compatible with this exact RouterBench split, model pair, upstream revisions and embedding revision. They are integration/methodology references, not accepted RouterBench artifacts.

**Execution snapshot:** GitHub Actions run [46920349972](https://github.com/oigorbrito/agent-routing-lab/actions/runs/46920349972) was executing the Phase 2 train/calibration job on 2026-12-02. At the last recorded inspection, setup, data extraction, pinned checkout, CPU dependency setup, manifest/pin verification and FrugalGPT import preflight had passed; training/calibration was still running. Artifact hash validation and package upload had not completed. Re-check the run and artifact before changing this status.

No paid provider or compute use is authorized without explicit provider and budget confirmation. Jules is read-only during its announced sunset period and must not be treated as an available new training route. The lack of external training capacity is a scoped blocker only: it must not stop independent offline code, tests or documentation.

**Phase 2 exit evidence required:** successful training/calibration; complete artifact provenance; source/model/embedding/scorer versions; exact train/validation manifest; configuration; per-file hashes; successful fail-closed artifact validation; and explicit harness injection. A successful job alone is not sufficient if its artifact package is missing or fails validation.

## Phase 3 — comparative benchmark

Phase 3 remains gated and has not been run. It requires:
1. Phase 1 harness assembly accepted.
2. Phase 2 RouterBench-specific artifacts validated and injected.
3. Evaluation configuration and protocol frozen.
4. Explicit user authorization to use the held-out partition.

Only then may the assembled LRE path, native FrugalGPT path and agreed baselines be compared on identical held-out inputs with cost/quality accounting, traces and provenance. Do not use held-out data for training, calibration, metric tuning or development feedback.

## Reliability implementation in open PRs

The following PRs were open and unmerged at the time of this snapshot. Re-fetch their current heads, CI checks and review state before acting.

| PR | Scope | Implemented on branch | Not implemented / acceptance limitation |
|---|---|---|---|
| [#21 — dependency-aware parallelism gate](https://github.com/oigorbrito/agent-routing-lab/pull/21) | Assess whether a set of work units can safely form a parallel layer | Pure planner types and assessment for duplicate/invalid metadata, unresolved dependencies and read/write or write/write conflicts; read/read sharing allowed; eight synthetic tests. | No actual dispatch, locks, cancellation, agent creation or merge execution. Full repository test suite not confirmed. |
| [#22 — reversibility-aware compensation policy](https://github.com/oigorbrito/agent-routing-lab/pull/22) | Decide whether compensation/retry is permissible | Pure fail-closed decision primitive across reversibility classes R0–R3, requiring evidence and explicit authorization for compensable actions; six synthetic tests. | Does not execute rollback, compensation, retry or file writes. |
| [#23 — transaction interruption reconciliation](https://github.com/oigorbrito/agent-routing-lab/pull/23) | Classify interrupted/inconsistent delegated writes | Pure classifier for journal event order, write observation, version lineage, writer identity and delegated ownership; recovery fault scenarios added to tests. | Does not resume work, mutate journal/files or execute compensation. Branch is stacked on the compensation-policy branch; validate dependency order. |

An isolated smoke matrix previously exercised ten classifier scenarios, but it was not a run of the repository's full test suite and is not CI evidence. These branches must not be described as merged or as capabilities available on `main` until review, current-head CI and merge gates are satisfied.

## Remaining code and validation

### Required to close the current MVP / artifact gate
- Finish Phase 2 training/calibration without using held-out rows.
- Validate the produced package, provenance and every file hash.
- Inject validated artifacts into explicit harness configuration.
- Run offline repository tests and relevant CI on the exact candidate commits.

### Post-MVP reliability
- Actual safe scheduling/dispatch, bounded concurrency, resource/lock ownership, cancellation propagation and cleanup.
- Durable transaction journal, idempotent operation identity, checkpoints and reconciliation workflow.
- Controlled fault-injection tests using the actual repository implementation, including dirty workspaces, human edits, delegated writes and interrupted operations.
- Verify primary research sources and archive exact versions/methods before treating reported numerical findings as established evidence.
- Keep automatic rollback conservative; decision primitives must not silently become execution authority.

### Evaluation quality
- Add a separately specified generated-answer quality evaluator. Historical RouterBench candidate outcomes are not a substitute for measuring the answer produced by a harness run.
- Record evaluator/model/version provenance, calibration and uncertainty.
- Keep synthetic fixtures for implementation tests; do not run against held-out rows before Phase 3 authorization.

### Operational / production layer
- Structured traces and logs for routing, verification, provider calls, budgets, retries, cancellation and recovery decisions.
- Surface native FrugalGPT score/stop internals only if the pinned upstream API exposes them without changing decision semantics; current FrugalGPT trace scope is native model calls only.
- Authentication and secret handling, provider rate limits, retry budgets, cost ceilings, health checks, deployment packaging, monitoring/alerts, retention/privacy policy, incident procedures and operational runbooks.
- Define operational ownership and recovery escalation before any production-readiness claim.

## Completion reports to publish at their gates

1. **MVP completion report** — supported paths, upstream pins, artifact hashes, install/run instructions, offline test results and known limitations.
2. **Empirical validation report** — frozen protocol, datasets/splits, model pool, artifact provenance, cost/quality metrics, uncertainty and reproducible traces. Requires validated Phase 2 artifacts and an authorized, completed Phase 3.
3. **Post-MVP readiness report** — recovery, concurrency, generated-answer quality, observability and fault-injection evidence, clearly separating implemented from deferred capabilities.
4. **Production readiness report** — deployment, security, reliability, cost controls, monitoring, operational ownership and runbooks, only after implementation and exercises.

## Working rules

- Continue independent engineering while external artifacts are pending; block only work that actually consumes those artifacts.
- Keep CI offline by default. Paid APIs, provider inference, paid compute and training quotas must be opt-in and budget-authorized.
- Keep the order: harness → training/artifacts → authorized benchmark. Do not skip gates.
- Do not use held-out/test data for training, calibration or iterative tuning.
- Do not merge PRs without explicit authorization.
- Report evidence precisely: a narrow green CI job proves only its tested scope; synthetic tests do not establish production safety; training completion is not a benchmark; evaluator implementation is not empirical evaluation.


---

## Live status update — 2026-12-02 (after snapshot)

This dated update supersedes the execution and reliability statuses recorded in the historical snapshot above. The original snapshot is intentionally retained unchanged for audit history.

### Phase 2 — RouterBench training execution

GitHub Actions run [46920349972](https://github.com/oigorbrito/agent-routing-lab/actions/runs/46920349972), workflow `RouterBench Phase 2 train-only artifact build`, ended with **`completed / cancelled`** on attempt 2. The user manually cancelled the run after confirming that repeating the same CPU training configuration was not viable.

- Attempt 1 had reached approximately 1,918 / 21,016 training iterations (about 9.1%) before it was cancelled at the six-hour job limit.
- Attempt 2 reached 234 / 21,016 iterations (about 1.1%) before manual cancellation. Its observed iteration rate was approximately 9.2 seconds per iteration, implying roughly 54 hours for that training loop alone; this is an estimate from the observed rate, not a completed runtime measurement.
- Setup, train/validation extraction, pinned upstream checkout, CPU dependency installation, train/validation manifest verification and native FrugalGPT import preflight passed in attempt 2.
- The training/calibration step was cancelled. Cache cleanup, provenance/hash validation and artifact upload were skipped.
- The run published **no artifacts**. No trained RouterBench package is accepted or available for harness injection.

**Conclusion:** Phase 2 training/calibration and artifact validation remain incomplete. Do not repeat the same configuration. Before another run, redesign the execution as resumable/checkpointed work or otherwise establish a feasible non-paid compute plan. Any paid provider or compute still requires explicit provider and budget authorization. The train-only boundary remains in force; no held-out/test data was used by this run.

### Reliability PRs — integrated on main

The following implementation PRs are merged and present on `main`:

| PR | Merge commit | Scope now present on main | Remaining boundary |
|---|---|---|---|
| [#21 — dependency-aware parallelism gate](https://github.com/oigorbrito/agent-routing-lab/pull/21) | `0de15d3` | Pure dependency/conflict planner and synthetic tests. | No dispatch, locks, cancellation, agent creation or merge execution. |
| [#22 — reversibility-aware compensation policy](https://github.com/oigorbrito/agent-routing-lab/pull/22) | `92d7a83` | Pure fail-closed compensation/retry decision primitive. | No rollback/compensation/retry executor or file writes. `safe_to_apply` is true only for a `merged` plan. The compensator registry is caller-supplied and must be trusted; the executor still lacks an atomic version comparison before an `agent_change_only` write. |
| [#23 — transaction interruption reconciliation](https://github.com/oigorbrito/agent-routing-lab/pull/23) | `536d3fc` | Pure interruption/journal observation classifier and deterministic synthetic tests. | `observation_complete=True` is a trusted caller contract, not independent proof. Reliable write discovery, delegated-write enumeration and current-version discovery are not implemented. The classifier does not resume work or execute compensation. |

These merges establish the listed decision/classification code on `main`; they do not establish operational recovery, safe concurrent execution or production readiness.

### PR #25 — portable Phase 2 handoff and artifact loader

[PR #25](https://github.com/oigorbrito/agent-routing-lab/pull/25) is **OPEN, non-draft, not merged**, at head `3b241f5`, with the three required CI jobs green at that head. Its branch contains:
- a portable train/validation-only handoff builder and hash/file-set verification;
- a loader that exposes artifacts only after Phase 2 artifact validation and checks calibrated LRE configuration values;
- synthetic-fixture tests and handoff documentation.

This is implementation on the PR branch only. It does not mean RouterBench training artifacts exist, have been validated, or are injected into the harness. No merge is authorized by this status update.

### Phase 3

Comparative held-out evaluation remains **not started and blocked**. It requires validated RouterBench-specific Phase 2 artifacts, frozen evaluation configuration and separate explicit user authorization. No test/held-out rows may be used for training, calibration, tuning or development feedback.

### Current execution rule

Keep independent offline engineering and documentation moving. Do not restart the same CPU training job, incur paid compute/provider charges without explicit approval, or treat a green workflow setup/preflight as artifact completion. Do not merge PR #24 or #25 without separate explicit authorization.


---

## Live status update — 2026-12-02 (after PR #27)

This update supersedes earlier live-status statements in this report where they conflict. The dated historical snapshot above is retained for audit context.

### Verified repository state

- PR #21 — merged into `main` (merge commit `0de15d3`).
- PR #22 — merged into `main` (merge commit `92d7a83`).
- PR #23 — merged into `main` (merge commit `536d3fc`).
- PR #25 — merged into `main` (merge commit `c9b21592945c9cb43d8c61879962b3f77c5f6bc3`). Its portable train/validation handoff and artifact loader are present; this does not mean trained RouterBench artifacts exist.
- PR #26 — closed without merge; superseded by isolated PR #27.
- PR #27 — merged into `main` (merge commit `cdbaa4c15574296a461775b37394bd6cbfddd1ec`). It adds synthetic recovery/three-way-merge invariant tests only.
- PR #24 — remains open and unmerged. Its branch is being refreshed against the newer `main`; it must not be merged until the updated diff and CI are reviewed.

### Phase 2 and Phase 3

The Phase 2 train-only workflow run `46920349972` was cancelled on attempt 2 after the CPU training loop proved impractical at the observed rate. Attempt 1 reached about 1,918/21,016 iterations; attempt 2 reached 234/21,016. Provenance/hash validation and artifact upload were skipped, and no artifact was published. Do not repeat the same configuration. Redesign as resumable/checkpointed work or use a feasible already-available non-paid compute path. Paid compute/provider use still requires explicit provider and budget approval.

Phase 3 remains not started and blocked. No held-out/test evaluation is authorized or implied by the PR merges. Keep test data out of training, calibration, tuning and development feedback.

### Reliability boundary

PRs #21–23 provide decision/classification primitives; PR #27 adds synthetic invariants. These do not implement production dispatch, atomic write authorization, durable recovery execution, or operational rollback. The trust assumptions documented for caller-supplied compensation registries and observation completeness remain in force.

### Current sequencing

Continue independent offline engineering and documentation. Keep the fixed order: harness → Phase 2 training/artifact validation → separately authorized held-out benchmark. No paid costs and no PR merge without the required explicit authorization.


---

## Live status update — 2026-12-03 (after PR #28 refresh)

This update supersedes earlier live-status statements above where they conflict; earlier dated entries remain as audit history.

### Verified pull-request state

- PRs #21, #22 and #23 are merged into `main`; their decision/classification limitations remain as documented above.
- PR #25 is merged into `main` (merge commit `c9b21592945c9cb43d8c61879962b3f77c5f6bc3`); its handoff/loader does not create or imply trained RouterBench artifacts.
- PR #26 is closed without merge; PR #27 is merged into `main` (merge commit `cdbaa4c15574296a461775b37394bd6cbfddd1ec`).
- PR #24 is closed without merge and superseded by PR #28; it was not merged.
- PR #28 is the clean documentation replacement: [docs: record project status and remaining work](https://github.com/oigorbrito/agent-routing-lab/pull/28). Its initial head `6e1eee7d6d5eecee8a802c38ef1a336e610e0c7d` contained exactly two documentation files and passed all three CI jobs (verify, frugalgpt-live and llm-routing-engine-live). A review then found stale historical-status wording in the live section; this update corrects that record. Re-check the PR's latest head and CI after this commit before merge.

### Phase 2 and Phase 3

Phase 2 training/calibration remains incomplete. Run `46920349972` was cancelled on attempt 2; no artifact was published, and provenance/hash validation and artifact upload were skipped. Do not repeat the same CPU configuration. Redesign as resumable/checkpointed work or use a feasible non-paid compute path. Paid compute/provider use requires explicit provider and budget approval.

Phase 3 remains not started and blocked pending validated RouterBench-specific Phase 2 artifacts, frozen evaluation configuration and separate explicit user authorization. Keep held-out/test data out of training, calibration, tuning and development feedback.

### Current sequencing

Continue independent offline engineering and documentation. Preserve the order harness → Phase 2 training/artifact validation → separately authorized held-out benchmark. No paid costs and no PR merge without the required explicit authorization.


---

## Live status update — 2026-12-03 (after RouterBench Phase 2 Run #5)

This update supersedes earlier Phase 2 execution statuses above where they conflict; earlier entries remain as audit history.

### Phase 2 — training, calibration and artifact validation

- PR #33 was merged into `main` at `10136fd5e423c2b7e247e928b684c9cd675da6f6`; its three required CI jobs passed before merge.
- Workflow [Run #5](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47152552477) completed successfully on CPU-only `ubuntu-latest`; the single training job and all 14 steps passed in approximately 2 h 53 min.
- The run used seed 42 and a 0.95 validation quality-retention target. It extracted only train/validation inputs (26,266 / 2,925 rows); the log explicitly states that the test partition was not extracted.
- Native LRE router and verifier training, FrugalGPT's two native DistilBERT scorer trainings, and validation-only calibration completed. Both FrugalGPT scorers beat the required validation ROC-AUC and Brier-skill baselines. LRE router/cascade validation qualities and the FrugalGPT policy cleared their configured 95% quality floors; FrugalGPT expected cost remained within its calibrated budget.
- Artifact [`routerbench-phase2-trained-artifacts`](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47152552477/artifacts/15764298228) was uploaded (artifact ID `15764298228`, about 495 MB). The fail-closed validator returned `status=valid`, schema v2, 12 files, all hashes verified, and `held_out_test_access=false`. All 12 internal file hashes were independently recomputed from the downloaded package and matched the manifest.
- Build-provenance attestation was created: [attestation #75977158](https://github.com/oigorbrito/agent-routing-lab/attestations/75977158). Artifact ZIP SHA-256: `e6de2225849de3dc26e0e2019090284de91308aa462481a8501b0bc5f6a6c0c2`.

**Conclusion:** Phase 2 training/calibration and artifact production/validation are complete. This is not a held-out benchmark and does not establish generated-answer quality.

### Remaining integration boundary

The artifact validator checks provenance, calibration gates, package structure and hashes; it does not load weights or run inference. `harness.artifacts.load_phase2_package` validates and exposes paths/calibrated values, but its current tests use synthetic packages. The FrugalGPT native-cascade bootstrap and provider bindings remain explicit deployment work. The final package does not contain the MiniLM snapshot itself; deployment must supply the exact pinned embedding snapshot and inject query/answer embedders. A real-package loader/integration smoke test is still outstanding.

The Actions artifact has a one-day retention period and is scheduled to expire at `2026-12-04T19:29:18Z`; preserve it outside Actions retention before that deadline if it is needed later.

### Phase 3

Phase 3 remains not started and blocked pending a frozen evaluation protocol and separate explicit user authorization. Do not access held-out/test rows for training, calibration, tuning or development feedback.

See [Phase 2 Run #5 results](PHASE2-RUN-5-RESULTS.md) for detailed metrics, pins, hashes and caveats.
