"""Redaction of secrets, credentials and personal data before anything is stored.

Redaction is applied to every string that enters the trace store, recursively
through mappings and sequences. Keys whose names look like credentials have
their values replaced regardless of content. The patterns are conservative:
they remove recognisable secret formats, not arbitrary text. Callers that
handle other sensitive formats should pass extra patterns; the default set
does not claim to cover every secret.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

REDACTED = "[REDACTED]"

_SECRET_KEY = re.compile(r"(?i)(api[_-]?key|secret|token|password|passwd|pwd|authorization|credential|private[_-]?key)")

_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # Private key blocks.
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S), REDACTED),
    # key=value and key: value assignments for credential-like names.
    (re.compile(r"(?i)\b(api[_-]?key|secret|token|password|passwd|pwd|access[_-]?key|private[_-]?key)(\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;&]+)"),
     r"\1\2" + REDACTED),
    # Authorization headers and bearer tokens.
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+"), "Bearer " + REDACTED),
    # Well-known token formats.
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), REDACTED),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), REDACTED),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), REDACTED),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\b"), REDACTED),
    # Personal data: e-mail addresses, Brazilian CPF and payment-card-like numbers.
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[EMAIL]"),
    (re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"), "[CPF]"),
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "[CARD]"),
)


def redact_text(text: str, extra_patterns: Sequence[tuple[re.Pattern[str], str]] = ()) -> str:
    """Return ``text`` with every recognised secret or personal-data pattern replaced."""
    if not isinstance(text, str):
        raise TypeError("redact_text expects a string")
    result = text
    for pattern, replacement in (*_PATTERNS, *extra_patterns):
        result = pattern.sub(replacement, result)
    return result


def redact(value: Any, extra_patterns: Sequence[tuple[re.Pattern[str], str]] = ()) -> Any:
    """Redact strings recursively; values under credential-like keys are replaced."""
    if isinstance(value, str):
        return redact_text(value, extra_patterns)
    if isinstance(value, Mapping):
        out = {}
        for key, item in value.items():
            key_text = str(key)
            if _SECRET_KEY.search(key_text) and item is not None:
                out[key_text] = REDACTED
            else:
                out[key_text] = redact(item, extra_patterns)
        return out
    if isinstance(value, (list, tuple)):
        return [redact(item, extra_patterns) for item in value]
    return value
