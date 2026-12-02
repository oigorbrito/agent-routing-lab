"""Conservative, side-effect-free three-way text recovery primitive.

This module plans a merge only. It never writes files, rewinds a workspace,
executes compensators, or claims that external effects were undone.
"""
from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher


@dataclass(frozen=True)
class MergeConflict:
    """An overlapping edit that cannot be reconciled automatically."""

    base_start: int
    base_end: int
    reason: str


@dataclass(frozen=True)
class MergePlan:
    """Auditable merge proposal; a missing merged_text means refusal."""

    merged_text: str | None
    conflicts: tuple[MergeConflict, ...]
    status: str

    @property
    def safe_to_apply(self) -> bool:
        return self.status == "merged" and self.merged_text is not None


@dataclass(frozen=True)
class _Edit:
    start: int
    end: int
    replacement: tuple[str, ...]
    source: str


def _edits(base: list[str], changed: list[str], source: str) -> list[_Edit]:
    matcher = SequenceMatcher(a=base, b=changed, autojunk=False)
    return [
        _Edit(i1, i2, tuple(changed[j1:j2]), source)
        for tag, i1, i2, j1, j2 in matcher.get_opcodes()
        if tag != "equal"
    ]


def _overlaps(left: _Edit, right: _Edit) -> bool:
    # Insertions at the same point conflict unless they are identical (handled
    # before this check). An insertion on a replacement boundary is also
    # treated conservatively as overlapping.
    if left.start == left.end and right.start == right.end:
        return left.start == right.start
    if left.start == left.end:
        return right.start <= left.start <= right.end
    if right.start == right.end:
        return left.start <= right.start <= left.end
    return max(left.start, right.start) < min(left.end, right.end)


def three_way_merge_text(
    *, base_text: str, agent_text: str, current_text: str
) -> MergePlan:
    """Merge independent edits while preserving current workspace changes.

    base_text is the common checkpoint, agent_text is the agent's intended
    result, and current_text is the latest observed file. Any overlapping
    non-identical edits cause a fail-closed conflict. No I/O or automatic
    rollback is performed.
    """
    if not all(isinstance(value, str) for value in (base_text, agent_text, current_text)):
        raise TypeError("three-way merge inputs must be strings")

    if agent_text == current_text:
        return MergePlan(agent_text, (), "unchanged_or_identical")
    if agent_text == base_text:
        return MergePlan(current_text, (), "current_preserved")
    if current_text == base_text:
        return MergePlan(agent_text, (), "agent_change_only")

    base = base_text.splitlines(keepends=True)
    agent_edits = _edits(base, agent_text.splitlines(keepends=True), "agent")
    current_edits = _edits(base, current_text.splitlines(keepends=True), "current")

    accepted: list[_Edit] = list(agent_edits)
    conflicts: list[MergeConflict] = []
    for current in current_edits:
        duplicate = next(
            (
                prior for prior in accepted
                if prior.start == current.start
                and prior.end == current.end
                and prior.replacement == current.replacement
            ),
            None,
        )
        if duplicate is not None:
            continue
        overlapping = next((prior for prior in accepted if _overlaps(prior, current)), None)
        if overlapping is not None:
            conflicts.append(
                MergeConflict(
                    base_start=min(overlapping.start, current.start),
                    base_end=max(overlapping.end, current.end),
                    reason="overlapping_non_identical_edits",
                )
            )
        else:
            accepted.append(current)

    if conflicts:
        return MergePlan(None, tuple(conflicts), "conflict")

    merged = list(base)
    for edit in sorted(accepted, key=lambda item: (item.start, item.end), reverse=True):
        merged[edit.start:edit.end] = edit.replacement
    return MergePlan("".join(merged), (), "merged")
