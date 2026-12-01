import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapter_lab import AdapterManifest, EvaluationRequest, JsonProcessAdapter
from adapter_lab.conformance import assert_adapter_conforms
from adapter_lab.process import AdapterExecutionError


class AdapterContractTests(unittest.TestCase):
    def make_adapter(self, *, timeout=5):
        return JsonProcessAdapter(
            AdapterManifest(
                adapter_id="test.echo", project="test-project", module="echo",
                version="0.1.0", capabilities=("evaluate",),
            ),
            [sys.executable, "-c", (
                "import json,sys; r=json.load(sys.stdin); "
                "print(json.dumps({'protocol_version':r['protocol_version'],"
                "'output':{'echo':r['input']},'usage':{},'metadata':{}}))"
            )],
            cwd=str(ROOT), timeout_seconds=timeout,
        )

    def test_json_process_adapter_round_trip(self):
        adapter = self.make_adapter()
        result = adapter.evaluate(EvaluationRequest(input={"value": 42}, request_id="r1"))
        self.assertEqual(result.output, {"echo": {"value": 42}})
        self.assertEqual(result.adapter_id, "test.echo")
        self.assertGreaterEqual(result.duration_ms, 0)

    def test_reusable_conformance_check(self):
        assert_adapter_conforms(self.make_adapter())

    def test_protocol_mismatch_fails_closed(self):
        adapter = JsonProcessAdapter(
            AdapterManifest("test.bad", "test", "bad", "1"),
            [sys.executable, "-c", "import json; print(json.dumps({'protocol_version':'2','output':{}}))"],
            cwd=str(ROOT),
        )
        with self.assertRaises(AdapterExecutionError):
            adapter.evaluate(EvaluationRequest(input={}))

    def test_manifest_rejects_duplicate_capabilities(self):
        with self.assertRaises(ValueError):
            AdapterManifest("x", "p", "m", "1", ("evaluate", "evaluate"))


if __name__ == "__main__":
    unittest.main()
