"""Provider-neutral, fail-closed configuration for optional live deployments.

This module validates deployment intent only. It does not import an SDK,
discover credentials, create clients, or make network requests.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import os
import re
from collections.abc import Mapping


_TRUE = {"1", "true", "yes", "on"}
_ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{0,127}$")


class ProviderConfigurationError(ValueError):
    """Raised when explicit live-provider configuration is incomplete."""


@dataclass(frozen=True)
class ProviderRuntimeConfig:
    enabled: bool
    provider: str | None
    api_key_env: str | None
    api_key: str | None = field(repr=False)
    max_cost_usd: float
    max_calls: int
    request_timeout_seconds: float
    # Aggregate ceilings across every model binding of one run. Required when enabled.
    total_max_cost_usd: float | None = None
    total_max_calls: int | None = None
    # True only after the explicit ROUTING_KEYLESS_LOOPBACK opt-in: no credential,
    # and every endpoint must be loopback.
    keyless_loopback: bool = False


def load_provider_config(
    environ: Mapping[str, str] | None = None,
) -> ProviderRuntimeConfig:
    """Load explicit provider settings without ever printing secret values.

    Live mode is opt-in. When enabled, the caller must name the provider and
    the environment variable that contains its credential. The variable name
    is configuration; its value is retained only in memory for caller use.
    """
    env = os.environ if environ is None else environ
    enabled = env.get("ROUTING_LIVE_ENABLED", "").strip().lower() in _TRUE

    def positive_float(name: str, default: str) -> float:
        raw = env.get(name, default).strip()
        try:
            value = float(raw)
        except (TypeError, ValueError) as exc:
            raise ProviderConfigurationError(f"{name} must be a positive number") from exc
        if value <= 0 or value == float("inf") or value != value:
            raise ProviderConfigurationError(f"{name} must be a finite positive number")
        return value

    def positive_int(name: str, default: str) -> int:
        raw = env.get(name, default).strip()
        try:
            value = int(raw)
        except (TypeError, ValueError) as exc:
            raise ProviderConfigurationError(f"{name} must be a positive integer") from exc
        if value <= 0:
            raise ProviderConfigurationError(f"{name} must be a positive integer")
        return value

    max_cost = positive_float("ROUTING_MAX_COST_USD", "0.01")
    max_calls = positive_int("ROUTING_MAX_CALLS", "2")
    timeout = positive_float("ROUTING_REQUEST_TIMEOUT_SECONDS", "30")

    if not enabled:
        return ProviderRuntimeConfig(False, None, None, None, max_cost, max_calls, timeout)


    provider = env.get("ROUTING_PROVIDER", "").strip()
    key_env = env.get("ROUTING_API_KEY_ENV", "").strip()
    keyless_loopback = env.get("ROUTING_KEYLESS_LOOPBACK", "").strip().lower() in _TRUE
    if not provider:
        raise ProviderConfigurationError("ROUTING_PROVIDER is required when live mode is enabled")
    secret: str | None
    if keyless_loopback:
        # Explicit opt-in for a local server that takes no credential (for example
        # Ollama on 127.0.0.1). The provider factory then refuses any endpoint that
        # is not loopback, so a remote provider can never be reached without a key.
        if key_env:
            raise ProviderConfigurationError(
                "set either ROUTING_API_KEY_ENV or ROUTING_KEYLESS_LOOPBACK, not both"
            )
        key_env_name: str | None = None
        secret = None
    else:
        if not _ENV_NAME.fullmatch(key_env):
            raise ProviderConfigurationError(
                "ROUTING_API_KEY_ENV must name an uppercase environment variable "
                "(or set ROUTING_KEYLESS_LOOPBACK=1 for a local server without a key)"
            )
        secret = env.get(key_env, "")
        if not secret.strip():
            raise ProviderConfigurationError(
                f"credential environment variable {key_env} is missing or empty"
            )
        key_env_name = key_env

    if not env.get("ROUTING_TOTAL_MAX_COST_USD", "").strip():
        raise ProviderConfigurationError("ROUTING_TOTAL_MAX_COST_USD is required when live mode is enabled")
    if not env.get("ROUTING_TOTAL_MAX_CALLS", "").strip():
        raise ProviderConfigurationError("ROUTING_TOTAL_MAX_CALLS is required when live mode is enabled")
    total_cost = positive_float("ROUTING_TOTAL_MAX_COST_USD", "0")
    total_calls = positive_int("ROUTING_TOTAL_MAX_CALLS", "0")

    return ProviderRuntimeConfig(
        True, provider, key_env_name, secret, max_cost, max_calls, timeout,
        total_max_cost_usd=total_cost, total_max_calls=total_calls,
        keyless_loopback=keyless_loopback,
    )
