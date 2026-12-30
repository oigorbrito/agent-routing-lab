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
The operational configuration, multi-turn workspace reuse and unique tool-call identities passed. The native Pax CLI enters the managed agent context and removes the fresh BoxLite workspaces it owns at exit. Consequently, a persisted transcript does not guarantee that its former workspace remains available; cross-process workspace resume is outside this offline acceptance scope.

## Offline acceptance record

Validated source: 40aafadc495c1d73387ad693e1eeaaacdc98f884.
- [Real VM and operational CLI 47607917444](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47607917444): success, including the real streamed seven-module session, configuration and consecutive turns, standalone owned-workspace failure/cancellation teardown, and native Pax CLI inventory comparison.
- [Offline regression 47607917471](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47607917471): success.

Confirmed log markers: ARL_REAL_BOXLITE_PASS, ARL_OPERATIONAL_CONFIG_PASS,
ARL_WORKSPACE_LIFECYCLE_PASS and ARL_MANAGED_CLI_PASS.
CLI normal-exit cleanup and standalone failure/cancellation cleanup are
separate tests, not proof of all CLI failure paths or abrupt process death.

The initial CLI inventory test used the wrong SDK method; BoxLite 0.10.7
exposes list_info(). The subsequent test held the exclusive runtime directory
lock while spawning Pax. The passing test takes independent sequential
inventory snapshots in separate processes, without disabling protection.

Decision: GO for credential-free operational MVP on the tested runner.
Real-provider readiness is a separate phase. Do not infer model quality,
cost savings, production security, arbitrary task solving or authorization
to merge from these synthetic tests. Monetary enforcement remains deferred.


## Local model mode (loopback only, no key, no cost)

`mode: "local"` connects both tiers to an OpenAI-compatible server on this machine,
such as Ollama. Example: `examples/agentic-local.json`.

```sh
export ARL_AGENTIC_CONFIG=/absolute/path/to/arl/examples/agentic-local.json
pax --agent harness.agentic_mvp.pax_operational:agent
```

- `base_url` must be `scheme://host:port` on `localhost`, `127.0.0.1` or `::1`.
  Remote providers stay unauthorized. `/v1` is appended.
- No credential is read. The OpenAI SDK client uses `max_retries=0`, so each model
  request is one attempt.
- Both models must support **tool calling**: the agent only acts through tools.
  Check with `ollama show <model>` (Capabilities must list `tools`). The official
  `gemma3` tags may not; the example uses `qwen3` tags, which is an assumption to
  verify on your machine, not a tested recommendation.
- The BoxLite host requirements of the operational entry point are unchanged.

Evidence: `tests/agentic_local_mode.py` validates the configuration rules and runs a
real OpenAI SDK round trip, including a tool call, against a fake server on 127.0.0.1
inside the network-disabled container. It has not run against a real Ollama server.

## Provider errors and the reservation ledger

`ReservedModel` re-raises the provider's own exception. When the cause chain shows a
failure to connect (`ConnectionRefusedError`, `httpx.ConnectError`,
`httpx.ConnectTimeout`), nothing was sent: the reservation is returned and the ledger
stays usable. Any other failure is still an unknown charge that freezes the ledger;
the refusal is attached to the original exception as a note. Covered by
`tests/agentic_budget_transport_smoke.py` and the closed-port case in
`tests/agentic_local_mode.py`.

## Running these tests locally

The agentic modules depend on pydantic-ai from a pinned source checkout, so they are
excluded from the wheel (`pyproject.toml`) and are not part of
`python -m unittest discover -s tests`. To run the offline suite as CI does:

```sh
sh scripts/run_agentic_tests.sh
```

It needs Docker and git, builds a disposable image from the pinned source, and runs
the nine offline tests with `--network none`. The real BoxLite (KVM) gate is CI only.
