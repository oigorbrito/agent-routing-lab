# Agentic MVP (isolated branch)

Six responsibilities plus TUI: Agent and AI (Pydantic AI Slim), Cascade (ARL),
Context (JetBrains-inspired request-only masking), Tools (Pydantic Harness),
Environment (BoxLite), TUI (Pax). Upstream pin: ba7d24e967df589123fbcdd696ae341addc197a9.

This first increment tests a deterministic weak-to-strong handoff with a synthetic
tool. It is not trained routing, does not use LRE/FrugalGPT artifacts for agentic
decisions, and does not authorize live inference. Existing textual routing is
unchanged. Request count limit is not a monetary ceiling. Before live execution,
validate per-attempt budget reservation, real sandbox isolation and Pax integration.
Do not fall back to LocalWorkspace. No production entry point is exposed.
