"""Mutation tests: break the valid tiny timetable in one way and expect exactly the matching code.

The tiny timetable (ss = self-study, slot = day, period):

    slot   0,0       0,1       0,2       0,3       1,0       1,1       1,2       1,3
    G01    C001 R01  C003 R01  ss R01    C004 L01  C001 R02  C001 R01  C003 R02  ss R01
    G02    ss R02    C003 R01  C002 R02  ss R02    ss L01    ss R02    C003 R02  ss R02

T01 teaches C001 and C002, T02 teaches C003 and C004. Limits per day: 2 meetings of a course,
3 periods of a group, 3 periods of a teacher.
"""

import json
import sys
from pathlib import Path

import pytest

from timetabling.cli import main
from validator.check import find_violations

INSTANCE_FILE = Path("tests/fixtures/tiny_instance.json")
TIMETABLE_FILE = Path("tests/fixtures/tiny_timetable.json")


@pytest.fixture
def instance():
    return json.loads(INSTANCE_FILE.read_text(encoding="utf-8"))


@pytest.fixture
def timetable():
    return json.loads(TIMETABLE_FILE.read_text(encoding="utf-8"))


def codes(instance, timetable):
    return {violation.code for violation in find_violations(instance, timetable)}


def event(timetable, event_id):
    return next(e for e in timetable["events"] if e["id"] == event_id)


def self_study(timetable, group, day, period):
    return next(
        s
        for s in timetable["self_study"]
        if (s["group"], s["day"], s["period"]) == (group, day, period)
    )


def put(timetable, event_id, day, period, room):
    event(timetable, event_id).update(day=day, period=period, room=room)


def refill_self_study(instance, timetable):
    """Give every idle group a free room, so that a moved event breaks only the rule under test."""
    groups_of = {c["id"]: c["groups"] for c in instance["courses"]}
    timetable["self_study"] = []
    for day in range(2):
        for period in range(4):
            now = [e for e in timetable["events"] if (e["day"], e["period"]) == (day, period)]
            busy = {g for e in now for g in groups_of[e["course"]]}
            taken = {e["room"] for e in now}
            free = [room for room in ("R01", "R02", "L01") if room not in taken]
            for group in ("G01", "G02"):
                if group not in busy:
                    entry = {"group": group, "day": day, "period": period, "room": free.pop(0)}
                    timetable["self_study"].append(entry)


def test_fixture_is_valid(instance, timetable):
    assert find_violations(instance, timetable) == []


def test_refill_keeps_the_fixture_valid(instance, timetable):
    refill_self_study(instance, timetable)
    assert find_violations(instance, timetable) == []


def test_h1_teacher_in_two_classes(instance, timetable):
    put(timetable, "C002-0", 0, 0, "R02")  # T01 already teaches C001 then
    refill_self_study(instance, timetable)
    assert codes(instance, timetable) == {"H1_PERSON_CLASH"}


def test_h1_group_in_two_classes(instance, timetable):
    put(timetable, "C004-0", 0, 0, "L01")  # G01 already has C001 then
    refill_self_study(instance, timetable)
    assert codes(instance, timetable) == {"H1_PERSON_CLASH"}


def test_h1_group_with_two_self_study_entries(instance, timetable):
    timetable["self_study"].append({"group": "G01", "day": 1, "period": 3, "room": "L01"})
    assert codes(instance, timetable) == {"H1_PERSON_CLASH"}


def test_h2_missing_meeting(instance, timetable):
    timetable["events"].remove(event(timetable, "C004-0"))
    refill_self_study(instance, timetable)
    assert codes(instance, timetable) == {"H2_MISSING_MEETING"}


def test_h2_duplicate_meeting(instance, timetable):
    timetable["events"].append({**event(timetable, "C002-0"), "day": 1, "period": 3})
    refill_self_study(instance, timetable)
    assert codes(instance, timetable) == {"H2_DUPLICATE_MEETING"}


def test_h3_two_classes_in_one_room(instance, timetable):
    instance["courses"][3]["needs_lab"] = False  # C004, so that C002 and C004 may both use R01
    put(timetable, "C004-0", 0, 3, "R01")
    put(timetable, "C002-0", 0, 3, "R01")
    refill_self_study(instance, timetable)
    assert codes(instance, timetable) == {"H3_ROOM_CLASH"}


