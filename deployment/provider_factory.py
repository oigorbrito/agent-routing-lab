"""Explicit assembly of the optional HTTP provider and its execution guard.

This factory never reads the environment or creates a network connection. The
caller must first load provider configuration (which is disabled by default)
and supply endpoint/model/rate-card settings from deployment configuration.
"""
from __future__ import annotations

from harness.runtime import ModelBinding
from deployment.http_chat_adapter import ChatCompletionsHTTPAdapter, is_loopback_endpoint
from deployment.provider_config import ProviderRuntimeConfig
from deployment.provider_guard import BudgetLedger, GuardedProvider


SUPPORTED_PROVIDER = "openai-compatible-chat-completions"


def build_guarded_http_model_binding(
    config: ProviderRuntimeConfig,
    *,
    model_id: str,
    endpoint_url: str,
    input_price_per_million: float,
    output_price_per_million: float,
    max_output_tokens: int = 512,
    system_prompt: str = "You are a helpful assistant.",
    ledger: BudgetLedger | None = None,
) -> tuple[ModelBinding, GuardedProvider]:
    """Build one guarded model binding after explicit live-provider opt-in.

    The returned guard exposes cumulative usage for operational accounting.
    The caller owns its lifecycle and must not treat rate-card estimates as
    provider invoices or as a guaranteed hard spending cap.
    """
    if not config.enabled:
        raise ValueError("live provider mode is disabled")
    if config.provider != SUPPORTED_PROVIDER:
        raise ValueError(
            f"provider must be {SUPPORTED_PROVIDER!r} for this adapter"
        )
    if not isinstance(model_id, str) or not model_id.strip():
        raise ValueError("model_id must not be empty")
    if config.api_key is None:
        if not config.keyless_loopback:
            raise ValueError("live provider mode has no credential and no keyless loopback opt-in")
        if not is_loopback_endpoint(endpoint_url):
            raise ValueError(
                "ROUTING_KEYLESS_LOOPBACK allows only loopback endpoints (localhost, 127.0.0.1, ::1)"
            )

    adapter = ChatCompletionsHTTPAdapter(
        endpoint_url=endpoint_url,
        model=model_id,
        input_price_per_million=input_price_per_million,
        output_price_per_million=output_price_per_million,
        max_output_tokens=max_output_tokens,
        api_key=config.api_key,
        system_prompt=system_prompt,
        timeout_seconds=config.request_timeout_seconds,
    )
    # A shared ledger enforces one aggregate ceiling across all bindings of a run.
    # Without it, this binding keeps its own per-model ceiling.
    guard = GuardedProvider(
        adapter,
        max_cost_usd=config.max_cost_usd,
        max_calls=config.max_calls,
        timeout_seconds=config.request_timeout_seconds,
        ledger=ledger,
    )
    return ModelBinding(model_id=model_id, generate=guard.generate), guard
