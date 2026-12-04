# Bloco 3: scientific closure and delivery consolidation

**Date:** 2026-12-04
**Main at closure:** `3f01529` (PRs #52 and #53 merged). Final validation of this main: section 8.
**Decision adopted:** option D of `BLOCO3-METHODOLOGICAL-DECISION.md`. The scientific track ends here. The operational harness is delivered. No scientific validity is claimed beyond what is listed below.

## 1. What is delivered (operational)

- **Harness:** the generic cascade engine, the weak-first policy, the native LLM Routing Engine path, the FrugalGPT native path, and the CLI `scripts/run_harness.py` with a factory entry point.
- **Provider boundary:** an OpenAI-compatible Chat Completions HTTP adapter (standard library only), a guard with per-model and **aggregate** call and cost ceilings (`BudgetLedger`), fail-closed live configuration, and an operator factory with external, credential-free configuration.
- **Execution record:** one live call, under explicit authorization, returned `status=success` through the real CLI (section 2). The call was the only provider request made in the project.

## 2. Results already obtained

### 2.1 Operational (real)

| Item | Result | Evidence |
|---|---|---|
| Live call through the real CLI | `status=success`, 1 model call, `mistralai/mistral-small-2603`, verifier accepted | `docs/evidence/bloco2/run-01/20261204T221615Z-stdout.json` |
| Tokens | 36 in, 43 out | same file |
| Estimated cost (rate card) | US$ 0.0000312 (`cost_source: configured_rate_card_estimate`) | same file, recomputed |
| Billed cost | **Not reconciled** (see limitations) | — |
| Latency | engine 1,093 ms; provider call 1,031 ms; process 7.7 s | record file |
| Aggregate cap enforced | US$ 0.01 and 1 call, confirmed before the call | `...-key-limit-check.json` |

### 2.2 Scientific and experimental (all on synthetic or certified-existing data)

| Result | Status | Limit |
|---|---|---|
| Phase 2 train-only artifact package (run 47152552477) | Validated: 12 files, hashes verified, `held_out_test_access=false` | The trained models were calibrated on the **original** pair, which is unavailable (section 3) |
| Phase 2 audit | PASS 15, FAIL 0, NOT_VERIFIABLE 2, verdict `INCOMPLETE` | Two items kept open (section 4) |
| Native runtime smokes (FrugalGPT and LRE) | CI-green with deterministic synthetic provider fixtures | Prove that the components execute together; no quality claim |
| Phase 3 comparative evaluator | Implemented and tested on synthetic fixtures (PR #47) | Not run on held-out rows. No benchmark result exists |
| EKV memory prototype (issue #39) | Synthetic fixtures. Lexical reference: Recall@1 = Recall@2 = Recall@3 = 1.0. Dense strategy: Recall@3 = 1.0, Recall@1 ≈ 0.52 | Fixture-specific. The fixture embeddings encode only the topic. No cross-method conclusion. No prior memory baseline existed in the repository |
| Verifier-gated cascade (PR #42, issue #38) | Synthetic experiment, not merged | Optional. Moved to the backlog (section 6) |

## 3. Formal record: the original benchmark cannot be executed with the frozen models

The Phase 2 artifacts and the RouterBench comparison were designed around the pair `mistralai/mistral-7b-chat` (weak) and `gpt-4-1106-preview` (strong). Both are unavailable from their providers, as checked on 2026-12-04:

- `mistralai/mistral-7b-chat` is not served by any checked provider. The Mistral 7B (`open-mistral-7b`) was retired on 2025-03-30 according to Mistral's model table. OpenRouter lists no such model, and its 7B page states that no provider has served it since 2026-03-17.
- `gpt-4-1106-preview` appears in OpenAI's deprecation table with a shutdown date of 2026-10-23 (replacement `gpt-5.6-sol`). The row layout is linearized, so the date should be confirmed on the page.

**Consequence:** the comparative benchmark defined for Phase 3, with the frozen pair and the frozen artifacts, cannot be executed. This is a material incompatibility of the project's external dependencies. It is not a code defect, and no one can fix it by changing the code.

## 4. The two NOT_VERIFIABLE items: kept open, not promoted

- `calibration.validation_only` and `training.train_only` require **row-level** identity for the training and calibration reads. The archived log proves partition hashes and counts (train `4fd05ea7…`, validation `b0cad73c…`, 26,266 and 2,925 rows), and the code derives each `query_id` from the pinned source row. No retained record contains the row identity used at runtime.
- Both items remain `NOT_VERIFIABLE`. The audit verdict remains `INCOMPLETE`. This is recorded in `docs/phase2-audit/REASSESSMENT-2026-12-04.md`.
- Closing them needs either an archived train/validation-only corpus with per-row manifests (which reads the corpus archive, so it needs its own decision), or a future training run that logs row identities. Neither is authorized.

## 5. Limitations of the calibration with substitute models

The only live call used `mistralai/mistral-small-2603` (weak) and `openai/gpt-5.6-sol` (strong), declared as `operational-smoke-only`. Accordingly:

1. **No calibration validity.** The thresholds `alpha` and `tau`, the verifier, the router, and the FrugalGPT policy were produced from the original pair's answers and costs. Their meaning does not transfer to the substitutes.
2. **No quality claim.** The one answer was judged acceptable by the verifier, which is a calibrated component applied out of its calibration domain. The answer also contained an imprecise factual statement about hash uniqueness (`BLOCO2-RUN01-RESULT.md`, section 5). The harness does not evaluate answer correctness.
3. **No comparability.** The results cannot be placed next to the RouterBench tables.
4. **Recalibration would need new outcome data.** RouterBench records the original models' outcomes, not the substitutes'. A valid calibration of the substitutes requires new labelled outcomes and new training. That is outside this block and is not authorized.

## 6. Cost: estimated versus billed

- Estimated (rate card, recomputed): US$ 0.0000312 for the single call. Maximum exposure under the caps: US$ 0.01.
- Billed: not reconciled. The key's usage must be read in the OpenRouter dashboard. Until that is done, the billed amount is unknown. The operational PASS does not depend on it, because the cap was enforced locally and the provider limit was confirmed before the call.

## 7. Preserved artifacts, logs, hashes and recovery

| Artifact | Location | SHA-256 (or identifier) | Recovery |
|---|---|---|---|
| Trained package ZIP | `D:\arl_evidence\phase2\package\` and `C:\arl_evidence_copy\phase2\` | `e6de2225849de3dc26e0e2019090284de91308aa462481a8501b0bc5f6a6c0c2` | `RESTORE.md` in that folder; `scripts/fetch_phase2_package.py` while the GitHub copy lasts |
| `provenance.json` | same | `220eb2bf1b8546e76be556185a8ff4223d3751c1554c691936e1b638a2377bbb` | attested: `gh attestation verify` (exit 0) |
| Build attestation | GitHub | attestation `75977158`, Rekor `4233982433` | `gh attestation verify` |
| Training log (run 47152552477) | `docs/evidence/phase2-training/` | `2035271019997818c17b692019300e1b57d5e0f02ccbaaee593bc0a22d62e572` | committed |
| Corpus-gate log (run 46901600809) | `docs/evidence/phase2-training/` | `1187ddefca06ddac9e0421c74942f6bbdcd6b905c24da932f252f191ed23da33` | committed |
| Run 01 real attempts and call | `docs/evidence/bloco2/run-01/` and `D:\arl_evidence\bloco2\run-01\` | per-file hashes in `MANIFEST.json` | committed; canonical stdout hash `d8d96eb6…` |
| Preserved Actions copy | GitHub artifact `15880881031` | retention until `2027-03-04` | refreshed by every PR verification run |

The package was re-verified in this block: `SHA256SUMS` passed in both local copies, and the validator returned `status=valid`.

**Independent backup is not done.** Two copies exist, but both are on the same machine. An off-host copy needs a destination chosen by the user. Until then, the only durable copy is the GitHub preserved artifact, which expires on 2027-03-04 unless refreshed. This is a delivery risk to be decided by the user (section 9).

## 8. Final validation of main

Executed on a clean worktree of the final main (see the closing report for the exact commands and output). Results are recorded there.

## 9. Decision for Bloco 4 (publication of v0.0.1)

Bloco 4 is taken to mean the publication of v0.0.1. The user did not define it, so this decision states its scope.

- **Technical GO** for the release candidate at main `3f01529`, for the operational harness. The scientific limitations in sections 3 to 5 are documented, and they do not block the operational delivery.
- **NO-GO for publication until:**
  1. the user chooses a license (OSPS-LE-03.01 is a local GAP, and a release triggers the release-conditioned controls);
  2. the user gives explicit authorization to publish, including the tag;
  3. the release-conditioned checks are run after the release is observed, and every newly applicable gap is reported;
  4. the platform settings are verified by the user: MFA, branch protection and deletion protection are `UNKNOWN_EXTERNAL` in the local harness;
  5. the off-host backup decision in section 7 is made, or accepted as a documented risk.
- **Not a blocker:** the NOT_VERIFIABLE items, the substitute calibration limits, the unreconciled billing, and the optional experiments. Each is documented in section 4 to 6 and in the backlog.
