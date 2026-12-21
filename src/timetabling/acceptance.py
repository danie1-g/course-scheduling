"""Dominance, the archive and the acceptance rules (docs/formulation.md, section 5.2)."""

import hashlib
import math
import operator
import random
from collections.abc import Iterable, Sequence
from typing import NamedTuple

from timetabling.objectives import Objectives, score
from timetabling.timetable import Placements

RULES = ("sweep", "single", "dominance")


def dominates(a: Sequence[float], b: Sequence[float]) -> bool:
    """a is at least as good as b on every objective and strictly better on at least one."""
    return a != b and all(map(operator.ge, a, b))


class Member(NamedTuple):
    objectives: Objectives
    placements: Placements
    scores: tuple[float, ...]  # under each protected weight vector


class Archive:
    """Timetables of which none dominates or equals another one (compared by their objectives)."""

    def __init__(self, max_size: int, protected: Sequence[Sequence[float]], rng: random.Random):
        """The best member for each protected weight vector is never evicted."""
        if max_size <= len(protected):
            raise ValueError("the archive must have room for more than the protected members")
        self.max_size = max_size
        self.protected = protected
        self.rng = rng
        self.members: list[Member] = []

    def offer(self, objectives: Objectives, placements: Placements) -> bool:
        """Add a timetable if no member dominates or equals it. Returns whether it was added."""
        for member in self.members:
            if member.objectives == objectives or dominates(member.objectives, objectives):
                return False
        self.members = [m for m in self.members if not dominates(objectives, m.objectives)]
        scores = tuple(score(objectives, weights) for weights in self.protected)
        self.members.append(Member(objectives, placements, scores))
        if len(self.members) > self.max_size:
            self._evict_one()
        return True

    def _evict_one(self) -> None:
        """A random member leaves, but not the newest one and not a protected one."""
        numbers = range(len(self.members))
        keep = {len(self.members) - 1}
        for k in range(len(self.protected)):
            keep.add(max(numbers, key=lambda i, k=k: self.members[i].scores[k]))
        del self.members[self.rng.choice([i for i in numbers if i not in keep])]

    def best(self, weights: Sequence[float]) -> int:
        """Position of the member with the highest weighted score."""
        return max(
            range(len(self.members)), key=lambda i: score(self.members[i].objectives, weights)
        )

    def hash(self) -> str:
        """Equal for equal members in the same order, in every run and on every computer."""
        return hashlib.sha256(repr([m.placements for m in self.members]).encode()).hexdigest()


def weighted_energy(old: Objectives, new: Objectives, weights: Sequence[float]) -> float:
    """Loss of weighted score, for the rules `single` and `sweep`."""
    return score(old, weights) - score(new, weights)


def dominance_energy(old: Objectives, new: Objectives, archive: Iterable[Objectives]) -> float:
    """By how much more (as a share of all known timetables) the new one is dominated."""
    known = {old, new, *archive}
    return sum(dominates(x, new) - dominates(x, old) for x in known) / len(known)


def temperature(start: float, end: float, progress: float) -> float:
    """Falls from start (progress 0) to end (progress 1) by a constant factor per step."""
    return start * (end / start) ** progress


def accept(energy: float, temperature: float, rng: random.Random) -> bool:
    """Always accept a change that is not worse; accept a worse one with some probability."""
    return energy <= 0 or rng.random() < math.exp(-energy / temperature)
