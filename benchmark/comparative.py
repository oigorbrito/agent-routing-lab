"""Independent comparative evaluator for cascade policies (Phase 3 tooling).

This module is deliberately separate from ``benchmark/phase3_evaluator.py``,
which verifies the held-out RouterBench run records. This evaluator works on
any task set that satisfies its input contract. The repository's own tests use
synthetic fixtures only. Nothing here reads RouterBench test data.

Separation of decision and scoring
---------------------------------
A policy never receives observed quality or observed cost. It receives a
``DecisionView`` containing the task ID and the declared decision signals, and
nothing else. Observed quality and cost are used only after a decision has been
made, to score the outcome and to charge the calls that were actually made.

Accounting
----------
- A policy that calls only the weak tier is charged the weak cost.
- A policy that escalates is charged the weak cost *and* the strong cost, and its
  final answer is the strong answer.
- Only ``cost_kind == "actual"`` costs are accepted. Estimates are not accepted
  for accounting, and undeclared fields are rejected.

Reference policies
------------------
``threshold_cascade`` and ``route_to_strong`` are *reference decision rules* with
the shape of a weak-first cascade and of a pre-generation router. They are not
the native FrugalGPT or LLM Routing Engine algorithms. Native execution needs
the Phase 2 artifacts and is out of scope here. Results must always name the
policy type and never describe a reference rule as a native one.

The oracle is an upper bound. It reads observed quality and is marked
``deployable: false``. It is never placed on the cost-quality frontier of
deployable policies.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

EVALUATOR_VERSION = "comparative-evaluator-1"
ALLOWED_SPLITS = ("synthetic",)
FORBIDDEN_SPLIT_NAMES = ("test", "held_out", "heldout", "reserved")
SIGNAL_NAME_FORBIDDEN_FRAGMENTS = ("quality", "label", "observed", "outcome", "correct", "truth")
TASK_FIELDS = {"task_id", "split", "weak", "strong", "signals"}
CANDIDATE_FIELDS = {"model_id", "quality", "cost", "cost_kind"}
POLICY_TYPES = ("always_weak", "always_strong", "random", "oracle", "threshold_cascade", "route_to_strong")
DEPLOYABLE_TYPES = ("always_weak", "always_strong", "random", "threshold_cascade", "route_to_strong")


class EvaluationInputError(ValueError):
    """Input, configuration or provenance is inconsistent. The evaluation is refused."""


# -- validated input contract -------------------------------------------------

@dataclass(frozen=True)
class Candidate:
    model_id: str
    quality: float
    cost: float


@dataclass(frozen=True)
class Task:
    task_id: str
    weak: Candidate
    strong: Candidate
    signals: Mapping[str, float]


@dataclass(frozen=True)
class DecisionView:
    """The only object a policy receives. It has no quality or cost attributes."""
    task_id: str
    signals: Mapping[str, float]


def _finite(value: Any, label: str, *, low: float | None = None, high: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise EvaluationInputError(f"{label} must be a finite number")
    number = float(value)
    if low is not None and number < low:
        raise EvaluationInputError(f"{label} must be >= {low}")
    if high is not None and number > high:
        raise EvaluationInputError(f"{label} must be <= {high}")
    return number


def _parse_candidate(raw: Any, label: str) -> Candidate:
    if not isinstance(raw, dict):
        raise EvaluationInputError(f"{label} must be an object")
    unknown = set(raw) - CANDIDATE_FIELDS
    if unknown:
        raise EvaluationInputError(f"{label} has unexpected fields: {sorted(unknown)}")
    missing = CANDIDATE_FIELDS - set(raw)
    if missing:
        raise EvaluationInputError(f"{label} is missing fields: {sorted(missing)}")
    if not isinstance(raw["model_id"], str) or not raw["model_id"].strip():
        raise EvaluationInputError(f"{label}.model_id must be a non-empty string")
    if raw["cost_kind"] != "actual":
        raise EvaluationInputError(f"{label}.cost_kind must be 'actual'; estimates are not accepted for accounting")
    return Candidate(
        model_id=raw["model_id"],
        quality=_finite(raw["quality"], f"{label}.quality", low=0.0, high=1.0),
        cost=_finite(raw["cost"], f"{label}.cost", low=0.0),
    )


def parse_tasks(records: Sequence[Mapping[str, Any]], *, split: str,
                weak_model_id: str, strong_model_id: str, required_signals: Sequence[str]) -> list[Task]:
    """Validate every record strictly. Any inconsistency refuses the whole evaluation."""
    if split not in ALLOWED_SPLITS:
        raise EvaluationInputError(f"split must be one of {ALLOWED_SPLITS}")
    if any(fragment in split.lower() for fragment in FORBIDDEN_SPLIT_NAMES):
        raise EvaluationInputError("held-out split names are refused by this evaluator")
    if not records:
        raise EvaluationInputError("at least one task record is required")
    seen: set[str] = set()
    tasks: list[Task] = []
    for index, record in enumerate(records):
        label = f"task[{index}]"
        if not isinstance(record, Mapping):
            raise EvaluationInputError(f"{label} must be an object")
        unknown = set(record) - TASK_FIELDS
        if unknown:
            raise EvaluationInputError(f"{label} has unexpected fields: {sorted(unknown)}")
        missing = TASK_FIELDS - set(record)
        if missing:
            raise EvaluationInputError(f"{label} is missing fields: {sorted(missing)}")
        task_id = record["task_id"]
        if not isinstance(task_id, str) or not task_id.strip():
            raise EvaluationInputError(f"{label}.task_id must be a non-empty string")
        if task_id in seen:
            raise EvaluationInputError(f"duplicate task_id: {task_id}")
        seen.add(task_id)
        if record["split"] != split:
            raise EvaluationInputError(f"{label} belongs to split {record['split']!r}, expected {split!r}")
        weak = _parse_candidate(record["weak"], f"{label}.weak")
        strong = _parse_candidate(record["strong"], f"{label}.strong")
        if weak.model_id != weak_model_id or strong.model_id != strong_model_id:
            raise EvaluationInputError(f"{label} model ids do not match the configured pair")
        if weak.model_id == strong.model_id:
            raise EvaluationInputError("weak and strong model ids must differ")
        signals_raw = record["signals"]
        if not isinstance(signals_raw, dict):
            raise EvaluationInputError(f"{label}.signals must be an object")
        missing_signals = [name for name in required_signals if name not in signals_raw]
        if missing_signals:
            raise EvaluationInputError(f"{label} is missing signals: {missing_signals}")
        unexpected_signals = set(signals_raw) - set(required_signals)
        if unexpected_signals:
            raise EvaluationInputError(f"{label} has undeclared signals: {sorted(unexpected_signals)}")
        signals = {name: _finite(signals_raw[name], f"{label}.signals.{name}", low=0.0, high=1.0)
                   for name in sorted(signals_raw)}
        tasks.append(Task(task_id=task_id, weak=weak, strong=strong, signals=signals))
    return sorted(tasks, key=lambda t: t.task_id)


def check_signal_names(signal_names: Sequence[str]) -> None:
    for name in signal_names:
        lowered = name.lower()
        if any(fragment in lowered for fragment in SIGNAL_NAME_FORBIDDEN_FRAGMENTS):
            raise EvaluationInputError(f"signal name {name!r} looks like a label; decision inputs must not carry outcomes")


def check_signal_provenance(provenance: Mapping[str, Any], signal_names: Sequence[str], split: str) -> dict[str, Any]:
    """Each decision signal must declare how it was produced and which splits trained it.

    A signal trained on the evaluated split, or on any held-out split, is leakage.
    """
    sources = provenance.get("signal_sources")
    if not isinstance(sources, dict):
        raise EvaluationInputError("signal provenance must contain a signal_sources object")
    for name in signal_names:
        entry = sources.get(name)
        if not isinstance(entry, dict):
            raise EvaluationInputError(f"signal {name!r} has no provenance")
        trained_on = entry.get("trained_on_splits")
        if not isinstance(trained_on, list) or not all(isinstance(x, str) for x in trained_on):
            raise EvaluationInputError(f"signal {name!r} must declare trained_on_splits")
        if split in trained_on:
            raise EvaluationInputError(f"signal {name!r} was trained on the evaluated split: leakage")
        if any(any(fragment in s.lower() for fragment in FORBIDDEN_SPLIT_NAMES) for s in trained_on):
            raise EvaluationInputError(f"signal {name!r} was trained on a held-out split: leakage")
        if not isinstance(entry.get("producer"), str) or not entry["producer"].strip():
            raise EvaluationInputError(f"signal {name!r} must name its producer")
        artifact = entry.get("artifact_sha256")
        if artifact is not None and not _is_sha256(artifact):
            raise EvaluationInputError(f"signal {name!r} artifact_sha256 is not a SHA-256 digest")
    return {name: sources[name] for name in sorted(signal_names)}


def check_not_copied_labels(tasks: Sequence[Task], signal_names: Sequence[str]) -> None:
    """A signal equal to the observed quality of the weak answer for every task is a copied label."""
    for name in signal_names:
        if all(task.signals[name] == task.weak.quality for task in tasks):
            raise EvaluationInputError(f"signal {name!r} equals the observed weak quality for every task: label copied")
        if all(task.signals[name] == task.strong.quality for task in tasks):
            raise EvaluationInputError(f"signal {name!r} equals the observed strong quality for every task: label copied")


def _is_sha256(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


# -- policies -----------------------------------------------------------------

@dataclass(frozen=True)
class Decision:
    action: str  # "weak", "strong" or "escalate"


class Policy:
    name: str
    type: str
    deployable: bool = True
    signal: str | None = None

    def decide(self, view: DecisionView) -> Decision:  # pragma: no cover - interface
        raise NotImplementedError

    def config(self) -> dict[str, Any]:
        return {"name": self.name, "type": self.type}


class AlwaysWeak(Policy):
    type = "always_weak"

    def __init__(self, name: str = "always_weak") -> None:
        self.name = name

    def decide(self, view: DecisionView) -> Decision:
        return Decision("weak")


class AlwaysStrong(Policy):
    type = "always_strong"

    def __init__(self, name: str = "always_strong") -> None:
        self.name = name

    def decide(self, view: DecisionView) -> Decision:
        return Decision("strong")


class RandomSelection(Policy):
    """Chooses the strong tier with a fixed probability, from a seed derived per task.

    The per-task seed depends only on the evaluation seed and the task ID, so the
    outcome does not depend on the order in which tasks are processed.
    """
    type = "random"

    def __init__(self, seed: int, strong_probability: float = 0.5, name: str = "random") -> None:
        if not 0.0 <= strong_probability <= 1.0:
            raise EvaluationInputError("strong_probability must be in [0, 1]")
        self.name = name
        self._seed = seed
        self._p = strong_probability

    def decide(self, view: DecisionView) -> Decision:
        digest = hashlib.sha256(f"{self._seed}:{view.task_id}".encode("utf-8")).digest()
        draw = random.Random(int.from_bytes(digest[:8], "big")).random()
        return Decision("strong" if draw < self._p else "weak")

    def config(self) -> dict[str, Any]:
        return {"name": self.name, "type": self.type, "strong_probability": self._p}


class ThresholdCascade(Policy):
    """Reference weak-first cascade: keep the weak answer if its signal is at least the threshold."""
    type = "threshold_cascade"

    signal: str

    def __init__(self, signal: str, threshold: float, name: str) -> None:
        if not 0.0 <= threshold <= 1.0:
            raise EvaluationInputError("threshold must be in [0, 1]")
        self.name, self.signal, self._t = name, signal, threshold

    def decide(self, view: DecisionView) -> Decision:
        return Decision("weak" if view.signals[self.signal] >= self._t else "escalate")

    def config(self) -> dict[str, Any]:
        return {"name": self.name, "type": self.type, "signal": self.signal, "threshold": self._t}


class RouteToStrong(Policy):
    """Reference pre-generation router: send to the strong tier when the signal reaches the threshold."""
    type = "route_to_strong"

    signal: str

    def __init__(self, signal: str, threshold: float, name: str) -> None:
        if not 0.0 <= threshold <= 1.0:
            raise EvaluationInputError("threshold must be in [0, 1]")
        self.name, self.signal, self._t = name, signal, threshold

    def decide(self, view: DecisionView) -> Decision:
        return Decision("strong" if view.signals[self.signal] >= self._t else "weak")

    def config(self) -> dict[str, Any]:
        return {"name": self.name, "type": self.type, "signal": self.signal, "threshold": self._t}


class Oracle(Policy):
    """Upper bound only. Reads observed quality, so it is never deployable."""
    type = "oracle"
    deployable = False

    def __init__(self, name: str = "oracle_upper_bound") -> None:
        self.name = name

    def decide_for(self, task: Task) -> Decision:
        if task.strong.quality > task.weak.quality:
            return Decision("strong")
        return Decision("weak")  # ties go to the cheaper tier

    def decide(self, view: DecisionView) -> Decision:  # pragma: no cover - oracle is decided with labels
        raise EvaluationInputError("oracle is decided from observed outcomes and must use decide_for")


def build_policies(config: Mapping[str, Any], seed: int) -> list[Policy]:
    if not isinstance(config.get("policies"), list) or not config["policies"]:
        raise EvaluationInputError("config.policies must be a non-empty list")
    names: set[str] = set()
    policies: list[Policy] = []
    for raw in config["policies"]:
        if not isinstance(raw, dict) or "type" not in raw or "name" not in raw:
            raise EvaluationInputError("each policy needs a name and a type")
        name, kind = raw["name"], raw["type"]
        if not isinstance(name, str) or not name.strip() or name in names:
            raise EvaluationInputError(f"policy name must be unique and non-empty: {name!r}")
        names.add(name)
        if kind == "always_weak":
            policies.append(AlwaysWeak(name))
        elif kind == "always_strong":
            policies.append(AlwaysStrong(name))
        elif kind == "random":
            policies.append(RandomSelection(seed, _finite(raw.get("strong_probability", 0.5), "strong_probability",
                                                          low=0.0, high=1.0), name))
        elif kind == "oracle":
            policies.append(Oracle(name))
        elif kind == "threshold_cascade":
            policies.append(ThresholdCascade(_signal(raw), _finite(raw.get("threshold"), "threshold", low=0.0, high=1.0), name))
        elif kind == "route_to_strong":
            policies.append(RouteToStrong(_signal(raw), _finite(raw.get("threshold"), "threshold", low=0.0, high=1.0), name))
        else:
            raise EvaluationInputError(f"unknown policy type: {kind!r}; allowed: {POLICY_TYPES}")
    return policies


def _signal(raw: Mapping[str, Any]) -> str:
    signal = raw.get("signal")
    if not isinstance(signal, str) or not signal:
        raise EvaluationInputError(f"policy {raw.get('name')!r} needs a signal name")
    return signal


def required_signals(config: Mapping[str, Any]) -> list[str]:
    names = []
    for raw in config.get("policies", []):
        if isinstance(raw, dict) and raw.get("type") in ("threshold_cascade", "route_to_strong"):
            names.append(_signal(raw))
    return sorted(set(names))


# -- evaluation ---------------------------------------------------------------

@dataclass(frozen=True)
class Outcome:
    task_id: str
    action: str
    calls: int
    cost: float
    final_tier: str
    quality: float


def _run_policy(policy: Policy, tasks: Sequence[Task]) -> list[Outcome]:
    outcomes = []
    for task in tasks:
        if isinstance(policy, Oracle):
            decision = policy.decide_for(task)
        else:
            decision = policy.decide(DecisionView(task.task_id, dict(task.signals)))
        if decision.action == "weak":
            calls, cost, tier, quality = 1, task.weak.cost, "weak", task.weak.quality
        elif decision.action == "strong":
            calls, cost, tier, quality = 1, task.strong.cost, "strong", task.strong.quality
        elif decision.action == "escalate":
            calls, cost, tier, quality = 2, task.weak.cost + task.strong.cost, "strong", task.strong.quality
        else:
            raise EvaluationInputError(f"policy {policy.name!r} returned an unknown action: {decision.action!r}")
        outcomes.append(Outcome(task.task_id, decision.action, calls, cost, tier, quality))
    return outcomes


def _mean(values: Sequence[float]) -> float:
    return math.fsum(values) / len(values)


def summarise(policy: Policy, outcomes: Sequence[Outcome]) -> dict[str, Any]:
    n = len(outcomes)
    escalations = sum(1 for o in outcomes if o.action == "escalate")
    strong_final = sum(1 for o in outcomes if o.final_tier == "strong")
    return {
        "name": policy.name,
        "type": policy.type,
        "deployable": policy.deployable,
        "tasks": n,
        "mean_quality": _mean([o.quality for o in outcomes]),
        "mean_cost": _mean([o.cost for o in outcomes]),
        "strong_fraction": strong_final / n,
        "escalation_rate": escalations / n,
        "calls_per_task": _mean([float(o.calls) for o in outcomes]),
        "on_frontier": False,
    }


def pareto_frontier(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    """Deployable policies not dominated on (lower mean_cost, higher mean_quality). Deterministic order."""
    deployable = [r for r in rows if r["deployable"]]
    frontier = []
    for row in deployable:
        dominated = any(
            other["mean_cost"] <= row["mean_cost"] and other["mean_quality"] >= row["mean_quality"]
            and (other["mean_cost"] < row["mean_cost"] or other["mean_quality"] > row["mean_quality"])
            for other in deployable if other is not row
        )
        if not dominated:
            frontier.append(row["name"])
    return sorted(frontier, key=lambda name: next(r for r in rows if r["name"] == name)["mean_cost"])


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def evaluate(
    records: Sequence[Mapping[str, Any]],
    config: Mapping[str, Any],
    signal_provenance: Mapping[str, Any],
    *,
    artifact_hashes: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Run every configured policy on identical task IDs and return a deterministic report."""
    for key in ("split", "seed", "weak_model_id", "strong_model_id", "policies"):
        if key not in config:
            raise EvaluationInputError(f"config.{key} is required")
    seed = config["seed"]
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise EvaluationInputError("config.seed must be a non-negative integer")
    signal_names = required_signals(config)
    check_signal_names(signal_names)
    tasks = parse_tasks(records, split=config["split"], weak_model_id=config["weak_model_id"],
                        strong_model_id=config["strong_model_id"], required_signals=signal_names)
    provenance = check_signal_provenance(signal_provenance, signal_names, config["split"])
    check_not_copied_labels(tasks, signal_names)
    policies = build_policies(config, seed)

    rows = []
    per_task: list[Outcome] = []
    for policy in policies:
        outcomes = _run_policy(policy, tasks)
        row = summarise(policy, outcomes)
        row["config"] = policy.config()
        rows.append(row)
        per_task.extend(outcomes)
    frontier = pareto_frontier(rows)
    for row in rows:
        row["on_frontier"] = row["name"] in frontier

    records_digest = _sha256_text(_canonical([_record_fingerprint(r) for r in sorted(
        records, key=lambda r: str(r.get("task_id")))]))
    config_digest = _sha256_text(_canonical(dict(config)))
    provenance_digest = _sha256_text(_canonical(provenance))
    artifacts = dict(sorted((artifact_hashes or {}).items()))
    for name, digest in artifacts.items():
        if not _is_sha256(digest):
            raise EvaluationInputError(f"artifact hash {name!r} is not a SHA-256 digest")
    return {
        "schema": "comparative-evaluation-report-v1",
        "evaluator_version": EVALUATOR_VERSION,
        "split": config["split"],
        "seed": seed,
        "tasks": len(tasks),
        "task_ids": [t.task_id for t in tasks],
        "models": {"weak": config["weak_model_id"], "strong": config["strong_model_id"]},
        "hashes": {
            "records_sha256": records_digest,
            "config_sha256": config_digest,
            "signal_provenance_sha256": provenance_digest,
            "artifacts": artifacts,
        },
        "signal_provenance": provenance,
        "policies": rows,
        "frontier": frontier,
        "per_task": [o.__dict__ for o in per_task],
        "notes": [
            "Reference decision rules are not the native FrugalGPT or LLM Routing Engine algorithms.",
            "Oracle is an upper bound and is not deployable.",
            "Quality is a recorded label used for scoring after decisions; it is not a decision input.",
            "Synthetic fixtures only; no benchmark result is implied.",
        ],
    }


