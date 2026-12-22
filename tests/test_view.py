"""The week of a group, teacher or room and the trade-off plot."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from timetabling.view import Cell, build_grid, plot_tradeoff, write_grid

PNG_START = b"\x89PNG"


@pytest.fixture
def data():
    return json.loads(Path("tests/fixtures/tiny_timetable.json").read_text(encoding="utf-8"))


def cells(grid):
    return [cell for row in grid for cell in row if cell is not None]


def test_week_of_a_group_is_complete(tiny, data):
    grid = build_grid(tiny.indexed.instance, data, "group", "G01")
    assert (len(grid), len(grid[0])) == (4, 2)  # periods x days
    assert None not in [cell for row in grid for cell in row]  # class or self-study all week
    assert sum(not cell.is_study for cell in cells(grid)) == 3 + 2 + 1  # C001, C003, C004


@pytest.mark.parametrize(
    ("kind", "detail"),
    [
        ("group", "{teacher}, {room}"),
        ("teacher", "{groups}, {room}"),
        ("room", "{groups}, {teacher}"),
    ],
)
def test_every_event_is_in_its_slot(tiny, data, kind, detail):
    instance = tiny.indexed.instance
    courses = {course.id: course for course in instance.courses}
    shown = 0
    for item in getattr(instance, f"{kind}s"):
        grid = build_grid(instance, data, kind, item.id)
        shown += sum(not cell.is_study for cell in cells(grid))
        for event in data["events"]:
            course = courses[event["course"]]
            owner = {"group": course.groups, "teacher": [course.teacher], "room": [event["room"]]}
            if item.id in owner[kind]:
                text = detail.format(
                    teacher=course.teacher, room=event["room"], groups=" + ".join(course.groups)
                )
                expected = Cell(course.subject.capitalize(), text, False)
                assert grid[event["period"]][event["day"]] == expected
    # The 2 meetings of the shared elective appear in the week of both groups.
    assert shown == len(data["events"]) + (2 if kind == "group" else 0)


def test_self_study_is_shown_for_groups_and_rooms_only(tiny, data):
    instance = tiny.indexed.instance
    entry = data["self_study"][0]
    group_grid = build_grid(instance, data, "group", entry["group"])
    room_grid = build_grid(instance, data, "room", entry["room"])
    assert group_grid[entry["period"]][entry["day"]] == Cell("Self-study", entry["room"], True)
    assert room_grid[entry["period"]][entry["day"]] == Cell("Self-study", entry["group"], True)
    for teacher in instance.teachers:
        assert not any(c.is_study for c in cells(build_grid(instance, data, "teacher", teacher.id)))


def test_unknown_item_is_rejected(tiny, data):
    with pytest.raises(ValueError, match="tiny_s0 has no room R99"):
        build_grid(tiny.indexed.instance, data, "room", "R99")


def test_html_has_every_cell_and_escapes_text(tiny, data, tmp_path):
    instance = tiny.indexed.instance
    courses = tuple(replace(course, subject="arts & <crafts>") for course in instance.courses)
    grid = build_grid(replace(instance, courses=courses), data, "group", "G01")
    write_grid(grid, "Week of G01", tmp_path / "new" / "week.html")
    page = (tmp_path / "new" / "week.html").read_text(encoding="utf-8")
    assert page.count('<td class="class">') == 6
    assert page.count('<td class="study">') == 2
    assert page.count("Arts &amp; &lt;crafts&gt;") == 6
    assert "<crafts>" not in page
    assert "Monday" in page and "Wednesday" not in page  # the tiny school has 2 days


def test_pictures_are_written(tiny, data, tmp_path):
    grid = build_grid(tiny.indexed.instance, data, "teacher", "T01")
    write_grid(grid, "Week of T01", tmp_path / "week.png")
    archive = [
        {"student_walk": 0.2, "teacher_walk": 0.9, "time_fit": 0.5},
        {"student_walk": 0.8, "teacher_walk": 0.3, "time_fit": 0.6},
    ]
    plot_tradeoff(archive, 1, "Two timetables", tmp_path / "tradeoff.png")
    for name in ("week.png", "tradeoff.png"):
        assert (tmp_path / name).read_bytes().startswith(PNG_START)
