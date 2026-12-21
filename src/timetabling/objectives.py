"""The five objectives and the weighted score (docs/formulation.md, section 4).

Every objective lies in [0, 1] and is maximized; 1 means that the wish is met perfectly.
"""

from collections.abc import Sequence
from typing import NamedTuple

from timetabling.timetable import Timetable


class Objectives(NamedTuple):
    time_fit: float
    spacing: float
    student_walk: float
    teacher_walk: float
    home_study: float


def evaluate(timetable: Timetable) -> Objectives:
    group_rooms = timetable.group_rooms()  # used twice, so derive self-study only once
    return Objectives(
        time_fit=time_fit(timetable),
        spacing=spacing(timetable),
        student_walk=student_walk(timetable, group_rooms),
        teacher_walk=teacher_walk(timetable),
        home_study=home_study(timetable, group_rooms),
    )


def score(objectives: Sequence[float], weights: Sequence[float]) -> float:
    """Weighted sum; the weights are in the order of the fields of Objectives and sum to 1."""
    return sum(w * s for w, s in zip(weights, objectives, strict=True))


def time_fit(timetable: Timetable) -> float:
    """Important courses in their preferred periods."""
    indexed = timetable.indexed
    total = 0.0
    count = 0
    for course, first, last in indexed.windows:
        # If the window covers the whole day nothing can deviate; "or 1" avoids dividing by 0.
        worst = max(first, indexed.n_periods - 1 - last) or 1
        for event in indexed.course_events[course]:
            slot = timetable.slot_of[event]
            if slot is not None:
                period = slot % indexed.n_periods
                total += max(0, first - period, period - last) / worst
                count += 1
    return 1 - total / count if count else 1.0


def spacing(timetable: Timetable) -> float:
    """Far pairs on different days, close pairs back to back."""
    indexed = timetable.indexed
    widest = indexed.n_periods - 1
    far = [gap / widest for pair in indexed.far_pairs for gap in _gaps(timetable, *pair)]
    close = [1 - gap / widest for pair in indexed.close_pairs for gap in _gaps(timetable, *pair)]
    terms = far + close
    return sum(terms) / len(terms) if terms else 1.0


def _gaps(timetable: Timetable, a: int, b: int) -> list[int]:
    """Gap between each event of the course with fewer meetings and the other course.

    The gap counts the periods strictly between the event and the nearest meeting of the other
    course on the same day. It is periods - 1, the largest value, if there is none on that day.
    """
    indexed = timetable.indexed
    courses = indexed.instance.courses
    fewer, other = sorted((a, b), key=lambda c: (courses[c].meetings, courses[c].id))
    n_periods = indexed.n_periods
    other_slots = [timetable.slot_of[e] for e in indexed.course_events[other]]
    gaps = []
    for event in indexed.course_events[fewer]:
        slot = timetable.slot_of[event]
        if slot is None:
            continue
        gap = n_periods - 1
        for other_slot in other_slots:
            if other_slot is not None and other_slot // n_periods == slot // n_periods:
                gap = min(gap, abs(other_slot - slot) - 1)
        gaps.append(gap)
    return gaps


def student_walk(timetable: Timetable, group_rooms: list[list[int]]) -> float:
    """Little walking for groups, between consecutive periods of a day."""
    indexed = timetable.indexed
    distance = indexed.distance
    n_periods = indexed.n_periods
    walked = 0.0
    for rooms in group_rooms:
        for start in range(0, indexed.n_slots, n_periods):
            for slot in range(start + 1, start + n_periods):
                walked += distance[rooms[slot - 1]][rooms[slot]]
    steps = len(group_rooms) * indexed.n_days * (n_periods - 1)
    return 1 - walked / (indexed.max_distance * steps)


def teacher_walk(timetable: Timetable) -> float:
    """Little walking for teachers, from class to class within a day; free periods are skipped."""
    indexed = timetable.indexed
    n_periods = indexed.n_periods
    walked = 0.0
    for events in timetable.teacher_event:
        for start in range(0, indexed.n_slots, n_periods):
            rooms = [
                timetable.room_of[e] for e in events[start : start + n_periods] if e is not None
            ]
            for i in range(1, len(rooms)):
                walked += indexed.distance[rooms[i - 1]][rooms[i]]
    return 1 - walked / (indexed.max_distance * indexed.n_events)


def home_study(timetable: Timetable, group_rooms: list[list[int]]) -> float:
    """Share of self-study periods in the group's own home room."""
    at_home = 0
    count = 0
    for group, events in enumerate(timetable.group_event):
        home = timetable.indexed.home_room[group]
        for slot, event in enumerate(events):
            if event is None:
                count += 1
                at_home += group_rooms[group][slot] == home
    return at_home / count if count else 1.0
