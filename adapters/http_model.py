"""HTTP model adapter: maps a JSON-over-HTTP model endpoint to the cascade contract.

Request contract (POST ``<base_url><path>``, JSON body)::

    {"model": "<model_id>", "prompt": "<task>"}

Success response (HTTP 200, JSON object)::

    {"output": "<text>",                                  # required string
     "usage": {"input_tokens": <int>, "output_tokens": <int>},  # optional
     "cost": <number or null>,                            # provider-reported
     "cost_source": "<non-empty string>"}                 # optional

Error mapping: 401/403 are authentication errors; 429 is rate limiting and honours
``Retry-After``; 5xx and connection failures are unavailability; other 4xx are
rejections; a socket timeout is a timeout; anything that does not match the
success contract is a malformed response. Only rate limiting, unavailability and
timeouts are retried, under a fixed attempt limit and a total deadline.

Cost honesty: a response obtained after failed attempts reports an unknown cost,
because earlier attempts may also have been charged.

The adapter makes no connection other than to ``base_url``, ignores environment
proxies, and never includes the API key in an error message or in ``repr``.
"""
from __future__ import annotations

import http.client
import json
import math
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from cascade.contracts import ModelResponse
from cascade.guard import ModelCallCancelled, abandonment_token, call_abandoned

MAX_RESPONSE_BYTES = 1_000_000
MAX_ATTEMPTS_LIMIT = 10


class ProviderConfigError(ValueError):
    """Invalid adapter configuration. Raised at construction, before any request."""


