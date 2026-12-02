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
