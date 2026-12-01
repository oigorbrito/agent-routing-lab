"""Reusable contract checks for every adapter implementation."""
from __future__ import annotations

from .contract import Adapter, EvaluationRequest


def assert_adapter_conforms(adapter: Adapter) -> None:
    manifest = adapter.manifest
    assert manifest.adapter_id.strip()
    assert manifest.project.strip()
    assert manifest.module.strip()
    assert manifest.protocol_version == "1"
    result = adapter.evaluate(EvaluationRequest(input={"probe": "adapter-conformance"}, request_id="conformance-1"))
    assert result.adapter_id == manifest.adapter_id
    assert isinstance(result.output, dict)
    assert result.duration_ms >= 0
    assert isinstance(result.usage, dict)
    assert isinstance(result.metadata, dict)
    adapter.close()
