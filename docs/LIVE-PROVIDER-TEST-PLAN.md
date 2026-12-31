# Live-provider test plan (Bloco 2): readiness and authorization request

**Status (2026-12-04): executed once, PASS operational.** The single authorized call returned `status=success`. See [BLOCO2-RUN01-RESULT.md](BLOCO2-RUN01-RESULT.md). The sections below are the pre-execution plan, kept as recorded. Research date: **2026-12-04**.

## 1. Result of the availability research

The frozen Phase 2 pair cannot be used as specified. This is a material incompatibility proven from official sources, not a configuration problem.

| Frozen model | Finding | Source (retrieved 2026-12-04) |
|---|---|---|
| `gpt-4-1106-preview` | OpenAI's deprecation table lists `gpt-4-1106-preview` as affected, with replacement `gpt-5.6-sol` and shutdown **Oct 23, 2026**. That date is before today. The row layout is linearized, so confirm the date on the page before relying on it. The other GPT-4 snapshots in the same table (`gpt-4`, `gpt-4-turbo`, `gpt-4-0613`) share the same shutdown date. | https://developers.openai.com/api/docs/deprecations |
| `mistralai/mistral-7b-chat` | Not a model ID that any checked provider serves. Mistral's own 7B (`open-mistral-7b`, v0.3) is in the "Deprecated & retired" table with **retirement Mar 30, 2025**. The 7B v0.1 and v0.2 are also retired. OpenRouter has no `mistral-7b-chat`, and its `mistralai/mistral-7b-instruct` page states "Not currently available. No provider has served this model since March 17, 2026." | https://docs.mistral.ai/getting-started/models/ · https://openrouter.ai/mistralai/mistral-7b-instruct · https://openrouter.ai/api/v1/models |

The Mistral 7B and the GPT-4 snapshots have no currently served equivalent under their original IDs. Nothing in this research shows that either frozen model is available to an account at any price.

## 2. Alternatives (not applied silently)

Compatible endpoints: Chat Completions over HTTPS with Bearer auth, which is the only protocol the adapter implements.

| Option | Weak tier | Strong tier | Tariff per 1M tokens (in / out) | Notes |
|---|---|---|---|---|
| **A (proposed for run 01)** | `mistralai/mistral-small-2603` (Mistral Small 4) | `openai/gpt-5.6-sol` | Small 4: **$0.15 / $0.60**. GPT-5.6 Sol: **$5 / $30** | One endpoint and one key: `https://openrouter.ai/api/v1/chat/completions`. The GPT-5.6 Sol tariff matches OpenAI's model page (https://developers.openai.com/api/docs/models/gpt-5.6-sol) and OpenRouter's list. Small 4 is confirmed on OpenRouter only. Mistral's pricing page shows no per-model table in text, so the official Mistral price is unverified. |
| B | same as A | same as A, direct | Strong direct: OpenAI `api.openai.com/v1/chat/completions`. Weak direct: Mistral `api.mistral.ai/v1/chat/completions` (its `/v1/models` requires auth, so the model ID could not be checked without a key) | Two providers and two keys. Official Mistral price still to be confirmed. |
| C | no substitute | no substitute | — | Not a test. The frozen pair is unavailable. |

**Recommendation:** Option A for run 01, because it uses one credential and one endpoint, and every price is documented. OpenRouter bills at its own rates, and its routing may change over time. The estimate in section 6 is a rate-card estimate, not an invoice.

**Impact on the trained artifacts and on scientific validity (applies to any substitute):**

- The LRE RouterGate and VerifierParams weights were trained on query and answer embeddings produced by the frozen pair. They do not depend on model names, so the adapter will run. Its tier decisions were calibrated on the frozen models' answer quality. A different model's answers fall outside that distribution, so the decision thresholds (`alpha`, `tau`) have no validated meaning for this pair.
- The cost and quality calibration (`budget`, quality floor, thresholds) was produced from the frozen pair's costs and outcomes. Neither applies to the substitute.
- The RouterBench outcome data used for training records the original models. Recalibrating for the substitutes needs new outcome data that the repository does not contain, and it would be a training step that requires separate authorization.
- **Consequence:** a run with a substitute is an operational smoke test. It verifies connectivity, budget enforcement, and runtime assembly. It does not validate routing quality, cost-quality behaviour, or comparability with the RouterBench results. Phase 3 cannot use it. The run record is labelled `model_pair_frozen=false` with the scope `operational-smoke-only`.

