# Project Roadmap

This roadmap is an execution plan for evolving Agent Routing Lab from isolated upstream adapters into a reproducible environment for composing and comparing routing, scoring, verification, and cascade policies.

The roadmap is evidence-driven: a phase is complete only when its exit criteria are met by code, tests, or recorded benchmark artifacts. A planned capability is not treated as implemented merely because its design is documented.

## Current baseline

- [x] Common adapter contract and manifest.
- [x] JSON-over-stdio process bridge with a fresh process per evaluation.
- [x] Adapter conformance checks and repository tests.
- [x] Scoped FrugalGPT adapter for native `LLMChain.predict` over precomputed responses.
- [x] Scoped LLM Routing Engine adapter for native router/verifier decisions over precomputed inputs.
- [x] Pinned upstream revisions and adapter-specific CI checks.
- [x] Local RouterBench comparison runner and documented evaluation protocol.
- [ ] Successful end-to-end RouterBench training and held-out comparison with metrics. The runner exists, but a complete successful run has not yet been demonstrated.
- [ ] Cross-project policy composition through a shared runtime interface.

## Principles and constraints

1. **Adapters stay thin.** Keep upstream projects independent; do not copy their runtimes into this repository.
2. **Preserve native behavior.** An adapter must identify exactly which upstream entry point it invokes and what behavior it does not cover.
3. **Normalize boundaries, not algorithms.** Normalize inputs, outputs, errors, metadata, and lifecycle. Do not silently rewrite an upstream policy.
4. **Reproducibility is mandatory.** Pin source revisions, dataset revisions and hashes, model/config identifiers, seeds, split IDs, and dependency versions.
5. **No test leakage.** Train on train, calibrate/select on validation, and use test only for final reporting.
6. **Measure trade-offs.** Report quality and cost together with latency, escalation, and uncertainty where available.
7. **Fail closed.** Missing models, incompatible artifacts, absent metrics, or incomplete runs must produce explicit failures—not silent fallback or fabricated results.
8. **Keep data local by default.** Do not commit datasets, provider responses, credentials, checkpoints, embeddings, or generated benchmark artifacts unless a reviewed policy explicitly permits it.

## Execution phases

### Phase 1 — Stabilize the shared adapter foundation

**Goal:** Make isolated integrations predictable and safe to compose later.

- [x] Define the adapter manifest and evaluation contract.
- [x] Implement the process-isolated JSON-over-stdio bridge.
- [x] Add reusable contract/conformance tests.
- [ ] Define a versioned input/output schema for query, candidate response, model identity, cost, latency, quality metadata, and trace metadata.
- [ ] Define typed error categories: invalid input, unsupported capability, upstream failure, timeout, protocol violation, and artifact/configuration mismatch.
- [ ] Add contract-version negotiation and explicit capability discovery.
- [ ] Add deterministic timeout, cancellation, and cleanup tests for process adapters.
- [ ] Add fixture-based compatibility tests that run without network access or model-provider credentials.

**Exit gate G1**

- Every adapter passes the same conformance suite.
- Invalid requests and upstream failures are distinguishable and machine-readable.
- A process crash or timeout cannot corrupt the next evaluation.
- Contract and capability versions are documented and tested.

### Phase 2 — Complete independent adapter coverage

**Goal:** Treat each upstream module as an independently testable component before composition.

- [x] FrugalGPT: scoped native LLMChain policy adapter.
- [x] LLM Routing Engine: scoped native router/verifier adapter.
- [ ] FrugalGPT: expose scorer outputs and optimizer decisions as separately inspectable stages where upstream APIs permit.
- [ ] LLM Routing Engine: expose router, verifier, and cascade decisions as separately inspectable stages.
- [ ] Add adapter metadata for upstream revision, configuration fingerprint, supported inputs, and known limitations.
- [ ] Add deterministic fixtures for representative easy, ambiguous, and difficult examples.
- [ ] Add a third independently implemented baseline adapter (for example, always-cheap or always-strong) to validate that the harness is not coupled to the two current upstreams.

**Exit gate G2**

- Each module can be invoked alone through the shared contract.
- Each adapter reports its own decision and provenance.
- Tests prove that adapter behavior is not accidentally substituted by another upstream implementation.
- Unsupported upstream features are explicitly declared rather than approximated silently.

### Phase 3 — Establish a trustworthy benchmark baseline

**Goal:** Produce the first reproducible, end-to-end comparison before adding hybrid policies.

- [x] Implement a local RouterBench comparison runner.
- [x] Pin RouterBench data revision and verify the dataset file hash before loading.
- [x] Use a shared deterministic train/validation/test split for the compared policies.
- [x] Keep threshold calibration on validation and final reporting on held-out test.
- [x] Include always-weak, always-strong, random, and pair-oracle reference policies in the runner.
- [ ] Complete one full run successfully from clean checkout through artifact generation.
- [ ] Review the generated split manifest, model/artifact fingerprints, and metric calculations.
- [ ] Publish a compact result report with sample counts, exclusions, confidence intervals or repeated-seed variation, and known limitations.
- [ ] Add a small smoke dataset/test mode to validate the complete pipeline cheaply before a full training run.

**Required metrics**

