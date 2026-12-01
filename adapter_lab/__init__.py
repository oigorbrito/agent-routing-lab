"""Independent adapter test harness."""

from .contract import Adapter, AdapterManifest, EvaluationRequest, EvaluationResult
from .process import JsonProcessAdapter

__all__ = ["Adapter", "AdapterManifest", "EvaluationRequest", "EvaluationResult", "JsonProcessAdapter"]
