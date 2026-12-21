"""Check a timetable against every hard rule (docs/formulation.md, section 3).

This package shares no code with the solver. It works on the plain JSON data and recomputes
everything, so a bug in the solver's own bookkeeping cannot hide here.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class Violation:
    code: str
    message: str


def find_violations(instance: dict, timetable: dict) -> list[Violation]:
    """All broken rules; an empty list means that the timetable is valid.

    Both arguments are parsed JSON in the formats of docs/formats.md. An entry with an unknown
    reference is reported as REF_UNKNOWN and skipped only by the rules that need the unknown value.
    """
    courses = {c["id"]: c for c in instance["courses"]}
    room_kind = {r["id"]: r["kind"] for r in instance["rooms"]}
    group_ids = [g["id"] for g in instance["groups"]]
    limits = instance["limits"]
    slots = [
        (day, period)
        for day in range(instance["meta"]["days"])
        for period in range(instance["meta"]["periods"])
    ]
    events = timetable["events"]
    self_study = timetable["self_study"]

    in_class = [e for e in events if e["course"] in courses and _slot(e) in slots]
    studying = [s for s in self_study if s["group"] in group_ids and _slot(s) in slots]
    in_room = [x for x in events + self_study if x["room"] in room_kind and _slot(x) in slots]

    return [
        *_check_references(instance, timetable, courses, room_kind, group_ids, slots),
        *_check_person_clashes(in_class, studying, courses),
        *_check_completeness(events, courses),
        *_check_room_clashes(in_room),
        *_check_same_course_per_day(in_class, limits),
        *_check_daily_loads(in_class, courses, limits),
        *_check_room_kinds(events, courses, room_kind),
        *_check_self_study(in_class, studying, courses, group_ids, slots),
    ]


def _slot(entry: dict) -> tuple[int, int]:
    return entry["day"], entry["period"]


def _label(entry: dict) -> str:
    if "course" in entry:
        return f"{entry['course']} meeting {entry['meeting']}"
    return f"self-study of {entry['group']}"


def _people(course: dict) -> list[tuple[str, str]]:
    return [("teacher", course["teacher"])] + [("group", g) for g in course["groups"]]


def _check_references(instance, timetable, courses, room_kind, group_ids, slots):
    """Everything the timetable mentions must exist in the instance."""
    expected = f"{instance['meta']['preset']}_s{instance['meta']['seed']}"
    if timetable["instance"] != expected:
        yield Violation(
            "REF_UNKNOWN", f"timetable is for instance {timetable['instance']}, not {expected}"
        )
    for event in timetable["events"]:
        if event["course"] not in courses:
            yield Violation("REF_UNKNOWN", f"{_label(event)}: unknown course")
        elif event["meeting"] not in range(courses[event["course"]]["meetings"]):
            yield Violation("REF_UNKNOWN", f"{_label(event)}: the course has no such meeting")
    for entry in timetable["self_study"]:
        if entry["group"] not in group_ids:
            yield Violation("REF_UNKNOWN", f"{_label(entry)}: unknown group")
    for entry in timetable["events"] + timetable["self_study"]:
        if entry["room"] not in room_kind:
            yield Violation("REF_UNKNOWN", f"{_label(entry)}: unknown room {entry['room']}")
        if _slot(entry) not in slots:
            yield Violation("REF_UNKNOWN", f"{_label(entry)}: unknown slot {_slot(entry)}")


def _check_person_clashes(in_class, studying, courses):
    """H1. Two self-study entries of one group in one slot also put that group in two places."""
    classes = defaultdict(list)
    for event in in_class:
        for person in _people(courses[event["course"]]):
            classes[_slot(event), person].append(_label(event))
    for (slot, (kind, name)), labels in classes.items():
        if len(labels) > 1:
            yield Violation("H1_PERSON_CLASH", f"{kind} {name} in slot {slot}: {', '.join(labels)}")

    for (slot, group), count in Counter((_slot(s), s["group"]) for s in studying).items():
        if count > 1:
            yield Violation(
                "H1_PERSON_CLASH", f"group {group} in slot {slot}: {count} self-study entries"
            )


def _check_completeness(events, courses):
    """H2."""
    placed = Counter((e["course"], e["meeting"]) for e in events)
    for course_id, course in courses.items():
        for meeting in range(course["meetings"]):
            count = placed[course_id, meeting]
            if count == 0:
                yield Violation(
                    "H2_MISSING_MEETING", f"{course_id} meeting {meeting} is not placed"
                )
            elif count > 1:
                yield Violation(
                    "H2_DUPLICATE_MEETING", f"{course_id} meeting {meeting} is placed {count} times"
                )


def _check_room_clashes(in_room):
    """H3, for classes and self-study together."""
    occupants = defaultdict(list)
    for entry in in_room:
        occupants[_slot(entry), entry["room"]].append(_label(entry))
    for (slot, room), labels in occupants.items():
        if len(labels) > 1:
            yield Violation("H3_ROOM_CLASH", f"room {room} in slot {slot}: {', '.join(labels)}")


def _check_same_course_per_day(in_class, limits):
    """H4."""
    limit = limits["max_same_course_per_day"]
    for (course, day), count in Counter((e["course"], e["day"]) for e in in_class).items():
        if count > limit:
            yield Violation(
                "H4_SAME_COURSE_DAY", f"{course} meets {count} times on day {day}, limit {limit}"
            )


def _check_daily_loads(in_class, courses, limits):
    """H5, for groups and teachers."""
    limit_of = {"group": limits["max_group_periods"], "teacher": limits["max_teacher_periods"]}
    load = Counter(
        (person, event["day"]) for event in in_class for person in _people(courses[event["course"]])
    )
    for ((kind, name), day), count in load.items():
        if count > limit_of[kind]:
            yield Violation(
                "H5_DAILY_LOAD",
                f"{kind} {name} has {count} periods on day {day}, limit {limit_of[kind]}",
            )


def _check_room_kinds(events, courses, room_kind):
    """H6."""
    for event in events:
        if event["course"] not in courses or event["room"] not in room_kind:
            continue
        needed = "lab" if courses[event["course"]]["needs_lab"] else "classroom"
        actual = room_kind[event["room"]]
        if actual != needed:
            yield Violation(
                "H6_ROOM_KIND", f"{_label(event)} needs a {needed}, {event['room']} is a {actual}"
            )


def _check_self_study(in_class, studying, courses, group_ids, slots):
    """Every idle group has a self-study entry, and no group has one while it is in class."""
    busy = {(_slot(e), group) for e in in_class for group in courses[e["course"]]["groups"]}
    covered = {(_slot(s), s["group"]) for s in studying}
    for group in group_ids:
        for slot in slots:
            if (slot, group) in busy and (slot, group) in covered:
                yield Violation(
                    "SS_DURING_CLASS", f"group {group} has class and self-study in slot {slot}"
                )
            elif (slot, group) not in busy and (slot, group) not in covered:
                yield Violation("SS_MISSING", f"group {group} is idle in slot {slot}")
