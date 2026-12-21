"""Stage 1: a first feasible timetable (docs/formulation.md, section 5.1)."""

import random
from collections import deque
from typing import NamedTuple

from timetabling.timetable import IndexedInstance, Timetable

INIT_ITERATIONS_PER_EVENT = 20
TABU_TENURE = 50  # iterations


class InitialResult(NamedTuple):
    timetable: Timetable
    success: bool  # every event is placed
    iterations: int


class Option(NamedTuple):
    slot: int
    room: int
    ejected: set[int]  # events that have to leave to make this placement possible


def build_initial(
    indexed: IndexedInstance, method: str, seed: int, max_iterations: int | None = None
) -> InitialResult:
    """Place all events with the method "greedy" or "tabu"; the timetable never breaks a rule."""
    if method not in ("greedy", "tabu"):
        raise ValueError(f"unknown method {method!r}")
    if max_iterations is None:
        max_iterations = INIT_ITERATIONS_PER_EVENT * indexed.n_events
    rng = random.Random(seed)
    timetable = Timetable(indexed)
    queue = deque(rng.sample(range(indexed.n_events), indexed.n_events))
    tabu_until: dict[tuple[int, int], int] = {}  # (event, slot): last forbidden iteration
    failed_in_a_row = 0
    iteration = 0

    while queue and iteration < max_iterations:
        iteration += 1
        event = queue.popleft()
        options = _options(timetable, event, rng)
        if method == "greedy":
            options = [o for o in options if not o.ejected]
        else:
            options = [o for o in options if tabu_until.get((event, o.slot), 0) < iteration]
            fewest = min((len(o.ejected) for o in options), default=0)
            options = [o for o in options if len(o.ejected) == fewest]

        if not options:
            queue.append(event)
            failed_in_a_row += 1
            # Greedy never removes anything, so after a full pass without a placement no event in
            # the queue will ever fit. For tabu, waiting helps: the forbidden slots open again.
            if method == "greedy" and failed_in_a_row == len(queue):
                break
            continue

        failed_in_a_row = 0
        slot, room, ejected = rng.choice(options)
        for other in sorted(ejected):
            tabu_until[other, timetable.slot_of[other]] = iteration + TABU_TENURE
            timetable.remove(other)
            queue.append(other)
        timetable.place(event, slot, room)

    return InitialResult(timetable, success=not queue, iterations=iteration)


def _options(timetable: Timetable, event: int, rng: random.Random) -> list[Option]:
    """One option per slot: a random free room of the right kind, or an occupied one if none is."""
    indexed = timetable.indexed
    needs_lab = indexed.event_needs_lab[event]
    right_kind = [r for r, is_lab in enumerate(indexed.room_is_lab) if is_lab == needs_lab]
    options = []
    for slot in range(indexed.n_slots):
        free = [r for r in right_kind if timetable.room_event[slot][r] is None]
        room = rng.choice(free or right_kind)
        options.append(Option(slot, room, _ejection_set(timetable, event, slot, room, rng)))
    return options


def _ejection_set(
    timetable: Timetable, event: int, slot: int, room: int, rng: random.Random
) -> set[int]:
    """The events that must leave so that this event fits into this slot and room."""
    indexed = timetable.indexed
    limits = indexed.instance.limits
    teacher_events = timetable.teacher_event[indexed.event_teacher[event]]
    group_events = [timetable.group_event[g] for g in indexed.event_groups[event]]

    # H1 and H3: whoever uses the teacher, a group or the room in this slot.
    ejected = {timetable.room_event[slot][room], teacher_events[slot]}
    ejected.update(events[slot] for events in group_events)
    ejected.discard(None)

    def keep_limit(events_of_day: list[int], limit: int) -> None:
        """Eject random events until the new one fits under the limit of this day."""
        staying = [e for e in events_of_day if e not in ejected]
        excess = len(staying) + 1 - limit
        if excess > 0:
            ejected.update(rng.sample(staying, excess))

    first = slot - slot % indexed.n_periods  # first slot of this day
    end = first + indexed.n_periods
    # H4: meetings of the same course on this day.
    course_slots = [
        (e, timetable.slot_of[e]) for e in indexed.course_events[indexed.event_course[event]]
    ]
    keep_limit(
        [e for e, s in course_slots if s is not None and first <= s < end],
        limits.max_same_course_per_day,
    )
    # H5: classes of the teacher and of each group on this day.
    keep_limit([e for e in teacher_events[first:end] if e is not None], limits.max_teacher_periods)
    for events in group_events:
        keep_limit([e for e in events[first:end] if e is not None], limits.max_group_periods)
    return ejected
