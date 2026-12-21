"""Dominance, the archive, the energies and the acceptance test."""

import math
import random

import pytest

from timetabling.acceptance import (
    Archive,
    accept,
    dominance_energy,
    dominates,
    temperature,
    weighted_energy,
)
from timetabling.objectives import Objectives, score

VECTORS = [Objectives(*[0.2] * 5)] + [
    Objectives(*[0.6 if i == j else 0.1 for i in range(5)]) for j in range(5)
]


def random_point(rng):
    """Few different values, so that dominated and equal points really occur."""
    return Objectives(*[rng.randint(0, 6) / 6 for _ in range(5)])


def test_dominates():
    a = (0.5, 0.5, 0.5, 0.5, 0.5)
    better = (0.5, 0.5, 0.6, 0.5, 0.5)
    mixed = (0.4, 0.5, 0.6, 0.5, 0.5)
    assert dominates(better, a) and not dominates(a, better)
    assert not dominates(a, a)
    assert not dominates(a, mixed) and not dominates(mixed, a)


def test_archive_is_mutually_non_dominated_and_never_exceeds_its_cap():
    rng = random.Random(0)
    archive = Archive(20, VECTORS, rng)
    sizes = set()
    for _ in range(3000):
        point = random_point(rng)
        before = [m.objectives for m in archive.members]
        entered = archive.offer(point, placements=((), ()))
        after = [m.objectives for m in archive.members]
        assert entered == (not any(m == point or dominates(m, point) for m in before))
        assert entered == (point in after and point not in before)
        assert not any(dominates(a, b) for a in after for b in after)
        assert len(set(after)) == len(after) <= 20
        sizes.add(len(after))
    assert 20 in sizes


def test_best_member_per_weight_vector_survives_eviction():
    rng = random.Random(1)
    archive = Archive(10, VECTORS, rng)
    best_so_far = [0.0] * len(VECTORS)
    evictions = 0
    for _ in range(2000):
        # Points near the surface of a sphere rarely dominate each other, so the archive overflows.
        raw = [rng.random() for _ in range(5)]
        point = Objectives(*[x / math.hypot(*raw) for x in raw])
        size = len(archive.members)
        evictions += archive.offer(point, ((), ())) and size == 10
        for k, weights in enumerate(VECTORS):
            best_so_far[k] = max(best_so_far[k], score(point, weights))
            kept = archive.members[archive.best(weights)].objectives
            assert score(kept, weights) == best_so_far[k]
    assert evictions > 100


def test_archive_needs_room_for_more_than_the_protected_members():
    with pytest.raises(ValueError, match="room"):
        Archive(6, VECTORS, random.Random(0))


def test_sign_of_the_dominance_energy():
    rng = random.Random(2)
    checked = 0
    for _ in range(2000):
        old, new = random_point(rng), random_point(rng)
        archive = [random_point(rng) for _ in range(10)]
        energy = dominance_energy(old, new, archive)
        if dominates(new, old):
            assert energy < 0
            checked += 1
        elif dominates(old, new):
            assert energy > 0
            checked += 1
        assert -1 <= energy <= 1
        assert energy == -dominance_energy(new, old, archive)
    assert checked > 50


def test_dominance_energy_by_hand():
    old, new = (0.6,) * 5, (0.4,) * 5
    archive = [(0.5,) * 5, (0.7,) * 5]
    # new is dominated by 0.5, 0.6 and 0.7, old only by 0.7; there are 4 known timetables.
    assert dominance_energy(old, new, archive) == (3 - 1) / 4


def test_weighted_energy_is_the_loss_of_score():
    old, new = Objectives(0.5, 0.5, 0.5, 0.5, 0.5), Objectives(0.4, 0.5, 0.5, 0.5, 0.5)
    assert weighted_energy(old, new, VECTORS[1]) == pytest.approx(0.06)
    assert weighted_energy(new, old, VECTORS[1]) == pytest.approx(-0.06)


def test_temperature_falls_from_start_to_end():
    assert temperature(0.01, 0.0001, 0) == 0.01
    assert temperature(0.01, 0.0001, 0.5) == pytest.approx(0.001)
    assert temperature(0.01, 0.0001, 1) == pytest.approx(0.0001)


def test_accept():
    rng = random.Random(3)
    assert all(accept(energy, 0.001, rng) for energy in (0, -0.1) for _ in range(100))
    accepted = sum(accept(0.001, 0.001, rng) for _ in range(20_000)) / 20_000
    assert accepted == pytest.approx(math.exp(-1), abs=0.01)
    assert not any(accept(1, 0.001, rng) for _ in range(1000))
