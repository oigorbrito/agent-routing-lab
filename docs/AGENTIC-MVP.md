# Agentic MVP (isolated branch)

Six responsibilities plus TUI: Agent and AI (Pydantic AI Slim), Cascade (ARL),
Context (JetBrains-inspired request-only masking), Tools (Pydantic Harness),
Environment (BoxLite), TUI (Pax). Upstream pin: ba7d24e967df589123fbcdd696ae341addc197a9.

Offline MVP gate: synthetic models, native tools, workspace continuity, Pax,
and trajectory-based routing. A conservative opt-in TrajectoryPolicy escalates
on explicit retry signals or a weak-step cap, without de-escalating inside a run.
It is not a trained router or a quality estimator. Existing textual LRE/FrugalGPT
routing and prior deterministic conformance fixtures remain unchanged.

Deferred by owner decision: production monetary enforcement and real provider
pricing/transport certification. Keep reservation code and regression tests.
This is not authorization to send paid requests. No production entry point.
Do not fall back to LocalWorkspace. Real VM isolation and interactive Pax
validation remain separate offline MVP gates.