def _record_fingerprint(record: Mapping[str, Any]) -> Any:
    return json.loads(json.dumps(record, sort_keys=True))


# -- reports ------------------------------------------------------------------

def report_json(report: Mapping[str, Any]) -> str:
    return json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n"


def report_policies_csv(report: Mapping[str, Any]) -> str:
    columns = ["name", "type", "deployable", "tasks", "mean_quality", "mean_cost",
               "strong_fraction", "escalation_rate", "calls_per_task", "on_frontier"]
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for row in report["policies"]:
        writer.writerow([_csv_value(row[c]) for c in columns])
    return buffer.getvalue()


def report_decisions_csv(report: Mapping[str, Any]) -> str:
    columns = ["policy", "task_id", "action", "calls", "cost", "final_tier", "quality"]
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    policies = [row["name"] for row in report["policies"]]
    tasks_per_policy = len(report["task_ids"])
    for index, policy in enumerate(policies):
        for o in report["per_task"][index * tasks_per_policy:(index + 1) * tasks_per_policy]:
            writer.writerow([policy, o["task_id"], o["action"], o["calls"], _csv_value(o["cost"]),
                             o["final_tier"], _csv_value(o["quality"])])
    return buffer.getvalue()


def _csv_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return repr(value)
    return str(value)


def write_reports(report: Mapping[str, Any], out_dir: str | Path) -> dict[str, str]:
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    files = {
        "report.json": report_json(report),
        "policies.csv": report_policies_csv(report),
        "decisions.csv": report_decisions_csv(report),
    }
    for name, text in files.items():
        with open(directory / name, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    return {name: _sha256_text(text) for name, text in files.items()}
