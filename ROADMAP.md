# Roadmap — Empirical Cascade Assembly

## North star

Assemble one cascade from **original, benchmarked modules** taken from existing projects. This repository selects, pins, and connects upstream implementations through thin adapters. It does not invent replacement routers, verifiers, cascade algorithms, or caches.

The target is an empirical Frankenstein: the best-supported module for each responsibility, with original code, weights, configuration, license, benchmark context, and limitations preserved. Published results guide selection; they are not measurements of the assembled combination.

## Selection rule

Select per responsibility, not by one overall leaderboard:
- Predictive router: use published router comparisons at the relevant operating point.
- Cascade policy: select the original sequential decision logic with the strongest relevant cost-quality evidence.
- Verifier: keep the original scorer, embedding model, weights, and calibrated threshold together.
- Cache: optional; include only when measured benefits justify correctness and staleness risks.
- If a paper reports only an integrated system result, do not attribute it to one internal module without ablation evidence.

The source-level candidates and provisional role choices are in [Empirical Module Map](docs/EMPIRICAL-MODULE-MAP.md).

## Adapter foundation

Use the existing Haystack Component contract and integration conventions as the generic adapter base. Do not build or benchmark a separate adapter framework. See [Adapter Foundation Decision](docs/ADAPTER-FOUNDATION.md).

## Current baseline

The repository contains an initial native cascade prototype and adapter experiments. The native weak-first policy is scaffolding only—not an empirical winner and not the intended production policy. Existing CI validates code contracts, not performance of imported modules.

## Milestone 3 — Select and integrate upstream modules (P0)

**Priority: P0 | Purpose: assemble the empirical Frankenstein from original implementations**

- [ ] Complete the module inventory: exact source path, callable/API, model and embedding dependencies, artifacts, license, and pinned source revision.
- [ ] Build a role-by-role evidence matrix; separate direct module metrics from end-to-end project metrics.
- [ ] Pin one provisional winner per role and retain runner-ups behind the same adapter contract.
- [ ] Replace the native weak-first policy/verifier in the production path with selected upstream modules; retain native code only as test scaffolding.
- [ ] Integrate FrugalGPT cascade/scoring, LLM Routing Engine router/verifier, and optional cache where APIs and artifacts are compatible.
- [ ] Treat RouteLLM families as alternatives; do not presume a project-level headline establishes the best family.
- [ ] Write thin adapters only: contract translation, dependency isolation, lifecycle, and provenance. Do not port or rewrite algorithms.
- [ ] Pin upstream commits, checkpoints, embedding model IDs, thresholds, dependencies, and licenses.
- [ ] Add fixture-based adapter contract tests. These are compatibility tests, not performance benchmarks.

**Acceptance criteria**
- Every module maps to an upstream source file and pinned revision.
- Every selection has an empirical rationale and explicit limitations.
- Original algorithms/artifacts remain intact; adapters contain no substitute routing logic.
- One request can traverse router → weak model → verifier → accept/escalate → final model with a trace.
- No local performance benchmark is run during this milestone.

## Milestone 4 — Local comparative benchmark (P2; gated)

**Priority: P2 | Purpose: measure the assembled combination after integration**

- [ ] Obtain explicit approval to begin local benchmarking.
- [ ] Freeze module revisions, model pool, artifacts, thresholds, and adapter configuration.
- [ ] Use one held-out workload and consistent quality/cost/latency accounting.
- [ ] Compare the assembled system with upstream and simple baselines under the same protocol.
- [ ] Attribute results to individual components only where ablations support it.
- [ ] Publish traces, configuration, source hashes, and limitations.

**Acceptance criteria**
- No local winner is declared from incomparable published results.
- Every measured result is reproducible and has provenance.
- Benchmarking begins only after integration is complete and the user authorizes it.
