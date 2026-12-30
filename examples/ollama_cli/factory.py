"""Local Ollama factory for scripts/run_harness.py: a real model, no account, no cost.

It runs the same guarded HTTP path as a paid provider (``ChatCompletionsHTTPAdapter``
behind ``GuardedProvider`` and one shared ``BudgetLedger``), pointed at Ollama's
OpenAI-compatible endpoint on this machine. Nothing is downloaded or installed here.

Live mode stays an explicit opt-in. Typical run, after ``ollama pull`` of both models::

    export ROUTING_LIVE_ENABLED=1
    export ROUTING_PROVIDER=openai-compatible-chat-completions
    export ROUTING_KEYLESS_LOOPBACK=1
    export ROUTING_TOTAL_MAX_COST_USD=0.01      # a ceiling is mandatory; local calls cost 0
    export ROUTING_TOTAL_MAX_CALLS=2
    export ROUTING_REQUEST_TIMEOUT_SECONDS=300  # CPU inference can be slow
    python scripts/ollama_preflight.py
    python scripts/run_harness.py --factory examples.ollama_cli.factory:build_run \\
        --trace-db runs/ollama-trace.sqlite

Optional settings (defaults in brackets):

- ``ARL_OLLAMA_URL`` [http://127.0.0.1:11434]: must be loopback.
- ``ARL_WEAK_MODEL`` [gemma3:1b] and ``ARL_STRONG_MODEL`` [gemma3:4b].
- ``ARL_TASK`` and ``ARL_EXPECT``: the task and the text a correct answer must contain.
  The default task has one checkable answer, so the verifier is deterministic.

The verifier only checks that ``ARL_EXPECT`` appears in the answer. It is a smoke
check of the cascade on a real model, not a quality evaluation.
"""
from __future__ import annotations

import os
from collections.abc import Mapping

from cascade.contracts import RunRequest
from cascade.strategies import WeakFirstStrategy
from deployment.http_chat_adapter import is_loopback_endpoint
from deployment.provider_config import load_provider_config
from deployment.provider_factory import build_guarded_http_model_binding
from deployment.provider_guard import BudgetLedger
from harness import CascadeBinding, HarnessRuntime

DEFAULT_URL = "http://127.0.0.1:11434"
DEFAULT_WEAK_MODEL = "gemma3:1b"
DEFAULT_STRONG_MODEL = "gemma3:4b"
DEFAULT_TASK = "What is 17 + 25? Answer with the number only."
DEFAULT_EXPECT = "42"


def chat_completions_url(base_url: str) -> str:
    """Return Ollama's OpenAI-compatible endpoint for ``base_url`` (loopback only)."""
    base = base_url.strip().rstrip("/")
    if not is_loopback_endpoint(base):
        raise ValueError(
            "ARL_OLLAMA_URL must be a loopback address (localhost, 127.0.0.1, ::1). "
            "From WSL2 to Ollama on Windows, see docs/LOCAL-MODELS.md."
        )
    return f"{base}/v1/chat/completions"


def build_run(environ: Mapping[str, str] | None = None) -> tuple[HarnessRuntime, RunRequest]:
    env = os.environ if environ is None else environ
    provider = load_provider_config(env)
    if not provider.enabled:
        raise ValueError("live provider mode is disabled; set ROUTING_LIVE_ENABLED=1 (see module docstring)")

    endpoint = chat_completions_url(env.get("ARL_OLLAMA_URL", DEFAULT_URL))
    weak_id = env.get("ARL_WEAK_MODEL", DEFAULT_WEAK_MODEL).strip()
    strong_id = env.get("ARL_STRONG_MODEL", DEFAULT_STRONG_MODEL).strip()
    if not weak_id or not strong_id or weak_id == strong_id:
        raise ValueError("ARL_WEAK_MODEL and ARL_STRONG_MODEL must be two different, non-empty model names")
    task = env.get("ARL_TASK", DEFAULT_TASK).strip()
    expect = env.get("ARL_EXPECT", DEFAULT_EXPECT).strip()
    if not task or not expect:
        raise ValueError("ARL_TASK and ARL_EXPECT must not be empty")

    # One ledger for the whole run: the call ceiling covers both models.
    ledger = BudgetLedger(max_cost_usd=provider.total_max_cost_usd, max_calls=provider.total_max_calls)
    models = {}
    for model_id in (weak_id, strong_id):
        binding, _guard = build_guarded_http_model_binding(
            provider, model_id=model_id, endpoint_url=endpoint,
            input_price_per_million=0.0, output_price_per_million=0.0, ledger=ledger,
        )
        models[model_id] = binding

    strategy = WeakFirstStrategy(lambda _task, answer: expect in answer)
    runtime = HarnessRuntime(models=models, cascade=CascadeBinding(strategy=strategy), execution_path="cascade")
    request = RunRequest(
        task=task, weak_model_id=weak_id, strong_model_id=strong_id,
        request_id=env.get("ARL_REQUEST_ID", "ollama-local-smoke"), max_calls=provider.total_max_calls,
    )
    return runtime, request
