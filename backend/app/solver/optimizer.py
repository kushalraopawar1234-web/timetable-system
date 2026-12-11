"""Soft-score optimizer: simulated annealing with hard-safe move/swap moves.

A candidate move is only ever *committed* when the resulting timetable has no
hard violation, so the optimizer can improve soft score but never trade away
correctness. The full soft score is recomputed after each trial move; for the
prototype sizes (hundreds of sessions) this is comfortably fast.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field
from typing import Any

from .hard import check_hard
from .model import Placement, Problem
from .soft import SoftScore, SoftWeights, score_soft

Slot = tuple[int, int, int]


@dataclass
class OptimizeResult:
    ok: bool
    placements: list[Placement]
    score_before: float
    score_after: float
    breakdown_before: dict[str, Any]
    breakdown_after: dict[str, Any]
    stats: dict[str, Any] = field(default_factory=dict)


class LocalSearchOptimizer:
    def __init__(
        self,
        problem: Problem,
        placements: list[Placement],
        weights: SoftWeights | None = None,
        seed: int = 42,
        time_budget_s: float = 5.0,
    ) -> None:
        self.problem = problem
        self.weights = weights or SoftWeights()
        self.seed = seed
        self.rng = random.Random(seed)
        self.time_budget_s = max(0.1, time_budget_s)
        self.by_key: dict[str, Placement] = {p.session_key: p for p in placements}
        self.domains = problem.static_domains
        self.teacher_busy: set[tuple[int, int, int]] = set()
        self.section_busy: set[tuple[int, int, int]] = set()
        self.room_busy: set[tuple[int, int, int]] = set()
        self.teacher_day: dict[tuple[int, int], int] = {}
        self.teacher_week: dict[int, int] = {}
        for p in self.by_key.values():
            self._add(p)

    # ---------------------------------------------------------------- state
    def _add(self, p: Placement) -> None:
        for period in range(p.period, p.last_period + 1):
            self.teacher_busy.add((p.teacher_id, p.day, period))
            self.section_busy.add((p.section_id, p.day, period))
            self.room_busy.add((p.room_id, p.day, period))
        self.teacher_day[(p.teacher_id, p.day)] = (
            self.teacher_day.get((p.teacher_id, p.day), 0) + p.block_size
        )
        self.teacher_week[p.teacher_id] = (
            self.teacher_week.get(p.teacher_id, 0) + p.block_size
        )

    def _remove(self, p: Placement) -> None:
        for period in range(p.period, p.last_period + 1):
            self.teacher_busy.discard((p.teacher_id, p.day, period))
            self.section_busy.discard((p.section_id, p.day, period))
            self.room_busy.discard((p.room_id, p.day, period))
        self.teacher_day[(p.teacher_id, p.day)] -= p.block_size
        self.teacher_week[p.teacher_id] -= p.block_size

    def _fits(self, p: Placement) -> bool:
        teacher = self.problem.teachers[p.teacher_id]
        if self.teacher_day.get((p.teacher_id, p.day), 0) + p.block_size > teacher.max_per_day:
            return False
        if self.teacher_week.get(p.teacher_id, 0) + p.block_size > teacher.max_per_week:
            return False
        for period in range(p.period, p.last_period + 1):
            if not self.problem.teacher_available(p.teacher_id, p.day, period):
                return False
            if (p.teacher_id, p.day, period) in self.teacher_busy:
                return False
            if (p.section_id, p.day, period) in self.section_busy:
                return False
            if (p.room_id, p.day, period) in self.room_busy:
                return False
        return True

    def _with_slot(self, p: Placement, slot: Slot) -> Placement:
        day, start, room_id = slot
        return Placement(
            session_key=p.session_key,
            assignment_id=p.assignment_id,
            subject_id=p.subject_id,
            section_id=p.section_id,
            teacher_id=p.teacher_id,
            room_id=room_id,
            day=day,
            period=start,
            block_size=p.block_size,
            is_lab=p.is_lab,
        )

    def _score(self) -> SoftScore:
        return score_soft(self.problem, self.by_key.values(), self.weights)

    # ---------------------------------------------------------------- moves
    def _try_move(self) -> bool:
        if not self.by_key:
            return False
        key = self.rng.choice(list(self.by_key))
        current = self.by_key[key]
        options = self.domains.get(key, [])
        if not options:
            return False
        self._remove(current)
        self.by_key.pop(key, None)
        candidates = self.rng.sample(options, min(24, len(options)))
        for slot in candidates:
            if slot == (current.day, current.period, current.room_id):
                continue
            candidate = self._with_slot(current, slot)
            if self._fits(candidate):
                self.by_key[key] = candidate
                self._add(candidate)
                return True
        self.by_key[key] = current
        self._add(current)
        return False

    def _try_swap(self) -> bool:
        if len(self.by_key) < 2:
            return False
        keys = list(self.by_key)
        a = self.by_key[self.rng.choice(keys)]
        b = self.by_key[self.rng.choice(keys)]
        if a.session_key == b.session_key or a.block_size != b.block_size or a.is_lab != b.is_lab:
            return False
        room_b = self.problem.rooms[b.room_id]
        room_a = self.problem.rooms[a.room_id]
        if room_b.capacity < self.problem.sections[a.section_id].strength:
            return False
        if room_a.capacity < self.problem.sections[b.section_id].strength:
            return False
        section_a = self.problem.sections[a.section_id]
        section_b = self.problem.sections[b.section_id]
        if self.problem.strict_room_ownership:
            if room_b.department_id not in (None, section_a.department_id):
                return False
            if room_a.department_id not in (None, section_b.department_id):
                return False
        self._remove(a)
        self._remove(b)
        new_a = self._with_slot(a, (b.day, b.period, b.room_id))
        new_b = self._with_slot(b, (a.day, a.period, a.room_id))
        if self._fits(new_a):
            self._add(new_a)
            if self._fits(new_b):
                self._add(new_b)
                self.by_key[a.session_key] = new_a
                self.by_key[b.session_key] = new_b
                return True
            self._remove(new_a)
        self._add(a)
        self._add(b)
        return False

    # ------------------------------------------------------------------ run
    def run(self) -> OptimizeResult:
        before = self._score()
        current_score = before.total
        best_score = current_score
        best = dict(self.by_key)
        started = time.monotonic()
        iterations = 0
        accepted = 0
        temperature0 = 4.0

        while time.monotonic() - started < self.time_budget_s:
            iterations += 1
            progress = min(1.0, (time.monotonic() - started) / self.time_budget_s)
            temperature = max(0.05, temperature0 * (1.0 - progress) ** 2)
            snapshot = dict(self.by_key)
            moved = (
                self._try_move() if self.rng.random() < 0.75 else self._try_swap()
            )
            if not moved:
                continue
            trial = self._score().total
            delta = trial - current_score
            if delta <= 0 or self.rng.random() < math.exp(-delta / max(temperature, 1e-6)):
                current_score = trial
                accepted += 1
                if trial < best_score:
                    best_score = trial
                    best = dict(self.by_key)
            else:
                self._rebuild(snapshot)

        self._rebuild(best)
        after = self._score()
        placements = list(self.by_key.values())
        violations = check_hard(self.problem, placements)
        return OptimizeResult(
            ok=len(violations) == 0,
            placements=placements,
            score_before=before.total,
            score_after=after.total,
            breakdown_before=before.as_dict(),
            breakdown_after=after.as_dict(),
            stats={
                "iterations": iterations,
                "accepted": accepted,
                "elapsed_ms": int((time.monotonic() - started) * 1000),
                "hard_violations": len(violations),
                "score_improvement": round(before.total - after.total, 4),
                "seed": self.seed,
            },
        )

    def _rebuild(self, snapshot: dict[str, Placement]) -> None:
        self.by_key = dict(snapshot)
        self.teacher_busy.clear()
        self.section_busy.clear()
        self.room_busy.clear()
        self.teacher_day.clear()
        for p in self.by_key.values():
            self._add(p)
