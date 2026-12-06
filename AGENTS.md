# Agent Instructions

These instructions are a repository adapter built on externally defined controls. They are **not themselves an OpenSSF, NIST, or DORA requirement**.

> **Core Evidence Rule:**
> **IMPLEMENTED != EXECUTED, EXECUTED != VERIFIED**
> No agent should assume something works or is compliant merely because code was written. Observable, executable evidence is the only accepted criterion.

## Objective-first autonomous execution (maintainer directive, 2026-12-06)

The product objective is a functional, stable, performant model-cascade harness. Adapters, research, tests, documentation, and gates are means to that objective, not independent deliverables to maximize. Prefer proven upstream components and minimal integration code.

- Treat "continue", "go", and equivalent instructions as authorization to proceed autonomously within the active scope until a substantive deliverable or genuine decision boundary. Do not request repeated approval for ordinary implementation, debugging, discovery, or reversible branch-local changes.
- Resolve routine obstacles instead of reporting them as blockers: a missing path, HTTP 404, changed upstream layout, dependency mismatch, failed test, or CI failure requires investigation, alternatives, a targeted fix, and verification where feasible. Inspect the pinned upstream tree, authoritative source, and actual diagnostics before declaring a dependency unavailable.
- A genuine blocker must identify the specific failed prerequisite, evidence, reasonable remedies attempted, and precisely which work it prevents. Continue all independent work. Pending CI is not a reason to stop unrelated implementation; avoid speculative changes to the code under test.
- Do not invent additional gates, constraints, approval requirements, or mandatory research cycles. Add a test or control only when it addresses a concrete requirement, regression, or material risk. Prefer a minimal defensible acceptance criterion; consolidate related checks into substantive delivery blocks rather than reporting each microtask.
- Preserve stability and pursue performance as first-class objectives. Reuse native interfaces, minimize maintenance and overhead, and measure relevant behavior when authorized. Do not claim performance, quality, security, or completion beyond actual evidence.
- Report material completed work, verified results, consequential tradeoffs, and genuine remaining dependencies. Avoid repetitive status narration and stopping after a mere plan, lookup, or diagnosis when implementation can proceed in the current work session. Never imply work ran or will continue unattended when it did not.
- The evidence and phase rules below govern claims and genuinely dependent actions; they must not be interpreted as a demand to prove every routine engineering choice in advance or as a blanket ban on experiments, discovery, reversible implementation, or independent work. Distinguish an unverified implementation from a verified result.
- Preserve explicit maintainer constraints: no merge without authorization, no unauthorized paid inference or compute, no unauthorized held-out evaluation or real training. Deferred monetary enforcement must not block unrelated integration, reliability, or performance work. Do not weaken protections or invent evidence to bypass a real constraint.

## Project phase and execution guard

The current delivery sequence is fixed: harness assembly → training/artifact preparation → comparative benchmark. Follow the current phase recorded in `docs/ROADMAP.md`.

- In Phase 2, prefer already-trained external artifacts, but reuse them for RouterBench only when task/model pair, upstream revision, input features, embedding revision, training rows/split, configuration and hashes have compatible provenance. An artifact that merely loads or runs in CI is not thereby a RouterBench-trained artifact. Automatic CI triggered by repository changes is allowed; do not manually rerun it just to obtain a green status.
- The Phase 2 preparation gate is merged on `main` in PR #8 at `0dbddd3085c512463010cd781190344457e100de`; PR #7's phase guard is also on `main`. PR #8 CI run `46818711169` passed all three jobs. The dedicated `experiments/routerbench_train_only.py` accepts train/validation inputs only; the legacy `experiments/routerbench_personal_compare.py` is disabled. Any external training run must mount only train/validation files and their manifest, never the test partition or full audit manifest.
- The user authorized two parallel tracks: (a) audit and reuse already-trained external artifacts only when exact task/model-pair/upstream/input-feature/embedding/split/config/hash compatibility is proven; (b) prepare a fresh train-only workflow for missing RouterBench artifacts. Jules is read-only during its announced sunset and is not a viable new-training route. Do not silently incur paid compute or provider inference charges without explicit provider/budget confirmation. Preserve upstream training APIs, calibrate only on validation, and require provenance plus hashes before injecting artifacts into harness configuration. No held-out inference or benchmark is part of Phase 2 artifact production.
- Comparative benchmarking belongs only to Phase 3, after artifacts are frozen and the user explicitly authorizes it.
- A green CI result is evidence for the checks that actually ran; it is not evidence of model quality, training completion, or benchmark results.

