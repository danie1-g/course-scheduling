"""Stage 2: improve a feasible timetable without ever leaving the feasible region.

See docs/formulation.md, section 5.2. `solve` runs both stages.
"""

import random
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import yaml

from timetabling.acceptance import (
    RULES,
    Archive,
    accept,
    dominance_energy,
    temperature,
    weighted_energy,
)
from timetabling.initial import build_initial
from timetabling.objectives import OBJECTIVES, Objectives, evaluate
from timetabling.operators import OPERATORS, apply_changes
from timetabling.timetable import IndexedInstance, Timetable


@dataclass(frozen=True)
class Settings:
    """The content of config/solver.yaml."""

    accept: str
    operators: str
    iterations: int
    init_iterations_per_event: int
    tabu_tenure: int
    segment: int
    rho: float
    min_weight: float
    reward_archive: float
    reward_accept: float
    temperature: dict[str, tuple[float, float]]
    archive_max: int


@dataclass(frozen=True)
class Weights:
    """The objectives in use and their weights (config/weights.yaml). Vectors follow `names`."""

    names: tuple[str, ...]
    default: tuple[float, ...]
    sweep: list[tuple[float, ...]]  # for the acceptance rule `sweep`


class Budget(NamedTuple):
    """Limit of stage 2: a number of proposals or a time in seconds."""

    amount: float
    unit: str  # "iterations" or "seconds"


class SearchResult(NamedTuple):
    start: Objectives  # of the stage 1 timetable
    archive: Archive
    log: list[dict]  # one row per segment


def load_settings(path: Path) -> Settings:
    return Settings(**yaml.safe_load(path.read_text(encoding="utf-8")))


def load_weights(path: Path) -> Weights:
    """Every objective named in the file is used; the others are left out."""
    default = yaml.safe_load(path.read_text(encoding="utf-8"))["default"]
    unknown = [name for name in default if name not in OBJECTIVES]
    if unknown:
        raise ValueError(f"unknown objectives {unknown}; known: {list(OBJECTIVES)}")
    values = tuple(default.values())
    if not values or min(values) < 0 or abs(sum(values) - 1) > 1e-9:
        raise ValueError(f"weights must be >= 0 and sum to 1: {default}")
    return Weights(tuple(default), values, sweep_vectors(len(values)))


def sweep_vectors(n: int) -> list[tuple[float, ...]]:
    """One balanced vector, then one per objective with 0.6 on it and the rest shared equally."""
    vectors = [tuple([1 / n] * n)]
    if n > 1:
        vectors += [tuple(0.6 if i == j else 0.4 / (n - 1) for i in range(n)) for j in range(n)]
    return vectors


def solve(
    indexed: IndexedInstance,
    settings: Settings,
    weights: Weights,
    rule: str,
    adaptive: bool,
    budget: Budget,
    seed: int,
) -> SearchResult:
    """Stage 1 with tabu search, then stage 2. The budget is for stage 2 only."""
    rng = random.Random(seed)  # the only source of randomness of a run
    max_iterations = settings.init_iterations_per_event * indexed.n_events
    initial = build_initial(indexed, "tabu", rng, max_iterations, settings.tabu_tenure)
    if not initial.success:
        raise RuntimeError(f"no feasible timetable after {initial.iterations} iterations")
    return improve(initial.timetable, settings, weights, rule, adaptive, budget, rng)


def improve(
    timetable: Timetable,
    settings: Settings,
    weights: Weights,
    rule: str,
    adaptive: bool,
    budget: Budget,
    rng: random.Random,
) -> SearchResult:
    """Stage 2. Changes the given timetable."""
    if rule not in RULES:
        raise ValueError(f"unknown acceptance rule {rule!r}")
    current = start = evaluate(timetable, weights.names)
    archive = Archive(settings.archive_max, [weights.default, *weights.sweep], rng)
    archive.offer(current, timetable.snapshot())
    segments = _Segments(settings, adaptive, archive)

    # Only `sweep` has several parts, one per weight vector.
    parts = weights.sweep if rule == "sweep" else [weights.default]
    for part, part_weights in enumerate(parts):
        if rule == "sweep":
            best = archive.members[archive.best(part_weights)]
            timetable = Timetable.from_snapshot(timetable.indexed, best.placements)
            current = best.objectives

        for progress in _progress(budget, part, len(parts)):
            name = segments.choose_operator(rng)
            changes = OPERATORS[name](timetable, rng)
            old_places = apply_changes(timetable, changes)
            if old_places is None:
                segments.record(name, feasible=False, accepted=False, reward=0)
                continue
            if old_places == changes:  # nothing changed, so there is nothing to accept or reward
                segments.record(name, feasible=True, accepted=False, reward=0)
                continue

            new = evaluate(timetable, weights.names)
            if rule == "dominance":
                energy = dominance_energy(current, new, [m.objectives for m in archive.members])
            else:
                energy = weighted_energy(current, new, part_weights)
            if not accept(energy, temperature(*settings.temperature[rule], progress), rng):
                apply_changes(timetable, old_places)
                segments.record(name, feasible=True, accepted=False, reward=0)
                continue

            if archive.offer(new, timetable.snapshot()):
                reward = settings.reward_archive
            elif new != current:
                reward = settings.reward_accept
            else:
                reward = 0
            current = new
            segments.record(name, feasible=True, accepted=True, reward=reward)

    segments.finish()
    return SearchResult(start, archive, segments.log)