## 3. Aggregate budget and call ceilings (implemented and tested)

- `deployment/provider_guard.py`: `BudgetLedger` is one call and cost ceiling shared by every guard of a run. A call slot is reserved atomically before the request. A refused request keeps its slot, which is the conservative choice. An unknown cost on any model blocks all models. Each guard forwards the **aggregate** remaining budget to the adapter.
- `deployment/provider_config.py`: `ROUTING_TOTAL_MAX_COST_USD` and `ROUTING_TOTAL_MAX_CALLS` are required when live mode is enabled. The per-model caps `ROUTING_MAX_COST_USD` and `ROUTING_MAX_CALLS` still apply. The effective ceiling is the smaller of the two.
- `deployment/operational_factory.py`: one ledger is created per run and given to both bindings. `engine_max_calls` caps the engine's calls and defaults to 2.
- Regression tests: `tests/test_aggregate_budget.py` (7 tests: shared call ceiling, shared cost ceiling with forwarded remainder, unknown cost blocking all models, refused request consuming a slot without money, separate ledgers keeping independent ceilings, a concurrent race for the last slot, invalid ceilings). `tests/test_provider_config.py` (aggregate limits required and positive). `tests/test_operational_factory.py` (substitution rules, placeholder refusal, engine call limit, and an offline wiring test showing both bindings share one ledger).

## 4. External configuration (no credentials)

Draft, outside the repository: `D:\arl_bloco2\run-01\config.json` and `D:\arl_bloco2\run-01\env.ps1`.

- The draft contains **no key**. Unknown keys are refused, so a key cannot be added to the file by mistake.
- The `substitution` block has `approved_by` and `authorization_reference` set to `REQUIRED_OPERATOR_TO_FILL`. **The factory refuses to start until the operator replaces both values.** This was verified: the draft is refused with "placeholder; operator authorization is required".
- Run 01 settings: 1 engine call, 1 provider call in total, $0.01 aggregate cap, `max_output_tokens=256` on both tiers, 60 s timeout.

## 5. Single controlled first call (plan)

- **Input:** a task authored for this test, not taken from RouterBench, not from any held-out partition: `"In one sentence, explain what a cryptographic hash function is."`.
- **Command (after authorization and credential setup):**

  ```powershell
  . D:\arl_bloco2\run-01\env.ps1
  cd D:\projetos\arl
  $env:PYTHONPATH = "D:\projetos\arl;D:\projetos\arl\upstream\llm-routing-engine"
  D:\arl_venv_lre\Scripts\python.exe scripts\run_harness.py --factory deployment.operational_factory:build_run
  ```

- **Expected outcomes (any of these is a valid result for one call):**
  - `status=success` with one model call, when the router chooses a tier and the verifier accepts the answer (the path validated offline in section 8), or
  - a non-success status with the engine's call-limit reason, when the verifier asks for escalation. The engine allows only one call, so the second call is refused without cost.
  - `run_harness.py` exits 0 only for `success`.
- **Stop conditions:** any call refused before sending, any `unknown cost` error, any cost above the aggregate cap, any response that is not a single completion. Stop and do not retry. Record the output.
- **Reasoning-token check:** GPT-5-family models may bill hidden reasoning tokens. Before the run, confirm in the provider's documentation that `max_tokens` also caps reasoning tokens. After the run, compare the dashboard's billed amount with the rate-card estimate in the output. If the billed amount exceeds the estimate, stop and report.
- **Evidence to keep:** the stdout JSON, the stderr, the timestamps, the provider's dashboard usage line for the call, the config file hash, and the `env.ps1` hash. Store them in `D:\arl_evidence\bloco2\run-01\`. Never store the key.

## 6. Credential procedure (operator, in the session only)

