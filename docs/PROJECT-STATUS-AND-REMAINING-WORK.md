# Project status and remaining work

**Snapshot:** 2026-12-04  
**Repository:** `oigorbrito/agent-routing-lab`  
**Purpose:** durable status record supporting the canonical [project roadmap](ROADMAP.md).

This document distinguishes code that exists, code proposed on open pull requests, work awaiting trained artifacts, empirical evaluation, and production readiness. These are different acceptance gates and must not be conflated.


> **Consolidation update — 2026-12-04 (Block 1):** PRs #35, #48, #40, #41 and #47 are merged into `main`. PR #34 is closed as superseded. PR #42 and issue #38 remain open as optional future work. The section at the end of this file is the authoritative current state. The paragraph below describes PR #35 before its merge and is kept as history.
>
> **Earlier update — 2026-12-04:** Phase 2 training artifacts are validated, provenance-pinned and hash-verified. PR #35, verified at commit `49bdb5b1bc132c779b22d33e1568e97ebccea2ea`, adds native offline provisioning/execution plus provider-neutral, fail-closed configuration. Verification run [47402319192](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47402319192) passed all four jobs (`verify`, `phase2-lre-native-smoke`, `llm-routing-engine-live`, `frugalgpt-live`); operational run [47402319356](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47402319356) passed `native-phase2-frugalgpt` and `native-phase2-lre`. The live-provider settings default off; tests validate opt-in, external secret reference, budget/call/timeout values, and missing/invalid configuration. This is not a provider implementation and does not itself enforce per-call spend. PR #35 remains open and unmerged. No live provider calls, paid inference, or held-out/test access occurred.

## Executive status

| Area | Status | What this means |
|---|---|---|
| Phase 1 — harness assembly | **Complete for initial supported scope** | The generic harness and the selected native LRE and FrugalGPT paths are assembled. This is not a performance claim. |
| Phase 2 — RouterBench training/artifacts/runtime bootstrap | **Validated for offline scope; PR #35 merged** | Train/validation artifacts validated and hash-verified; native FrugalGPT and LRE offline paths pass CI. Provider-neutral live config is added but no provider client or live call exists. |
| Phase 3 — comparative benchmark | **Not started; gated** | Held-out evaluation requires separate explicit authorization; no held-out/test rows used. |
| Reliability / recovery | **Design baselined; implementation PRs open** | Pure decision/classification primitives are proposed, not yet merged or proven operational. |
| Post-MVP | **Incomplete** | Generated-answer quality, orchestration, recovery execution, fault injection and broader observability remain. |
| Production readiness | **Not complete** | Provider SDK/client, per-call cost enforcement, hosted serving, auth, rate limits, retries, monitoring and SLO exercises remain. |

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

## Live status update — 2026-12-03 (Phase 2 operational bootstrap)

This section supersedes earlier dated status statements above where they conflict; historical snapshots remain for audit context.

### Phase 2 — artifact package validated; offline runtime accepted; training-log evidence archived

The train-only RouterBench artifact workflow completed successfully:
- Workflow run [47152552477](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47152552477), commit `10136fd5e423c2b7e247e928b684c9cd675da6f6`.
- Train/validation partitions only: 26,266 training rows and 2,925 validation rows. The held-out/test partition was not extracted.
- Artifact schema `routerbench-phase2-artifacts-v2`, 12 files, per-file hashes verified; provenance records `held_out_test_access=false`.
- CPU-only training/calibration; no real provider inference or paid provider calls.
- The trained FrugalGPT policy and LRE router/verifier artifacts are preserved in the immutable workflow artifact and its provenance.

### Native runtime acceptance

Both native runtimes have passed against the trained weights and frozen upstream revisions:
- FrugalGPT native smoke: [run 47244235512](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47244235512). The actual scorer weights, pinned DistilBERT tokenizer and native `LLMCascade.load() -> get_completion()` path executed with synthetic provider fixtures.
- LRE native smoke: [run 47247323020](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47247323020). The actual `RouterGate` and `VerifierParams` artifacts loaded with the exact pinned MiniLM runtime snapshot; route, verifier and composed `CascadeEngine` paths completed using synthetic inputs/model fixtures.
- Final full PR workflow: [run 47247455709](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47247455709): all four jobs passed — `phase2-lre-native-smoke`, `llm-routing-engine-live`, `frugalgpt-live` and `verify`.

