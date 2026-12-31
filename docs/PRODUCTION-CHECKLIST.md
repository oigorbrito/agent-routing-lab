# Production readiness checklist

[English](PRODUCTION-CHECKLIST.md) | [Português (Brasil)](PRODUCTION-CHECKLIST.pt-BR.md)

**Purpose:** a gate, not a promise. Each item has one status. Items are marked done only when a test or a documented, reproducible check backs them. Nothing here is a claim that the harness is ready for production use.

**Status legend**

- **DONE (tested):** implemented, and covered by a test that would fail if the behaviour broke.
- **PARTIAL:** implemented for a limited case. The gap is stated.
- **OPEN:** not implemented.
- **BLOCKED (external):** depends on a decision, a resource or an authorisation outside the repository.

## Execution and correctness

| Item | Status | Evidence / gap |
|---|---|---|
| Per-call timeout enforced during the call | DONE (tested) | `cascade/guard.py`; `tests/test_runtime_closure.py`; late results discarded. |
| Cancellation stops new work and in-flight waits | DONE (tested) | Wire-level test: no request reaches the simulator after cancellation. |
| Whole-run time budget | DONE (tested) | `max_elapsed_ms`; interrupts in-flight calls. |
| Cost budget with unknown costs | DONE (tested) | Unknown or unreported cost ends the run as `inconclusive`. Requires a model estimate to be enforced. |
| Retry and escalation count against budgets | DONE (tested) | Retries are calls; `max_calls` and `max_depth` checked before each call. |
| Closed terminal vocabulary | DONE (tested) | `TERMINAL_STATUSES`; every run ends in one of five states. |
| Failed model call has unknown cost, not zero | DONE (tested) | Found during smoke testing and fixed in the engine; regression tests in two places. |
| Adapter exceptions reported uniformly | DONE (tested) | Model, strategy and adapter exceptions become `failed` on both paths. |
| Concurrency at budget boundaries | DONE (tested, small) | 16 engine runs and 12 HTTP runs. Not a load test. |
| Recovery after provider interruption | DONE (tested, simulated) | Provider drops mid-escalation; the next run succeeds; no thread leak. |

## Adapters and providers

| Item | Status | Evidence / gap |
|---|---|---|
| Generic HTTP model adapter | DONE (tested against a simulator) | `adapters/http_model.py`; 29 tests. |
| Real provider adapter | BLOCKED (external) | No provider is selected. See `docs/PROVIDER-CONFIGURATION.md`. |
| Request and response contract compatibility with any real provider | OPEN | Not verified against any real service. |
| Cost reporting from a real provider | OPEN | The adapter reads a `cost` field. No pricing table or invoice reconciliation exists. |
| Pricing and token accounting | OPEN | Tokens are recorded when a response reports them. Embedding tokens are not measured. |

## Observability

| Item | Status | Evidence / gap |
|---|---|---|
| Structured trace per run | DONE (tested) | `observability/recorder.py`; decisions, retries, escalations, calls and failures. |
| Trace persistence and integrity | DONE (tested) | `SqliteRunStore`; `verify_trace`; survives reopening. |
| Redaction before storage | DONE (tested, pattern-based) | Secrets, e-mail, CPF and card-like numbers. Unknown formats are not detected. |
| Metrics: success, failure, escalation, calls, cost, tokens, latency | DONE (tested) | `compute_metrics`; rates are `null` without data. |
| Export | DONE (tested) | Deterministic JSONL. |
| Retention and deletion policy for traces | OPEN | The store grows without limit. |
| Monitoring and alerting | OPEN | No metrics export to an external system, no dashboards, no alerts. |

## Memory

| Item | Status | Evidence / gap |
|---|---|---|
| Replaceable memory interface | DONE (tested) | `memory/interface.py`; retrieval strategies depend only on the protocol. |
| Provenance, scope, TTL, supersession, soft deletion | DONE (tested) | 46 test methods across store, sessions, strategies and evaluation; mutation-checked. |
| Cross-session behaviour | DONE (tested) | File database reopened between connections. |
| Default use by the runtime | NOT ADOPTED | Opt-in only. A test checks the runtime does not import it. |
| Migration of an existing memory | BLOCKED (external) | No existing memory baseline exists in this repository. Migration needs realistic sessions and evidence. |
| Retrieval quality on real sessions | OPEN | Measured only on synthetic fixtures. The fixture embeddings encode topic only. |
| Embedding token cost | OPEN | Not measured. |

## Security and privacy

| Item | Status | Evidence / gap |
|---|---|---|
| No credentials in the repository | DONE (checked) | No secret references in required CI. Examples use placeholders. |
| API keys kept out of logs, `repr` and errors | DONE (tested) | HTTP adapter tests. |
| Refusal of unsafe endpoint URLs | DONE (tested) | Embedded credentials, query strings, non-HTTP schemes. |
| Task text not stored in traces | DONE (tested) | Only a SHA-256 digest and the length are stored. |
| Threat model | OPEN | No written threat model. |
| Security review by a second party | OPEN | None performed. |
| Secret management in deployment | OPEN | The adapter reads a string. Deployment is not defined. |
| Redaction coverage | PARTIAL | Pattern-based. Unknown secret formats pass through. |

## Data and evaluation integrity

| Item | Status | Evidence / gap |
|---|---|---|
| Phase 2 artifact package validated | DONE (validator run on one package) | Run 47152552477, checked by `validate_phase2_artifacts`. The read-only audit is in PR #48, not in this PR. |
| Phase 2 runtime row identity | BLOCKED (evidence) | `NOT_VERIFIABLE` until the training log is archived. |
| Held-out data isolation | PARTIAL | The runtime, the memory and the integration tests do not read held-out data. The audit and the comparative evaluator, which refuse held-out names, are in PRs #48 and #47. Residual CI exposure is disclosed in PR #48. |
| Comparative evaluator | NOT INTEGRATED (PR #47) | Tested on synthetic fixtures in PR #47. No benchmark run. |
| Benchmark gate | BLOCKED (decision) | NO-GO. See `docs/BENCHMARK-PREPARATION.md`. |

## Operations and delivery

| Item | Status | Evidence / gap |
|---|---|---|
| Single offline smoke command | DONE (tested) | `python scripts/smoke_integration.py`, or `make smoke`. |
| End-to-end example | DONE (tested) | `examples/end_to_end/run_example.py`. |
| Configuration documented | DONE | `docs/RUNTIME-CONFIGURATION.md`. |
| Packaging and installation | OPEN | No package metadata, no installer, no container. |
| Versioning and release process | OPEN | No tags or changelog discipline beyond PR history. |
| Runbooks | OPEN | None written for operators. |
| Incident response | OPEN | None. |
| Load and soak testing | OPEN | Not performed. |
| Backup and restore of trace and memory stores | OPEN | SQLite files only. No procedure. |
| Licence selection | BLOCKED (decision) | `OSPS-LE-03.01` gap reported by `scripts/harness.py`. |
| Continuous integration | DONE | Required checks run on pull requests. Some pull requests showed a delayed start; see `docs/MATURITY-REPORT.md`. |

## Gate decision

**Not ready for production.** Sixteen items are OPEN and five are BLOCKED on external decisions or evidence. The items marked DONE are verified against simulators and synthetic fixtures, not against real services.
