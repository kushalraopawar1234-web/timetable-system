"""Soft-constraint scoring (lower cost is better).

Weights live in an ``AppSetting`` row and are editable through the API. Hard
constraints are intentionally absent from this module: they are never traded
off for soft score.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from .model import Placement, Problem


@dataclass(frozen=True)
class SoftWeights:
    consecutive: float = 1.0
    preference: float = 1.0
    balance: float = 0.5
    idle_gap: float = 0.5
    same_subject_same_day: float = 1.0

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any] | None) -> "SoftWeights":
        values = values or {}
        return cls(
            consecutive=float(values.get("consecutive", 1.0)),
            preference=float(values.get("preference", 1.0)),
            balance=float(values.get("balance", 0.5)),
            idle_gap=float(values.get("idle_gap", 0.5)),
            same_subject_same_day=float(values.get("same_subject_same_day", 1.0)),
        )

    def as_dict(self) -> dict[str, float]:
        return {
            "consecutive": self.consecutive,
            "preference": self.preference,
            "balance": self.balance,
            "idle_gap": self.idle_gap,
            "same_subject_same_day": self.same_subject_same_day,
        }


@dataclass
class SoftScore:
    total: float
    components: dict[str, dict[str, float]] = field(default_factory=dict)
    raw: dict[str, float] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {"total": round(self.total, 4), "components": self.components, "raw": self.raw}


def _variance(values: list[int]) -> float:
    if not values:
        return 0.0
    mean = sum(values) / len(values)
    return sum((v - mean) ** 2 for v in values) / len(values)


def score_soft(
    problem: Problem,
    placements: Iterable[Placement],
    weights: SoftWeights | Mapping[str, Any] | None = None,
) -> SoftScore:
    w = weights if isinstance(weights, SoftWeights) else SoftWeights.from_mapping(weights)
    placements = list(placements)

    teacher_day: dict[tuple[int, int], set[int]] = defaultdict(set)
    section_day: dict[tuple[int, int], set[int]] = defaultdict(set)
    section_day_load: dict[tuple[int, int], int] = defaultdict(int)
    teacher_day_load: dict[tuple[int, int], int] = defaultdict(int)
    subject_day: Counter[tuple[int, int, int]] = Counter()

    for p in placements:
        for period in range(p.period, p.last_period + 1):
            teacher_day[(p.teacher_id, p.day)].add(period)
            section_day[(p.section_id, p.day)].add(period)
        teacher_day_load[(p.teacher_id, p.day)] += p.block_size
        section_day_load[(p.section_id, p.day)] += p.block_size
        if not p.is_lab:
            subject_day[(p.section_id, p.subject_id, p.day)] += 1

    # 1) runs of 3+ consecutive periods for a teacher on a day
    consecutive_raw = 0.0
    for periods in teacher_day.values():
        ordered = sorted(periods)
        run = 1
        for prev, cur in zip(ordered, ordered[1:]):
            if cur == prev + 1:
                run += 1
                if run >= 3:
                    consecutive_raw += 1
            else:
                run = 1

    # 2) teacher preferred slots
    preference_raw = 0.0
    for p in placements:
        teacher = problem.teachers.get(p.teacher_id)
        if not teacher or not teacher.preferences:
            continue
        if (p.day, p.period) not in teacher.preferences:
            preference_raw += 1.0

    # 3) balanced daily load (variance, summed over sections and teachers)
    section_daily = [
        section_day_load.get((s.id, d), 0)
        for s in problem.sections.values()
        for d in range(1, problem.grid.days + 1)
    ]
    teacher_daily = [
        teacher_day_load.get((t.id, d), 0)
        for t in problem.teachers.values()
        for d in range(1, problem.grid.days + 1)
    ]
    balance_raw = _variance(section_daily) + _variance(teacher_daily)

    # 4) idle gaps between a section's first and last period on a day
    idle_raw = 0.0
    for periods in section_day.values():
        if periods:
            idle_raw += (max(periods) - min(periods) + 1) - len(periods)

    # 5) same subject twice on one day for a section (labs excluded)
    same_day_raw = float(sum(max(0, count - 1) for count in subject_day.values()))

    raw = {
        "consecutive": consecutive_raw,
        "preference": preference_raw,
        "balance": balance_raw,
        "idle_gap": idle_raw,
        "same_subject_same_day": same_day_raw,
    }
    weights_map = w.as_dict()
    components: dict[str, dict[str, float]] = {}
    total = 0.0
    for key, value in raw.items():
        weighted = value * weights_map[key]
        total += weighted
        components[key] = {
            "raw": round(value, 4),
            "weight": weights_map[key],
            "weighted": round(weighted, 4),
        }
    return SoftScore(total=total, components=components, raw=raw)
