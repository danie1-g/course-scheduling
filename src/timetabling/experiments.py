"""The experiments behind the README (PLAN.md, section 2). Each one writes to results/.

Every timetable that counts as a result is checked by the independent validator first.
"""

import csv
import json
import random
import statistics
import time
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # draw to files only, no window
import matplotlib.pyplot as plt

from timetabling.initial import build_initial
from timetabling.instance import load_instance
from timetabling.search import load_settings
from timetabling.timetable import IndexedInstance, Timetable
from validator.check import find_violations

INSTANCE_DIR = Path("data/instances")
SOLVER_FILE = Path("config/solver.yaml")
RESULTS_DIR = Path("results")
FIGURES_DIR = RESULTS_DIR / "figures"

Q1_PRESETS = ("small", "medium", "large")
Q1_METHODS = ("greedy", "tabu")
Q1_SEEDS = range(100)

TEXT = "#191919"
MUTED_TEXT = "#666666"
GRID = "#e3e3e3"
METHOD_COLOR = {"greedy": "#257de0", "tabu": "#f47230"}


@cache
def _load(name: str) -> tuple[IndexedInstance, dict]:
    """The instance for the solver and, read separately, for the validator. Once per process."""
    path = INSTANCE_DIR / f"{name}.json"
    return IndexedInstance(load_instance(path)), json.loads(path.read_text(encoding="utf-8"))


def require_valid(instance_data: dict, timetable: Timetable) -> None:
    violations = find_violations(instance_data, timetable.to_json())
    if violations:
        raise RuntimeError(f"the solver returned an invalid timetable: {violations}")


def _write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {path.as_posix()}")


# Q1: how often does the greedy method fail, and does tabu search fix it?


def run_initial(workers: int) -> None:
    tasks = [(p, m, seed) for p in Q1_PRESETS for m in Q1_METHODS for seed in Q1_SEEDS]
    with ProcessPoolExecutor(workers) as pool:
        rows = list(pool.map(_initial_run, tasks))
    summary = _summarize_initial(rows)
    _write_csv(RESULTS_DIR / "q1_initial.csv", rows)
    _write_csv(RESULTS_DIR / "q1_summary.csv", summary)
    _plot_initial(summary, FIGURES_DIR / "q1_initial.png")


def _initial_run(task: tuple[str, str, int]) -> dict:
    preset, method, seed = task
    indexed, instance_data = _load(f"{preset}_s1")
    settings = load_settings(SOLVER_FILE)
    max_iterations = settings.init_iterations_per_event * indexed.n_events
    rng = random.Random(seed)
    start = time.perf_counter()
    result = build_initial(indexed, method, rng, max_iterations, settings.tabu_tenure)
    seconds = time.perf_counter() - start
    if result.success:
        require_valid(instance_data, result.timetable)
    return {
        "preset": preset,
        "method": method,
        "seed": seed,
        "success": int(result.success),
        "iterations": result.iterations,
        "seconds": round(seconds, 4),
    }


def _summarize_initial(rows: list[dict]) -> list[dict]:
    """One row per preset and method; the medians are over all runs, failed ones included."""
    summary = []
    for preset in Q1_PRESETS:
        for method in Q1_METHODS:
            runs = [r for r in rows if (r["preset"], r["method"]) == (preset, method)]
            summary.append(
                {
                    "preset": preset,
                    "method": method,
                    "runs": len(runs),
                    "failures": sum(1 - r["success"] for r in runs),
                    "median_iterations": statistics.median(r["iterations"] for r in runs),
                    "median_seconds": round(statistics.median(r["seconds"] for r in runs), 4),
                }
            )
            print(
                "{preset:<7} {method:<7} {failures:>3} failures in {runs} runs, "
                "median {median_iterations} iterations, {median_seconds:.3f} s".format(
                    **summary[-1]
                )
            )
    return summary


def _plot_initial(summary: list[dict], path: Path) -> None:
    """Two panels with a shared legend: failures and seconds, per preset and method."""
    n_runs = len(Q1_SEEDS)
    panels = [
        ("failures", f"Runs without a complete timetable (of {n_runs})", "{:.0f}"),
        ("median_seconds", "Median seconds per run", "{:.3f}"),
    ]
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.4), sharey=True, facecolor="white")
    height = 0.3
    for ax, (column, title, number) in zip(axes, panels, strict=True):
        for i, method in enumerate(Q1_METHODS):
            values = [row[column] for row in summary if row["method"] == method]
            positions = [y + (i - 0.5) * (height + 0.04) for y in range(len(Q1_PRESETS))]
            bars = ax.barh(positions, values, height, color=METHOD_COLOR[method], label=method)
            labels = [number.format(value) for value in values]
            ax.bar_label(bars, labels, padding=4, color=TEXT, fontsize=9)
        ax.set_title(title, loc="left", fontsize=10, color=TEXT)
        ax.margins(x=0.12)
        ax.set_xlim(left=0)
        ax.grid(axis="x", color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, labelsize=9, colors=MUTED_TEXT)
    axes[0].set_yticks(range(len(Q1_PRESETS)), Q1_PRESETS)
    axes[0].invert_yaxis()
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper left", ncols=2, frameon=False, labelcolor=TEXT)
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)
    print(f"wrote {path.as_posix()}")