def test_h3_self_study_in_an_occupied_room(instance, timetable):
    self_study(timetable, "G02", 0, 0)["room"] = "R01"  # C001 is there
    assert codes(instance, timetable) == {"H3_ROOM_CLASH"}


def test_h3_two_self_study_groups_in_one_room(instance, timetable):
    self_study(timetable, "G02", 1, 3)["room"] = "R01"  # G01 is there
    assert codes(instance, timetable) == {"H3_ROOM_CLASH"}


def test_h4_course_three_times_on_one_day(instance, timetable):
    put(timetable, "C001-0", 1, 2, "R01")  # C001-0 and C003-1 exchange slots
    put(timetable, "C003-1", 0, 0, "R01")
    refill_self_study(instance, timetable)
    assert codes(instance, timetable) == {"H4_SAME_COURSE_DAY"}


def test_h5_group_with_four_periods(instance, timetable):
    put(timetable, "C001-2", 0, 2, "R01")  # C001-2 and C002-0 exchange slots
    put(timetable, "C002-0", 1, 1, "R02")
    refill_self_study(instance, timetable)
    assert codes(instance, timetable) == {"H5_DAILY_LOAD"}


def test_h5_teacher_over_a_stricter_limit(instance, timetable):
    # In this small fixture no teacher can exceed 3 periods without breaking H4 too, so instead of
    # the timetable the limit changes.
    instance["limits"]["max_teacher_periods"] = 1
    assert codes(instance, timetable) == {"H5_DAILY_LOAD"}


@pytest.mark.parametrize(
    ("event_id", "room"),
    [("C004-0", "R01"), ("C003-0", "L01")],
    ids=["lab course in a classroom", "other course in a lab"],
)
def test_h6_wrong_room_kind(instance, timetable, event_id, room):
    event(timetable, event_id)["room"] = room
    assert codes(instance, timetable) == {"H6_ROOM_KIND"}


def test_ss_missing(instance, timetable):
    timetable["self_study"].remove(self_study(timetable, "G01", 1, 3))
    assert codes(instance, timetable) == {"SS_MISSING"}


def test_ss_during_class(instance, timetable):
    timetable["self_study"].append({"group": "G02", "day": 0, "period": 1, "room": "L01"})
    assert codes(instance, timetable) == {"SS_DURING_CLASS"}


def test_ref_unknown_instance(instance, timetable):
    timetable["instance"] = "tiny_s1"
    assert codes(instance, timetable) == {"REF_UNKNOWN"}


def test_ref_unknown_course(instance, timetable):
    timetable["events"].append(
        {"id": "C999-0", "course": "C999", "meeting": 0, "day": 0, "period": 2, "room": "L01"}
    )
    assert codes(instance, timetable) == {"REF_UNKNOWN"}


def test_ref_unknown_meeting(instance, timetable):
    extra = {"id": "C002-1", "meeting": 1, "day": 1, "period": 3}  # C002 only has meeting 0
    timetable["events"].append({**event(timetable, "C002-0"), **extra})
    refill_self_study(instance, timetable)
    assert codes(instance, timetable) == {"REF_UNKNOWN"}


def test_ref_unknown_room(instance, timetable):
    event(timetable, "C001-0")["room"] = "R99"
    assert codes(instance, timetable) == {"REF_UNKNOWN"}


def test_ref_unknown_group(instance, timetable):
    timetable["self_study"].append({"group": "G99", "day": 0, "period": 0, "room": "L01"})
    assert codes(instance, timetable) == {"REF_UNKNOWN"}


def test_ref_unknown_slot(instance, timetable):
    timetable["self_study"].append({"group": "G01", "day": 0, "period": 4, "room": "R01"})
    assert codes(instance, timetable) == {"REF_UNKNOWN"}


@pytest.mark.parametrize("valid", [True, False])
def test_cli_exit_code(valid, timetable, tmp_path, monkeypatch, capsys):
    if not valid:
        timetable["self_study"].pop()
    path = tmp_path / "timetable.json"
    path.write_text(json.dumps(timetable), encoding="utf-8")
    argv = ["timetable", "validate", "--instance", str(INSTANCE_FILE), "--timetable", str(path)]
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == (0 if valid else 1)
    assert ("SS_MISSING" in capsys.readouterr().out) == (not valid)
