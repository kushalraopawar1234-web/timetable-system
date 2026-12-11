"""Genetic algorithm comparison solver (own implementation, no library).

Chromosome = one (day, start, room) gene per session unit. Crossover copies
*whole sections* from either parent, which preserves per-section structure and
avoids tearing lab blocks apart. Mutation relocates genes. A greedy repair
step rebuilds a conflict-free chromosome from the valid genes and re-inserts
the rest, so the population converges to zero hard violations whenever the
instance is feasible.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field
from typing import Any, Optional

from .backtracking import Slot, SolveResult, SolveStats
from .hard import check_hard
from .model import Placement, Problem, Session
from .soft import SoftWeights, score_soft


@dataclass
class GAConfig:
    population: int = 24
    generations: int = 80
    tournament: int = 3
    crossover_rate: float = 0.9
    mutation_rate: float = 0.15
    elite: int = 2
    hard_penalty: float = 10_000.0
    seed: int = 0
    timeout_s: float = 30.0


def _static_domain(problem: Problem, session: Session) -> list[Slot]:
    rooms = problem.compatible_rooms(session)
    starts = problem.grid.valid_starts(session.block_size)
    out: list[Slot] = []
    for day in range(1, problem.grid.days + 1):
        for start in starts:
            if not all(
                problem.teacher_available(session.teacher_id, day, p)
                for p in range(start, start + session.block_size)
            ):
                continue
            for room in rooms:
                out.append((day, start, room.id))
    return out


class GeneticSolver:
    def __init__(self, problem: Problem, config: GAConfig | None = None,
                 weights: SoftWeights | None = None) -> None:
        self.problem = problem
        self.cfg = config or GAConfig()
        self.weights = weights or SoftWeights()
        self.sessions = problem.sessions
        self.rng = random.Random(self.cfg.seed)
        self.deadline = time.monotonic() + max(0.5, self.cfg.timeout_s)
        self.domains = [_static_domain(problem, s) for s in self.sessions]
        self.section_indices: dict[int, list[int]] = {}
        for i, s in enumerate(self.sessions):
            self.section_indices.setdefault(s.section_id, []).append(i)
        self._fit_cache: dict[tuple, float] = {}
        self.stats = SolveStats(
            solver="ga",
            seed=self.cfg.seed,
            variables=len(self.sessions),
            initial_domain_total=sum(len(d) for d in self.domains),
        )

    # --------------------------------------------------------------- helpers
    def _placement(self, i: int, gene: Slot) -> Placement:
        s = self.sessions[i]
        day, start, room_id = gene
        return Placement(
            session_key=s.key,
            assignment_id=s.assignment_id,
            subject_id=s.subject_id,
            section_id=s.section_id,
            teacher_id=s.teacher_id,
            room_id=room_id,
            day=day,
            period=start,
            block_size=s.block_size,
            is_lab=s.is_lab,
        )

    def _placements(self, genes: tuple[Slot | None, ...]) -> list[Placement]:
        return [self._placement(i, g) for i, g in enumerate(genes) if g is not None]

    def _hard_count(self, genes: tuple[Slot | None, ...]) -> int:
        return len(check_hard(self.problem, self._placements(genes)))

    def _fitness(self, genes: tuple[Slot | None, ...]) -> float:
        cached = self._fit_cache.get(genes)
        if cached is not None:
            return cached
        placements = self._placements(genes)
        hard = len(check_hard(self.problem, placements))
        soft = score_soft(self.problem, placements, self.weights).total
        value = hard * self.cfg.hard_penalty + soft
        self._fit_cache[genes] = value
        return value

    def _occupied(self, genes: tuple[Slot | None, ...]):
        teacher: set[tuple[int, int, int]] = set()
        section: set[tuple[int, int, int]] = set()
        room: set[tuple[int, int, int]] = set()
        teacher_day: dict[tuple[int, int], int] = {}
        for i, gene in enumerate(genes):
            if gene is None:
                continue
            s = self.sessions[i]
            day, start, room_id = gene
            for p in range(start, start + s.block_size):
                teacher.add((s.teacher_id, day, p))
                section.add((s.section_id, day, p))
                room.add((room_id, day, p))
            teacher_day[(s.teacher_id, day)] = (
                teacher_day.get((s.teacher_id, day), 0) + s.block_size
            )
        return teacher, section, room, teacher_day

    def _fits(self, i: int, gene: Slot, occ) -> bool:
        teacher, section, room, teacher_day = occ
        s = self.sessions[i]
        day, start, room_id = gene
        if teacher_day.get((s.teacher_id, day), 0) + s.block_size > (
            self.problem.teachers[s.teacher_id].max_per_day
        ):
            return False
        for p in range(start, start + s.block_size):
            if (s.teacher_id, day, p) in teacher:
                return False
            if (s.section_id, day, p) in section:
                return False
            if (room_id, day, p) in room:
                return False
        return True

    def _add(self, i: int, gene: Slot, occ) -> None:
        teacher, section, room, teacher_day = occ
        s = self.sessions[i]
        day, start, room_id = gene
        for p in range(start, start + s.block_size):
            teacher.add((s.teacher_id, day, p))
            section.add((s.section_id, day, p))
            room.add((room_id, day, p))
        teacher_day[(s.teacher_id, day)] = (
            teacher_day.get((s.teacher_id, day), 0) + s.block_size
        )

    def _greedy(self) -> tuple[Slot | None, ...]:
        order = list(range(len(self.sessions)))
        self.rng.shuffle(order)
        order.sort(key=lambda i: len(self.domains[i]))
        genes: list[Slot | None] = [None] * len(self.sessions)
        occ = (set(), set(), set(), {})
        for i in order:
            options = [g for g in self.domains[i] if self._fits(i, g, occ)]
            if options:
                gene = self.rng.choice(options)
                genes[i] = gene
                self._add(i, gene, occ)
        return tuple(genes)

    def _repair(self, genes: tuple[Slot | None, ...]) -> tuple[Slot | None, ...]:
        """Keep conflict-free genes, re-insert the rest greedily."""
        order = list(range(len(self.sessions)))
        self.rng.shuffle(order)
        order.sort(key=lambda i: len(self.domains[i]))
        out: list[Slot | None] = [None] * len(self.sessions)
        occ = (set(), set(), set(), {})
        for i in order:
            gene = genes[i]
            if gene is not None and self._fits(i, gene, occ):
                out[i] = gene
                self._add(i, gene, occ)
        for i in order:
            if out[i] is not None:
                continue
            options = [g for g in self.domains[i] if self._fits(i, g, occ)]
            if options:
                gene = self.rng.choice(options)
                out[i] = gene
                self._add(i, gene, occ)
        return tuple(out)

    def _crossover(
        self, a: tuple[Slot | None, ...], b: tuple[Slot | None, ...]
    ) -> tuple[Slot | None, ...]:
        # Whole-section inheritance keeps each section's structure coherent.
        chosen = {
            sid for sid in self.section_indices if self.rng.random() < 0.5
        }
        if not chosen:
            chosen = {self.rng.choice(list(self.section_indices))}
        child = list(b)
        for sid in chosen:
            for i in self.section_indices[sid]:
                child[i] = a[i]
        return tuple(child)

    def _mutate(self, genes: tuple[Slot | None, ...]) -> tuple[Slot | None, ...]:
        genes = list(genes)
        for i in range(len(genes)):
            if self.rng.random() < self.cfg.mutation_rate and self.domains[i]:
                genes[i] = self.rng.choice(self.domains[i])
        return tuple(genes)

    def _tournament(self, population: list[tuple[Slot | None, ...]]) -> tuple:
        picks = [self.rng.choice(population) for _ in range(self.cfg.tournament)]
        return min(picks, key=self._fitness)

    # ------------------------------------------------------------------ run
    def solve(self) -> SolveResult:
        started = time.monotonic()
        population = [self._greedy()]
        while len(population) < self.cfg.population:
            population.append(self._greedy())

        best = min(population, key=self._fitness)
        best_fitness = self._fitness(best)
        generation = 0
        hard_before_repair = self._hard_count(best)

        while (
            generation < self.cfg.generations
            and time.monotonic() < self.deadline
        ):
            generation += 1
            ranked = sorted(population, key=self._fitness)
            next_pop = ranked[: self.cfg.elite]
            while len(next_pop) < self.cfg.population:
                parent_a = self._tournament(population)
                parent_b = self._tournament(population)
                if self.rng.random() < self.cfg.crossover_rate:
                    child = self._crossover(parent_a, parent_b)
                else:
                    child = parent_a
                child = self._mutate(child)
                child = self._repair(child)
                next_pop.append(child)
                if time.monotonic() > self.deadline:
                    break
            population = next_pop
            candidate = min(population, key=self._fitness)
            if self._fitness(candidate) < best_fitness:
                best = candidate
                best_fitness = self._fitness(best)
            hard_before_repair = min(
                hard_before_repair, self._hard_count(candidate)
            )

        best = self._repair(best)
        hard = self._hard_count(best)
        placements = self._placements(best)
        soft = score_soft(self.problem, placements, self.weights)
        self.stats.nodes = generation
        self.stats.backtracks = 0
        self.stats.elapsed_ms = int((time.monotonic() - started) * 1000)
        self.stats.extra.update(
            {
                "generations": generation,
                "population": self.cfg.population,
                "fitness": round(best_fitness, 4),
                "hard_violations_before_repair": hard_before_repair,
                "hard_violations": hard,
                "soft_score": round(soft.total, 4),
                "evaluations": len(self._fit_cache),
            }
        )
        if hard == 0:
            return SolveResult(ok=True, placements=placements, stats=self.stats.as_dict())
        reason = {
            "code": "GA_INFEASIBLE",
            "message": (
                f"GA could not repair all hard violations ({hard} remain). The API falls back "
                "to backtracking when this happens."
            ),
            "entities": [],
        }
        return SolveResult(
            ok=False, placements=placements, stats=self.stats.as_dict(), reason=reason
        )


def solve_ga(
    problem: Problem,
    seed: int = 0,
    timeout_s: float = 30.0,
    weights: SoftWeights | None = None,
    population: int = 24,
    generations: int = 80,
) -> SolveResult:
    cfg = GAConfig(
        seed=seed,
        timeout_s=timeout_s,
        population=population,
        generations=generations,
    )
    return GeneticSolver(problem, cfg, weights).solve()
