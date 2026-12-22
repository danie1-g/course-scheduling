"""Pictures for people: the week of one group, teacher or room, and the trade-off plot.

The week is read from the timetable JSON as it is, so it shows what the validator has checked.
People count from 1, so the first period is shown as 1 although it is 0 in the files.
"""

from collections.abc import Sequence
from html import escape
from pathlib import Path
from typing import NamedTuple

import matplotlib

matplotlib.use("Agg")  # draw to files only, no window
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Patch, Rectangle

from timetabling.instance import Instance

DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

TEXT = "#191919"
MUTED_TEXT = "#666666"
GRID = "#e3e3e3"
CLASS_FILL = "#e8f2fd"
STUDY_FILL = "#d9d9d9"
CHOSEN_COLOR = "#f47230"
LOW_TO_HIGH = LinearSegmentedColormap.from_list("blues", ["#9dc8f7", "#338ced", "#0e3d7e"])


class Cell(NamedTuple):
    title: str
    detail: str
    is_study: bool


Grid = list[list[Cell | None]]  # grid[period][day], None if nothing happens


def build_grid(instance: Instance, timetable: dict, kind: str, item: str) -> Grid:
    """What a "group", "teacher" or "room" with the id `item` does in every slot of the week."""
    if item not in {x.id for x in getattr(instance, f"{kind}s")}:
        raise ValueError(f"{instance.name} has no {kind} {item}")
    grid: Grid = [[None] * instance.meta.days for _ in range(instance.meta.periods)]
    courses = {course.id: course for course in instance.courses}
    for event in timetable["events"]:
        course = courses[event["course"]]
        groups = " + ".join(course.groups)
        # Everything about the class except the item itself, which is in the heading.
        is_shown, detail = {
            "group": (item in course.groups, f"{course.teacher}, {event['room']}"),
            "teacher": (item == course.teacher, f"{groups}, {event['room']}"),
            "room": (item == event["room"], f"{groups}, {course.teacher}"),
        }[kind]
        if is_shown:
            grid[event["period"]][event["day"]] = Cell(course.subject.capitalize(), detail, False)
    for study in timetable["self_study"]:
        if kind in ("group", "room") and study[kind] == item:
            detail = study["room"] if kind == "group" else study["group"]
            grid[study["period"]][study["day"]] = Cell("Self-study", detail, True)
    return grid


def write_grid(grid: Grid, heading: str, path: Path) -> None:
    """Write an HTML page or a picture, depending on the ending of the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".html":
        path.write_text(_grid_html(grid, heading), encoding="utf-8", newline="\n")
        print(f"wrote {path.as_posix()}")
    else:
        _draw_grid(grid, heading, path)


def _grid_html(grid: Grid, heading: str) -> str:
    days = "".join(f"<th>{name}</th>" for name in DAY_NAMES[: len(grid[0])])
    rows = []
    for period, cells in enumerate(grid):
        row = f"<th>{period + 1}</th>"
        for cell in cells:
            if cell is None:
                row += "<td></td>"
            else:
                css_class = "study" if cell.is_study else "class"
                row += (
                    f'<td class="{css_class}"><b>{escape(cell.title)}</b>'
                    f"<br><small>{escape(cell.detail)}</small></td>"
                )
        rows.append(f"<tr>{row}</tr>")
    body = "\n".join(rows)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(heading)}</title>
<style>
body {{ font-family: system-ui, sans-serif; color: {TEXT}; background: white; margin: 2rem; }}
h1 {{ font-size: 1.25rem; }}
table {{ border-collapse: separate; border-spacing: 3px; }}
th {{ color: {MUTED_TEXT}; font-weight: normal; padding: 0.3rem 0.6rem; }}
td {{ width: 8.5rem; height: 3rem; padding: 0 0.7rem; border-radius: 4px; }}
td.class {{ background: {CLASS_FILL}; }}
td.study {{ background: {STUDY_FILL}; }}
</style>
</head>
<body>
<h1>{escape(heading)}</h1>
<table>
<tr><th>Period</th>{days}</tr>
{body}
</table>
</body>
</html>
"""


