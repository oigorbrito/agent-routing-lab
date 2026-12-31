#!/usr/bin/env python3
"""Check a local Ollama server before a real-model ARL run. Standard library only.

Prints one line per check (OK, MISSING or INFO) and exits 0 only when every
required check passed. It reads ``ARL_OLLAMA_URL``, ``ARL_WEAK_MODEL`` and
``ARL_STRONG_MODEL`` with the same defaults as ``examples/ollama_cli/factory.py``.

Checks:
1. the URL is loopback (the harness refuses plain HTTP elsewhere);
2. the server answers ``/api/version``;
3. both models are already pulled (``/api/tags``); nothing is downloaded here;
4. each model's capabilities from ``/api/show`` (``tools`` matters only for the
   agentic MVP; the textual cascade does not need it);
5. unless ``--no-chat-probe``: one tiny ``/v1/chat/completions`` request per model
   returns content and token usage, which the HTTP adapter requires.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from deployment.http_chat_adapter import is_loopback_endpoint  # noqa: E402

DEFAULT_URL = "http://127.0.0.1:11434"
DEFAULT_WEAK_MODEL = "gemma3:1b"
DEFAULT_STRONG_MODEL = "gemma3:4b"


def _request(url: str, payload: dict | None, timeout: float) -> dict:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = Request(url, data=data, method="GET" if payload is None else "POST",
                  headers={"Content-Type": "application/json", "Accept": "application/json"})
    with urlopen(req, timeout=timeout) as response:  # noqa: S310 - loopback only, checked first
        return json.loads(response.read())


def _installed_names(tags: dict) -> set[str]:
    names = set()
    for item in tags.get("models", []):
        for key in ("name", "model"):
            value = item.get(key)
            if isinstance(value, str):
                names.add(value)
                if value.endswith(":latest"):
                    names.add(value[: -len(":latest")])
    return names


def run_checks(base_url: str, models: list[str], *, chat_probe: bool, timeout: float) -> list[tuple[str, str]]:
    """Return (status, message) lines. Status is OK, MISSING or INFO."""
    lines: list[tuple[str, str]] = []
    base = base_url.strip().rstrip("/")
    if not is_loopback_endpoint(base):
        lines.append(("MISSING", f"loopback URL: {base} is not localhost, 127.0.0.1 or ::1 "
                                 "(see docs/LOCAL-MODELS.md for WSL2)"))
        return lines
    lines.append(("OK", f"loopback URL {base}"))
    try:
        version = _request(f"{base}/api/version", None, timeout).get("version", "?")
    except (URLError, HTTPError, TimeoutError, OSError, ValueError) as exc:
        lines.append(("MISSING", f"Ollama server at {base}: {type(exc).__name__}"))
        return lines
    lines.append(("OK", f"Ollama server version {version}"))
    try:
        installed = _installed_names(_request(f"{base}/api/tags", None, timeout))
    except (URLError, HTTPError, TimeoutError, OSError, ValueError) as exc:
        lines.append(("MISSING", f"model list /api/tags: {type(exc).__name__}"))
        return lines
    for model in models:
        if model not in installed:
            lines.append(("MISSING", f"model {model} is not pulled (run: ollama pull {model})"))
            continue
        lines.append(("OK", f"model {model} is pulled"))
        try:
            show = _request(f"{base}/api/show", {"model": model}, timeout)
            caps = show.get("capabilities")
            if isinstance(caps, list):
                tools = "yes" if "tools" in caps else "no"
                lines.append(("INFO", f"model {model} capabilities: {', '.join(map(str, caps)) or 'none'}; "
                                      f"tool calling: {tools}"))
            else:
                lines.append(("INFO", f"model {model}: this Ollama version does not report capabilities"))
        except (URLError, HTTPError, TimeoutError, OSError, ValueError) as exc:
            lines.append(("INFO", f"model {model} /api/show failed: {type(exc).__name__}"))
        if chat_probe:
            try:
                body = _request(f"{base}/v1/chat/completions", {
                    "model": model, "max_tokens": 8,
                    "messages": [{"role": "user", "content": "Reply with the word OK."}],
                }, timeout)
                content = body["choices"][0]["message"]["content"]
                usage = body["usage"]
                ok = isinstance(content, str) and isinstance(usage.get("prompt_tokens"), int) \
                    and isinstance(usage.get("completion_tokens"), int)
            except (URLError, HTTPError, TimeoutError, OSError, ValueError, KeyError, IndexError, TypeError) as exc:
                lines.append(("MISSING", f"chat probe {model}: {type(exc).__name__}"))
                continue
            if ok:
                lines.append(("OK", f"chat probe {model}: content and token usage returned"))
            else:
                lines.append(("MISSING", f"chat probe {model}: response lacks content or token usage"))
    return lines


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Check a local Ollama server for an ARL run")
    parser.add_argument("--no-chat-probe", action="store_true", help="skip the one-request-per-model check")
    parser.add_argument("--timeout", type=float, default=120.0, help="seconds per request (default 120)")
    args = parser.parse_args(argv)
    base = os.environ.get("ARL_OLLAMA_URL", DEFAULT_URL)
    models = [os.environ.get("ARL_WEAK_MODEL", DEFAULT_WEAK_MODEL),
              os.environ.get("ARL_STRONG_MODEL", DEFAULT_STRONG_MODEL)]
    lines = run_checks(base, models, chat_probe=not args.no_chat_probe, timeout=args.timeout)
    for status, message in lines:
        print(f"{status:<8}{message}")
    return 1 if any(status == "MISSING" for status, _ in lines) else 0


if __name__ == "__main__":
    raise SystemExit(main())
