# Evidence-backed agent handoff contract

## Version and boundary

The receiver-facing Python contract is versioned as `harness.handoff.HANDOFF_SCHEMA_VERSION` (currently `1.0`). A handoff is structured data; free-form notes may supplement it but do not replace its fields.

This module validates the handoff boundary. It does not execute delegated work, independently prove source truth, enforce filesystem permissions, or provide process isolation. The sender remains responsible for accurate evidence references and the receiving workflow must call `validate_handoff` before accepting a handoff.

## Required contract fields

- Objective and expected output.
- Authorized repository paths and explicit out-of-scope paths.
- Constraints and tool/budget limits.
- Material premises, each with evidence ID, source, excerpt, and relation.
- Actions taken and produced artifact references.
- Validation commands, results, and evidence references.
- Acceptance criteria with explicit met state and evidence.
- Status (`accepted`, `rejected`, `blocked`, `inconclusive`) and reason.

## Acceptance rules

An `accepted` handoff is accepted only when:
1. The schema version is supported and required fields are present.
2. Every material premise has evidence and all evidence supports it.
3. Validation records exist, include evidence, and report a passing result.
4. Every acceptance criterion is met and has evidence.
5. Repository paths are safe and scope is explicit.

Missing, refuting, or insufficient evidence blocks acceptance. Failed validation or unmet criteria cannot be silently promoted. Non-accepted statuses remain non-accepted; the validator does not turn them into success.

## Compatibility and tests

Existing single-agent execution paths do not need to construct a handoff. The contract is opt-in at delegation boundaries. Synthetic unit tests cover valid acceptance, missing/refuting evidence, failed validation, unmet criteria, unsafe paths, schema mismatch, and non-accepted status preservation.

Run:

```bash
python -m unittest tests.test_handoff_contract -v
```

No provider calls, paid inference, held-out data, or benchmark execution are required.