def _draw_grid(grid: Grid, heading: str, path: Path) -> None:
    n_periods, n_days = len(grid), len(grid[0])
    fig, ax = plt.subplots(figsize=(1.7 * n_days + 0.6, 0.62 * n_periods + 1), facecolor="white")
    for period, cells in enumerate(grid):
        for day, cell in enumerate(cells):
            if cell is None:
                continue
            fill = STUDY_FILL if cell.is_study else CLASS_FILL
            ax.add_patch(Rectangle((day + 0.015, period + 0.03), 0.97, 0.94, color=fill, lw=0))
            ax.text(day + 0.07, period + 0.36, cell.title, va="center", color=TEXT, weight="bold")
            ax.text(day + 0.07, period + 0.7, cell.detail, va="center", color=TEXT, fontsize=8.5)
    ax.set(xlim=(0, n_days), ylim=(n_periods, 0))  # the first period is at the top
    ax.set_xticks([day + 0.5 for day in range(n_days)], DAY_NAMES[:n_days])
    ax.set_yticks([p + 0.5 for p in range(n_periods)], range(1, n_periods + 1))
    ax.set_ylabel("Period", color=MUTED_TEXT)
    ax.xaxis.tick_top()
    ax.tick_params(length=0, colors=MUTED_TEXT)
    ax.spines[:].set_visible(False)
    ax.set_title(heading, loc="left", color=TEXT, pad=12)
    kinds = [Patch(color=CLASS_FILL, label="class"), Patch(color=STUDY_FILL, label="self-study")]
    fig.legend(handles=kinds, loc="upper right", ncols=2, frameon=False, labelcolor=TEXT)
    save_figure(fig, path)


# The objectives that plot_tradeoff shows, whatever config/weights.yaml uses.
PLOTTED = ("student_walk", "teacher_walk", "time_fit")


def plot_tradeoff(
    archive: Sequence[dict[str, float]], chosen: int, heading: str, path: Path
) -> None:
    """Student walking against teacher walking, one point per timetable (objectives by name)."""
    fig, ax = plt.subplots(figsize=(7, 5), facecolor="white")
    points = ax.scatter(
        [o["student_walk"] for o in archive],
        [o["teacher_walk"] for o in archive],
        c=[o["time_fit"] for o in archive],
        cmap=LOW_TO_HIGH,
        s=55,
        edgecolors="white",
        linewidths=0.8,
    )
    best = archive[chosen]
    ax.scatter(
        best["student_walk"],
        best["teacher_walk"],
        s=190,
        facecolors="none",
        edgecolors=CHOSEN_COLOR,
        linewidths=2.2,
        label="chosen with the default weights",
    )
    bar = fig.colorbar(points, ax=ax)
    bar.outline.set_visible(False)
    bar.ax.tick_params(length=0, colors=MUTED_TEXT)
    bar.set_label("time_fit (1 = important courses at good hours)", color=TEXT)
    ax.set_xlabel("student_walk (1 = students never walk)", color=TEXT)
    ax.set_ylabel("teacher_walk (1 = teachers never walk)", color=TEXT)
    ax.set_title(heading, loc="left", color=TEXT, fontsize=11, pad=26)
    style_axes(ax)
    ax.legend(loc="lower left", bbox_to_anchor=(-0.02, 1), frameon=False, labelcolor=TEXT)
    save_figure(fig, path)


def style_axes(ax: plt.Axes, grid: str = "both") -> None:
    """Light grid lines behind the data and no frame."""
    ax.grid(axis=grid, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0, colors=MUTED_TEXT)


def save_figure(fig: plt.Figure, path: Path, top: float = 1) -> None:
    """`top` is the share of the height for the plots; a legend can go above them."""
    fig.tight_layout(rect=(0, 0, 1, top))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)
    print(f"wrote {path.as_posix()}")
