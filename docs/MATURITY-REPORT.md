# Maturity report: runtime, memory and operational integration

**Scope:** PR #49 (branch `feat/operational-integration`), which integrates PR #44 (runtime closure), PR #45 (observability), PR #46 (offline simulator and smoke command) and PR #43 (memory, redesigned). It does **not** include PR #47 (comparative evaluator) or PR #48 (Phase 2 audit). Section 0 separates the three groups.

**Verdict:** the runtime runs end to end offline, against local simulators, with tested limits, terminal states, traces and metrics. It is **not ready for production**. No real provider is configured or tested. The benchmark remains NO-GO.

## 0. Integration status: what is in this PR, what is separate, what is pending

| Group | Item | Where it is | Evidence in this PR |
|---|---|---|---|
| **Integrated in PR #49** | Runtime closure: timeouts, cancellation, budgets, closed terminal states | `cascade/engine.py`, `cascade/guard.py`, `cascade/contracts.py` | `tests/test_runtime_closure.py`, `tests/test_cascade_engine.py` |
| **Integrated in PR #49** | Observability: redacted, persisted traces, integrity check, metrics, JSONL export | `observability/` | 43 test methods, `tests/test_observability_*.py` |
| **Integrated in PR #49** | HTTP model adapter and offline simulator | `adapters/http_model.py`, `simulation/` | 29 test methods in `tests/test_http_model.py` |
| **Integrated in PR #49** | Smoke command and end-to-end example | `scripts/smoke_integration.py`, `examples/end_to_end/` | `tests/test_integration_resilience.py`, `tests/test_end_to_end_and_smoke.py` |
| **Integrated in PR #49** | Governed external memory (PR #43, redesigned) | `memory/` | 46 test methods, `tests/test_memory_*.py` |
| **Separate PR #47, not in this PR** | Independent comparative evaluator (synthetic fixtures only) | `benchmark/comparative.py`, `scripts/evaluate_comparative.py`, `docs/PHASE3-COMPARATIVE-EVALUATOR.md` | Only in PR #47. Not on `main`. |
| **Separate PR #48, not in this PR** | Read-only Phase 2 audit and completion report | `benchmark/phase2_audit.py`, `scripts/audit_phase2_package.py`, `docs/PHASE2-COMPLETION-REPORT.md`, `docs/phase2-audit/` | Only in PR #48. Not on `main`. |
| **Pending evidence or authorisation** | Real provider; training-log archive; Phase 3; corpus-validator decision; licence | See section 6 | Not claimed. |

Nothing in the "separate" group is described as delivered by this PR. PRs #47 and #48 remain open and independent. Their integration, if wanted, is a separate decision.

## 1. Implemented and integrated

| Capability | Where | Tests |
|---|---|---|
| Per-call timeout, cancellation, run-time and cost budgets, closed terminal states | `cascade/engine.py`, `cascade/guard.py`, `cascade/contracts.py` | `tests/test_runtime_closure.py`, `tests/test_cascade_engine.py` |
| Failed calls have unknown cost, not zero | `cascade/engine.py` | Regression tests in both files above. |
| Per-call abandonment signal for adapters | `cascade/guard.py` | Wire-level tests in `tests/test_integration_resilience.py`. |
| HTTP model adapter with validation, typed errors, bounded retries | `adapters/http_model.py` | `tests/test_http_model.py` (29). |
| Local scripted provider simulator, bound to 127.0.0.1 | `simulation/provider.py` | Exercised by the tests above. |
| Offline smoke command with a JSON report, optional traces | `scripts/smoke_integration.py`, `simulation/smoke.py` | `tests/test_integration_resilience.py`, `tests/test_end_to_end_and_smoke.py`. |
| Structured, redacted, persisted traces; integrity check; metrics; JSONL export | `observability/` | `tests/test_observability_*.py` (43). |
| Governed external memory: provenance, scope, TTL, supersession, soft deletion, file persistence | `memory/` | `tests/test_memory_*.py` (46). |
| Retrieval strategies: a lexical reference and a cosine strategy | `memory/strategies.py` | `tests/test_memory_strategies.py`. |
| Equal-budget memory comparison on synthetic sessions | `memory/evaluation.py`, `experiments/ekv_memory_synthetic.py` | `tests/test_memory_evaluation.py`. |
| End-to-end example: two sessions, memory, cascade, traces, metrics | `examples/end_to_end/run_example.py` | `tests/test_end_to_end_and_smoke.py`. |

## 2. Test results

