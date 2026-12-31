"""Minimal OpenAI-compatible Chat Completions HTTP adapter.

No SDK, provider selection, credential discovery, or network call occurs at
import time. The endpoint must be supplied explicitly by the application.
Costs are estimates from a caller-supplied rate card and returned token usage;
they are not provider invoices or hard remote spend guarantees.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from cascade.contracts import ModelResponse
from deployment.provider_guard import RequestNotSentError


class ChatCompletionsError(RuntimeError):
    """The HTTP endpoint failed or returned an invalid completion."""


class ChatCompletionsRequestNotSent(ChatCompletionsError, RequestNotSentError):
    """Refused before sending: the estimated cost exceeds the remaining budget."""


class _NoRedirect(HTTPRedirectHandler):
    """Never follow a redirect. A bearer token must not be sent to a Location target."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # urllib then raises HTTPError for the 3xx status, which fails closed


_OPENER = build_opener(_NoRedirect)

LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def is_loopback_endpoint(endpoint_url: str) -> bool:
    """True when the URL's host is this machine's loopback interface.

    Only the literal names in ``LOOPBACK_HOSTS`` count. A private-network address
    (for example the Windows host seen from WSL2) is deliberately not loopback.
    """
    try:
        host = urlparse(endpoint_url).hostname
    except ValueError:
        return False
    return host in LOOPBACK_HOSTS


@dataclass(frozen=True)
class ChatCompletionsHTTPAdapter:
    endpoint_url: str
    model: str
    input_price_per_million: float
    output_price_per_million: float
    max_output_tokens: int = 512
    api_key: str | None = field(default=None, repr=False)
    system_prompt: str = "You are a helpful assistant."
    timeout_seconds: float = 30.0

    def __post_init__(self) -> None:
        parsed = urlparse(self.endpoint_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("endpoint_url must be an absolute HTTP(S) URL")
        if parsed.scheme != "https" and not is_loopback_endpoint(self.endpoint_url):
            raise ValueError("non-local endpoints must use HTTPS")
        if not self.model.strip():
            raise ValueError("model must not be empty")
        if not math.isfinite(self.timeout_seconds) or self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be finite and positive")
        for name in ("input_price_per_million", "output_price_per_million"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                raise ValueError(f"{name} must be finite and non-negative")
            if value == 0 and not is_loopback_endpoint(self.endpoint_url):
                # A zero rate card is only credible for a model served on this machine
                # (for example Ollama on 127.0.0.1). A remote provider must declare its prices.
                raise ValueError(
                    f"{name} may be zero only for a loopback endpoint (localhost, 127.0.0.1, ::1)"
                )
        if isinstance(self.max_output_tokens, bool) or not isinstance(self.max_output_tokens, int) or self.max_output_tokens < 1:
            raise ValueError("max_output_tokens must be a positive integer")
        if self.api_key is not None and not self.api_key.strip():
            raise ValueError("api_key must be non-empty when provided")

    def __call__(
        self, task: str, *, timeout_seconds: float, max_cost_usd: float
    ) -> ModelResponse:
        if not isinstance(task, str) or not task.strip():
            raise ValueError("task must not be empty")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be finite and positive")
        if not math.isfinite(max_cost_usd) or max_cost_usd <= 0:
            raise ValueError("max_cost_usd must be finite and positive")

        # Include both messages in the estimate. This remains a heuristic
        # (not a tokenizer), but omitting the system prompt would systematically
        # understate the request's input side.
        estimated_input_tokens = max(
            1, math.ceil((len(self.system_prompt) + len(task)) / 4)
        )
        estimated_max_cost = (
            estimated_input_tokens * self.input_price_per_million
            + self.max_output_tokens * self.output_price_per_million
        ) / 1_000_000
        if estimated_max_cost > max_cost_usd:
            raise ChatCompletionsRequestNotSent(
                "estimated request cost exceeds remaining budget; request not sent"
            )

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": task},
            ],
            "max_tokens": self.max_output_tokens,
        }
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = Request(
            self.endpoint_url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        started = time.monotonic()
        try:
            with _OPENER.open(request, timeout=min(timeout_seconds, self.timeout_seconds)) as response:
                raw = response.read()
        except HTTPError as exc:
            # Provider error bodies are untrusted and may echo prompts, headers,
            # or credentials. Surface only the status code; never reflect body.
            raise ChatCompletionsError(
                f"Chat Completions endpoint returned HTTP {exc.code}"
            ) from None
        except (URLError, TimeoutError, OSError) as exc:
            raise ChatCompletionsError(
                f"Chat Completions transport failed: {type(exc).__name__}"
            ) from exc

        elapsed_ms = (time.monotonic() - started) * 1000
        try:
            data = json.loads(raw)
            output = data["choices"][0]["message"]["content"]
            usage = data["usage"]
            input_tokens = usage["prompt_tokens"]
            output_tokens = usage["completion_tokens"]
        except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
            raise ChatCompletionsError(
                "endpoint response must include choices[0].message.content and token usage"
            ) from exc

        if not isinstance(output, str):
            raise ChatCompletionsError("completion content must be a string")
        if (
            isinstance(input_tokens, bool) or not isinstance(input_tokens, int) or input_tokens < 0
            or isinstance(output_tokens, bool) or not isinstance(output_tokens, int) or output_tokens < 0
        ):
            raise ChatCompletionsError("usage token counts must be non-negative integers")

        estimated_cost = (
            input_tokens * self.input_price_per_million
            + output_tokens * self.output_price_per_million
        ) / 1_000_000
        if not math.isfinite(estimated_cost):
            raise ChatCompletionsError("calculated usage cost is not finite")

        zero_rate_card = self.input_price_per_million == 0 and self.output_price_per_million == 0
        return ModelResponse(
            output=output,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost=estimated_cost,
            cost_source="local_zero_rate_card" if zero_rate_card else "configured_rate_card_estimate",
            duration_ms=elapsed_ms,
            metadata={
                "model": self.model,
                "cost_basis": "local_zero_rate_card" if zero_rate_card else "configured_rate_card",
            },
        )
