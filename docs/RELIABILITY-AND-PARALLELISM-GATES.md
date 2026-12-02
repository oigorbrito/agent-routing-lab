# Reliability, Recovery, and Parallelism Evidence Gates

**Status:** partially implemented with deterministic offline primitives; broader implementation and empirical validation remain pending.

This document converts the 2026-12-02 Agent Engineering Intelligence evidence intake into testable engineering gates. The cited study results below were supplied in the project discussion; they are treated as **external evidence claims pending independent source/version verification**, not as measurements made by this repository.

## Decision principles

1. A leaderboard score is a hypothesis generator, not proof that a harness caused a gain.
2. A recovery feature is not reliable merely because a checkpoint, resume, undo, or rollback command exists.
3. Rollback must preserve concurrent and subsequent work; restoring an old snapshot is not a safe default.
4. Parallel execution is conditional. If coordination cost or uncertainty cannot be estimated, prefer serial execution.

## Gate A — model × harness comparability

For a claim that a harness improves results independently of the model, require a controlled 2×2 design:

| Cell | Model | Harness |
|---|---|---|
| A | M1 | H1 |
| B | M1 | H2 |
| C | M2 | H1 |
| D | M2 | H2 |

Freeze and record for every cell:

- exact model identifier and immutable model/version reference;
- harness commit, configuration, tool/runtime versions and dependency lock;
- task set, task order/randomization, prompts, tool permissions and environment image;
- timeout, retry, budget, scoring and termination rules;
- seed where the stack supports it, raw run records, failures and exclusions.

Use paired tasks and identical protocol across all four cells. Record the model main effect, harness main effect, and interaction; do not attribute a mixed contrast to the harness alone. Treat 20–28 paired executions as a planning range from the supplied audit, not a universal statistical power guarantee. Determine the final sample size from variance, desired power and the pre-registered primary outcome.

**Pass:** all four cells are populated under the same frozen protocol, with complete run-level provenance and a predeclared analysis.

**Fail closed:** any cell differs in model version, harness version, task window or protocol without an explicit, separately analyzed stratum. Public leaderboard ranks alone never satisfy this gate.

## Gate B — recovery under dirty state and delegated work

A recovery test suite must exercise real failure boundaries, not just clean checkpoint round trips. Use deterministic fixtures and fault injection; do not require provider calls.

Minimum scenarios:

1. uncommitted local edits exist before a task starts;
2. the agent edits a file, then a human edits the same file after the checkpoint;
3. a subagent creates or modifies files not present in the parent agent's initial snapshot;
4. failure occurs between a filesystem write and the corresponding journal/manifest update;
5. resume is attempted after process termination and after partial tool completion;
6. an external side effect occurs (for example, a remote operation) with no confirmed compensator.

For each scenario, assert:
- pre-existing dirty work is preserved byte-for-byte unless the user explicitly selected otherwise;
- post-checkpoint edits are never silently overwritten;
- delegated changes are enumerated and ownership is recorded;
- interrupted writes are detected as incomplete, not reported as committed;
- recovery reports exactly what was restored, retained, skipped or left unresolved;
- non-compensatable external effects are reported as unresolved, never claimed undone.

Track outcomes separately as **full recovery**, **partial recovery**, **failed recovery**, and **not applicable**. A successful resume of process state does not prove external side effects were reversed.

**Pass:** every supported recovery path has deterministic tests for dirty state, delegated writes, interruption windows and explicit unresolved side effects.

**Fail closed:** if ownership or state lineage is ambiguous, stop and request reconciliation rather than deleting or overwriting data.

## Gate C — transactional rollback and reversibility

Every mutating tool/action must declare a reversibility class before it can participate in automatic compensation:

| Class | Meaning | Default rollback behavior |
|---|---|---|
| R0 — irreversible | No reliable inverse exists (e.g. message sent, external payment settled) | Never claim rollback; expose the side effect and any manual remedy |
| R1 — compensatable | A distinct compensating action exists, but does not erase the original effect | Run only with explicit policy/authorization; record both actions |
| R2 — conditionally reversible | Local state can be restored only if no conflicting later change exists | Compare versions and perform a three-way merge; otherwise refuse |
| R3 — idempotent/replay-safe | Repeating the same operation is safe under a documented idempotency key/contract | Retry only within the declared idempotency scope; this is not equivalent to undo |

For R2 file/state rollback, retain the original base, the agent's intended change and the current state. Apply a three-way merge; never replace the entire current file/database record with an old snapshot when later edits exist. Preserve unrelated changes. If conflicts touch a safety control, permission, lock, policy or invariant, refuse automatic rollback and surface the conflict.

A rollback journal should include operation ID, actor/agent, resource, reversibility class, base version/hash, intended patch, observed post-write version/hash, timestamps, external effect references, compensation status and unresolved conflicts. Never store secrets in the journal.

**Pass:** tests prove that later human/subagent changes and active safety invariants survive rollback, and that conflicts lead to refusal rather than silent overwrite.

**Fail closed:** unknown reversibility, missing base version, stale compare-and-swap token, or ambiguous ownership means no automatic rollback.

## Gate D — conditional parallelization

The scheduler must make the serial/parallel decision analytically, without an additional LLM call.

