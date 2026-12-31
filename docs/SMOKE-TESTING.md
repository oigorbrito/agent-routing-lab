# Offline integration and resilience testing

[English](SMOKE-TESTING.md) | [Português (Brasil)](SMOKE-TESTING.pt-BR.md)

**What this is:** an end-to-end check of the harness against a **local simulator** of an HTTP model endpoint. The simulator runs on `127.0.0.1`, uses scripted responses, and is deterministic.

**What this is not:** evidence about any real provider. A green result shows that the harness behaves as specified against the simulator. It says nothing about the behaviour, latency, pricing or availability of a real model service. Reports carry the field `"evidence": "local simulator; not a real provider"` for this reason.

## Running it

```
python scripts/smoke_integration.py                       # all scenarios, text table
python scripts/smoke_integration.py --report runs/smoke-report.json
python scripts/smoke_integration.py --only malformed_json  # one scenario
make smoke                                                # same as the report command
```

Exit code `0` means every scenario met its expectation. The command needs no network beyond loopback, no credential, and no paid service. `runs/` is git-ignored.

The test suite runs the same scenarios:

```
python -m unittest discover -s tests
```

## Components

| Component | Role |
|---|---|
| `simulation/provider.py` | Scripted HTTP endpoint bound to `127.0.0.1` on an ephemeral port. Records every request, including whether it reached the endpoint. Authentication is checked before a scripted step is consumed. |
| `adapters/http_model.py` | `HttpModel`: the cascade `Model` contract over JSON/HTTP. Validates configuration, maps errors to typed exceptions, and retries only retryable failures under a fixed attempt limit and a total deadline. |
| `simulation/smoke.py` | Scenario table, runner, expectations and report. |
| `scripts/smoke_integration.py` | The single command. |

## Request and response contract

Request: `POST <base_url><path>` with `Authorization: Bearer <api_key>` (when a key is configured) and body `{"model": "<id>", "prompt": "<task>"}`.

Success: HTTP 200 with a JSON object. `output` is required and must be a string. `usage.input_tokens` and `usage.output_tokens` are optional non-negative integers. `cost` is optional: `null` or a finite non-negative number. `cost_source` is optional and must be non-empty when present.

## Error mapping and retries

| Condition | Error | Retried |
|---|---|---|
| HTTP 401, 403 | `ProviderAuthError` | no |
| HTTP 429 | `ProviderRateLimited` (honours `Retry-After`, capped) | yes |
| HTTP 5xx, connection failure or dropped connection | `ProviderUnavailable` | yes |
| Socket timeout | `ProviderTimeout` | yes, within the total deadline |
| Other 4xx | `ProviderRejected` | no |
| Body that breaks the contract | `MalformedResponse` | no |
| Attempt limit or total deadline reached | `RetryBudgetExceeded` | final |

Backoff is exponential from `backoff_base_s` and capped at `backoff_cap_s`. A retry that would finish after the total deadline is not attempted. Attempts never exceed `max_attempts` (1 to 10).

**Cost after retries:** a response obtained after one or more failed attempts reports an unknown cost (`cost: null`). Earlier attempts may also have been charged, so the successful response's cost is not the full cost.

**No request after abandonment:** when the engine's guard abandons a call (timeout or cancellation), the adapter stops before its next attempt and while waiting between attempts. Tests check this at the wire level.

## Configuration validation

Rejected at construction, before any request:

- a URL with embedded credentials, a query or a fragment;
- a scheme other than `http` or `https`, or a missing host;
- an API key containing whitespace, control characters or non-ASCII characters;
- a required key that is absent;
- non-positive or non-finite timeouts, a total timeout smaller than the attempt timeout, a backoff cap smaller than its base;
- an attempt limit outside 1–10, or a negative or non-finite estimated cost.

The key never appears in `repr` or in error messages.

## Scenarios

| Scenario | What it exercises | Expected |
|---|---|---|
| `happy_path_escalation` | Weak answer rejected, strong accepted | success, cost known |
| `auth_rejected` | HTTP 401, no retry | failed, `ProviderAuthError`, one request |
| `rate_limited_then_ok` | HTTP 429 once, then success | success, cost unknown |
| `server_error_exhausted` | HTTP 500 on every attempt | failed, `RetryBudgetExceeded`, three requests |
| `unavailable_connection_dropped` | Connection closed without a response | failed, three requests |
| `provider_unreachable` | Nothing listens on the address | failed, `RetryBudgetExceeded` |
| `malformed_json` | HTTP 200 with non-JSON body | failed, `MalformedResponse` |
| `malformed_cost` | Cost given as a string | failed, `MalformedResponse` |
| `engine_call_timeout` | Provider never answers; per-call timeout | timeout |
| `partial_failure_during_escalation` | Weak succeeds, strong fails | failed, total cost unknown |

## Report format

```json
{
  "all_passed": true,
  "scenarios": [
    {
      "scenario": "malformed_json",
      "description": "HTTP 200 with a body that is not JSON",
      "status": "failed",
      "expected_status": "failed",
      "reason": "model sim-weak failed: MalformedResponse: response body is not valid UTF-8 JSON",
      "duration_ms": 0.0,
      "total_cost": null,
      "provider_requests": {"sim-weak": 1, "sim-strong": 0},
      "checks": {"status": true, "reason": true, "provider_requests": true, "total_cost_known": true},
      "passed": true,
      "evidence": "local simulator; not a real provider"
    }
  ]
}
```

Durations are wall-clock on the machine that ran the test and will differ between runs. Statuses, reasons and request counts are deterministic.

## Tests

| File | Covers |
|---|---|
| `tests/test_http_model.py` | Configuration validation, request and response contract, malformed responses, 401/403/429/5xx, retry limits, backoff, deadlines, cancellation during backoff, the abandonment window |
| `tests/test_integration_resilience.py` | Concurrency (12 runs), recovery after a provider interruption, leaked worker threads, wire-level silence after cancellation, the smoke command and its report |

Mutation checks were run on the adapter: removing the abandonment check, removing the attempt limit, and keeping the cost after failed attempts each make at least one test fail.

## Known limits

- The simulator covers the HTTP contract as this repository defines it. It is not a model of any real provider's API.
- Timing tests use real clocks with generous margins, and assert outcomes that do not depend on exact timing.
- On Windows, a connection to a closed localhost port may time out rather than be refused. The scenario asserts the outcome, not the mechanism, and uses a short attempt timeout.
- Failed attempts that a real provider charges cannot be measured here; the adapter reports their cost as unknown.
- The engine's per-call timeout is provided by the runtime-closure change; this work stacks on it.
