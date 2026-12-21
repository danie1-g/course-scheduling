"""Stage 1: greedy and tabu search."""

import json
import random
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from timetabling.experiments import require_valid
from timetabling.initial import _ejection_set, build_initial
from timetabling.instance import load_instance
from timetabling.timetable import IndexedInstance, Timetable
from validator.check import find_violations

INSTANCE_FILES = sorted(Path("data/instances").glob("*.json"))


def run(indexed, method, seed=0, max_iterations=20_000):
    return build_initial(indexed, method, random.Random(seed), max_iterations, tabu_tenure=50)


def codes(timetable):
    instance = json.loads(json.dumps(asdict(timetable.indexed.instance)))
    return {v.code for v in find_violations(instance, timetable.to_json())}


def test_all_12_instances_are_there():
    assert len(INSTANCE_FILES) == 12


@pytest.mark.parametrize("path", INSTANCE_FILES, ids=lambda path: path.stem)
def test_tabu_gives_a_valid_timetable(path):
    result = run(IndexedInstance(load_instance(path)), "tabu")
    assert result.success
    assert codes(result.timetable) == set()


@pytest.mark.parametrize("method", ["greedy", "tabu"])
def test_same_seed_same_timetable(small, method):
    hashes = [run(small, method, seed).timetable.hash() for seed in (5, 5, 6)]
    assert hashes[0] == hashes[1] != hashes[2]


@pytest.mark.parametrize("method", ["greedy", "tabu"])
def test_iteration_limit_reports_failure(small, method):
    result = run(small, method, max_iterations=1)
    assert not result.success
    assert result.iterations == 1
    assert codes(result.timetable) == {"H2_MISSING_MEETING"}


def test_unknown_method_is_rejected(small):
    with pytest.raises(ValueError, match="unknown method"):
        run(small, "magic")


def impossible(tiny):
    """The tiny school with one lesson a day per group: 2 days, so 2 lessons of G01 fit, not 6."""
    instance = tiny.indexed.instance
    limits = replace(instance.limits, max_group_periods=1)
    return IndexedInstance(replace(instance, limits=limits))


def test_greedy_stops_after_a_full_pass_without_a_placement(tiny):
    result = run(impossible(tiny), "greedy", max_iterations=1000)
    left = result.timetable.slot_of.count(None)
    assert not result.success
    assert left > 0
    # 7 events: at most one full pass over the queue between two placements, and one at the end.
    assert result.iterations <= 7 * 7
    assert codes(result.timetable) == {"H2_MISSING_MEETING"}


def test_tabu_never_breaks_a_rule_even_if_it_cannot_finish(tiny):
    result = run(impossible(tiny), "tabu", max_iterations=1000)
    assert not result.success
    assert result.iterations == 1000
    assert codes(result.timetable) == {"H2_MISSING_MEETING"}


def test_ejection_set_is_empty_exactly_when_the_event_fits(small, random_timetable):
    rng = random.Random(0)
    seen = set()
    for _ in range(20):
        timetable = random_timetable(small, rng)
        for event in [e for e, slot in enumerate(timetable.slot_of) if slot is None][:10]:
            slot = rng.randrange(small.n_slots)
            room = 6 if small.event_needs_lab[event] else 0  # L01 or R01
            ejected = _ejection_set(timetable, event, slot, room, rng)
            assert timetable.can_place(event, slot, room) == (not ejected)
            seen.add(bool(ejected))
            # Without the ejected events the new one always fits.
            for other in ejected:
                timetable.remove(other)
            assert timetable.can_place(event, slot, room)
            timetable.place(event, slot, room)
    assert seen == {True, False}


def test_experiments_refuse_an_invalid_timetable(tiny):
    instance = json.loads(json.dumps(asdict(tiny.indexed.instance)))
    require_valid(instance, tiny)
    with pytest.raises(RuntimeError, match="H2_MISSING_MEETING"):
        require_valid(instance, Timetable(tiny.indexed))
