"""The five operators of stage 2 (docs/formulation.md, section 5.2).

An operator only proposes: it returns new places for a few events and does not check any rule.
apply_changes then makes the change, or refuses it if it breaks a hard rule.
"""

import random
from collections.abc import Callable
from itertools import permutations

from timetabling.timetable import Timetable

Changes = list[tuple[int, int, int]]  # (event, slot, room)


def apply_changes(timetable: Timetable, changes: Changes) -> Changes | None:
    """Make the change and return the old places, which undo it when they are applied.

    If a hard rule would be broken, return None and leave the timetable as it was.
    """
    old = [(e, timetable.slot_of[e], timetable.room_of[e]) for e, _, _ in changes]
    for event, _, _ in changes:
        timetable.remove(event)
    for i, (event, slot, room) in enumerate(changes):
        if not timetable.can_place(event, slot, room):
            for placed, _, _ in changes[:i]:
                timetable.remove(placed)
            for place in old:
                timetable.place(*place)
            return None
        timetable.place(event, slot, room)
    return old


def move(timetable: Timetable, rng: random.Random) -> Changes:
    """A random event goes to a random slot and a random room."""
    indexed = timetable.indexed
    event = rng.randrange(indexed.n_events)
    return [(event, rng.randrange(indexed.n_slots), rng.randrange(len(indexed.room_is_lab)))]


def swap_slots(timetable: Timetable, rng: random.Random) -> Changes:
    """Two random events exchange slots and keep their rooms."""
    (a, slot_a, room_a), (b, slot_b, room_b) = _two_events(timetable, rng)
    return [(a, slot_b, room_a), (b, slot_a, room_b)]


def swap_rooms(timetable: Timetable, rng: random.Random) -> Changes:
    """Two random events exchange rooms and keep their slots."""
    (a, slot_a, room_a), (b, slot_b, room_b) = _two_events(timetable, rng)
    return [(a, slot_a, room_b), (b, slot_b, room_a)]


def swap_places(timetable: Timetable, rng: random.Random) -> Changes:
    """Two random events exchange both slot and room."""
    (a, slot_a, room_a), (b, slot_b, room_b) = _two_events(timetable, rng)
    return [(a, slot_b, room_b), (b, slot_a, room_a)]


def tidy_teacher_day(timetable: Timetable, rng: random.Random) -> Changes:
    """A random teacher keeps the times of one day and uses the same rooms in the best order.

    Trying every order is cheap: H5 allows at most 6 classes a day, so at most 720 orders.
    """
    indexed = timetable.indexed
    busy_days = [
        (teacher, day)
        for teacher, loads in enumerate(timetable.teacher_load)
        for day, load in enumerate(loads)
        if load >= 2
    ]
    if not busy_days:
        return []
    teacher, day = rng.choice(busy_days)
    first = day * indexed.n_periods
    day_events = timetable.teacher_event[teacher][first : first + indexed.n_periods]
    events = [e for e in day_events if e is not None]  # in time order

    def walk(rooms: tuple[int, ...]) -> float:
        return sum(indexed.distance[a][b] for a, b in zip(rooms, rooms[1:], strict=False))

    # The current order comes first, so min() keeps it unless another one is really shorter.
    best = min(permutations([timetable.room_of[e] for e in events]), key=walk)
    return [(e, timetable.slot_of[e], room) for e, room in zip(events, best, strict=True)]


def _two_events(timetable: Timetable, rng: random.Random) -> Changes:
    """Two different random events with their current places."""
    pair = rng.sample(range(timetable.indexed.n_events), 2)
    return [(e, timetable.slot_of[e], timetable.room_of[e]) for e in pair]


OPERATORS: dict[str, Callable[[Timetable, random.Random], Changes]] = {
    "move": move,
    "swap_slots": swap_slots,
    "swap_rooms": swap_rooms,
    "swap_places": swap_places,
    "tidy_teacher_day": tidy_teacher_day,
}
