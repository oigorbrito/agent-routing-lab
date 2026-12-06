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

## Real VM verification

At commit 2486647782992a49d9220c4988624fa6e721884d, both workflows completed successfully:
- [Real BoxLite gate 47602969019](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47602969019): KVM probe, dependency installation, targeted AppArmor profile, real VM test, and ARL_REAL_BOXLITE_PASS.
- [Offline regression 47602969042](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47602969042): all eight test steps, including all seven modules in one streamed session.

The real VM probe verifies host-file and environment sentinel isolation, failed
guest external connection, native write and shell operations across model
handoff, workspace identity and teardown. These are bounded smoke assertions,
not a comprehensive security audit. At commit 2fc105e53133c1111669cf41f552b9994dde2806, both the [real seven-module session](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47604230197) and [offline regression](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47604230217) passed.

Ubuntu 26.04 hosted runner initially lacked usable KVM. Ubuntu 24.04 with
upstream-style KVM device permissions progressed to VM boot; kernel audit logs
in run 47602823962 identified AppArmor denial of bundled Bubblewrap. The
targeted upstream-style AppArmor profile for the pinned executable resolved it.
The profile and device permission adjustment are for disposable CI only, not
general host setup instructions. Global user namespace restriction and the
BoxLite jailer were not disabled.

## Decision and remaining work

GO for the offline functional MVP. NO-GO for unrestricted production operation
or paid inference. The unified real-VM interactive session passed with synthetic models. Real provider integration and quality/cost evaluation are not yet established.

Production monetary enforcement and provider pricing/transport certification
remain deferred by owner decision. Preserve reservation regression tests.
No paid compute, training, held-out evaluation, implicit local workspace
fallback, or merge authorization.

## Configurable offline entry point

A JSON configuration selects the tested image, offline mode and weak step cap.
From the pinned environment with ARL on PYTHONPATH:

```sh
export ARL_AGENTIC_CONFIG=/absolute/path/to/arl/examples/agentic-offline.json
pax --agent harness.agentic_mvp.pax_operational:agent
```

This is a deterministic workspace probe, not a general coding assistant.
The configuration rejects live mode. Use only on a validated BoxLite host.
The new configuration smoke is pending CI at publication.