| Dimension | Minimum reporting |
|---|---|
| Quality | Mean task-quality score and task-specific quality distribution |
| Cost | Mean cost per query, total cost, and cost distribution |
| Quality/cost trade-off | Quality at matched cost and cost at matched quality where supported |
| Routing | Weak/strong selection rates and escalation rate |
| Latency | Median and p95 end-to-end latency; stage-level latency when measurable |
| Reliability | Failure, timeout, and missing-output rates |
| Calibration | AUC/Brier or other justified diagnostics for learned scorers |
| Uncertainty | Confidence intervals or variation across fixed seeds |

**Exit gate G3**

- A clean, documented command completes from pinned inputs to final report.
- All compared policies use the same held-out examples and comparable cost accounting.
- The report includes baselines and uncertainty, and distinguishes measured results from estimates.
- Artifacts contain enough provenance to reproduce or audit the run.
- No metric is described as real/measured unless it was produced by the executed run.

### Phase 4 — Add a composition runtime

**Goal:** Compose independently tested stages without binding the harness to one upstream architecture.

- [ ] Define a small policy interface for stages such as scorer, router, verifier, selector, and executor.
- [ ] Define a normalized decision object containing selected candidate/model, confidence or score when available, reason code, escalation flag, and provenance.
- [ ] Implement a sequential pipeline that can connect compatible stages.
- [ ] Support explicit routing and fallback rules with bounded retries and timeouts.
- [ ] Make stage order and configuration declarative (for example, YAML/JSON), validated against a schema.
- [ ] Preserve per-stage traces so a final answer can be attributed to each decision.
- [ ] Add compatibility checks that reject invalid stage combinations before execution.

**Initial compositions to evaluate**

1. FrugalGPT scorer/optimizer with the LRE router as an alternative decision stage.
2. LRE router with an independently replaceable verifier.
3. Router plus verifier plus a separately configured escalation policy.
4. Native FrugalGPT and native LRE policies as unchanged reference compositions.
5. Simple baselines built from the same composition interface.

**Exit gate G4**

- At least two hybrid compositions run through the same runtime and benchmark interface.
- Each stage can be replaced without modifying unrelated adapters.
- The runtime records decisions, stage timings, errors, and selected model for every query.
- Native upstream baselines remain available and are not silently modified by composition.

### Phase 5 — Run controlled policy experiments

**Goal:** Determine whether composition provides a measurable improvement rather than assuming that more modules are better.

- [ ] Compare native policies, simple baselines, and hybrid compositions on the same dataset and splits.
- [ ] Evaluate quality at fixed cost budgets and cost at fixed quality targets.
- [ ] Perform ablations: remove verifier, replace scorer, disable escalation, and vary thresholds.
- [ ] Test multiple seeds or repeated splits where the dataset supports it.
- [ ] Analyze performance by query difficulty, model pair, and failure category.
- [ ] Measure latency overhead introduced by each additional stage.
- [ ] Evaluate robustness to missing candidate responses, malformed outputs, and unavailable stages.
- [ ] Record negative results and cases where composition is not beneficial.

**Exit gate G5**

- Every claimed improvement is supported by held-out measurements and uncertainty.
- Ablations identify which components contribute to the result.
- Cost and latency overhead are included in conclusions.
- Results are reproducible from versioned experiment configurations.

### Phase 6 — Operationalize experiments and results

**Goal:** Make experiments easy to launch, inspect, compare, and reproduce.

- [ ] Provide a CLI for listing adapters, validating configurations, running a single example, and launching experiments.
- [ ] Store experiment manifests with source revisions, data hashes, configuration, seed, environment, and output artifact references.
- [ ] Generate machine-readable JSON/CSV results and a human-readable Markdown report.
- [ ] Add experiment comparison tooling for quality/cost/latency and policy ablations.
- [ ] Add CI gates for unit tests, adapter conformance, and small offline smoke experiments.
- [ ] Keep expensive training and full-dataset evaluation opt-in; do not make normal pull-request CI depend on long or network-sensitive runs.
- [ ] Document setup, data access, privacy, artifact handling, and troubleshooting.

**Exit gate G6**

- A new user can validate the environment, run a smoke experiment, and understand the report using documented commands.
- Every result links to its exact experiment manifest and provenance.
- CI catches contract regressions without requiring provider credentials or full benchmark training.

## Recommended implementation order

The next work should follow dependency order, not parallel feature accumulation:

1. **Finish G3 first:** get the current RouterBench runner through one complete clean run and validate its artifacts and metrics.
2. **Close G1/G2 gaps:** version the contract, standardize errors/metadata, and complete adapter conformance.
3. **Implement G4 minimally:** build the smallest composable pipeline and one hybrid policy; avoid a generic plugin framework until a concrete experiment requires it.
4. **Run G5:** compare the hybrid against native policies and baselines with ablations.
5. **Build G6 around proven workflows:** add CLI/reporting only after the experiment lifecycle is stable.

## Definition of done for the project

The project is delivering its intended value when an experiment can select independently versioned modules, compose them through a stable contract, execute them over a shared dataset and split, and produce an auditable comparison of quality, cost, latency, routing behavior, and uncertainty—without requiring upstream projects to be merged or rewritten.

## Status vocabulary

- **Done:** implemented and verified by an explicit test or artifact.
- **In progress:** implementation exists but its exit gate is not yet satisfied.
- **Planned:** not implemented.
- **Blocked:** cannot proceed until a named dependency or external condition is resolved.

Do not mark a gate complete based on documentation alone.
