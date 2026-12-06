# Agentic MVP (isolated branch)

## Architecture
Six responsibilities plus TUI: Agent and AI (Pydantic AI Slim), Cascade (ARL),
Context (JetBrains-inspired request-only masking), Tools (Pydantic Harness),
Environment (BoxLite), TUI (Pax). Upstream pin: ba7d24e967df589123fbcdd696ae341addc197a9.

## Verified baseline
At ARL commit b3faca0523ac8ca80950a251a02306d6e1624f69, workflow
[47601605152](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47601605152)
passed the full offline integration, including the seven-module streamed session.
The session uses synthetic models, native tools, upstream FakeBoxLite inside
a network-disabled disposable container, adaptive routing, context projection
and Pax native editor/session. It is not a real micro-VM isolation result.

TrajectoryPolicy escalates on typed retry signals or a weak-step cap and stays
strong within a run. This is a heuristic, not a trained router or quality
estimator. Existing textual LRE/FrugalGPT routing remains unchanged.

## Reproduce
On the feature/agentic-mvp branch, the workflow agentic-mvp.yml fetches exact
source commits, installs the upstream locked dependencies and runs the offline
probes in a disposable Docker image without network access. See that workflow
for executable commands. The separate agentic-boxlite-live.yml gate must run
on a runner with working KVM. No local workspace fallback is permitted.

## Remaining gates
Real VM gate [47601605125](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47601605125)
stopped at KVM access before boot. Try standard Ubuntu 24.04 hosted runner with
account-specific device ACL if the device exists; require actual KVM API probe.
No paid compute, training or held-out evaluation. Production monetary
enforcement and provider pricing/transport certification are deferred by owner
decision. Keep reservation regression tests. No paid inference authorization
or production entry point. No merge authorization.
