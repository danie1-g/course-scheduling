"""A timetable that can be changed one event at a time (docs/formulation.md, section 3).

The solver looks at millions of small changes, so inside this module every room, group, teacher,
course and event is a number (its position in a list) and a slot is day * periods + period. Ids
appear only when a timetable is read from or written to JSON.
"""

import hashlib
import math

from timetabling.instance import Instance

# Slot and room of every event: all that is needed to rebuild a timetable.
Placements = tuple[tuple[int | None, ...], tuple[int | None, ...]]


class IndexedInstance:
    """An instance with ids replaced by numbers, plus tables that all its timetables share."""

    def __init__(self, instance: Instance):
        if len(instance.rooms) < len(instance.groups):
            raise ValueError("self-study needs at least as many rooms as groups")
        self.instance = instance
        self.n_days = instance.meta.days
        self.n_periods = instance.meta.periods
        self.n_slots = self.n_days * self.n_periods

        room_number = {room.id: i for i, room in enumerate(instance.rooms)}
        group_number = {group.id: i for i, group in enumerate(instance.groups)}
        teacher_number = {teacher.id: i for i, teacher in enumerate(instance.teachers)}
        course_number = {course.id: i for i, course in enumerate(instance.courses)}
        self.room_number = room_number

        # One event per meeting of each course.
        self.event_course = []
        self.event_meeting = []
        self.course_events = []
        for c, course in enumerate(instance.courses):
            first = len(self.event_course)
            self.course_events.append(list(range(first, first + course.meetings)))
            self.event_course += [c] * course.meetings
            self.event_meeting += range(course.meetings)
        self.n_events = len(self.event_course)
        course_groups = [tuple(group_number[g] for g in c.groups) for c in instance.courses]
        course_teacher = [teacher_number[c.teacher] for c in instance.courses]
        self.event_groups = [course_groups[c] for c in self.event_course]
        self.event_teacher = [course_teacher[c] for c in self.event_course]
        self.event_needs_lab = [instance.courses[c].needs_lab for c in self.event_course]

        self.room_is_lab = [room.kind == "lab" for room in instance.rooms]
        self.distance = [
            [math.dist((a.x, a.y), (b.x, b.y)) for b in instance.rooms] for a in instance.rooms
        ]
        self.max_distance = max(max(row) for row in self.distance)
        self.home_room = [room_number[group.home_room] for group in instance.groups]
        # Where a group would like to study: at home, then the nearest room (ties: lowest room id).
        self.study_rooms = [
            sorted(
                range(len(instance.rooms)),
                key=lambda r, home=home: (
                    r != home,
                    self.distance[home][r],
                    instance.rooms[r].id,
                ),
            )
            for home in self.home_room
        ]
        # Self-study rooms are given out in the order of the group ids.
        self.group_order = sorted(group_number.values(), key=lambda g: instance.groups[g].id)

        self.windows = [(course_number[w.course], w.first, w.last) for w in instance.windows]
        self.far_pairs = [(course_number[a], course_number[b]) for a, b in instance.far_pairs]
        self.close_pairs = [(course_number[a], course_number[b]) for a, b in instance.close_pairs]


