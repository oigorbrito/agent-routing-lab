# Agent Instructions

These instructions are a repository adapter built on externally defined controls. They are **not themselves an OpenSSF, NIST, or DORA requirement**.

> **Core Evidence Rule:**
> **IMPLEMENTED != EXECUTED, EXECUTED != VERIFIED**
> No agent should assume something works or is compliant merely because code was written. Observable, executable evidence is the only accepted criterion.

## Project phase and execution guard

The current delivery sequence is fixed: harness assembly → training/artifact preparation → comparative benchmark. Follow the current phase recorded in `docs/ROADMAP.md`.

- During harness assembly, do not start training, benchmark runs, metric tuning, performance experiments, or manual test campaigns unless the user explicitly authorizes a change to scope. Automatic CI triggered by a repository change is allowed and should be observed rather than manually rerun.
- Training and artifact preparation belong only to Phase 2, after the harness gate is accepted. Do not begin it merely because Phase 1 code exists or a documentation PR is open.
- Before Phase 2 execution, require explicit user authorization and a dedicated train/artifact-preparation entry point that cannot read or report held-out test outcomes. PR #8 is merged on `main` at `0dbddd3085c512463010cd781190344457e100de`; the phase guard from PR #7 is also present on `main`. The latest PR #8 automatic CI run (`46818711169`) passed all three jobs. The legacy `experiments/routerbench_personal_compare.py` is disabled and must not be used for Phase 2. Isolate any authorized training environment by mounting only train/validation files and their manifest; do not mount the test partition or full audit manifest. A merged preparation gate does not itself authorize training.
- Comparative benchmarking belongs only to Phase 3, after training is complete and the user explicitly authorizes it.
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