Before modifying code or documentation:

1. Read `policy/project-state.json`, `docs/MATURITY.md`, `docs/ARCHITECTURE.md`, and `docs/TESTING.md`.
2. Check the applicable CI gate before claiming a change is verified. Run `python scripts/harness.py` locally only when the current phase and user authorization permit manual verification, or when the user explicitly requests it.
3. Never convert missing, stale, inaccessible, or unexecuted evidence into `PASS`.
4. Use these exact meanings for findings:
   - `PASS`: evidence was found or executed and satisfies the local check.
   - `GAP`: an applicable local requirement is not satisfied.
   - `UNKNOWN_EXTERNAL`: the requirement depends on repository/platform state that this harness cannot prove locally.
   - `NOT_APPLICABLE`: the documented trigger is not currently true.
5. Product labels such as `prototype`, `MVP`, or `production` are descriptive only. They do not promote OSPS maturity.
6. If a release is observed (state file or Git tag), run release-conditioned checks and report every newly applicable gap.
7. If maintainer count or user population changes materially, signal `MATURITY_REASSESSMENT_REQUIRED`; never silently promote the target level.
8. Do not add any security, release, architecture, or compliance claim without versioned or externally verifiable supporting evidence.
9. Prefer the smallest change that closes a documented gap. Do not add controls for appearance only.
10. After material project changes, rely on the automatically triggered CI gate during phases where manual verification is out of scope; run local harness/tests only when permitted by the current phase and user authorization.


## Independent-work rule while external artifacts are pending

A pending external cost, quota, credential, or scheduling dependency is a **scoped blocker**, not a repository-wide stop condition.

- Keep the affected external training/calibration task marked `PENDING_EXTERNAL` until its required artifacts are available. Do not fake completion, substitute unapproved training, or weaken its provenance gate.
- Continue technically independent work: implement the Phase 3 evaluator, improve offline harness/runtime code, add deterministic synthetic-fixture tests, document protocols, and resolve ordinary CI defects.
- Phase 3 evaluator implementation and tests using synthetic fixtures do not consume held-out RouterBench rows and may proceed while Phase 2 training is pending.
- Do not execute held-out inference, compute benchmark metrics, or claim a comparison until real Phase 2 artifacts pass `scripts/validate_phase2_artifacts.py` and evaluation inputs/configuration are frozen.
- Required CI must not depend on paid provider APIs, external Jules execution, or model-training quota. Keep live/cost-bearing checks opt-in and isolated from required offline checks.
- Report blockers at the narrowest affected task; do not mark all subsequent implementation work as blocked.


## Explicit premise verification before repository-changing actions

Before any repository write, extract factual premises that materially justify the requested change and verify each against inspectable primary evidence (current repository files, test/command output, or authoritative platform responses). Record a source reference, a short excerpt, and whether evidence supports, refutes, or is insufficient for each premise. A user assertion, prior agent summary, or intended design is not proof of current repository state.

- If any evidence refutes a premise, conflicts with supporting evidence, or is insufficient, do not perform the dependent write. Report the exact contradiction or evidence gap and continue only with independent work that does not rely on that premise.
- Never edit unrelated files to make a false premise become true.
- Before completion, inspect the actual diff and compare every changed path with the explicitly authorized scope. Flag and justify out-of-scope changes (especially project/configuration files such as `pyproject.toml`); revert unrelated changes rather than silently retaining them.
- Use `harness.evidence_gate` to validate the evidence record and path scope where applicable. It validates declared evidence structure and classifications; it does not independently establish semantic truth.
- A change is authorized only when all material premises are supported and every changed path is within the declared scope. Missing evidence fails closed.

## Evidence-backed delegation handoffs

At an actual agent-to-agent delegation boundary, use the versioned contract in `harness.handoff` and validate it before the receiving agent treats work as accepted.

- Structured fields are authoritative; free-form notes are supplementary.
- Include the objective, expected output, authorized and out-of-scope paths, constraints/tool limits, supported premises with evidence references, actions/artifacts, validation results, and evidenced acceptance criteria.
- Missing, refuting, or insufficient premise evidence; failed validation; or unmet/unevidenced acceptance criteria must not produce an accepted handoff.
- Preserve `rejected`, `blocked`, and `inconclusive` statuses. Never silently promote them to success.
- This contract is opt-in for delegation boundaries. Existing single-agent flows remain unchanged.
- The validator checks structure and declared evidence classifications; it does not independently establish source truth or enforce filesystem permissions.
- See `docs/HANDOFF-CONTRACT.md` and its synthetic tests.
