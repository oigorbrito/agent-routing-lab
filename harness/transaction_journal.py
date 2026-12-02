"""Pure classifier for interrupted transaction/journal boundaries.

This module inspects supplied evidence only. It does not read or write files,
append journals, resume operations, or execute compensation.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

JournalEvent = Literal[
    "intent_recorded", "write_applied", "effect_registered", "committed"
]
RecoveryDisposition = Literal[
    "pending", "committed", "interrupted_uncertain", "ownership_conflict",
    "delegated_work_unverified", "journal_inconsistent", "refuse",
]


@dataclass(frozen=True)
class DelegatedWrite:
    """A child-agent write discovered during reconciliation."""

    resource: str
    actor: str
    owner_verified: bool
    registered: bool


@dataclass(frozen=True)
class TransactionObservation:
    """Evidence gathered by a caller for one operation/resource."""

    operation_id: str
    expected_actor: str
    events: tuple[str, ...] = ()
    write_observed: bool = False
    observed_actor: str | None = None
    expected_post_write_version: str | None = None
    current_version: str | None = None
    delegated_writes: tuple[DelegatedWrite, ...] = ()
    external_effect_reference: str | None = None
    # Caller attests that events, write observation and delegated writes are
    # complete for this resource. Absent attestation, the classifier refuses.
    observation_complete: bool = False


@dataclass(frozen=True)
class RecoveryAssessment:
    """Fail-closed classification; no recovery action is performed."""

    operation_id: str
    disposition: RecoveryDisposition
    safe_to_resume: bool
    requires_reconciliation: bool
    reason: str
    unresolved_resources: tuple[str, ...] = ()
    unresolved_external_effect: bool = False


_ALLOWED_EVENTS = (
    "intent_recorded", "write_applied", "effect_registered", "committed"
)


def assess_transaction_observation(
    observation: TransactionObservation,
) -> RecoveryAssessment:
    """Classify journal/write evidence without mutating the observed state.

    A filesystem write without a matching journal event is uncertain, not
    committed. A version change after the recorded post-write version is
    treated as a possible concurrent human/subagent edit. Delegated writes
    must have verified ownership and explicit registration before resume.
    """
    if not isinstance(observation, TransactionObservation):
        raise TypeError("observation must be a TransactionObservation")
    if not isinstance(observation.operation_id, str) or not observation.operation_id.strip():
        raise ValueError("operation_id must be a non-empty string")
    if not isinstance(observation.expected_actor, str) or not observation.expected_actor.strip():
        raise ValueError("expected_actor must be a non-empty string")
    if type(observation.write_observed) is not bool:
        raise ValueError("write_observed must be a boolean")
    if type(observation.observation_complete) is not bool:
        raise ValueError("observation_complete must be a boolean")
    if not observation.observation_complete:
        return RecoveryAssessment(
            observation.operation_id, "refuse", False, True,
            "observation_not_attested_complete",
            unresolved_external_effect=bool(observation.external_effect_reference),
        )
    if not isinstance(observation.events, tuple):
        raise ValueError("events must be a tuple")
    if not isinstance(observation.delegated_writes, tuple):
        raise ValueError("delegated_writes must be a tuple")
    if any(not isinstance(event, str) for event in observation.events):
        raise ValueError("journal events must be strings")
    if any(event not in _ALLOWED_EVENTS for event in observation.events):
        return RecoveryAssessment(
            observation.operation_id, "refuse", False, True,
            "unknown_journal_event", unresolved_external_effect=bool(
                observation.external_effect_reference
            ),
        )
    if len(set(observation.events)) != len(observation.events):
        return RecoveryAssessment(
            observation.operation_id, "journal_inconsistent", False, True,
            "duplicate_journal_event",
            unresolved_external_effect=bool(observation.external_effect_reference),
        )
    expected_prefixes = {
        "intent_recorded": ("intent_recorded",),
        "write_applied": ("intent_recorded", "write_applied"),
        "effect_registered": ("intent_recorded", "write_applied", "effect_registered"),
        "committed": ("intent_recorded", "write_applied", "effect_registered", "committed"),
    }
    for index, event in enumerate(observation.events):
        if observation.events[: index + 1] != expected_prefixes[event]:
            return RecoveryAssessment(
                observation.operation_id, "journal_inconsistent", False, True,
                "journal_events_out_of_order_or_missing_predecessor",
                unresolved_external_effect=bool(observation.external_effect_reference),
            )

    delegated_unresolved = tuple(
        item.resource if isinstance(item, DelegatedWrite) and isinstance(item.resource, str)
        else "<unknown-resource>"
        for item in observation.delegated_writes
        if not isinstance(item, DelegatedWrite)
        or not isinstance(item.resource, str) or not item.resource.strip()
        or not isinstance(item.actor, str) or not item.actor.strip()
        or type(item.owner_verified) is not bool or not item.owner_verified
        or type(item.registered) is not bool or not item.registered
    )
    if delegated_unresolved:
        return RecoveryAssessment(
            observation.operation_id, "delegated_work_unverified", False, True,
            "delegated_write_missing_verified_owner_or_registration",
            delegated_unresolved,
            bool(observation.external_effect_reference),
        )

    if observation.write_observed and observation.observed_actor != observation.expected_actor:
        return RecoveryAssessment(
            observation.operation_id, "ownership_conflict", False, True,
            "observed_writer_differs_from_expected_actor",
            unresolved_external_effect=bool(observation.external_effect_reference),
        )

    if (
        observation.expected_post_write_version is not None
        and (
            not isinstance(observation.current_version, str)
            or not observation.current_version.strip()
            or observation.current_version != observation.expected_post_write_version
        )
    ):
        return RecoveryAssessment(
            observation.operation_id, "ownership_conflict", False, True,
            "resource_changed_after_recorded_post_write_version",
            unresolved_external_effect=bool(observation.external_effect_reference),
        )

    if observation.write_observed and "write_applied" not in observation.events:
        return RecoveryAssessment(
            observation.operation_id, "interrupted_uncertain", False, True,
            "write_observed_without_matching_journal_registration",
            unresolved_external_effect=bool(observation.external_effect_reference),
        )
    if "write_applied" in observation.events and not observation.write_observed:
        return RecoveryAssessment(
            observation.operation_id, "journal_inconsistent", False, True,
            "journal_claims_write_that_was_not_observed",
            unresolved_external_effect=bool(observation.external_effect_reference),
        )
    if "effect_registered" in observation.events and "write_applied" not in observation.events:
        return RecoveryAssessment(
            observation.operation_id, "journal_inconsistent", False, True,
            "effect_registration_without_write",
            unresolved_external_effect=bool(observation.external_effect_reference),
        )
    if "committed" in observation.events:
        return RecoveryAssessment(
            observation.operation_id, "committed", False, False,
            "journal_and_observed_write_reach_committed_state",
            unresolved_external_effect=bool(observation.external_effect_reference),
        )
    if observation.events == ("intent_recorded",) and not observation.write_observed:
        return RecoveryAssessment(
            observation.operation_id, "pending", True, False,
            "intent_recorded_with_no_observed_write",
            unresolved_external_effect=bool(observation.external_effect_reference),
        )
    if not observation.events and not observation.write_observed:
        return RecoveryAssessment(
            observation.operation_id, "pending", True, False,
            "no_write_or_journal_intent_observed",
            unresolved_external_effect=bool(observation.external_effect_reference),
        )
    return RecoveryAssessment(
        observation.operation_id, "interrupted_uncertain", False, True,
        "incomplete_transaction_requires_reconciliation",
        unresolved_external_effect=bool(observation.external_effect_reference),
    )
