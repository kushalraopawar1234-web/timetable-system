"""Pure-Python backtracking CSP solver.

* Variables: session units (a lab block is ONE variable).
* Domains: (day, start_period, room) triples filtered by availability,
  capacity, lab-ness and break-aware block starts.
* Variable order: MRV, tie-broken by degree heuristic.
* Value order: least-constraining value (counts domain values it would remove
  from teacher/section neighbours), deterministic shuffle for seed variety.
* Forward checking with an undo trail; room conflicts are propagated through a
  (room, day) index so a placed block immediately prunes competing values.
* Hard deadline + node limit. On failure the tightest variable is reported.
"""

from __future__ import annotations

import random
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Optional

from .hard import most_constrained_failure
from .model import Placement, Problem, Session

Slot = tuple[int, int, int]  # day, start period, room id

DEFAULT_TIMEOUT_S = 30.0
DEFAULT_NODE_LIMIT = 200_000


class _Timeout(Exception):
    pass


class _NodeLimit(Exception):
    pass


@dataclass
class SolveStats:
    solver: str = "backtracking"
    seed: int = 0
    nodes: int = 0
    backtracks: int = 0
    elapsed_ms: int = 0
    timed_out: bool = False
    node_limit_hit: bool = False
    initial_domain_total: int = 0
    variables: int = 0
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        data = {
            "solver": self.solver,
            "seed": self.seed,
            "nodes": self.nodes,
            "backtracks": self.backtracks,
            "elapsed_ms": self.elapsed_ms,
            "timed_out": self.timed_out,
            "node_limit_hit": self.node_limit_hit,
            "initial_domain_total": self.initial_domain_total,
            "variables": self.variables,
        }
        data.update(self.extra)
        return data


@dataclass
class SolveResult:
    ok: bool
    placements: list[Placement]
    stats: dict[str, Any]
    reason: Optional[dict[str, Any]] = None


