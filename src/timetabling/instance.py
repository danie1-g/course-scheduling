"""The data of one school (docs/formulation.md, section 2) and its JSON format (docs/formats.md)."""

import json
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class Room:
    id: str
    kind: str  # "classroom" or "lab"
    x: int
    y: int


@dataclass(frozen=True)
class Group:
    id: str
    home_room: str


@dataclass(frozen=True)
class Teacher:
    id: str


@dataclass(frozen=True)
class Course:
    id: str
    subject: str
    teacher: str
    groups: tuple[str, ...]
    meetings: int  # per week
    needs_lab: bool


@dataclass(frozen=True)
class Window:
    """Preferred periods first..last (inclusive) of an important course."""

    course: str
    first: int
    last: int


@dataclass(frozen=True)
class Meta:
    preset: str
    seed: int
    generator_version: int
    days: int
    periods: int


@dataclass(frozen=True)
class Limits:
    max_same_course_per_day: int  # H4
    max_group_periods: int  # H5
    max_teacher_periods: int  # H5


@dataclass(frozen=True)
class Instance:
    meta: Meta
    rooms: tuple[Room, ...]
    groups: tuple[Group, ...]
    teachers: tuple[Teacher, ...]
    courses: tuple[Course, ...]
    windows: tuple[Window, ...]
    far_pairs: tuple[tuple[str, str], ...]
    close_pairs: tuple[tuple[str, str], ...]
    limits: Limits

    @property
    def name(self) -> str:
        return f"{self.meta.preset}_s{self.meta.seed}"


def save_instance(instance: Instance, path: Path) -> None:
    text = json.dumps(asdict(instance), indent=2) + "\n"
    # newline="\n" keeps the bytes identical on Windows and Linux.
    path.write_text(text, encoding="utf-8", newline="\n")


def load_instance(path: Path) -> Instance:
    data = json.loads(path.read_text(encoding="utf-8"))
    return Instance(
        meta=Meta(**data["meta"]),
        rooms=tuple(Room(**r) for r in data["rooms"]),
        groups=tuple(Group(**g) for g in data["groups"]),
        teachers=tuple(Teacher(**t) for t in data["teachers"]),
        # JSON has no tuples, so the lists inside a course or a pair are converted back.
        courses=tuple(Course(**{**c, "groups": tuple(c["groups"])}) for c in data["courses"]),
        windows=tuple(Window(**w) for w in data["windows"]),
        far_pairs=tuple(tuple(pair) for pair in data["far_pairs"]),
        close_pairs=tuple(tuple(pair) for pair in data["close_pairs"]),
        limits=Limits(**data["limits"]),
    )
