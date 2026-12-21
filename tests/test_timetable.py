"""Placing and removing events, the check of a single event, self-study and the hash."""

import copy
import json
import random
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from timetabling.timetable import IndexedInstance, Timetable
from validator.check import find_violations


def as_json(instance):
    """The instance as the validator reads it."""
    return json.loads(json.dumps(asdict(instance)))


def state(timetable):
    """Everything a timetable stores except the shared instance."""
    return copy.deepcopy({k: v for k, v in vars(timetable).items() if k != "indexed"})


def validator_accepts(timetable, event, slot, room):
    """Does the independent validator find H1 and H3 to H6 kept after adding this event?"""
    indexed = timetable.indexed
    day, period = divmod(slot, indexed.n_periods)
    entry = {
        "course": indexed.instance.courses[indexed.event_course[event]].id,
        "meeting": indexed.event_meeting[event],
        "day": day,
        "period": period,
        "room": indexed.instance.rooms[room].id,
    }
    data = timetable.to_json()
    data = {**data, "events": data["events"] + [entry], "self_study": []}
    codes = {v.code for v in find_violations(as_json(indexed.instance), data)}
    # Events that are not placed yet and the self-study left out above are not the question here.
    return codes <= {"H2_MISSING_MEETING", "SS_MISSING"}


def test_reading_and_writing_the_fixture(tiny):
    fixture = json.loads(Path("tests/fixtures/tiny_timetable.json").read_text(encoding="utf-8"))
    written = tiny.to_json()
    assert written["instance"] == fixture["instance"]
    assert sorted(written["events"], key=lambda e: e["id"]) == sorted(
        fixture["events"], key=lambda e: e["id"]
    )
    # Also shows that the self-study rule gives the rooms that were worked out by hand.
    assert written["self_study"] == fixture["self_study"]


def test_can_place_agrees_with_the_validator_on_every_move_of_the_fixture(tiny):
    answers = []
    for event in range(tiny.indexed.n_events):
        slot_before, room_before = tiny.slot_of[event], tiny.room_of[event]
        tiny.remove(event)
        for slot in range(tiny.indexed.n_slots):
            for room in range(len(tiny.indexed.instance.rooms)):
                answer = tiny.can_place(event, slot, room)
                assert answer == validator_accepts(tiny, event, slot, room), (event, slot, room)
                answers.append(answer)
        tiny.place(event, slot_before, room_before)
    assert True in answers and False in answers


@pytest.mark.parametrize("rule", ["H4", "H5 group", "H5 teacher"])
def test_can_place_agrees_with_the_validator_when_a_daily_limit_is_tight(tiny, rule):
    limit = {
        "H4": "max_same_course_per_day",
        "H5 group": "max_group_periods",
        "H5 teacher": "max_teacher_periods",
    }[rule]
    instance = tiny.indexed.instance
    # Only the limit under test can be reached; the others are out of the way.
    loose = replace(
        instance.limits, max_same_course_per_day=9, max_group_periods=9, max_teacher_periods=9
    )
    indexed = IndexedInstance(replace(instance, limits=replace(loose, **{limit: 1})))
    timetable = Timetable(indexed)
    timetable.place(0, 0, 0)  # C001 of G01 and T01, on day 0
    answers = {}
    for event in range(1, indexed.n_events):
        for slot in range(1, indexed.n_slots):
            for room in range(len(instance.rooms)):
                answer = timetable.can_place(event, slot, room)
                assert answer == validator_accepts(timetable, event, slot, room)
                answers[event, slot, room] = answer
    # The second meeting of C001 is refused on day 0 and allowed on day 1.
    assert not answers[1, 1, 0]
    assert answers[1, 4, 0]


def test_can_place_agrees_with_the_validator_on_random_timetables(small, random_timetable):
    rng = random.Random(0)
    answers = []
    for _ in range(20):
        timetable = random_timetable(small, rng)
        unplaced = [e for e, slot in enumerate(timetable.slot_of) if slot is None]
        for _ in range(10 if unplaced else 0):
            event = rng.choice(unplaced)
            slot, room = rng.randrange(small.n_slots), rng.randrange(len(small.instance.rooms))
            answer = timetable.can_place(event, slot, room)
            assert answer == validator_accepts(timetable, event, slot, room)
            answers.append(answer)
    assert True in answers and False in answers


def test_remove_undoes_place(small, random_timetable):
    rng = random.Random(1)
    timetable = random_timetable(small, rng)
    placed = [e for e, slot in enumerate(timetable.slot_of) if slot is not None]
    before = state(timetable)
    for event in placed:
        slot, room = timetable.slot_of[event], timetable.room_of[event]
        timetable.remove(event)
        assert state(timetable) != before
        timetable.place(event, slot, room)
        assert state(timetable) == before
    for event in placed:
        timetable.remove(event)
    assert state(timetable) == state(Timetable(small))


def test_self_study_never_fails_on_random_partial_timetables(small, random_timetable):
    instance = as_json(small.instance)
    rng = random.Random(2)
    for _ in range(200):
        data = random_timetable(small, rng).to_json()
        codes = {v.code for v in find_violations(instance, data)}
        # No SS_MISSING, no SS_DURING_CLASS and no H3_ROOM_CLASH: every idle group has a free room.
        assert codes <= {"H2_MISSING_MEETING"}


def test_self_study_when_every_room_is_needed(tiny):
    # As many rooms as groups, and one of them is used by a class: the tightest possible case.
    instance = tiny.indexed.instance
    rooms = tuple(room for room in instance.rooms if room.id != "L01")
    timetable = Timetable(IndexedInstance(replace(instance, rooms=rooms)))
    timetable.place(0, 0, 1)  # G01 has C001 in R02, the home room of G02
    assert [rooms[0] for rooms in timetable.group_rooms()] == [1, 0]


def test_self_study_goes_group_by_group_so_a_home_room_can_be_taken(small):
    # R01 and R02 are next to each other and far from all other rooms.
    instance = small.instance
    first_two = (replace(instance.rooms[0], x=0, y=0), replace(instance.rooms[1], x=1, y=0))
    others = tuple(replace(room, x=100, y=i) for i, room in enumerate(instance.rooms[2:]))
    timetable = Timetable(IndexedInstance(replace(instance, rooms=first_two + others)))
    event_of_g03 = small.event_groups.index((2,))
    timetable.place(event_of_g03, 0, 0)  # in R01, the home room of G01
    rooms = [rooms[0] for rooms in timetable.group_rooms()]
    assert rooms[0] == 1  # G01 goes next door to R02 ...
    assert rooms[1] == 2  # ... so G02, which comes later, has to leave its own home room


def test_too_few_rooms_are_rejected(tiny):
    instance = tiny.indexed.instance
    with pytest.raises(ValueError, match="rooms"):
        IndexedInstance(replace(instance, rooms=instance.rooms[:1]))


def test_hash_depends_only_on_the_placements(tiny):
    # SHA-256 of 'tiny_s0 [0, 4, 5, 2, 1, 6, 3] [0, 1, 0, 1, 0, 1, 2]', computed with sha256sum.
    before = tiny.hash()
    assert before == "bca4b96d3f2517b146ac53b4698903c356b27dd367f1f60724ea29a81f297a6e"
    slot, room = tiny.slot_of[0], tiny.room_of[0]
    tiny.remove(0)
    assert tiny.hash() != before
    tiny.place(0, slot, room)
    assert tiny.hash() == before