class Timetable:
    """Slot and room of every event, None while an event is not placed."""

    def __init__(self, indexed: IndexedInstance):
        instance = indexed.instance
        self.indexed = indexed
        self.slot_of: list[int | None] = [None] * indexed.n_events
        self.room_of: list[int | None] = [None] * indexed.n_events
        # Which event occupies a group, a teacher or a room in a slot. None means free.
        self.group_event = [[None] * indexed.n_slots for _ in instance.groups]
        self.teacher_event = [[None] * indexed.n_slots for _ in instance.teachers]
        self.room_event = [[None] * len(instance.rooms) for _ in range(indexed.n_slots)]
        # Number of events per day, for the limits of H4 and H5.
        self.course_load = [[0] * indexed.n_days for _ in instance.courses]
        self.group_load = [[0] * indexed.n_days for _ in instance.groups]
        self.teacher_load = [[0] * indexed.n_days for _ in instance.teachers]

    def can_place(self, event: int, slot: int, room: int) -> bool:
        """Would this unplaced event keep H1 and H3 to H6 in this slot and room?"""
        indexed = self.indexed
        limits = indexed.instance.limits
        day = slot // indexed.n_periods
        teacher = indexed.event_teacher[event]
        if indexed.room_is_lab[room] != indexed.event_needs_lab[event]:  # H6
            return False
        if self.room_event[slot][room] is not None:  # H3
            return False
        if self.teacher_event[teacher][slot] is not None:  # H1
            return False
        if self.teacher_load[teacher][day] >= limits.max_teacher_periods:  # H5
            return False
        if self.course_load[indexed.event_course[event]][day] >= limits.max_same_course_per_day:
            return False  # H4
        for group in indexed.event_groups[event]:
            if self.group_event[group][slot] is not None:  # H1
                return False
            if self.group_load[group][day] >= limits.max_group_periods:  # H5
                return False
        return True

    def place(self, event: int, slot: int, room: int) -> None:
        """Place an unplaced event. The caller has checked can_place."""
        self.slot_of[event] = slot
        self.room_of[event] = room
        self._update_tables(event, slot, room, occupant=event, change=1)

    def remove(self, event: int) -> None:
        """Undo place."""
        self._update_tables(
            event, self.slot_of[event], self.room_of[event], occupant=None, change=-1
        )
        self.slot_of[event] = None
        self.room_of[event] = None

    def _update_tables(
        self, event: int, slot: int, room: int, occupant: int | None, change: int
    ) -> None:
        indexed = self.indexed
        day = slot // indexed.n_periods
        teacher = indexed.event_teacher[event]
        self.room_event[slot][room] = occupant
        self.teacher_event[teacher][slot] = occupant
        self.teacher_load[teacher][day] += change
        self.course_load[indexed.event_course[event]][day] += change
        for group in indexed.event_groups[event]:
            self.group_event[group][slot] = occupant
            self.group_load[group][day] += change

    def group_rooms(self) -> list[list[int]]:
        """Room of every group in every slot: rooms[group][slot].

        In class that is the room of the event. An idle group gets a self-study room by the fixed
        rule: its home room if free, otherwise the nearest free room, group by group in id order.
        A free room always exists because there are at least as many rooms as groups.
        """
        indexed = self.indexed
        rooms = [[0] * indexed.n_slots for _ in self.group_event]
        for slot, occupants in enumerate(self.room_event):
            taken = [event is not None for event in occupants]
            for group in indexed.group_order:
                event = self.group_event[group][slot]
                if event is not None:
                    rooms[group][slot] = self.room_of[event]
                    continue
                for room in indexed.study_rooms[group]:
                    if not taken[room]:
                        taken[room] = True
                        rooms[group][slot] = room
                        break
        return rooms

    def snapshot(self) -> Placements:
        return tuple(self.slot_of), tuple(self.room_of)

    @classmethod
    def from_snapshot(cls, indexed: IndexedInstance, placements: Placements) -> "Timetable":
        timetable = cls(indexed)
        for event, (slot, room) in enumerate(zip(*placements, strict=True)):
            if slot is not None:
                timetable.place(event, slot, room)
        return timetable

    def hash(self) -> str:
        """Equal for equal placements, in every run and on every computer (unlike hash())."""
        text = f"{self.indexed.instance.name} {self.slot_of} {self.room_of}"
        return hashlib.sha256(text.encode()).hexdigest()

    def to_json(self) -> dict:
        """The placed events and the self-study periods in the format of docs/formats.md."""
        indexed = self.indexed
        instance = indexed.instance
        events = []
        for event, slot in enumerate(self.slot_of):
            if slot is None:
                continue
            course = instance.courses[indexed.event_course[event]].id
            meeting = indexed.event_meeting[event]
            day, period = divmod(slot, indexed.n_periods)
            events.append(
                {
                    "id": f"{course}-{meeting}",
                    "course": course,
                    "meeting": meeting,
                    "day": day,
                    "period": period,
                    "room": instance.rooms[self.room_of[event]].id,
                }
            )
        self_study = []
        for group, rooms in enumerate(self.group_rooms()):
            for slot, room in enumerate(rooms):
                if self.group_event[group][slot] is None:
                    day, period = divmod(slot, indexed.n_periods)
                    self_study.append(
                        {
                            "group": instance.groups[group].id,
                            "day": day,
                            "period": period,
                            "room": instance.rooms[room].id,
                        }
                    )
        return {"instance": instance.name, "events": events, "self_study": self_study}

    @classmethod
    def from_json(cls, indexed: IndexedInstance, data: dict) -> "Timetable":
        """Read a timetable that the validator has accepted. Self-study is derived again."""
        event_number = {
            (indexed.instance.courses[course].id, meeting): event
            for event, (course, meeting) in enumerate(
                zip(indexed.event_course, indexed.event_meeting, strict=True)
            )
        }
        timetable = cls(indexed)
        for entry in data["events"]:
            timetable.place(
                event_number[entry["course"], entry["meeting"]],
                entry["day"] * indexed.n_periods + entry["period"],
                indexed.room_number[entry["room"]],
            )
        return timetable