def archive_to_json(
    indexed: IndexedInstance, archive: Archive, weights: Weights, solver: dict
) -> dict:
    """The archive in the format of docs/formats.md. `solver` says how it was found."""
    timetables = [
        {
            **Timetable.from_snapshot(indexed, member.placements).to_json(),
            "objectives": dict(zip(weights.names, member.objectives, strict=True)),
            "solver": solver,
        }
        for member in archive.members
    ]
    return {
        "instance": indexed.instance.name,
        "chosen": archive.best(weights.default),
        "timetables": timetables,
    }


def _progress(budget: Budget, part: int, n_parts: int) -> Iterator[float]:
    """One value per proposal: the used share, from 0 to 1, of this part's share of the budget."""
    if budget.unit == "iterations":
        # Differences of rounded totals, so that the parts add up to exactly the whole budget.
        total = int(budget.amount)
        steps = total * (part + 1) // n_parts - total * part // n_parts
        for step in range(steps):
            yield step / steps
    else:
        limit = budget.amount / n_parts
        begin = time.perf_counter()
        while (used := time.perf_counter() - begin) < limit:
            yield used / limit


def update_weights(
    weights: Sequence[float],
    rewards: Sequence[float],
    uses: Sequence[int],
    rho: float,
    min_weight: float,
) -> list[float]:
    """Move the operator weights towards the average reward per use in the last segment."""
    quality = [reward / used if used else 0.0 for reward, used in zip(rewards, uses, strict=True)]
    total = sum(quality)
    share = [q / total if total else 1 / len(quality) for q in quality]
    raised = [max(min_weight, (1 - rho) * w + rho * s) for w, s in zip(weights, share, strict=True)]
    return [w / sum(raised) for w in raised]


class _Segments:
    """Operator weights and the progress log, both updated after every segment of proposals."""

    def __init__(self, settings: Settings, adaptive: bool, archive: Archive):
        self.settings = settings
        self.adaptive = adaptive
        self.archive = archive
        self.names = list(OPERATORS)
        self.weights = [1 / len(self.names)] * len(self.names)
        self.proposals = 0
        self.log: list[dict] = []
        self._reset()

    def _reset(self) -> None:
        self.uses = dict.fromkeys(self.names, 0)
        self.rewards = dict.fromkeys(self.names, 0)
        self.feasible = 0
        self.accepted = 0

    def choose_operator(self, rng: random.Random) -> str:
        return rng.choices(self.names, self.weights)[0]

    def record(self, name: str, feasible: bool, accepted: bool, reward: float) -> None:
        self.uses[name] += 1
        self.rewards[name] += reward
        self.feasible += feasible
        self.accepted += accepted
        self.proposals += 1
        if self.proposals % self.settings.segment == 0:
            self._end_segment()

    def finish(self) -> None:
        """Log the last segment if the budget ended in the middle of it."""
        if sum(self.uses.values()) > 0:
            self._end_segment()

    def _end_segment(self) -> None:
        in_segment = sum(self.uses.values())
        # The weights in the row are the ones that were used during the segment.
        self.log.append(
            {
                "proposals": self.proposals,
                "feasible_share": round(self.feasible / in_segment, 4),
                "accepted_share": round(self.accepted / in_segment, 4),
                **{f"w_{n}": round(w, 4) for n, w in zip(self.names, self.weights, strict=True)},
                "archive_size": len(self.archive.members),
                # The first protected vector is the user's own (see improve).
                "best_score": round(max(m.scores[0] for m in self.archive.members), 6),
            }
        )
        if self.adaptive:
            self.weights = update_weights(
                self.weights,
                list(self.rewards.values()),
                list(self.uses.values()),
                self.settings.rho,
                self.settings.min_weight,
            )
        self._reset()
