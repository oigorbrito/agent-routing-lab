import unittest

from adapter_lab.contract import EvaluationRequest
from adapters.frugalgpt.llmcascade import FrugalGPTLLMCascadeAdapter


class FakeChain:
    def __init__(self):
        self.calls = 0

    def nextAPIandScore(self):
        self.calls += 1
        return ("cheap", 0.2) if self.calls == 1 else (None, None)

    def reset(self):
        self.calls = 0


class FakeScore:
    def get_score(self, text):
        return 0.95


class FakeNativeCascade:
    def __init__(self):
        self.LLMChain = FakeChain()
        self.MyScores = {"cheap": FakeScore()}
        self.prefix = ""
        self.score_noise_injection = False
        self.cost = 0.0

    def get_completion(self, query, genparams):
        self.LLMChain.reset()
        while True:
            service, threshold = self.LLMChain.nextAPIandScore()
            if service is None:
                break
            answer = self.MyLLMEngine.get_completion(query, service, genparams)
            self.cost += self.MyLLMEngine.get_cost()
            score = self.MyScores[service].get_score(query + " " + answer)
            if score > 1 - threshold:
                break
        return answer

    def get_cost(self):
        return self.cost


class FrugalGPTLLMCascadeAdapterTests(unittest.TestCase):
    def test_executes_native_cascade_and_uses_provider_cost(self):
        native = FakeNativeCascade()
        adapter = FrugalGPTLLMCascadeAdapter(
            native,
            {"cheap": lambda query, params: ("native answer", 0.012)},
            genparams=object(),
        )
        result = adapter.evaluate(EvaluationRequest(input={"query": "question"}))
        self.assertEqual(result.output["answer"], "native answer")
        self.assertAlmostEqual(result.output["cost"], 0.012)
        self.assertEqual(
            result.metadata["upstream_operation"], "LLMCascade.get_completion"
        )

    def test_load_path_gets_native_empty_prefix_default(self):
        native = FakeNativeCascade()
        del native.prefix  # LLMCascade.load() does not initialize this field.
        FrugalGPTLLMCascadeAdapter(
            native, {"cheap": lambda query, params: ("answer", 0.01)}, genparams=object()
        )
        self.assertEqual(native.prefix, "")

    def test_rejects_provider_without_actual_cost(self):
        native = FakeNativeCascade()
        adapter = FrugalGPTLLMCascadeAdapter(
            native, {"cheap": lambda query, params: "answer"}, genparams=object()
        )
        with self.assertRaises(TypeError):
            adapter.evaluate(EvaluationRequest(input={"query": "question"}))

    def test_rejects_boolean_provider_cost(self):
        adapter = FrugalGPTLLMCascadeAdapter(
            FakeNativeCascade(),
            {"cheap": lambda query, params: ("answer", True)},
            genparams=object(),
        )
        with self.assertRaisesRegex(ValueError, "actual cost"):
            adapter.evaluate(EvaluationRequest(input={"query": "question"}))

    def test_rejects_empty_query(self):
        adapter = FrugalGPTLLMCascadeAdapter(
            FakeNativeCascade(),
            {"cheap": lambda query, params: ("answer", 0.01)},
            genparams=object(),
        )
        with self.assertRaises(ValueError):
            adapter.evaluate(EvaluationRequest(input={"query": " "}))


if __name__ == "__main__":
    unittest.main()
