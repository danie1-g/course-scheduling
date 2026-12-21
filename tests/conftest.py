"""Fixtures shared by the tests of the timetable and of the objectives."""

import json
from pathlib import Path

import pytest

from timetabling.instance import load_instance
from timetabling.timetable import IndexedInstance, Timetable


@pytest.fixture
def tiny():
    """The hand-made valid timetable, drawn at the top of test_validator.py."""
    instance = load_instance(Path("tests/fixtures/tiny_instance.json"))
    data = json.loads(Path("tests/fixtures/tiny_timetable.json").read_text(encoding="utf-8"))
    return Timetable.from_json(IndexedInstance(instance), data)


@pytest.fixture(scope="session")
def small():
    return IndexedInstance(load_instance(Path("data/instances/small_s1.json")))


@pytest.fixture
def random_timetable():
    """A function that fills a random part of a timetable without breaking a rule."""

    def build(indexed, rng):
        timetable = Timetable(indexed)
        n_rooms = len(indexed.instance.rooms)
        for event in rng.sample(range(indexed.n_events), rng.randint(0, indexed.n_events)):
            for _ in range(50):
                slot, room = rng.randrange(indexed.n_slots), rng.randrange(n_rooms)
                if timetable.can_place(event, slot, room):
                    timetable.place(event, slot, room)
                    break
        return timetable

    return build