class ProviderError(RuntimeError):
    """Base class for provider failures. ``kind`` is stable and safe to report."""

    kind = "provider"
    retryable = False

    def __init__(self, message: str, *, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class ProviderAuthError(ProviderError):
    kind = "auth"


class ProviderRejected(ProviderError):
    kind = "rejected"


class ProviderRateLimited(ProviderError):
    kind = "rate_limited"
    retryable = True


class ProviderUnavailable(ProviderError):
    kind = "unavailable"
    retryable = True


class ProviderTimeout(ProviderError):
    kind = "timeout"
    retryable = True


class MalformedResponse(ProviderError):
    kind = "malformed"


class RetryBudgetExceeded(ProviderError):
    kind = "retry_budget_exceeded"


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


@dataclass(frozen=True)
class HttpModelConfig:
    base_url: str
    model_id: str
    api_key: str | None = None
    path: str = "/v1/generate"
    attempt_timeout_s: float = 5.0
    total_timeout_s: float = 20.0
    max_attempts: int = 3
    backoff_base_s: float = 0.5
    backoff_cap_s: float = 4.0
    estimated_cost: float | None = None
    require_auth: bool = False

    def __post_init__(self) -> None:
        from urllib.parse import urlsplit

        try:
            parts = urlsplit(self.base_url)
        except ValueError as exc:
            raise ProviderConfigError(f"base_url is not a valid URL: {exc}") from None
        if parts.scheme not in ("http", "https"):
            raise ProviderConfigError("base_url must use http or https")
        if not parts.hostname:
            raise ProviderConfigError("base_url must include a host")
        if parts.username is not None or parts.password is not None:
            raise ProviderConfigError("base_url must not embed credentials; pass api_key instead")
        if parts.query or parts.fragment:
            raise ProviderConfigError("base_url must not contain a query or fragment")
        if not isinstance(self.model_id, str) or not self.model_id or any(c.isspace() for c in self.model_id):
            raise ProviderConfigError("model_id must be a non-empty string without whitespace")
        if not isinstance(self.path, str) or not self.path.startswith("/"):
            raise ProviderConfigError("path must start with '/'")
        if self.api_key is not None:
            if not isinstance(self.api_key, str) or not self.api_key:
                raise ProviderConfigError("api_key must be a non-empty string when provided")
            if any(ord(c) < 33 or ord(c) > 126 for c in self.api_key):
                raise ProviderConfigError("api_key must contain only printable, non-space ASCII")
        if self.require_auth and not self.api_key:
            raise ProviderConfigError("this endpoint requires an api_key; none was provided")
        for name in ("attempt_timeout_s", "total_timeout_s", "backoff_base_s", "backoff_cap_s"):
            value = getattr(self, name)
            if not _is_finite_number(value) or value <= 0:
                raise ProviderConfigError(f"{name} must be a positive finite number")
        if self.total_timeout_s < self.attempt_timeout_s:
            raise ProviderConfigError("total_timeout_s must be at least attempt_timeout_s")
        if self.backoff_cap_s < self.backoff_base_s:
            raise ProviderConfigError("backoff_cap_s must be at least backoff_base_s")
        if isinstance(self.max_attempts, bool) or not isinstance(self.max_attempts, int) \
                or not 1 <= self.max_attempts <= MAX_ATTEMPTS_LIMIT:
            raise ProviderConfigError(f"max_attempts must be an integer between 1 and {MAX_ATTEMPTS_LIMIT}")
        if self.estimated_cost is not None and (not _is_finite_number(self.estimated_cost) or self.estimated_cost < 0):
            raise ProviderConfigError("estimated_cost must be a finite non-negative number or None")


class HttpModel:
    """A cascade model backed by a JSON-over-HTTP endpoint."""

    def __init__(self, config: HttpModelConfig, *, opener: urllib.request.OpenerDirector | None = None) -> None:
        if not isinstance(config, HttpModelConfig):
            raise ProviderConfigError("config must be an HttpModelConfig")
        self._config = config
        self.model_id = config.model_id
        self.estimated_cost = config.estimated_cost
        # An empty ProxyHandler disables environment proxies: requests go only to base_url.
        self._opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def __repr__(self) -> str:
        return f"HttpModel(model_id={self.model_id!r}, base_url={self._config.base_url!r}, api_key=<redacted>)"

    # -- contract -------------------------------------------------------------

    def generate(self, task: str) -> ModelResponse:
        cfg = self._config
        started = time.monotonic()
        deadline = started + cfg.total_timeout_s
        attempts = 0
        failed = 0
        while True:
            if call_abandoned():
                raise ModelCallCancelled("call abandoned by its guard; no further attempt is made")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RetryBudgetExceeded(f"total timeout of {cfg.total_timeout_s}s exhausted after {attempts} attempt(s)")
            attempts += 1
            try:
                body = self._send(task, min(cfg.attempt_timeout_s, remaining))
            except ProviderError as exc:
                if not exc.retryable:
                    raise
                failed += 1
                if attempts >= cfg.max_attempts:
                    raise RetryBudgetExceeded(
                        f"{attempts} attempts failed; last error: {exc.kind}"
                    ) from exc
                delay = self._backoff(attempts, exc.retry_after)
                if time.monotonic() + delay >= deadline:
                    raise RetryBudgetExceeded(
                        f"next retry would exceed the total timeout; last error: {exc.kind}"
                    ) from exc
                self._wait(delay)
                continue
            return self._build_response(body, attempts, failed, (time.monotonic() - started) * 1000)

    # -- internals ------------------------------------------------------------

    def _backoff(self, attempt: int, retry_after: float | None) -> float:
        cfg = self._config
        exponential = min(cfg.backoff_cap_s, cfg.backoff_base_s * (2 ** (attempt - 1)))
        if retry_after is not None:
            return max(0.0, min(retry_after, cfg.backoff_cap_s))
        return exponential

    def _wait(self, delay: float) -> None:
        token = abandonment_token()
        if token is None:
            time.sleep(delay)
            return
        if token.wait(delay):
            raise ModelCallCancelled("call abandoned while waiting to retry")

    def _send(self, task: str, timeout: float) -> bytes:
        cfg = self._config
        payload = json.dumps({"model": cfg.model_id, "prompt": task}).encode("utf-8")
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if cfg.api_key:
            headers["Authorization"] = f"Bearer {cfg.api_key}"
        request = urllib.request.Request(cfg.base_url.rstrip("/") + cfg.path, data=payload,
                                         headers=headers, method="POST")
        try:
            with self._opener.open(request, timeout=timeout) as response:
                data = response.read(MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            # Close the error response so its socket is released before the error is raised.
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            status = exc.code
            exc.close()
            raise self._map_status(status, retry_after) from None
        except (socket.timeout, TimeoutError):
            raise ProviderTimeout(f"no response within {timeout:.3f}s") from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (socket.timeout, TimeoutError)):
                raise ProviderTimeout(f"no response within {timeout:.3f}s") from None
            raise ProviderUnavailable(f"connection failed: {type(exc.reason).__name__}") from None
        except (http.client.HTTPException, ConnectionError) as exc:
            raise ProviderUnavailable(f"connection interrupted: {type(exc).__name__}") from None
        except OSError as exc:
            raise ProviderUnavailable(f"transport error: {type(exc).__name__}") from None
        if len(data) > MAX_RESPONSE_BYTES:
            raise MalformedResponse("response exceeds the maximum allowed size")
        return data

    @staticmethod
    def _map_status(code: int, retry_after_header: str | None) -> ProviderError:
        if code in (401, 403):
            return ProviderAuthError(f"authentication rejected (HTTP {code})")
        if code == 429:
            return ProviderRateLimited("rate limited (HTTP 429)", retry_after=_parse_retry_after(retry_after_header))
        if 500 <= code <= 599:
            return ProviderUnavailable(f"server error (HTTP {code})")
        return ProviderRejected(f"request rejected (HTTP {code})")

    def _build_response(self, raw: bytes, attempts: int, failed: int, duration_ms: float) -> ModelResponse:
        try:
            document = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise MalformedResponse("response body is not valid UTF-8 JSON") from None
        if not isinstance(document, dict):
            raise MalformedResponse("response body must be a JSON object")
        output = document.get("output")
        if not isinstance(output, str):
            raise MalformedResponse("response field 'output' must be a string")

        usage = document.get("usage", {})
        if not isinstance(usage, dict):
            raise MalformedResponse("response field 'usage' must be an object when present")
        input_tokens = usage.get("input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)
        for name, value in (("input_tokens", input_tokens), ("output_tokens", output_tokens)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise MalformedResponse(f"usage.{name} must be a non-negative integer")

        cost = document.get("cost")
        if cost is not None and (not _is_finite_number(cost) or cost < 0):
            raise MalformedResponse("response field 'cost' must be null or a finite non-negative number")
        cost_source = document.get("cost_source", "provider-reported" if cost is not None else "unknown")
        if not isinstance(cost_source, str) or not cost_source.strip():
            raise MalformedResponse("response field 'cost_source' must be a non-empty string when present")

        if failed > 0:
            # Earlier attempts may have been charged: the successful cost is not the full cost.
            cost = None
            cost_source = "unknown-after-failed-attempts"

        return ModelResponse(
            output=output, input_tokens=input_tokens, output_tokens=output_tokens,
            cost=None if cost is None else float(cost), cost_source=cost_source,
            duration_ms=duration_ms,
            metadata={"attempts": str(attempts), "failed_attempts": str(failed)},
        )


def _parse_retry_after(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        seconds = float(value.strip())
    except (ValueError, AttributeError):
        return None
    if not math.isfinite(seconds) or seconds < 0:
        return None
    return seconds
