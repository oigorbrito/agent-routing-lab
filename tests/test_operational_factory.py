import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from benchmark.phase2_artifacts import ArtifactValidationError
from deployment.operational_factory import (
    CONFIG_ENV,
    CONFIG_SCHEMA,
    OperationalConfigError,
    build_run,
    load_operational_config,
)
from deployment.provider_factory import SUPPORTED_PROVIDER

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_SECRET = "fixture-secret-never-written-to-config"


def valid_config(**overrides):
    config = {
        "schema": CONFIG_SCHEMA,
        "phase2_package_dir": "/nonexistent/phase2-package",
        "embedding_dir": "/nonexistent/embedding",
        "embedding_manifest": "/nonexistent/manifest.json",
        "task": "Explain the water cycle.",
        "request_id": "unit-0001",
        "weak": {
            "model_id": "mistralai/mistral-7b-chat",
            "endpoint_url": "https://provider.example.invalid/v1/chat/completions",
            "input_price_per_million": 0.1,
            "output_price_per_million": 0.2,
        },
        "strong": {
            "model_id": "gpt-4-1106-preview",
            "endpoint_url": "https://provider.example.invalid/v1/chat/completions",
            "input_price_per_million": 10,
            "output_price_per_million": 30,
        },
    }
    config.update(overrides)
    return config


def live_env(config_path, **extra):
    env = {
        CONFIG_ENV: str(config_path),
        "ROUTING_LIVE_ENABLED": "true",
        "ROUTING_PROVIDER": SUPPORTED_PROVIDER,
        "ROUTING_API_KEY_ENV": "FIXTURE_PROVIDER_KEY",
        "FIXTURE_PROVIDER_KEY": FIXTURE_SECRET,
        "ROUTING_MAX_COST_USD": "0.05",
        "ROUTING_MAX_CALLS": "2",
        "ROUTING_REQUEST_TIMEOUT_SECONDS": "5",
        "ROUTING_TOTAL_MAX_COST_USD": "0.05",
        "ROUTING_TOTAL_MAX_CALLS": "2",
    }
    env.update(extra)
    return env


SUBSTITUTION = {
    "reason": "frozen model retired by its provider",
    "approved_by": "operator",
    "authorization_reference": "AUTH-TEST-0001",
    "scope": "operational-smoke-only",
}


class OperationalFactoryTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def write(self, payload, name="run.json"):
        path = self.dir / name
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_missing_config_variable_fails_closed(self):
        with self.assertRaisesRegex(OperationalConfigError, CONFIG_ENV):
            build_run({})

    def test_live_mode_disabled_fails_before_any_artifact_io(self):
        path = self.write(valid_config())
        with self.assertRaisesRegex(ValueError, "disabled"):
            build_run({CONFIG_ENV: str(path)})

    def test_unknown_keys_are_rejected_so_credentials_cannot_live_in_the_file(self):
        path = self.write(valid_config(api_key=FIXTURE_SECRET))
        with self.assertRaisesRegex(OperationalConfigError, "unknown configuration keys"):
            load_operational_config(path)

    def test_unknown_tier_keys_are_rejected(self):
        payload = valid_config()
        payload["weak"]["Authorization"] = "Bearer x"
        with self.assertRaisesRegex(OperationalConfigError, "unknown weak keys"):
            load_operational_config(self.write(payload))

    def test_model_pair_is_frozen(self):
        payload = valid_config()
        payload["strong"]["model_id"] = "some-other-model"
        with self.assertRaisesRegex(OperationalConfigError, "frozen Phase 2 model"):
            load_operational_config(self.write(payload))

    def test_schema_and_numeric_fields_are_strict(self):
        with self.assertRaisesRegex(OperationalConfigError, "schema"):
            load_operational_config(self.write(valid_config(schema="other")))
        payload = valid_config()
        payload["weak"]["input_price_per_million"] = True
        with self.assertRaisesRegex(OperationalConfigError, "non-negative"):
            load_operational_config(self.write(payload))
        payload = valid_config()
        payload["strong"]["max_output_tokens"] = 0
        with self.assertRaisesRegex(OperationalConfigError, "positive integer"):
            load_operational_config(self.write(payload))

    def test_valid_config_loads_without_secret_values(self):
        loaded = load_operational_config(self.write(valid_config()))
        self.assertEqual(loaded["weak"]["model_id"], "mistralai/mistral-7b-chat")
        self.assertNotIn(FIXTURE_SECRET, json.dumps(loaded))

    def test_committed_example_is_secret_free_and_schema_valid_after_placeholders(self):
        text = (ROOT / "deployment" / "operational_config.example.json").read_text(encoding="utf-8")
        self.assertNotIn(FIXTURE_SECRET, text)
        self.assertNotIn("api_key", text.lower())
        example = json.loads(text)
        self.assertEqual(example["schema"], CONFIG_SCHEMA)
        loaded = load_operational_config(ROOT / "deployment" / "operational_config.example.json")
        self.assertEqual(loaded["strong"]["model_id"], "gpt-4-1106-preview")

    def test_a_different_model_without_a_substitution_block_is_refused(self):
        payload = valid_config()
        payload["strong"]["model_id"] = "openai/gpt-5.6-sol"
        with self.assertRaisesRegex(OperationalConfigError, "frozen Phase 2 model.*substitution"):
            load_operational_config(self.write(payload))

    def test_substitution_is_accepted_only_when_complete_and_scoped(self):
        payload = valid_config(substitution=dict(SUBSTITUTION))
        payload["strong"]["model_id"] = "openai/gpt-5.6-sol"
        loaded = load_operational_config(self.write(payload))
        self.assertEqual(loaded["substitution"]["scope"], "operational-smoke-only")
        self.assertEqual(loaded["strong"]["model_id"], "openai/gpt-5.6-sol")

    def test_substitution_rejects_missing_extra_wrong_scope_and_no_op(self):
        cases = {
            "missing key": ({k: v for k, v in SUBSTITUTION.items() if k != "reason"}, "substitution keys"),
            "extra key": (dict(SUBSTITUTION, api_key="x"), "substitution keys"),
            "wrong scope": (dict(SUBSTITUTION, scope="production"), "operational-smoke-only"),
        }
        for name, (block, message) in cases.items():
            payload = valid_config(substitution=block)
            payload["strong"]["model_id"] = "openai/gpt-5.6-sol"
            with self.subTest(name), self.assertRaisesRegex(OperationalConfigError, message):
                load_operational_config(self.write(payload))
        payload = valid_config(substitution=dict(SUBSTITUTION))  # block declared, models are the frozen pair
        with self.assertRaisesRegex(OperationalConfigError, "both tiers use the frozen models"):
            load_operational_config(self.write(payload))

    def test_placeholder_authorization_fields_are_refused(self):
        for key in ("approved_by", "authorization_reference"):
            payload = valid_config(substitution=dict(SUBSTITUTION, **{key: "REQUIRED_OPERATOR_TO_FILL"}))
            payload["strong"]["model_id"] = "openai/gpt-5.6-sol"
            with self.subTest(key=key), self.assertRaisesRegex(OperationalConfigError, "placeholder"):
                load_operational_config(self.write(payload))

    def test_engine_max_calls_defaults_to_two_and_must_be_positive(self):
        self.assertEqual(load_operational_config(self.write(valid_config()))["engine_max_calls"], 2)
        self.assertEqual(load_operational_config(self.write(valid_config(engine_max_calls=1)))["engine_max_calls"], 1)
        for bad in (0, -1, True, "2"):
            with self.subTest(bad=bad), self.assertRaisesRegex(OperationalConfigError, "engine_max_calls"):
                load_operational_config(self.write(valid_config(engine_max_calls=bad)))

    def test_build_rejects_missing_phase2_package_before_any_provider_construction(self):
        path = self.write(valid_config())
        with self.assertRaises(ArtifactValidationError):
            build_run(live_env(path))

    def test_embedding_manifest_written_beside_runtime_files_is_accepted_but_extras_are_not(self):
        import hashlib as _hashlib
        from benchmark.phase2_inputs import (
            EXPECTED_EMBED_MODEL_ID, EXPECTED_EMBED_REVISION, TrainingInputError, validate_embedding_snapshot,
        )

        snapshot = self.dir / "snapshot"
        (snapshot / "1_Pooling").mkdir(parents=True)
        payloads = {
            "config.json": b"{}", "modules.json": b"[]", "tokenizer.json": b"{}",
            "1_Pooling/config.json": b"{}", "model.safetensors": b"weights",
        }
        for name, payload in payloads.items():
            (snapshot / name).write_bytes(payload)
        files = {name: _hashlib.sha256(payload).hexdigest() for name, payload in payloads.items()}
        manifest = {
            "repo_id": EXPECTED_EMBED_MODEL_ID, "revision": EXPECTED_EMBED_REVISION, "files": files,
            "tree_sha256": _hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(),
        }
        manifest_path = snapshot / "routerbench-embedding-manifest.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        self.assertEqual(validate_embedding_snapshot(snapshot, manifest_path)["tree_sha256"], manifest["tree_sha256"])

        (snapshot / "unexpected.bin").write_bytes(b"extra")
        with self.assertRaisesRegex(TrainingInputError, "do not match"):
            validate_embedding_snapshot(snapshot, manifest_path)

    def test_secret_is_not_exposed_by_provider_config_repr(self):
        from deployment.provider_config import load_provider_config

        config = load_provider_config(live_env(self.write(valid_config())))
        self.assertTrue(config.enabled)
        self.assertNotIn(FIXTURE_SECRET, repr(config))