class BacktrackingSolver:
    def __init__(
        self,
        problem: Problem,
        seed: int = 0,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        node_limit: Optional[int] = None,
    ) -> None:
        self.problem = problem
        self.grid = problem.grid
        self.sessions: list[Session] = problem.sessions
        self.index = {s.key: i for i, s in enumerate(self.sessions)}
        self.rng = random.Random(seed)
        self.seed = seed
        self.deadline = time.monotonic() + max(0.2, timeout_s)
        self.node_limit = node_limit or problem.node_limit or DEFAULT_NODE_LIMIT
        self.stats = SolveStats(
            seed=seed,
            variables=len(self.sessions),
        )

        self.domains: list[set[Slot]] = []
        self.assigned: list[Optional[Slot]] = [None] * len(self.sessions)
        self.teacher_busy: set[tuple[int, int, int]] = set()
        self.section_busy: set[tuple[int, int, int]] = set()
        self.room_busy: set[tuple[int, int, int]] = set()
        self.teacher_day: dict[tuple[int, int], int] = {}
        self.neighbours: list[list[int]] = []
        self.degree: list[int] = []
        self.room_index: dict[tuple[int, int], list[tuple[int, int]]] = {}
        self.failure_var: Optional[int] = None
        self.failure_reason: str = ""

        self._build_initial_state()

    # ------------------------------------------------------------------ setup
    def _build_initial_state(self) -> None:
        for i, session in enumerate(self.sessions):
            rooms = self.problem.compatible_rooms(session)
            values: set[Slot] = set()
            starts = self.grid.valid_starts(session.block_size)
            for day in range(1, self.grid.days + 1):
                for start in starts:
                    if any(
                        not self.problem.teacher_available(session.teacher_id, day, p)
                        for p in range(start, start + session.block_size)
                    ):
                        continue
                    for room in rooms:
                        values.add((day, start, room.id))
            self.domains.append(values)
            self.stats.initial_domain_total += len(values)

        by_teacher: dict[int, list[int]] = {}
        by_section: dict[int, list[int]] = {}
        for i, s in enumerate(self.sessions):
            by_teacher.setdefault(s.teacher_id, []).append(i)
            by_section.setdefault(s.section_id, []).append(i)

        # Static adjacency (shares teacher or section). Room competition is
        # propagated index-wise at assignment time.
        neigh: list[set[int]] = [set() for _ in self.sessions]
        for group in list(by_teacher.values()) + list(by_section.values()):
            for i in group:
                neigh[i].update(j for j in group if j != i)
        self.neighbours = [sorted(n) for n in neigh]
        self.degree = [len(n) for n in self.neighbours]

        # (room, day) -> [(variable, start)] for room-based forward checking.
        index: dict[tuple[int, int], list[tuple[int, int]]] = {}
        for i, values in enumerate(self.domains):
            for day, start, room_id in values:
                index.setdefault((room_id, day), []).append((i, start))
        self.room_index = index

    # --------------------------------------------------------------- ordering
    def _select_variable(self) -> Optional[int]:
        best = None
        best_key = None
        for i, session in enumerate(self.sessions):
            if self.assigned[i] is not None:
                continue
            key = (len(self.domains[i]), -self.degree[i], i)
            if best_key is None or key < best_key:
                best_key = key
                best = i
        return best

    def _overlaps(self, start_a: int, size_a: int, start_b: int, size_b: int) -> bool:
        return start_a <= start_b + size_b - 1 and start_b <= start_a + size_a - 1

    def _lcv_cost(self, var: int, slot: Slot) -> int:
        """Approximate number of neighbour values this placement prunes."""
        day, start, _ = slot
        size = self.sessions[var].block_size
        occupied = range(start, start + size)
        cost = 0
        for j in self.neighbours[var]:
            if self.assigned[j] is not None:
                continue
            other = self.sessions[j]
            for d, s, _ in self.domains[j]:
                if d != day:
                    continue
                if self._overlaps(start, size, s, other.block_size):
                    # block size multiplier is unnecessary for ordering
                    cost += 1
        return cost

    def _neighbour_counters(self, var: int) -> list[Counter[tuple[int, int]]]:
        """Occupancy counters per unassigned neighbour domain.

        Built once per node: candidate values then get an O(block_size) cost
        lookup instead of rescanning every neighbour domain per value.
        """
        counters: list[Counter[tuple[int, int]]] = []
        for j in self.neighbours[var]:
            if self.assigned[j] is not None:
                continue
            counter: Counter[tuple[int, int]] = Counter()
            size = self.sessions[j].block_size
            for day, start, _ in self.domains[j]:
                for period in range(start, start + size):
                    counter[(day, period)] += 1
            counters.append(counter)
        return counters

    def _lcv_values(self, var: int, values: list[Slot]) -> list[Slot]:
        if len(values) <= 1:
            return values
        counters = self._neighbour_counters(var)
        if not counters:
            return values
        size = self.sessions[var].block_size

        def cost(slot: Slot) -> int:
            day, start, _ = slot
            total = 0
            for period in range(start, start + size):
                key = (day, period)
                for counter in counters:
                    total += counter.get(key, 0)
            return total

        return sorted(values, key=cost)

    # ---------------------------------------------------------------- pruning
    def _fits(self, var: int, slot: Slot) -> bool:
        session = self.sessions[var]
        day, start, room_id = slot
        if self.teacher_day.get((session.teacher_id, day), 0) + session.block_size > (
            self.problem.teachers[session.teacher_id].max_per_day
        ):
            return False
        for period in range(start, start + session.block_size):
            if (session.teacher_id, day, period) in self.teacher_busy:
                return False
            if (session.section_id, day, period) in self.section_busy:
                return False
            if (room_id, day, period) in self.room_busy:
                return False
        return True

    def _place(
        self, var: int, slot: Slot
    ) -> tuple[bool, list[tuple[int, Slot]]]:
        session = self.sessions[var]
        day, start, room_id = slot
        size = session.block_size
        periods = range(start, start + size)

        self.assigned[var] = slot
        for period in periods:
            self.teacher_busy.add((session.teacher_id, day, period))
            self.section_busy.add((session.section_id, day, period))
            self.room_busy.add((room_id, day, period))
        self.teacher_day[(session.teacher_id, day)] = (
            self.teacher_day.get((session.teacher_id, day), 0) + size
        )

        removed: list[tuple[int, Slot]] = []
        ok = True

        # Forward check teacher/section neighbours.
        for j in self.neighbours[var]:
            if self.assigned[j] is not None:
                continue
            other = self.sessions[j]
            domain = self.domains[j]
            doomed = [
                value
                for value in domain
                if value[0] == day
                and self._overlaps(start, size, value[1], other.block_size)
            ]
            for value in doomed:
                domain.discard(value)
                removed.append((j, value))
            if not domain:
                ok = False
                self.failure_var = j
                self.failure_reason = (
                    "forward checking wiped out its domain (teacher/section conflict)"
                )
                break

        # Forward check room competitors via the (room, day) index.
        if ok:
            bucket = self.room_index.get((room_id, day), ())
            for period in periods:
                for j, other_start in bucket:
                    if j == var or self.assigned[j] is not None:
                        continue
                    value = (day, other_start, room_id)
                    domain = self.domains[j]
                    if value in domain and self._overlaps(
                        start, size, other_start, self.sessions[j].block_size
                    ):
                        domain.discard(value)
                        removed.append((j, value))
                        if not domain:
                            ok = False
                            self.failure_var = j
                            self.failure_reason = (
                                "forward checking wiped out its domain (room conflict)"
                            )
                            break
                if not ok:
                    break

        if not ok:
            self._undo_place(var, slot, removed)
            return False, []
        return True, removed

    def _undo_place(self, var: int, slot: Slot, removed: list[tuple[int, Slot]]) -> None:
        session = self.sessions[var]
        day, start, room_id = slot
        size = session.block_size
        self.assigned[var] = None
        for period in range(start, start + size):
            self.teacher_busy.discard((session.teacher_id, day, period))
            self.section_busy.discard((session.section_id, day, period))
            self.room_busy.discard((room_id, day, period))
        self.teacher_day[(session.teacher_id, day)] = (
            self.teacher_day.get((session.teacher_id, day), 0) - size
        )
        for j, value in reversed(removed):
            self.domains[j].add(value)

    # ----------------------------------------------------------------- search
    def _search(self) -> bool:
        self.stats.nodes += 1
        if self.stats.nodes > self.node_limit:
            raise _NodeLimit()
        if self.stats.nodes % 32 == 0 and time.monotonic() > self.deadline:
            raise _Timeout()

        var = self._select_variable()
        if var is None:
            return True

        if not self.domains[var]:
            self.failure_var = var
            self.failure_reason = "its domain is empty before assignment"
            return False

        values = list(self.domains[var])
        self.rng.shuffle(values)
        values = self._lcv_values(var, values)

        for slot in values:
            if not self._fits(var, slot):
                continue
            ok, removed = self._place(var, slot)
            if not ok:
                continue
            if self._search():
                return True
            self._undo_place(var, slot, removed)
            self.stats.backtracks += 1
            if time.monotonic() > self.deadline:
                raise _Timeout()

        return False

    # ------------------------------------------------------------------ solve
    def solve(self) -> SolveResult:
        sys.setrecursionlimit(max(10_000, len(self.sessions) * 4 + 1000))
        started = time.monotonic()
        ok = False
        reason: Optional[dict[str, Any]] = None
        try:
            ok = self._search()
        except _Timeout:
            self.stats.timed_out = True
            reason = {
                "code": "SOLVER_TIMEOUT",
                "message": (
                    f"Solver hit the {round(self.deadline - started, 1)}s time limit after "
                    f"{self.stats.nodes} nodes."
                ),
                "entities": self._failure_entities(),
            }
        except _NodeLimit:
            self.stats.node_limit_hit = True
            reason = {
                "code": "SOLVER_NODE_LIMIT",
                "message": f"Solver hit the node limit of {self.node_limit}.",
                "entities": self._failure_entities(),
            }

        self.stats.elapsed_ms = int((time.monotonic() - started) * 1000)

        if ok:
            placements = self._placements()
            return SolveResult(ok=True, placements=placements, stats=self.stats.as_dict())

        if reason is None:
            tightest = self._tightest_variable()
            session = self.sessions[tightest]
            reason = most_constrained_failure(
                self.problem,
                session,
                self.failure_reason or "No combination of day, period and room satisfies all constraints.",
            )
            reason["entities"][0]["domain_size"] = len(self.domains[tightest])
            reason["entities"][0]["initial_domain_size"] = self._initial_domain_size(tightest)
        return SolveResult(ok=False, placements=[], stats=self.stats.as_dict(), reason=reason)

    def _failure_entities(self) -> list[dict[str, Any]]:
        var = self.failure_var if self.failure_var is not None else self._tightest_variable()
        if var is None:
            return []
        session = self.sessions[var]
        return [
            {
                "session": session.key,
                "assignment_id": session.assignment_id,
                "subject_id": session.subject_id,
                "section_id": session.section_id,
                "teacher_id": session.teacher_id,
                "domain_size": len(self.domains[var]),
            }
        ]

    def _tightest_variable(self) -> int:
        if self.failure_var is not None:
            return self.failure_var
        return min(range(len(self.sessions)), key=lambda i: len(self.domains[i]))

    def _initial_domain_size(self, var: int) -> int:
        session = self.sessions[var]
        starts = self.grid.valid_starts(session.block_size)
        rooms = self.problem.compatible_rooms(session)
        size = 0
        for day in range(1, self.grid.days + 1):
            for start in starts:
                if all(
                    self.problem.teacher_available(session.teacher_id, day, p)
                    for p in range(start, start + session.block_size)
                ):
                    size += len(rooms)
        return size

    def _placements(self) -> list[Placement]:
        out: list[Placement] = []
        for i, session in enumerate(self.sessions):
            slot = self.assigned[i]
            if slot is None:
                continue
            day, start, room_id = slot
            out.append(
                Placement(
                    session_key=session.key,
                    assignment_id=session.assignment_id,
                    subject_id=session.subject_id,
                    section_id=session.section_id,
                    teacher_id=session.teacher_id,
                    room_id=room_id,
                    day=day,
                    period=start,
                    block_size=session.block_size,
                    is_lab=session.is_lab,
                )
            )
        return out


def solve_backtracking(
    problem: Problem,
    seed: int = 0,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    node_limit: Optional[int] = None,
) -> SolveResult:
    return BacktrackingSolver(
        problem, seed=seed, timeout_s=timeout_s, node_limit=node_limit
    ).solve()
