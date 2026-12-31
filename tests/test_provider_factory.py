import unittest
from unittest.mock import patch

from cascade.contracts import ModelResponse
from deployment.provider_config import ProviderRuntimeConfig
from deployment.provider_factory import (
    SUPPORTED_PROVIDER,
    build_guarded_http_model_binding,
)


class ProviderFactoryTests(unittest.TestCase):
    def config(self, *, enabled=True, provider=SUPPORTED_PROVIDER):
        return ProviderRuntimeConfig(
            enabled=enabled,
            provider=provider,
            api_key_env="FIXTURE_API_KEY" if enabled else None,
            api_key="fixture-secret" if enabled else None,
            max_cost_usd=0.05,
            max_calls=2,
            request_timeout_seconds=3,
        )

    def test_live_mode_must_be_explicitly_enabled(self):
        with self.assertRaisesRegex(ValueError, "disabled"):
            build_guarded_http_model_binding(
                self.config(enabled=False),
                model_id="fixture-model",
                endpoint_url="https://example.invalid/v1/chat/completions",
                input_price_per_million=1,
                output_price_per_million=1,
            )

    def test_only_supported_provider_adapter_can_be_selected(self):
        with self.assertRaisesRegex(ValueError, "openai-compatible"):
            build_guarded_http_model_binding(
                self.config(provider="some-other-provider"),
                model_id="fixture-model",
                endpoint_url="https://example.invalid/v1/chat/completions",
                input_price_per_million=1,
                output_price_per_million=1,
            )

    def test_builds_model_binding_wrapped_in_cumulative_guard(self):
        created = {}

        class FakeHTTPAdapter:
            def __init__(self, **kwargs):
                created.update(kwargs)

            def __call__(self, task, *, timeout_seconds, max_cost_usd):
                created["call_limits"] = (timeout_seconds, max_cost_usd)
                return ModelResponse(
                    output="fixture answer",
                    input_tokens=10,
                    output_tokens=5,
                    cost=0.02,
                    cost_source="configured_rate_card_estimate",
                    duration_ms=1,
                )

        with patch(
            "deployment.provider_factory.ChatCompletionsHTTPAdapter",
            FakeHTTPAdapter,
        ):
            binding, guard = build_guarded_http_model_binding(
                self.config(),
                model_id="fixture-model",
                endpoint_url="https://example.invalid/v1/chat/completions",
                input_price_per_million=2,
                output_price_per_million=4,
                max_output_tokens=64,
                system_prompt="fixture system",
            )

        self.assertEqual(binding.model_id, "fixture-model")
        self.assertEqual(created["api_key"], "fixture-secret")
        self.assertEqual(created["model"], "fixture-model")
        self.assertEqual(created["max_output_tokens"], 64)
        self.assertEqual(created["system_prompt"], "fixture system")
        self.assertEqual(binding.generate("hello").output, "fixture answer")
        self.assertEqual(created["call_limits"], (3, 0.05))
        self.assertAlmostEqual(guard.usage.spent_cost_usd, 0.02)
        self.assertEqual(guard.usage.calls, 1)


if __name__ == "__main__":
    unittest.main()
