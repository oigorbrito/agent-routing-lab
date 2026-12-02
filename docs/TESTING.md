# Testing

## Canonical local verification

Run from the repository root:

    python scripts/harness.py
    python -m unittest discover -s tests -v

The default test suite is deterministic and does not require provider credentials or external model APIs. It covers:
- the repository's adapter contracts and protocol bridge;
- the native cascade engine, weak-first policy, deterministic fake models, call/depth/cost budgets, retries, traces, and failure handling.
- the offline Phase 3 evaluator, immutable held-out manifest/partition checks, exact run-record coverage, observed per-call cost aggregation, and the HarnessResponse normalizer's strict cost provenance checks, and the explicit distinction between observed run cost and historical candidate reference quality (synthetic fixtures only).
- the Phase 3 CLI's JSONL parsing, symlink rejection, and explicit held-out confirmation guard.

## GitHub Actions

The verify workflow runs the repository harness and complete default unittest suite. Separate jobs execute the pinned FrugalGPT and LLM Routing Engine decision paths. Those integration jobs do not call live model-provider APIs and do not constitute a complete model-cascade benchmark.

## Scope and limitations

- Native engine tests use deterministic fake models; they prove orchestration behavior, not model quality or live provider latency.
- Upstream integration tests prove only their documented decision boundaries.
- Hard cancellation and per-call timeout for synchronous provider calls are not implemented yet.
- The current Phase 3 run-record schema does not contain generated answers or their judgments. It therefore cannot measure generated-answer quality; it reports only historical candidate reference quality alongside observed execution cost. Empirical quality claims require a separately specified, reproducible evaluator for the actual generated answers.

## Maturity trigger

- OSPS Level 2: automated tests must be run by CI before a change is accepted when required by the applicable control.
- OSPS Level 3: documentation must explain when/how tests run, and material changes must add or update tests according to documented policy.

The harness does not claim that a repository is at Level 2/3 merely because this file exists.
