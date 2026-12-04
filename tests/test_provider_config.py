import unittest

from deployment.provider_config import (
    ProviderConfigurationError,
    load_provider_config,
)


class ProviderConfigTests(unittest.TestCase):
    def test_live_mode_is_disabled_by_default(self):
        config = load_provider_config({})
        self.assertFalse(config.enabled)
        self.assertIsNone(config.provider)
        self.assertIsNone(config.api_key)

    def test_live_mode_requires_explicit_provider_and_secret_reference(self):
        with self.assertRaisesRegex(ProviderConfigurationError, "ROUTING_PROVIDER"):
            load_provider_config({"ROUTING_LIVE_ENABLED": "true"})

    def test_secret_is_resolved_only_after_explicit_opt_in(self):
        env = {
            "ROUTING_LIVE_ENABLED": "yes",
            "ROUTING_PROVIDER": "example-provider",
            "ROUTING_API_KEY_ENV": "EXAMPLE_API_KEY",
            "EXAMPLE_API_KEY": "test-secret",
            "ROUTING_MAX_COST_USD": "0.25",
            "ROUTING_MAX_CALLS": "3",
            "ROUTING_REQUEST_TIMEOUT_SECONDS": "12",
            "ROUTING_TOTAL_MAX_COST_USD": "0.5",
            "ROUTING_TOTAL_MAX_CALLS": "4",
        }
        config = load_provider_config(env)
        self.assertTrue(config.enabled)
        self.assertEqual(config.total_max_cost_usd, 0.5)
        self.assertEqual(config.total_max_calls, 4)
        self.assertEqual(config.provider, "example-provider")
        self.assertEqual(config.api_key_env, "EXAMPLE_API_KEY")
        self.assertEqual(config.api_key, "test-secret")
        self.assertEqual(config.max_cost_usd, 0.25)
        self.assertEqual(config.max_calls, 3)
        self.assertEqual(config.request_timeout_seconds, 12)

    def test_missing_secret_fails_closed(self):
        env = {
            "ROUTING_LIVE_ENABLED": "true",
            "ROUTING_PROVIDER": "example",
            "ROUTING_API_KEY_ENV": "EXAMPLE_KEY",
        }
        with self.assertRaisesRegex(ProviderConfigurationError, "missing or empty"):
            load_provider_config(env)

    def test_invalid_budget_and_limits_fail_closed(self):
        for name, value in (
            ("ROUTING_MAX_COST_USD", "0"),
            ("ROUTING_MAX_CALLS", "-1"),
            ("ROUTING_REQUEST_TIMEOUT_SECONDS", "nan"),
        ):
            with self.subTest(name=name), self.assertRaises(ProviderConfigurationError):
                load_provider_config({name: value})

    def test_secret_variable_reference_must_be_an_env_name(self):
        env = {
            "ROUTING_LIVE_ENABLED": "true",
            "ROUTING_PROVIDER": "example",
            "ROUTING_API_KEY_ENV": "not-a-valid-name",
        }
        with self.assertRaisesRegex(ProviderConfigurationError, "uppercase"):
            load_provider_config(env)


class CredentialRedactionTests(unittest.TestCase):
    def test_repr_of_loaded_configuration_never_contains_the_key(self):
        secret = "sk-TEST-CONFIG-REPR-0001"
        config = load_provider_config({
            "ROUTING_LIVE_ENABLED": "true",
            "ROUTING_PROVIDER": "openai-compatible-chat-completions",
            "ROUTING_API_KEY_ENV": "PROVIDER_KEY",
            "PROVIDER_KEY": secret,
            "ROUTING_TOTAL_MAX_COST_USD": "0.05",
            "ROUTING_TOTAL_MAX_CALLS": "2",
        })
        self.assertEqual(config.api_key, secret)  # the caller still receives the value
        self.assertNotIn(secret, repr(config))
        self.assertNotIn(secret, str(config))


if __name__ == "__main__":
    unittest.main()


class AggregateBudgetConfigTests(unittest.TestCase):
    BASE = {
        "ROUTING_LIVE_ENABLED": "true",
        "ROUTING_PROVIDER": "openai-compatible-chat-completions",
        "ROUTING_API_KEY_ENV": "PROVIDER_KEY",
        "PROVIDER_KEY": "test-secret",
    }

    def test_aggregate_limits_are_required_when_live_mode_is_enabled(self):
        for missing in ("ROUTING_TOTAL_MAX_COST_USD", "ROUTING_TOTAL_MAX_CALLS"):
            env = dict(self.BASE, ROUTING_TOTAL_MAX_COST_USD="0.05", ROUTING_TOTAL_MAX_CALLS="2")
            del env[missing]
            with self.subTest(missing=missing), self.assertRaisesRegex(ProviderConfigurationError, missing):
                load_provider_config(env)

    def test_aggregate_limits_must_be_positive(self):
        for name, value in (
            ("ROUTING_TOTAL_MAX_COST_USD", "0"),
            ("ROUTING_TOTAL_MAX_COST_USD", "nan"),
            ("ROUTING_TOTAL_MAX_CALLS", "0"),
            ("ROUTING_TOTAL_MAX_CALLS", "1.5"),
        ):
            env = dict(self.BASE, ROUTING_TOTAL_MAX_COST_USD="0.05", ROUTING_TOTAL_MAX_CALLS="2")
            env[name] = value
            with self.subTest(name=name, value=value), self.assertRaises(ProviderConfigurationError):
                load_provider_config(env)

    def test_disabled_mode_does_not_require_aggregate_limits(self):
        config = load_provider_config({})
        self.assertFalse(config.enabled)
        self.assertIsNone(config.total_max_cost_usd)
        self.assertIsNone(config.total_max_calls)
