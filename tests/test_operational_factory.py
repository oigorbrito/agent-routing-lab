import json
import tempfile
import unittest
from pathlib import Path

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
    }
    env.update(extra)
    return env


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