For layer k, estimate:
- serial work time S_k;
- parallel critical-path time P_k;
- coordination/dispatch/merge overhead C_k;
- contention and failure-recovery penalty U_k.

A practical benefit ratio is:

    rho_hat_k = S_k / (P_k + C_k + U_k)

Parallelize only when rho_hat_k > alpha, where alpha > 1 is a configured safety margin. This ratio is a project operationalization of the supplied conditional-parallelism finding; it is not asserted to be the exact equation used by the cited paper.

Rules:
- derive estimates from observed durations and task/dependency metadata; do not add an LLM decision call;
- require independent work units or an explicit dependency DAG;
- account for shared-resource contention, rate limits, merge/review time and expected retries;
- use serial execution when estimates are missing, stale or low-confidence;
- log the inputs, estimate, threshold, decision and realized outcome for calibration;
- cap fan-out and preserve deterministic aggregation order where output ordering matters.

**Pass:** unit tests cover below/equal/above-threshold decisions, missing estimates, dependency constraints, contention penalties and deterministic fallback.

**Fail closed:** no evidence-backed estimate or no safe merge boundary means serial execution.



### Implemented offline gate — dependency and resource independence

The analytical threshold function is now complemented by a pure work-layer
safety assessment. A candidate layer must contain at least two uniquely
identified work units; dependencies must already be declared complete; and
cross-unit write/read or write/write conflicts block parallel execution.
Read/read sharing is allowed. The combined layer decision requires both this
safety assessment and the existing strict speedup threshold. It remains a
planner only: it does not dispatch work, create agents, acquire locks, or
claim cancellation/merge guarantees. Synthetic tests cover safe independent
units, shared reads, resource conflicts, unresolved and intra-layer
dependencies, malformed metadata, and the combined decision. Real concurrency
remains deferred pending ownership, cancellation, and merge semantics.

### Implemented offline compensation decision primitive

A pure reversibility-aware planner now distinguishes R0 irreversible effects,
R1 explicitly authorized compensators, R2 versioned three-way merges, and R3
idempotency-scoped retries. It records unresolved external effects in its
result and never executes a compensator, performs a retry, writes files, or
claims that a side effect was undone. Synthetic tests cover authorization,
missing compensators, missing version lineage, merge conflicts, idempotency
contracts, and unknown classes. This is a decision primitive, not a production
transaction journal or rollback executor.

## Evidence intake — 2026-12-02

The following references and numerical claims were supplied in the project discussion and have not yet been independently verified against their primary sources in this repository:

- *Audit of Terminal-Bench & SWE-bench*, arXiv:2612.00693 — reported absence of a clean 2×2 comparison in inspected top-20 leaderboard entries and a 20–28 paired-run planning requirement.
- *Exercised, Rarely Recovered*, arXiv:2611.27090 — reported 128 recovery incidents across 50 systems, with 19 full, 54 partial and 45 failed recoveries.
- *EnterpriseSim*, arXiv:2612.01881, and *Reversibility Classes*, arXiv:2611.22075 — supplied as evidence of rollback conflicts and safety-invariant hazards.
- *SquidAgent*, arXiv:2610.08647 — supplied as evidence for conditional, analytically gated parallelization and reported throughput/latency improvements.

Before promoting any numerical claim to verified project evidence, archive the paper version/date, inspect the methods and tables, record limitations, and distinguish reproduced results from author-reported results. If the primary source cannot be verified, retain the claim as unverified input and do not use it as a quantitative acceptance threshold.

## Implementation sequence

1. Add synthetic, offline tests for R2 three-way rollback and dirty-state preservation before introducing a production rollback API.
2. Add recovery fault-injection fixtures for process interruption and delegated writes.
3. Add a pure scheduler policy function and threshold tests; keep actual concurrency deferred until ownership, cancellation and merge boundaries are specified.
4. Add a controlled 2×2 experiment protocol only after the relevant models/harness versions and evaluation workload are frozen.
5. Keep all required CI tests deterministic, offline and independent of Phase 2 training artifacts.

These gates do not authorize held-out RouterBench evaluation, provider inference, paid compute, or changes to the currently running Phase 2 workflow.


### Implemented transaction interruption classifier

A pure observation classifier now distinguishes an unjournaled write after an
intent record, out-of-order or contradictory journal events, a resource version
change after the recorded post-write version, mismatched writer identity, and
delegated writes without verified ownership/registration. These conditions
block resume and require reconciliation; they are never treated as successful
commit or automatic rollback. A complete journal is classified as committed
only when the expected ordered events and observed write agree. The caller must attest
`observation_complete=True`; without that attestation the result is `refuse`, so an
empty or partial observation is never reported as safe to resume.

**Trust boundary:** `observation_complete=True` is a contract between trusted components, not proof of completeness. The classifier cannot discover writes on its own. The observed write, the delegated-write enumeration and the current version must come from a trusted discovery and reconciliation mechanism, which is not implemented in this repository yet. The classifier
does not access the filesystem, create or append a journal, resume work, or
invoke compensation. Deterministic tests cover the write/journal crash window,
human changes, delegated ownership, invalid event order, and unresolved
external effects.
