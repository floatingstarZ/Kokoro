from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import json
from typing import Any, Iterable

from .gate import ProactiveGate
from .models import ActionMode, Event, InterventionContext, NeedHypothesis


@dataclass(frozen=True)
class ReplayRow:
    event_id: str
    predicted: ActionMode
    expected: ActionMode
    net_utility: float
    reason: str

    @property
    def exact(self) -> bool:
        return self.predicted is self.expected


@dataclass(frozen=True)
class ReplayMetrics:
    samples: int
    exact_accuracy: float
    intervention_precision: float
    intervention_recall: float
    false_alarms: int
    missed_interventions: int


def load_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_number}: invalid JSON: {exc}") from exc


def replay(path: Path, gate: ProactiveGate | None = None) -> tuple[list[ReplayRow], ReplayMetrics]:
    gate = gate or ProactiveGate()
    rows: list[ReplayRow] = []
    for record in load_jsonl(path):
        event = Event.from_dict(record["event"])
        hypothesis = NeedHypothesis.from_dict(record["hypothesis"])
        context = InterventionContext.from_dict(record["context"])
        expected = ActionMode(str(record["label"]))
        decision = gate.decide(event, hypothesis, context)
        rows.append(
            ReplayRow(
                event_id=event.event_id,
                predicted=decision.mode,
                expected=expected,
                net_utility=decision.net_utility,
                reason=decision.reason,
            )
        )
    return rows, calculate_metrics(rows)


def calculate_metrics(rows: list[ReplayRow]) -> ReplayMetrics:
    intervene = lambda mode: mode is not ActionMode.SILENT
    true_positive = sum(intervene(row.predicted) and intervene(row.expected) for row in rows)
    false_positive = sum(intervene(row.predicted) and not intervene(row.expected) for row in rows)
    false_negative = sum(not intervene(row.predicted) and intervene(row.expected) for row in rows)
    predicted_positive = true_positive + false_positive
    actual_positive = true_positive + false_negative
    return ReplayMetrics(
        samples=len(rows),
        exact_accuracy=(sum(row.exact for row in rows) / len(rows)) if rows else 0.0,
        intervention_precision=(true_positive / predicted_positive) if predicted_positive else 0.0,
        intervention_recall=(true_positive / actual_positive) if actual_positive else 0.0,
        false_alarms=false_positive,
        missed_interventions=false_negative,
    )
