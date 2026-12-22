"""The objectives against values worked out by hand, and properties that must always hold."""

import json
import random
from dataclasses import replace
from pathlib import Path

import pytest

from timetabling.objectives import (
    OBJECTIVES,
    daily_balance,
    evaluate,
    score,
    spacing,
    student_walk,
    time_fit,
)
from timetabling.timetable import IndexedInstance, Timetable

# The tiny timetable by hand (it is drawn at the top of test_validator.py).
#
# Rooms: R01 (0, 0), R02 (30, 40), L01 (0, 40), so R01-R02 = 50, R01-L01 = 40, R02-L01 = 30.
# The largest distance is 50. There are 2 groups, 2 days, 4 periods and 7 events.
#
# time_fit      C001 and C002 are important, window 0..1. Worst deviation: max(0, 3 - 1) = 2.
#               C001 is in periods 0, 0 and 1: deviation 0. C002 is in period 2: deviation 1.
#               1 - (0 + 0 + 0 + 1/2) / 4 = 0.875
#
# spacing       Far pair C001, C004: C004 has fewer meetings. It is on day 0 in period 3 and C001 is
#               there in period 0: 2 periods in between, term 2/3.
#               Close pair C002, C003: C002 has fewer meetings. It is on day 0 in period 2 and C003
#               is there in period 1: 0 periods in between, term 1 - 0/3 = 1.
#               (2/3 + 1) / 2 = 5/6 = 0.8333...
#
# student_walk  G01 day 0: R01 R01 R01 L01 = 0 + 0 + 40   =  40
#               G01 day 1: R02 R01 R02 R01 = 50 + 50 + 50 = 150
#               G02 day 0: R02 R01 R02 R02 = 50 + 50 + 0  = 100
#               G02 day 1: L01 R02 R02 R02 = 30 + 0 + 0   =  30
#               1 - 320 / (50 * 2 groups * 2 days * 3 steps) = 1 - 320/600 = 0.4666...
#
# teacher_walk  T01 day 0: R01 (free) R02 = 50, day 1: R02 R01 = 50
#               T02 day 0: R01 (free) L01 = 40, day 1: only one class = 0
#               1 - 140 / (50 * 7 events) = 1 - 140/350 = 0.6
#
# home_study    7 self-study periods; only G02 on day 1 in period 0 is away (C001 uses R02): 6/7
#
# daily_balance At most 3 classes a day for a group. G01 has 3 and 3: gap 0. G02 has 2 and 1: its 3
#               classes cannot be split evenly, so a gap of 1 is the smallest possible. 1 for both.
#
# teacher_gaps  T01 day 0: periods 0 and 2, 1 free period between, at most 4 - 2 = 2.
#               T01 day 1: periods 0 and 1, 0 of at most 2.
#               T02 day 0: periods 1 and 3, 1 of at most 2.
#               T02 day 1: only one class, not counted.
#               1 - 2/6 = 0.6666...
EXPECTED = json.loads(Path("tests/fixtures/tiny_expected.json").read_text(encoding="utf-8"))


def test_hand_computed_values(tiny):
    assert set(EXPECTED) == set(OBJECTIVES)  # every objective has a value worked out by hand
    values = dict(zip(EXPECTED, evaluate(tiny, list(EXPECTED)), strict=True))
    assert values == pytest.approx(EXPECTED, abs=1e-9, rel=0)


def test_only_the_named_objectives_in_their_order(tiny):
    assert evaluate(tiny, ["teacher_walk", "time_fit"]) == pytest.approx((0.6, 0.875))


def test_score_is_the_weighted_sum(tiny):
    # 0.5 * 0.875 + 0.5 * 0.6
    assert score(evaluate(tiny, ["time_fit", "teacher_walk"]), (0.5, 0.5)) == pytest.approx(0.7375)


def test_objectives_lie_between_0_and_1(small, random_timetable):
    rng = random.Random(0)
    for _ in range(200):
        values = evaluate(random_timetable(small, rng), list(OBJECTIVES))
        assert all(0 <= value <= 1 for value in values)


def test_nothing_to_wish_for_gives_1(tiny):
    instance = replace(tiny.indexed.instance, windows=(), far_pairs=(), close_pairs=())
    values = evaluate(Timetable(IndexedInstance(instance)), list(OBJECTIVES))
    assert values == (1,) * len(OBJECTIVES)


def test_a_crowded_day_lowers_daily_balance(tiny):
    # Only two meetings of C001 (events 0 and 1, group G01), both on day 0: G01 has 2 and 0 classes,
    # gap 2 of at most 3, so 1 - 2/3. G02 has no classes: 1. The mean is 2/3.
    timetable = Timetable(tiny.indexed)
    timetable.place(0, 0, 0)
    timetable.place(1, 1, 0)
    assert daily_balance(timetable, timetable.group_rooms()) == pytest.approx(2 / 3)


def test_moving_an_important_event_into_its_window_never_lowers_time_fit(small, random_timetable):
    window = {course: (first, last) for course, first, last in small.windows}
    rng = random.Random(1)
    moves = 0
    for _ in range(50):
        timetable = random_timetable(small, rng)
        before = time_fit(timetable, timetable.group_rooms())
        for event, slot in enumerate(timetable.slot_of):
            course = small.event_course[event]
            if slot is None or course not in window:
                continue
            room = timetable.room_of[event]
            timetable.remove(event)
            first, last = window[course]
            for period in range(first, last + 1):
                target = rng.randrange(small.n_days) * small.n_periods + period
                if timetable.can_place(event, target, room):
                    timetable.place(event, target, room)
                    assert time_fit(timetable, timetable.group_rooms()) >= before - 1e-12
                    timetable.remove(event)
                    moves += 1
            timetable.place(event, slot, room)
    assert moves > 0


@pytest.mark.parametrize("kind", ["close_pairs", "far_pairs"])
def test_pairs_back_to_back_or_on_different_days(tiny, kind):
    no_pairs = replace(tiny.indexed.instance, far_pairs=(), close_pairs=())
    indexed = IndexedInstance(replace(no_pairs, **{kind: (("C002", "C003"),)}))
    values = {}
    for name, slot in (("back to back", 1), ("one period between", 2), ("different days", 4)):
        timetable = Timetable(indexed)
        timetable.place(3, 0, 1)  # C002 on day 0 in period 0
        timetable.place(4, slot, 1)  # first meeting of C003
        values[name] = spacing(timetable, timetable.group_rooms())
    if kind == "close_pairs":
        assert values["back to back"] == 1
        assert values["back to back"] > values["one period between"] > values["different days"]
    else:
        assert values["different days"] == 1
        assert values["back to back"] < values["one period between"] < values["different days"]


def test_group_with_all_its_classes_at_home_does_not_walk(small):
    # Only G01 has classes, all of them in its home room, and nobody else needs that room.
    timetable = Timetable(small)
    home = small.home_room[0]
    for event, groups in enumerate(small.event_groups):
        if groups == (0,) and not small.event_needs_lab[event]:
            slot = next(s for s in range(small.n_slots) if timetable.can_place(event, s, home))
            timetable.place(event, slot, home)
    rooms = timetable.group_rooms()
    assert rooms[0] == [home] * small.n_slots
    assert student_walk(timetable, rooms) == 1
