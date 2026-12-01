"""JSON-over-stdio adapter for independently launched project modules."""
from __future__ import annotations

import json
import os
import subprocess
import time
from collections.abc import Mapping, Sequence
from typing import Any

from .contract import AdapterManifest, EvaluationRequest, EvaluationResult


class AdapterExecutionError(RuntimeError):
    pass


class JsonProcessAdapter:
    """Run an adapter command without a shell and exchange one JSON document.

    Request: {protocol_version, request_id, input, options}
    Response: {protocol_version, output, usage?, metadata?}

    The child process is one-shot per evaluation: this gives test runs process
    isolation and avoids hidden cross-request state. Commands are argv arrays,
    never shell strings.
    """

    def __init__(
        self,
        manifest: AdapterManifest,
        command: Sequence[str],
        *,
        cwd: str | None = None,
        timeout_seconds: float = 60.0,
        env: Mapping[str, str] | None = None,
    ) -> None:
        if not command or not all(isinstance(part, str) and part for part in command):
            raise ValueError("command must be a non-empty argv sequence")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self._manifest = manifest
        self._command = tuple(command)
        self._cwd = cwd
        self._timeout = timeout_seconds
        self._env = dict(env or {})

    @property
    def manifest(self) -> AdapterManifest:
        return self._manifest

    def evaluate(self, request: EvaluationRequest) -> EvaluationResult:
        payload = {
            "protocol_version": self._manifest.protocol_version,
            "request_id": request.request_id,
            "input": dict(request.input),
            "options": dict(request.options),
        }
        started = time.monotonic()
        child_env = os.environ.copy()
        child_env.update(self._env)
        try:
            completed = subprocess.run(
                self._command,
                input=json.dumps(payload, ensure_ascii=False),
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=self._cwd,
                env=child_env,
                timeout=self._timeout,
                check=False,
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise AdapterExecutionError(
                f"adapter {self._manifest.adapter_id!r} timed out after {self._timeout}s"
            ) from exc
        except OSError as exc:
            raise AdapterExecutionError(f"could not start adapter: {exc}") from exc

        elapsed = (time.monotonic() - started) * 1000
        if completed.returncode != 0:
            detail = completed.stderr.strip()[-4000:]
            raise AdapterExecutionError(
                f"adapter {self._manifest.adapter_id!r} exited {completed.returncode}: {detail}"
            )
        try:
            response = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            raise AdapterExecutionError("adapter stdout must contain exactly one JSON object") from exc
        if not isinstance(response, dict):
            raise AdapterExecutionError("adapter response must be a JSON object")
        if response.get("protocol_version") != self._manifest.protocol_version:
            raise AdapterExecutionError("adapter protocol_version mismatch")
        output = response.get("output")
        if not isinstance(output, dict):
            raise AdapterExecutionError("adapter response.output must be a JSON object")
        usage = response.get("usage", {})
        metadata = response.get("metadata", {})
        if not isinstance(usage, dict) or not isinstance(metadata, dict):
            raise AdapterExecutionError("usage and metadata must be JSON objects")
        return EvaluationResult(
            output=output,
            adapter_id=self._manifest.adapter_id,
            duration_ms=elapsed,
            usage=usage,
            metadata=metadata,
        )

    def close(self) -> None:
        """No persistent child process is held between calls."""
        return None
