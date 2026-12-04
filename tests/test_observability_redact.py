"""Redaction tests: no recognisable secret or personal datum may survive."""
import unittest

from observability.redact import REDACTED, redact, redact_text


class RedactionTests(unittest.TestCase):
    SECRETS = {
        "openai-like": "use key sk-ABCDEFGHIJKLMNOPQRSTUV for this",
        "aws": "AKIAABCDEFGHIJKLMNOP",
        "github": "token ghp_abcdefghijklmnopqrstuvwxyz0123",
        "bearer": "Authorization: Bearer abc.def-ghi_123",
        "jwt": "eyJhbGciOi.eyJzdWIiOi.SflKxwRJSMe",
        "assignment": "api_key=SUPERSECRETVALUE123",
        "password": "password: hunter2-very-secret",
        "quoted": 'secret="my secret phrase"',
        "private key": "-----BEGIN RSA PRIVATE KEY-----\nMIIBOgIBAAJ\n-----END RSA PRIVATE KEY-----",
        "email": "contact igor@example.com today",
        "cpf": "CPF 123.456.789-09",
        "card": "card 4111 1111 1111 1111 expires",
    }

    def test_each_secret_format_is_removed(self):
        for name, text in self.SECRETS.items():
            with self.subTest(name):
                out = redact_text(text)
                for fragment in ("sk-ABC", "AKIAABC", "ghp_abc", "abc.def", "eyJhbGci",
                                 "SUPERSECRET", "hunter2", "my secret phrase", "MIIBOgIB",
                                 "igor@example", "123.456.789", "4111 1111"):
                    self.assertNotIn(fragment, out)
                self.assertTrue(REDACTED in out or "[EMAIL]" in out or "[CPF]" in out or "[CARD]" in out)

    def test_benign_text_is_unchanged(self):
        text = "Escolha o modelo mais barato e responda em 3 frases."
        self.assertEqual(redact_text(text), text)

    def test_credential_named_keys_are_replaced_regardless_of_value(self):
        out = redact({"api_key": "plain", "name": "ok", "Authorization": "x", "nested": {"password": 1}})
        self.assertEqual(out["api_key"], REDACTED)
        self.assertEqual(out["Authorization"], REDACTED)
        self.assertEqual(out["nested"]["password"], REDACTED)
        self.assertEqual(out["name"], "ok")

    def test_redaction_is_recursive_through_lists_and_tuples(self):
        out = redact({"items": ["a sk-ABCDEFGHIJKLMNOPQRSTUV", ("b", "igor@example.com")]})
        flat = repr(out)
        self.assertNotIn("sk-ABC", flat)
        self.assertNotIn("igor@example", flat)

    def test_non_string_scalars_pass_through(self):
        self.assertEqual(redact({"n": 3, "f": 1.5, "none": None, "b": True}),
                         {"n": 3, "f": 1.5, "none": None, "b": True})

    def test_rejects_non_string_for_text_api(self):
        with self.assertRaises(TypeError):
            redact_text(123)

    def test_extra_patterns_are_applied(self):
        import re
        out = redact_text("ticket INT-4242 open", extra_patterns=[(re.compile(r"INT-\d+"), "[TICKET]")])
        self.assertEqual(out, "ticket [TICKET] open")


if __name__ == "__main__":
    unittest.main()
