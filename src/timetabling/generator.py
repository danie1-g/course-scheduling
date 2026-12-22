"""Seeded generator of synthetic schools; the sizes are in config/instance_presets.yaml.

All randomness comes from one random.Random(seed): a preset and a seed always give the same school.
"""

import random
from dataclasses import dataclass, replace

from timetabling.instance import Course, Group, Instance, Limits, Meta, Room, Teacher, Window

# Raise this number whenever a change makes the same seed give a different school.
GENERATOR_VERSION = 1

DAYS = 5
PERIODS = 8
LIMITS = Limits(max_same_course_per_day=2, max_group_periods=7, max_teacher_periods=6)
MAX_COORDINATE = 100
MAX_TEACHER_MEETINGS = 18  # per week
WINDOW_LENGTH = 3
MAX_WINDOW_START = 2


@dataclass(frozen=True)
class Subject:
    name: str
    meetings: int  # per week and course
    needs_lab: bool = False


# Every group takes each of these alone: 3 * 5 + 2 * 3 + 3 = 24 periods a week.
MAIN_SUBJECTS = (Subject("math", 5), Subject("literature", 5), Subject("english", 5))
OTHER_SUBJECTS = (
    Subject("physics", 3, needs_lab=True),
    Subject("chemistry", 3, needs_lab=True),
    Subject("history", 3),
)
# Every group also takes 2 electives, each together with one other group: 2 * 3 = 6 periods.
ELECTIVE = Subject("elective", 3)
ELECTIVES_PER_GROUP = 2


def generate_instance(preset: str, seed: int, n_groups: int, n_labs: int) -> Instance:
    if n_groups % 2 != 0:
        raise ValueError(f"the number of groups must be even to pair them, got {n_groups}")
    rng = random.Random(seed)

    rooms = _make_rooms(rng, n_groups, n_labs)
    # The first n_groups rooms are the classrooms, one home room per group.
    groups = tuple(Group(f"G{i + 1:02d}", rooms[i].id) for i in range(n_groups))
    courses, teachers = _assign_teachers(rng, _make_courses(rng, groups))
    windows = _draw_windows(rng, courses)
    far_pairs, close_pairs = _draw_pairs(rng, groups, courses)

    return Instance(
        meta=Meta(preset, seed, GENERATOR_VERSION, DAYS, PERIODS),
        rooms=rooms,
        groups=groups,
        teachers=teachers,
        courses=courses,
        windows=windows,
        far_pairs=far_pairs,
        close_pairs=close_pairs,
        limits=LIMITS,
    )


def _make_rooms(rng: random.Random, n_classrooms: int, n_labs: int) -> tuple[Room, ...]:
    kinds = [(f"R{i + 1:02d}", "classroom") for i in range(n_classrooms)]
    kinds += [(f"L{i + 1:02d}", "lab") for i in range(n_labs)]
    while True:
        points = [(rng.randint(0, MAX_COORDINATE), rng.randint(0, MAX_COORDINATE)) for _ in kinds]
        if len(set(points)) == len(points):
            break
    return tuple(
        Room(room_id, kind, x, y) for (room_id, kind), (x, y) in zip(kinds, points, strict=True)
    )


def _make_courses(rng: random.Random, groups: tuple[Group, ...]) -> list[Course]:
    """All courses, subject by subject. Teachers are still empty."""
    group_ids = [g.id for g in groups]
    planned = [(subject, (g,)) for subject in MAIN_SUBJECTS + OTHER_SUBJECTS for g in group_ids]
    for _ in range(ELECTIVES_PER_GROUP):
        rng.shuffle(group_ids)
        for i in range(0, len(group_ids), 2):
            planned.append((ELECTIVE, tuple(sorted(group_ids[i : i + 2]))))
    return [
        Course(f"C{i + 1:03d}", subject.name, "", members, subject.meetings, subject.needs_lab)
        for i, (subject, members) in enumerate(planned)
    ]


def _assign_teachers(
    rng: random.Random, courses: list[Course]
) -> tuple[tuple[Course, ...], tuple[Teacher, ...]]:
    """Fill one teacher after another; each teacher gets courses of one subject only."""
    teacher_of = {}
    teachers = []
    subjects = dict.fromkeys(c.subject for c in courses)  # unique, in a fixed order
    for subject in subjects:
        own = [c for c in courses if c.subject == subject]
        rng.shuffle(own)
        load = MAX_TEACHER_MEETINGS  # as if full, so that every subject starts with a new teacher
        for course in own:
            if load + course.meetings > MAX_TEACHER_MEETINGS:
                teachers.append(Teacher(f"T{len(teachers) + 1:02d}"))
                load = 0
            teacher_of[course.id] = teachers[-1].id
            load += course.meetings
    return tuple(replace(c, teacher=teacher_of[c.id]) for c in courses), tuple(teachers)


def _draw_windows(rng: random.Random, courses: tuple[Course, ...]) -> tuple[Window, ...]:
    """One preferred window per main subject, shared by all courses of that subject."""
    start = {subject.name: rng.randint(0, MAX_WINDOW_START) for subject in MAIN_SUBJECTS}
    return tuple(
        Window(c.id, start[c.subject], start[c.subject] + WINDOW_LENGTH - 1)
        for c in courses
        if c.subject in start
    )


def _draw_pairs(
    rng: random.Random, groups: tuple[Group, ...], courses: tuple[Course, ...]
) -> tuple[tuple[tuple[str, str], ...], tuple[tuple[str, str], ...]]:
    """Per group: one far pair among its main courses, one close pair among its other courses."""
    main_names = {subject.name for subject in MAIN_SUBJECTS}
    far_pairs, close_pairs = [], []
    for group in groups:
        own = [c for c in courses if group.id in c.groups]
        main = [c.id for c in own if c.subject in main_names]
        other = [c.id for c in own if c.subject not in main_names]
        far_pairs.append(tuple(sorted(rng.sample(main, 2))))
        close_pairs.append(tuple(sorted(rng.sample(other, 2))))
    return tuple(far_pairs), tuple(close_pairs)
