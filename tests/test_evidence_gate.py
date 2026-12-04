import unittest
from harness.evidence_gate import EvidenceRef, Premise, authorize_repository_change, check_change_scope, verify_premises

def evidence(evidence_id, relation, source="README.md", excerpt="Observed repository evidence"):
    return EvidenceRef(evidence_id, source, excerpt, relation)

class PremiseVerificationTests(unittest.TestCase):
    def test_refuted_premise_blocks_write_even_if_other_evidence_supports(self):
        premises = (Premise("P1", "Setting is enabled by default", (
            evidence("E1", "supports"),
            evidence("E2", "refutes", source="deployment/provider_config.py"),
        )),)
        result = authorize_repository_change(premises, changed_paths=("deployment/provider_config.py",), allowed_paths=("deployment/",))
        self.assertFalse(result.allowed)
        self.assertEqual(result.premises.decisions[0].status, "contradicted")
        writes = []
        if result.allowed:
            writes.append("would-write")
        self.assertEqual(writes, [])

    def test_supported_premise_and_in_scope_diff_pass(self):
        result = authorize_repository_change(
            (Premise("P1", "Target module exists", (evidence("E1", "supports"),)),),
            changed_paths=("harness/evidence_gate.py", "tests/test_evidence_gate.py"),
            allowed_paths=("harness/", "tests/"),
        )
        self.assertTrue(result.allowed)

    def test_missing_or_inconclusive_evidence_fails_closed(self):
        result = verify_premises((Premise("P1", "Claim", (evidence("E1", "insufficient"),)),))
        self.assertEqual(result.status, "blocked")
        self.assertEqual(result.decisions[0].status, "insufficient")

    def test_no_evidence_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "no evidence"):
            verify_premises((Premise("P1", "Claim", ()),))

    def test_duplicate_ids_are_rejected(self):
        item = Premise("P1", "Claim", (evidence("E1", "supports"),))
        with self.assertRaisesRegex(ValueError, "duplicate premise_id"):
            verify_premises((item, item))
        item = Premise("P2", "Claim", (evidence("E1", "supports"), evidence("E1", "supports")))
        with self.assertRaisesRegex(ValueError, "duplicate evidence_id"):
            verify_premises((item,))

    def test_out_of_scope_config_change_is_reported(self):
        result = check_change_scope(("src/target.py", "pyproject.toml"), ("src/target.py",))
        self.assertEqual(result.status, "blocked")
        self.assertEqual(result.out_of_scope_paths, ("pyproject.toml",))

    def test_directory_allowance_does_not_match_sibling_prefix(self):
        result = check_change_scope(("tests/test_gate.py", "tests-extra/test_gate.py"), ("tests/",))
        self.assertEqual(result.out_of_scope_paths, ("tests-extra/test_gate.py",))

    def test_unsafe_paths_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "unsafe path"):
            check_change_scope(("../pyproject.toml",), ("src/",))

if __name__ == "__main__":
    unittest.main()