if __name__ == "__main__":
    unittest.main()


class FactoryWiringTests(unittest.TestCase):
    """Offline wiring test: real configuration parsing and runtime assembly, with artifact checks and encoder injected."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def write(self, payload):
        path = self.dir / "run.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_build_run_shares_one_aggregate_ledger_and_records_the_substitution(self):
        from unittest import mock

        payload = valid_config(
            engine_max_calls=1,
            substitution=dict(SUBSTITUTION, approved_by="test-operator"),
        )
        payload["strong"]["model_id"] = "openai/gpt-5.6-sol"
        payload["weak"]["model_id"] = "mistralai/mistral-small-2603"
        path = self.write(payload)

        class FakeEncoder:
            def encode(self, text, normalize_embeddings=True):
                return SimpleNamespace(tolist=lambda: [0.1, 0.2, 0.3])

        env = live_env(path)
        with mock.patch("deployment.operational_factory._validate_package"), \
                mock.patch("deployment.operational_factory.validate_embedding_snapshot"):
            runtime, request = build_run(env, encoder_factory=lambda _p: FakeEncoder())
        try:
            self.assertEqual(request.max_calls, 1)
            self.assertEqual((request.weak_model_id, request.strong_model_id),
                             ("mistralai/mistral-small-2603", "openai/gpt-5.6-sol"))
            self.assertEqual(request.metadata["model_pair_frozen"], "false")
            self.assertEqual(request.metadata["substitution_scope"], "operational-smoke-only")
            ledgers = {id(model._generate.__self__.ledger) for model in runtime._models.values()}
            self.assertEqual(len(ledgers), 1, "both model bindings must share one aggregate ledger")
            shared = next(iter(runtime._models.values()))._generate.__self__.ledger
            self.assertEqual(shared.max_calls, 2)
            self.assertAlmostEqual(shared.max_cost_usd, 0.05)
        finally:
            runtime.close()

    def test_frozen_pair_run_is_marked_as_frozen(self):
        from unittest import mock

        path = self.write(valid_config(engine_max_calls=2))

        class FakeEncoder:
            def encode(self, text, normalize_embeddings=True):
                return SimpleNamespace(tolist=lambda: [0.1])

        with mock.patch("deployment.operational_factory._validate_package"), \
                mock.patch("deployment.operational_factory.validate_embedding_snapshot"):
            runtime, request = build_run(live_env(path), encoder_factory=lambda _p: FakeEncoder())
        try:
            self.assertEqual(request.metadata["model_pair_frozen"], "true")
            self.assertNotIn("substitution_scope", request.metadata)
        finally:
            runtime.close()