1. In the provider dashboard, create one API key for this test. Set a spending limit on the key if the provider offers one. Verify the limit in the dashboard before the run.
2. In the PowerShell session, enter the key without writing it to disk:

   ```powershell
   $secure = Read-Host "Provider key" -AsSecureString
   $env:ARL_PROVIDER_API_KEY = [System.Net.NetworkCredential]::new("", $secure).Password
   ```

3. Run section 5. Then clear it: `Remove-Item Env:ARL_PROVIDER_API_KEY`, and revoke the key in the dashboard after the test.
4. `ROUTING_API_KEY_ENV=ARL_PROVIDER_API_KEY` names the variable. The repository never holds the value.

## 7. Cost estimate (1 call, rate-card basis)

The preflight uses the adapter's own formula: input tokens are `ceil((len(system_prompt)+len(task))/4)`. For this task that is 23 tokens.

| Tier | Model | Minimum billed (1 output token) | Preflight maximum (adapter's check) | Worst billed (100 input tokens, 256 output) |
|---|---|---:|---:|---:|
| weak | mistralai/mistral-small-2603 | $0.0000041 | $0.000157 | $0.000169 |
| strong | openai/gpt-5.6-sol | $0.000145 | $0.007795 | $0.008180 |

- **Plan minimum:** $0.0000041 (weak tier, minimal output).
- **Plan maximum:** $0.008180 (strong tier, full output). The aggregate cap of $0.01 covers it, and the preflight admits the strong call (estimate $0.007795 < $0.01).
- For information only, and **not authorized**: a follow-up of 10 calls at the worst case would be about $0.082. It needs its own plan and authorization.

## 8. Offline validation performed (no provider calls)

- Full test suite: **488 tests OK**, Windows, Python 3.12, with the new tests included.
- Harness: exit 0, `LOCAL_GAPS=1` (licence, OSPS-LE-03.01, unchanged).
- **End-to-end, offline, through the real CLI** (`scripts/run_harness.py --factory deployment.operational_factory:build_run`), with the real trained LRE artifacts, the real pinned encoder, the upstream LRE checkout at `0e1bf796…`, and a **local fake Chat Completions server on loopback**. Every non-loopback connection was blocked. Result: exit 0, `status=success`, one model call to `mistralai/mistral-small-2603`, the router chose the weak tier, the verifier accepted the answer, and the cost was 1.425e-05 (23 × $0.15 + 18 × $0.60, per million). The one request reached the fake server with a Bearer header, the configured model, `max_tokens=256`, and two messages.
- Real artifacts and real pinned embedding, encoder loaded from the local snapshot, and **network blocked** (`socket.connect` replaced by an assertion): the draft was refused as expected (gate 1), and the dry-run copy built a `lre` runtime with two models, one shared ledger, `max_calls=1`, cap $0.01, and metadata `model_pair_frozen=false`. The dry-run copy is not evidence and not an authorization.

## 9. Authorization request (single consolidated request)

Please reply with an explicit, dated authorization that covers all of the following, or with the changes you want:

1. **Provider:** OpenRouter (Option A). Endpoint `https://openrouter.ai/api/v1/chat/completions`. Alternatively, Option B, with the official Mistral price confirmed.
2. **Models (substitution, declared as such):** weak `mistralai/mistral-small-2603` at $0.15 / $0.60 per 1M; strong `openai/gpt-5.6-sol` at $5 / $30 per 1M. Both at `max_output_tokens=256`. Scope `operational-smoke-only`. The frozen pair is unavailable, and the results will not be comparable to RouterBench.
3. **Budget:** aggregate cap **$0.01** and **1 provider call** for run 01. Maximum exposure $0.00818. This is an estimate, not a provider invoice.
4. **Credential:** you create a key with the spending limit set, enter it in the session as in section 6, and revoke it after the run. The key is never committed or written to disk.
5. **Input:** the task text in section 5 (authored, not held-out).
6. **Fill the two fields** in `D:\arl_bloco2\run-01\config.json`: `substitution.approved_by` (your name) and `substitution.authorization_reference` (the reference you issue).
7. **Confirm that the Option A pricing is acceptable** (OpenRouter rates at the time of the call are what the provider bills).

Not authorized by this request: any further call, any retry, held-out data, training, benchmark, Phase 3, or release.
