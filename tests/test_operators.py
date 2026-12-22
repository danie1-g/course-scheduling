"""The operators: valid results, exact undo, and the shortest walk of a teacher's day."""

import json
import random
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from timetabling.initial import build_initial
from timetabling.instance import Course, Room, load_instance
from timetabling.objectives import teacher_walk
from timetabling.operators import OPERATORS, apply_changes, swap_rooms, tidy_teacher_day
from timetabling.timetable import IndexedInstance, Timetable
from validator.check import find_violations


@pytest.fixture(scope="module")
def start():
    indexed = IndexedInstance(load_instance(Path("data/instances/medium_s1.json")))
    return build_initial(indexed, "tabu", random.Random(0), 20_000, 50).timetable


@pytest.mark.parametrize("name", OPERATORS)
def test_200_random_moves_stay_valid(start, name):
    indexed = start.indexed
    instance = json.loads(json.dumps(asdict(indexed.instance)))
    timetable = Timetable.from_snapshot(indexed, start.snapshot())
    rng = random.Random(1)
    moves = 0
    for _ in range(100_000):
        if name == "tidy_teacher_day":  # once a day is tidy, something has to mix it up again
            apply_changes(timetable, swap_rooms(timetable, rng))
        changes = OPERATORS[name](timetable, rng)
        old = apply_changes(timetable, changes)
        if old is None or old == changes:
            continue
        assert find_violations(instance, timetable.to_json()) == []
        moves += 1
        if moves == 200:
            break
    assert moves == 200


@pytest.mark.parametrize("name", OPERATORS)
def test_refused_or_undone_proposals_leave_the_timetable_unchanged(start, name):
    timetable = Timetable.from_snapshot(start.indexed, start.snapshot())
    before = timetable.hash()
    rng = random.Random(2)
    refused = undone = 0
    for _ in range(2000):
        changes = OPERATORS[name](timetable, rng)
        old = apply_changes(timetable, changes)
        if old is None:
            refused += 1
        else:
            assert apply_changes(timetable, old) == changes
            undone += old != changes
        assert timetable.hash() == before
    assert refused > 0 and undone > 0
    # The tables behind can_place are restored too, not only the places.
    rebuilt = Timetable.from_snapshot(start.indexed, timetable.snapshot())
    for table in ("group_event", "teacher_event", "room_event"):
        assert getattr(timetable, table) == getattr(rebuilt, table)
    for table in ("course_load", "group_load", "teacher_load"):
        assert getattr(timetable, table) == getattr(rebuilt, table)


def test_tidy_teacher_day_finds_the_shortest_walk(tiny):
    """Rooms at x = 0, 30, 10, 20 on a line: walk 30 + 20 + 10 = 60, at best 10 + 10 + 10 = 30."""
    rooms = tuple(Room(f"R{i + 1:02d}", "classroom", x, 0) for i, x in enumerate((0, 30, 10, 20)))
    course = Course("C001", "math", "T01", ("G01",), 4, False)
    instance = tiny.indexed.instance
    instance = replace(
        instance,
        rooms=rooms,
        courses=(course,),
        windows=(),
        far_pairs=(),
        close_pairs=(),
        limits=replace(
            instance.limits, max_same_course_per_day=4, max_group_periods=4, max_teacher_periods=4
        ),
    )
    timetable = Timetable(IndexedInstance(instance))
    for period in range(4):
        timetable.place(period, period, period)

    def walk():
        # teacher_walk = 1 - walk / (largest distance 30 * 4 events)
        return (1 - teacher_walk(timetable, timetable.group_rooms())) * 30 * 4

    assert walk() == pytest.approx(60)
    assert apply_changes(timetable, tidy_teacher_day(timetable, random.Random(0))) is not None
    assert walk() == pytest.approx(30)
    assert timetable.slot_of == [0, 1, 2, 3]  # the times stay