These checks prove the trained decision components and the tested offline composition execute together. They do not prove live commercial-provider connectivity, production credentials, hosted serving, production SLOs or generated-answer quality.

### Current delivery branch

- PR [#35 — make trained Phase 2 cascades provisionable](https://github.com/oigorbrito/agent-routing-lab/pull/35) contains the operational provisioning, smoke workflows, tests and deployment runbook.
- The PR is open, unmerged and mergeable. CI is green at the last verified head. Do not infer merge approval from successful checks.
- The deployment guide now documents exact artifact download, validation, native provisioning, pinned upstream checkouts, synthetic smoke commands and explicit provider injection.

### Next sequence

1. Finish reviewing and validating the deployment/runbook changes on the latest PR head.
2. Keep PR #35 open until explicit merge approval is given.
3. Prepare a provider-backed deployment factory as an opt-in integration point; do not invoke real providers or incur costs without explicit provider/credential/budget authorization.
4. Keep Phase 3 held-out evaluation separate; do not access test rows until the user explicitly authorizes that stage.

Phase 2 artifact validation and offline native runtime acceptance are complete for this scope. The runtime row identity of the training is now traced in [PHASE2-TRAINING-EVIDENCE.md](PHASE2-TRAINING-EVIDENCE.md): the original run log is archived under `docs/evidence/phase2-training/`, and the partition hashes match an independent corpus-gate log. The original Actions artifact has expired (HTTP 404); the preserved copy and its attestation anchors are documented there. Production deployment integrations are not part of this acceptance.


---

## Live status update — 2026-12-04 (Phase 2 operational acceptance)

This update supersedes earlier statements in the historical snapshot that Phase 2 training/artifact production had not completed.

### Verified artifact and runtime evidence

- Train/validation-only Phase 2 training completed; the package passed provenance and per-file SHA-256 validation. The test partition was not extracted or accessed by the training workflow.
- The package is mirrored by PR verification as `routerbench-phase2-trained-artifacts-preserved` with 90-day retention. Latest retained copy: [artifact 15878730649 from run 47402319356](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47402319356/artifacts/15878730649) (zip sha256 `e6de2225849de3dc26e0e2019090284de91308aa462481a8501b0bc5f6a6c0c2`). Durable references: `docs/evidence/phase2-operational/MANIFEST.json`.
- Latest PR verification: [workflow run 47402319192](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47402319192), conclusion `success`, all four required jobs passed on commit `49bdb5b1bc132c779b22d33e1568e97ebccea2ea`.
- FrugalGPT native smoke loaded the actual trained scorer weights and pinned tokenizer, then executed the upstream native cascade with deterministic synthetic provider fixtures.
- LRE native smoke loaded the trained RouterGate and VerifierParams with the pinned embedding snapshot and exercised the native route/verifier path through CascadeEngine and the public HarnessRuntime.run() entry point.
- Runtime smoke evidence is synthetic/offline. No real provider calls, paid inference or held-out/test data access occurred.

### Current PR and remaining production boundary

PR [#35 — make trained Phase 2 cascades provisionable](https://github.com/oigorbrito/agent-routing-lab/pull/35) is open, unmerged and mergeable at the verified head. Do not merge without explicit approval for this PR.

Phase 2 training, artifact validation and offline native runtime acceptance are complete for the validated scope. Remaining production work is environment-specific: provider SDK/client implementation, credentials/secrets, hosted serving, authentication, rate limits, retries, monitoring, operational ownership and production SLO exercises. These are not established by synthetic smoke tests.

Phase 3 comparative evaluation remains a separate gate. Do not access held-out/test rows until explicit user authorization. Do not incur paid provider or compute costs without explicit provider and budget authorization.

## Live status update — 2026-12-04 (Block 1 consolidation, authoritative)

### Merged into `main`

| PR | Merge commit | Gate before merge |
|---|---|---|
| #35 operational bootstrap, factory, retained-package fetch | `50aa889` | six required checks SUCCESS at head `a24523b` |
| #48 Phase 2 audit | `bd9b2d8` | CI SUCCESS on the head merged with `main` (`99e7a43`) |
| #40 premise gate | `3e3c4c9` | CI SUCCESS on the head merged with `main` (`2bb0c80`) |
| #41 handoff contract | `1dcb8d8` | CI SUCCESS on the head merged with `main` (`b6d1454`) |
| #47 Phase 3 evaluator (synthetic only) | `63ebcfa` | CI SUCCESS on the head merged with `main` (`d8c50bc`) |

The merge order was #35 → #48 → #40 → #41 → #47. Each PR was updated with the then-current `main` before its CI run, so the CI result covers the content that entered `main`.

### Closed without merge

- #34 (run #5 docs): superseded by #35. Its run #5 metrics, hashes, attestation and FrugalGPT packaging findings are preserved in `docs/PHASE2-RUN-5-RESULTS.md`, with status notes.

### Still open (optional, not v1.0 blockers)

- #42 verifier-gated specialist cascade and issue #38: experimental, offline, synthetic. Not required by the Phase 2 runtime or by Phase 3 evaluation.

### Phase 2 status

- Package custody: the original Actions artifact `15764298228` has expired. The preserved copy and the local custody copy are verified by SHA-256 `e6de2225…`. Procedure: `docs/PHASE2-TRAINING-EVIDENCE.md` and `D:\arl_evidence\phase2\RESTORE.md` (local copy, outside the repository).
- Audit reassessment (`docs/phase2-audit/REASSESSMENT-2026-12-04.md`): PASS 15, NOT_VERIFIABLE 2, verdict INCOMPLETE. The two open items (`calibration.validation_only`, `training.train_only`) need row-level identity that no retained record contains. They are not promoted.
- Native runtimes: offline synthetic smokes passed in CI at head `a24523b`.
- Not executed: live provider calls, paid inference, held-out inference, benchmark, training.

### Phase 3

The evaluator code is in `main`. No held-out evaluation has been run and none is authorized by this update.

### Remaining gaps before a live-provider test

- Explicit provider choice, endpoint, rate cards, budget and credential provisioning (user authorization required).
- An off-host backup of the package (user action; the local second copy on C: is on the same machine).
- License decision (OSPS-LE-03.01 is a GAP in the local harness, report-only).

## Live status update — Bloco 2 closure (2026-12-04)

- **Bloco 2, run 01: PASS (operational).** One provider call, authorized under AUTH-BLOCO2-RUN01-2026-12-04, returned `status=success` through the real CLI, with the trained LRE artifacts. Details, evidence hashes and the factual caveats: [BLOCO2-RUN01-RESULT.md](BLOCO2-RUN01-RESULT.md) and `evidence/bloco2/run-01/MANIFEST.json`.
- **Substitute models.** The run used `mistralai/mistral-small-2603` and `openai/gpt-5.6-sol` as `operational-smoke-only`. The calibration of the trained artifacts does not apply to them. The run makes no scientific claim.
- **Cost.** The recorded US$ 0.0000312 is a rate-card estimate. The billed amount is an open reconciliation item.
- **Open, non-blocking:** billed reconciliation; operator confirmation of credential removal and key revocation; merge of PR #52 (CI green, awaiting authorization).
- **Bloco 3:** decision recorded in [BLOCO3-METHODOLOGICAL-DECISION.md](BLOCO3-METHODOLOGICAL-DECISION.md). Recommended: no held-out or benchmark work; the Phase 2 audit stays INCOMPLETE with its two NOT_VERIFIABLE items open.

## Live status update — Bloco 3 closure (2026-12-04, authoritative)

- **Main:** PRs #52 (CLI entry point) and #53 (Bloco 2 evidence) were merged after CI passed on their current heads.
- **Scientific track: closed.** The original benchmark cannot be executed with the frozen models, because they are unavailable at their providers. Record: `docs/BLOCO3-SCIENTIFIC-CLOSURE.md`, section 3.
- **Phase 2 audit:** PASS 15, FAIL 0, NOT_VERIFIABLE 2, verdict `INCOMPLETE`. The two items are kept open and are not promoted.
- **Live run:** one call, operational PASS. Estimated cost US$ 0.0000312; billed amount not reconciled.
- **Limits, stated:** the calibration does not apply to the substitute models; no answer-quality claim; no comparability with RouterBench.
- **Backlog:** `docs/BACKLOG-POST-V1.md`.
- **Release:** not published. Required items: `docs/V1-RELEASE-CHECKLIST.md`. The license choice and the explicit publication authorization are open.
