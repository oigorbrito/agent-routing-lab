# Bloco 3: methodological decision (prepared, not authorized)

**Question:** can the comparative benchmark (Phase 3, held-out) run next, given the retirement of the original models and the two `NOT_VERIFIABLE` items of the Phase 2 audit?

## 1. Facts that constrain the decision

1. **The frozen pair is unavailable at its providers** (`docs/LIVE-PROVIDER-TEST-PLAN.md`, sources retrieved 2026-12-04). `mistralai/mistral-7b-chat` is not served, and the Mistral 7B was retired on 2025-03-30. The GPT-4-family snapshot `gpt-4-1106-preview` has a listed shutdown date of 2026-10-23.
2. **The trained artifacts are calibrated to the frozen pair.** The LRE router and verifier thresholds, and the FrugalGPT policy, budgets and scorers, come from that pair's outcomes and costs. The Bloco 2 run used substitutes for an operational smoke only. Its results have no calibration validity.
3. **The Phase 2 audit verdict is `INCOMPLETE`:** 15 PASS, 2 `NOT_VERIFIABLE` (`calibration.validation_only`, `training.train_only`). Both need row-level identity, which no retained record contains (`docs/phase2-audit/REASSESSMENT-2026-12-04.md`).
4. **The RouterBench outcome data covers the original models, not the substitutes.** A substitute cannot be calibrated from the existing data.

## 2. Options

| Option | What it requires | Scientific validity | Assessment |
|---|---|---|---|
| **A. Phase 3 on the frozen pair now** | The frozen pair served by a provider | Would be valid | **Impossible**: the models are unavailable (fact 1). |
| **B. Phase 3 on substitutes with the existing artifacts** | Paid held-out inference with the substitutes | **Invalid.** The calibration does not apply (fact 2). | **Rejected.** It would produce numbers without meaning. |
| **C. New Phase 2 for a new pair** | Outcomes for the substitutes on train and validation, which means paid inference over the training partitions. Then training and calibration. Then a new audit. Then a held-out Phase 3 under a new protocol. | Valid only if every stage is provenance-complete and the audit resolves the NOT_VERIFIABLE items. | **Possible, but large.** It needs a cost estimate, a compute plan, and three separate authorizations. Not decided here. |
| **D. Close the scientific track, keep the harness operational** | Nothing paid. Declare that v1 makes no comparative claim. Record the run-01 smoke as operational only. | Makes no claim, so none can be invalid. | **Recommended for now.** It is the only option that needs no new authorization and changes no artifact. |

## 3. The two NOT_VERIFIABLE items

- They are not caused by a defect in the code. They are caused by the absence of **row-level identity** in the training and calibration records. The log proves the partition-level hashes and the counts, but not which row each step read.
- **Closure path 1 (no training):** publish a train/validation-only archive with per-row manifests, built by a documented extraction. This reads the corpus archive, which contains test bytes in the runner's storage. That is the disclosure already in the audit, so it needs an explicit decision and an isolated procedure.
- **Closure path 2 (training):** a future run that logs row identities. This is Option C and needs authorization.
- **If neither path is authorized,** the two items stay `NOT_VERIFIABLE` permanently. That is acceptable under Option D, because Option D makes no claim that depends on them.

## 4. Recommended decision for Bloco 3

**Adopt Option D.** Concretely:

1. Bloco 3 does **not** run held-out inference, a benchmark, or Phase 3.
2. The result of Bloco 2 stands as an **operational** smoke. No document may cite it as calibration or comparison evidence.
3. The Phase 2 audit stays `INCOMPLETE`, with the two items open and documented.
4. Phase 3 is reopened only if **all** of the following hold: (a) a frozen model pair is served by a provider at a documented endpoint and price; (b) its artifacts have a provenance that includes row-level identity, or the two items are closed by an explicit decision; (c) a new protocol is frozen and signed off before any held-out row is read; (d) the user gives a separate authorization with a budget.

## 5. Decision the user must make

- **D (recommended):** no further paid or training work. Close Bloco 3 as a documented decision.
- **C:** request a cost estimate for the substitute outcomes and the training compute. No paid work starts before that estimate and a separate authorization.

No option in this document executes anything.
