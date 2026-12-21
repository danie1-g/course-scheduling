"""The generator is deterministic and its schools match the tables in PLAN.md, section 4."""

import random
from collections import Counter
from pathlib import Path

import pytest
import yaml

from timetabling.generator import generate_instance
from timetabling.instance import load_instance, save_instance

CONFIG = yaml.safe_load(Path("config/instance_presets.yaml").read_text(encoding="utf-8"))
# preset: (groups, classrooms, labs, teachers, events), copied from the preset table in PLAN.md
EXPECTED = {
    "small": (6, 6, 2, 10, 162),
    "medium": (12, 12, 3, 20, 324),
    "large": (20, 20, 4, 37, 540),
}
MAIN_SUBJECTS = {"math", "literature", "english"}

every_school = pytest.mark.parametrize(
    ("preset", "seed"), [(preset, seed) for preset in EXPECTED for seed in CONFIG["seeds"]]
)


def generate(preset, seed):
    size = CONFIG["presets"][preset]
    return generate_instance(preset, seed, size["groups"], size["labs"])


@every_school
def test_counts_match_the_preset_table(preset, seed):
    school = generate(preset, seed)
    kinds = Counter(room.kind for room in school.rooms)
    n_events = sum(course.meetings for course in school.courses)
    counts = (len(school.groups), kinds["classroom"], kinds["lab"], len(school.teachers), n_events)
    assert counts == EXPECTED[preset]


@every_school
def test_curriculum_of_every_group(preset, seed):
    school = generate(preset, seed)
    for group in school.groups:
        own = [c for c in school.courses if group.id in c.groups]
        # (meetings, number of groups, needs a lab) of each of the 8 courses
        assert Counter((c.meetings, len(c.groups), c.needs_lab) for c in own) == {
            (5, 1, False): 3,
            (3, 1, True): 2,
            (3, 1, False): 1,
            (3, 2, False): 2,
        }


@every_school
def test_rooms_and_teachers(preset, seed):
    school = generate(preset, seed)
    classrooms = [room.id for room in school.rooms if room.kind == "classroom"]
    assert sorted(group.home_room for group in school.groups) == sorted(classrooms)
    positions = {(room.x, room.y) for room in school.rooms}
    assert len(positions) == len(school.rooms)
    assert all(0 <= x <= 100 and 0 <= y <= 100 for x, y in positions)
    for teacher in school.teachers:
        taught = [c for c in school.courses if c.teacher == teacher.id]
        assert len({c.subject for c in taught}) == 1
        assert sum(c.meetings for c in taught) <= 18


@every_school
def test_preferences(preset, seed):
    school = generate(preset, seed)
    course = {c.id: c for c in school.courses}

    important = {c.id for c in school.courses if c.subject in MAIN_SUBJECTS}
    assert {w.course for w in school.windows} == important
    assert all(0 <= w.first <= 2 and w.last == w.first + 2 for w in school.windows)
    # One window per subject: as many different (subject, start) combinations as subjects.
    assert len({(course[w.course].subject, w.first) for w in school.windows}) == 3

    for pairs, is_main in ((school.far_pairs, True), (school.close_pairs, False)):
        for group, (a, b) in zip(school.groups, pairs, strict=True):
            assert a != b
            assert group.id in course[a].groups and group.id in course[b].groups
            assert (a in important) == (b in important) == is_main


def test_same_seed_same_school_whatever_the_global_random_state():
    random.seed(1)
    first = generate("medium", 0)
    random.seed(2)
    assert generate("medium", 0) == first
    assert generate("medium", 1) != first


@every_school
def test_committed_instance_is_rebuilt_byte_for_byte(preset, seed, tmp_path):
    save_instance(generate(preset, seed), tmp_path / "again.json")
    committed = Path(f"data/instances/{preset}_s{seed}.json")
    assert (tmp_path / "again.json").read_bytes() == committed.read_bytes()


def test_load_reverses_save(tmp_path):
    school = generate("small", 0)
    save_instance(school, tmp_path / "school.json")
    assert load_instance(tmp_path / "school.json") == school


def test_odd_number_of_groups_is_rejected():
    with pytest.raises(ValueError, match="even"):
        generate_instance("odd", 0, n_groups=5, n_labs=1)