- **Full suite:** 339 tests. Four fail, and they failed before this work too. Two are `ImportError`s for `pandas`, which the CI installs and the local environment does not. Two are path-separator assertions in `test_frugalgpt_training` that assume POSIX paths.
- **Smoke:** 10 of 10 scenarios meet their expectation.
- **End-to-end example:** all five checks pass.
- **Mutation checks** were run on the engine's guard, budget and cost rules, on the memory's governance rules and on the HTTP adapter's retry and cost rules. The comparative evaluator and the audit's mutation checks were run in PRs #47 and #48, which are not part of this PR. Each mutation was detected by at least one test, and each file was restored afterwards.

## 3. Evidence and its limits

- **Evidence that exists:** unit and integration tests, mutation checks, deterministic reports, reproducible example bytes, and CI on pull requests.
- **Evidence that does not exist:** any measurement against a real provider; any measurement of real user sessions; any measurement of token or embedding cost; any load test; any comparison of memory against an external baseline.
- **Synthetic results are mechanics.** Recall@k on the memory fixture reflects how the fixture was built. It is not a finding about memory quality, and it is not a ranking of strategies.

## 4. Memory: what was decided and what was not

- The memory module is **opt-in**. The runtime, the harness and the default examples do not import it. A test checks this.
- **No automatic migration.** The repository contains no existing memory to migrate. The redesigned store is not a replacement for anything in production.
- **PR #43 was reworked, not merged as proposed.** Keys are now unique per scope. Supersession is checked against the same scope. Conflicts raise a typed error. `get` requires a scope.

## 5. Phase status

- **Phase 1 (harness assembly):** complete for the initial scope. The runtime closure was integrated here, and its branch was not yet on `main` when this report was written.
- **Phase 2 (artifact preparation):** one artifact package is produced and validated by `validate_phase2_artifacts` (run 47152552477). The read-only audit and the completion report are in PR #48, not in this PR. Runtime row identity and validation-only calibration are **not verifiable** from the package, and the training log is not archived in the repository.
- **Phase 3 (comparative benchmark):** not started. Gated by explicit authorisation, a frozen protocol and the comparison gate in `docs/COMPARATIVE-EVALUATION.md`. The independent evaluator is in PR #47, not in this PR, and has been tested on synthetic fixtures only.

## 6. Pending external dependencies

| Dependency | Owner | Status |
|---|---|---|
| Choice of a real provider and budget | User | Not decided. |
| Archive of the Phase 2 training log | User | Needed to close two `NOT_VERIFIABLE` items. |
| Review and decision on PR #47 (comparative evaluator) | User | Independent. Not part of this PR. |
| Review and decision on PR #48 (Phase 2 audit and completion report) | User | Independent. Not part of this PR. |
| Decision on the corpus-validator gate | User | The full-corpus validator reads held-out rows and was not run. |
| Licence selection (`OSPS-LE-03.01`) | User | Reported by `scripts/harness.py`. |
| Explicit authorisation for Phase 3 | User | Not given. |
| Review of PRs #43–#46 and this integration | User | Pending. Nothing has been merged. |

## 7. Risks

- **Redaction is pattern-based.** Secrets in unknown formats pass through to traces. Treat traces as sensitive.
- **Cost is only as good as the model's report.** An unreported cost ends a budgeted run as `inconclusive`. An unbudgeted run accepts unknown cost.
- **Cancellation cannot stop a provider request already in flight.** The request may complete and be charged. The run records the cost as unknown.
- **SQLite is single-writer.** Concurrent writers across processes have not been tested.
- **The synthetic memory results may be read as more than they are.** The report says so; a reader may not.
- **Residual test-partition exposure in CI.** The Phase 2 workflow downloads an archive that contains the test partition. Documented in PR #48 (`docs/PHASE2-COMPLETION-REPORT.md`).
- **A defect was found twice.** Failed calls were reported with a known cost of zero. It was fixed in the engine on one branch and then again on another. Integration also showed a mismatch between branches: one used the closed terminal vocabulary and another still expected the old names. Integration branches must be re-tested as a whole, as this one was.

## 8. Instructions to activate a real provider

Do not do this without explicit authorisation for the provider and the budget. The steps are in `docs/PROVIDER-CONFIGURATION.md`. In short:

1. Choose the provider and confirm that its request and response match the adapter contract, or write and test an adapter for it.
2. Store the key in the deployment's secret store and read it from the environment at runtime.
3. Set `max_cost`, `max_calls`, `max_elapsed_ms` and `call_timeout_ms` on every request.
4. Use a new trace database for each workload, and treat it as sensitive.
5. Make a first call with the smallest acceptable input, with the budget owner informed.

## 9. What is not claimed

- That any real provider works with this harness.
- That the memory improves answers, on real or synthetic sessions, beyond the fixture's mechanics.
- That the harness is safe for production, secure, or compliant with any standard.
- That any cost, token count or latency figure describes a real service.
- That Phase 3 can start, or that the benchmark gate is open.
