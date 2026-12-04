# Bloco 2, run 01: closure report

**Authorization:** AUTH-BLOCO2-RUN01-2026-12-04 (provider OpenRouter; substitution declared as `operational-smoke-only`; aggregate cap US$ 0.01; one provider call; 256 output tokens; no retry).
**Decision:** **PASS, operational scope.** The call was made once, under the authorized limits, and produced a complete, auditable trace. The scientific validity of the trained calibration with the substitute models is **not** established (section 3).

## 1. Audit of the real evidence

Folder: `D:\arl_evidence\bloco2\run-01` (operator machine). Committed copies: `docs/evidence/bloco2/run-01/`, with `MANIFEST.json` listing original and committed hashes.

| Attempt (UTC) | Harness exit | Provider request sent | Cause | Evidence |
|---|---|---|---|---|
| 20261204T215607Z | 1 | **No** | `ImportError`: `scripts/harness.py` shadowed the `harness` package (defect fixed in PR #52) | record, stderr, empty stdout |
| 20261204T221349Z | 2 | **No** | `live provider mode is disabled`: the `ROUTING_*` variables were not in the session | record, stderr, empty stdout |
| **20261204T221615Z** | **0** | **Yes, once** | Authorized call | record, stdout, stderr (empty), key-limit check |

Only the third attempt reached the provider. The first two stopped before any HTTP binding was created.

## 2. Separation of real and simulated evidence

- **Real:** the three attempts above, all in `D:\arl_evidence\bloco2\run-01\`.
- **Simulated, kept apart:** the offline loopback runs and the stubbed validation of `run_once.py`. These are in `D:\arl_runs\` (`loopback_*`, `final_loopback_*`, `offline_check.py`) and `D:\arl_runs\stub-validation\`. Stub outputs were moved out of the official folder when found (see section 6). The fake server ran on 127.0.0.1; none of its outputs are provider results.
- **Rule applied:** a file counts as evidence of the provider call only if it is in the official folder and its record reports `harness_exit` from the real CLI.

## 3. Operational PASS criteria

| Criterion | Result |
|---|---|
| Status terminal | `success` |
| Model calls, engine view | 1 (`model_calls` length 1; trace has one `model_call` event) |
| Model selected | `mistralai/mistral-small-2603` (weak tier), chosen by the native RouterGate |
| Verifier | accepted the weak answer (`VerifierParams`), no escalation |
| Input and output tokens | 36 in, 43 out |
| Cost within cap | recorded 3.12e-05 vs cap 0.01 |
| Retry | none |
| Held-out data | not used; the task was authored for this test |
| Trace | complete, 4 events, no credential |

**Scientific caveat (not a criterion):** the routing and verification decisions were calibrated on the original models' answers and costs. The substitute models are outside that calibration, so the decisions in this run have no validated meaning for the frozen pair. This is an operational smoke, not evidence of calibration quality. It does not support any claim about the trained artifacts or about RouterBench comparability.

## 4. Estimated cost versus billed cost

- **Estimated (recorded by the harness):** US$ 0.0000312. Computed from the rate card as `(36 × 0.15 + 43 × 0.60) / 1e6`. The record field is `cost_source: configured_rate_card_estimate`, so it is a **projection, not a charge**. I recomputed it: it matches.
- **Billed:** not yet reconciled. The provider's usage for this key must be read from the OpenRouter dashboard after the run. Expected value: approximately US$ 0.0000312, with any difference explained by the provider's own pricing or token counting. The reconciliation is an open item (section 7), and it does not change the operational PASS, because the cap was enforced locally and the key limit was confirmed before the call.
- **Latency:** the engine reports `elapsed_ms` 1,093 ms (about 1.09 s, not 1.093 ms as first reported) and the provider call `duration_ms` 1,031 ms. The whole process took 7.7 s, including Python start-up and artifact loading.

## 5. Factual error in the model's answer

The answer stated that the output of a hash function "is unique to that specific input and cannot be reversed". That is imprecise:

- A hash function maps inputs to fixed-size digests. By the pigeonhole principle, collisions exist. Cryptographic hash functions make finding a collision computationally infeasible. Uniqueness is not guaranteed.
- "Cannot be reversed" should read "cannot be inverted with practical computation" (preimage resistance). It is not an information-theoretic impossibility.

This is an error in the provider model's output. The harness does not evaluate answer correctness, and this run does not change any harness behaviour. It is recorded here so that no one cites the answer as a valid explanation.

## 6. Credential and session

- The run was executed on the operator's terminal. The key was entered with `Read-Host -AsSecureString`, set only in the session variable, and removed with `Remove-Item Env:ARL_PROVIDER_API_KEY`.
- **Removal confirmation:** requested. The agent session cannot read the operator's environment. The operator must run `if ($env:ARL_PROVIDER_API_KEY) { "set" } else { "not set" }` and report the result.
- **Revocation:** requested. The operator must revoke the key in the OpenRouter dashboard and report the confirmation. The key is not in any committed file. Only the provider's masked label appeared in the local key-limit check, and it is redacted in the committed copies.

Hygiene issue found during the audit, now corrected: an offline validation wrote simulated files into the official folder. They were moved out before the real run. The official folder now holds only the three real attempts.

## 7. Open items after closure

1. Billed-amount reconciliation for the key (operator, dashboard).
2. Confirmation of credential removal and key revocation (operator).
3. Merge decision for PR #52 (section 8).

## 8. PR #52 review and integration decision

- **Change:** `scripts/run_harness.py` puts the repository root first on `sys.path`, and adds a regression test that runs the script as the operator does. Two files, 32 lines.
- **CI:** all four required jobs SUCCESS at head `4360889`. `mergeStateStatus` CLEAN.
- **Evidence it is what ran:** the working tree HEAD at the time of the real run equals `4360889`. The entrypoint defect it fixes blocked the first attempt.
- **Risk:** low. The change only affects direct script execution and does not touch the factory, the guard, or the provider path.
- **Decision: integrate PR #52 by merge**, after explicit authorization. I have not merged it.

## 9. Status

- **Bloco 2: closed with PASS (operational).**
- **Open, non-blocking for the closure:** billed reconciliation, credential confirmation, revocation confirmation, PR #52 merge.
- **Not executed in this block:** any further call, training, recalibration, held-out benchmark, Phase 3, or release.
