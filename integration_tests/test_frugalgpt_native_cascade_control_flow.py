"""Exercise the pinned native LLMCascade loop without pretending scorer artifacts exist.

The upstream cascade implementation is real. Score objects and provider responses
are deterministic test doubles; this validates control flow, not model quality.
"""
from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path

UPSTREAM_SRC = Path("upstream/FrugalGPT/src").resolve()
sys.path.insert(0, str(UPSTREAM_SRC))

# Avoid FrugalGPT/__init__.py and legacy provider bootstrap. LLMCascade's
# orchestration method is imported from the pinned upstream file unchanged.
package = types.ModuleType("FrugalGPT")
package.__path__ = [str(UPSTREAM_SRC / "FrugalGPT")]
package.__package__ = "FrugalGPT"
sys.modules["FrugalGPT"] = package
legacy = types.ModuleType("FrugalGPT.llmvanilla")
legacy.LLMVanilla = object
sys.modules["FrugalGPT.llmvanilla"] = legacy

# Only the type is imported by llmcascade.py; provider/service implementations
# are deliberately outside this control-flow test.
modelservice = types.ModuleType("service.modelservice")
class GenerationParameterFixture:
    def __init__(self, *args, **kwargs):
        pass

modelservice.GenerationParameter = GenerationParameterFixture
sys.modules["service.modelservice"] = modelservice

# scoring.py imports the full Transformers training stack. This gate isolates
# orchestration, so inject minimal deterministic Score instances instead.
scoring = types.ModuleType("FrugalGPT.scoring")
scoring.Score = object
sys.modules["FrugalGPT.scoring"] = scoring

from FrugalGPT.llmcascade import LLMCascade
from adapters.frugalgpt.llmcascade import FrugalGPTLLMCascadeAdapter
from adapter_lab.contract import EvaluationRequest


class NativeChainFixture:
    def __init__(self):
        self.steps = iter([("cheap", 0.5), ("strong", 0.5), (None, None)])

    def reset(self):
        pass

    def nextAPIandScore(self):
        return next(self.steps)


class ScoreFixture:
    def __init__(self, score):
        self.score = score

    def get_score(self, _text):
        return self.score


class FrugalGPTNativeCascadeControlFlowTests(unittest.TestCase):
    def test_native_cascade_rejects_cheap_answer_then_escalates(self):
        native = LLMCascade.__new__(LLMCascade)
        native.LLMChain = NativeChainFixture()
        native.MyScores = {
            "cheap": ScoreFixture(0.1),
            "strong": ScoreFixture(0.9),
        }
        native.prefix = ""
        native.score_noise_injection = False

        calls = []

        def provider(service):
            def invoke(query, _params):
                calls.append((service, query))
                return (f"{service} answer", 0.001 if service == "cheap" else 0.02)
            return invoke

        adapter = FrugalGPTLLMCascadeAdapter(
            native,
            {"cheap": provider("cheap"), "strong": provider("strong")},
            genparams=object(),
        )
        result = adapter.evaluate(EvaluationRequest(input={"query": "native control-flow probe"}))

        self.assertEqual(result.output["answer"], "strong answer")
        self.assertAlmostEqual(result.output["cost"], 0.021)
        self.assertEqual([name for name, _ in calls], ["cheap", "strong"])
        self.assertEqual(
            result.metadata["upstream_operation"],
            "LLMCascade.get_completion",
        )


if __name__ == "__main__":
    unittest.main()
