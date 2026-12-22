"""The experiments reported in docs/experiments.md. Each one writes to results/.

Every timetable that counts as a result is checked by the independent validator first. The numbers
of runs are in config/experiments.yaml. With `quick` an experiment is only a smoke test and writes
to runs/quick/, so that it never replaces a result.
"""

import csv
import json
import random
import statistics
import time
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import cache
from itertools import combinations
from pathlib import Path
from typing import NamedTuple

import matplotlib.pyplot as plt
import numpy as np
import yaml

from timetabling.acceptance import RULES, dominates
from timetabling.hypervolume import hypervolume
from timetabling.initial import build_initial
from timetabling.instance import load_instance
from timetabling.objectives import Objectives, evaluate, score
from timetabling.operators import OPERATORS
from timetabling.search import (
    Budget,
    Settings,
    Weights,
    archive_to_json,
    load_settings,
    load_weights,
    solve,
)
from timetabling.timetable import IndexedInstance, Timetable
from timetabling.view import MUTED_TEXT, TEXT, plot_tradeoff, save_figure, style_axes
from validator.check import find_violations

INSTANCE_DIR = Path("data/instances")
EXPERIMENTS_FILE = Path("config/experiments.yaml")
SOLVER_FILE = Path("config/solver.yaml")
WEIGHTS_FILE = Path("config/weights.yaml")
RESULTS_DIR = Path("results")
RUNS_DIR = Path("runs")

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
MEASURES = ("hypervolume", "best_score")


def _load_config(
    name: str, quick: bool, workers: int | None, instance: Path | None
) -> tuple[dict, int, Path]:
    """The settings of one experiment, the number of processes and the folder for the output."""
    data = yaml.safe_load(EXPERIMENTS_FILE.read_text(encoding="utf-8"))
    config = data[name]
    if quick:
        config = {**config, **data["quick"], "instances": config["instances"][:1]}
    paths = [INSTANCE_DIR / f"{name}.json" for name in config["instances"]]
    config["instances"] = [instance] if instance else paths
    return config, workers or data["workers"], RUNS_DIR / "quick" if quick else RESULTS_DIR


@cache
def _load(path: Path) -> tuple[IndexedInstance, dict]:
    """The instance for the solver and, read separately, for the validator. Once per process."""
    return IndexedInstance(load_instance(path)), json.loads(path.read_text(encoding="utf-8"))


def require_valid(instance_data: dict, timetable: Timetable) -> None:
    violations = find_violations(instance_data, timetable.to_json())
    if violations:
        raise RuntimeError(f"the solver returned an invalid timetable: {violations}")


def _run_all(function: Callable, tasks: Sequence, workers: int) -> list:
    """Run all tasks in parallel processes. The results are in the order of the tasks."""
    start = time.perf_counter()
    results = []
    with ProcessPoolExecutor(workers) as pool:
        for result in pool.map(function, tasks):
            results.append(result)
            if len(results) % 10 == 0 or len(results) == len(tasks):
                seconds = time.perf_counter() - start
                print(f"{len(results)} of {len(tasks)} runs, {seconds:.0f} s", flush=True)
    return results


def _write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {path.as_posix()}")


def _print_table(rows: list[dict]) -> None:
    for line in [list(rows[0]), *[row.values() for row in rows]]:
        print("  ".join(f"{value!s:<17}" for value in line))


# Q1: how often does the greedy method fail, and does tabu search fix it?

Q1_METHODS = ("greedy", "tabu")


def run_initial(quick: bool, workers: int | None, instance: Path | None) -> None:
    config, workers, folder = _load_config("initial", quick, workers, instance)
    seeds = range(config["seeds"])
    tasks = [(path, m, seed) for path in config["instances"] for m in Q1_METHODS for seed in seeds]
    rows = _run_all(_initial_run, tasks, workers)
    summary = _summarize_initial(rows)
    _print_table(summary)
    _write_csv(folder / "q1_initial.csv", rows)
    _write_csv(folder / "q1_summary.csv", summary)
    _plot_initial(summary, folder / "figures/q1_initial.png")


def _initial_run(task: tuple[Path, str, int]) -> dict:
    path, method, seed = task
    indexed, instance_data = _load(path)
    settings = load_settings(SOLVER_FILE)
    max_iterations = settings.init_iterations_per_event * indexed.n_events
    rng = random.Random(seed)
    start = time.perf_counter()
    result = build_initial(indexed, method, rng, max_iterations, settings.tabu_tenure)
    seconds = time.perf_counter() - start
    if result.success:
        require_valid(instance_data, result.timetable)
    return {
        "preset": indexed.instance.meta.preset,
        "method": method,
        "seed": seed,
        "success": int(result.success),
        "iterations": result.iterations,
        "seconds": round(seconds, 4),
    }


def _summarize_initial(rows: list[dict]) -> list[dict]:
    """One row per preset and method; the medians are over all runs, failed ones included."""
    summary = []
    for preset in _distinct(row["preset"] for row in rows):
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
    return summary


def _distinct(values: Iterable) -> list:
    """Without repetitions, in the order of the first appearance."""
    return list(dict.fromkeys(values))


def _plot_initial(summary: list[dict], path: Path) -> None:
    """Two panels with a shared legend: failures and seconds, per preset and method."""
    presets = _distinct(row["preset"] for row in summary)
    panels = [
        ("failures", f"Runs without a complete timetable (of {summary[0]['runs']})", "{:.0f}"),
        ("median_seconds", "Median seconds per run", "{:.3f}"),
    ]
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.4), sharey=True, facecolor="white")
    height = 0.3
    for ax, (column, title, number) in zip(axes, panels, strict=True):
        for i, (method, color) in enumerate(zip(Q1_METHODS, (BLUE, ORANGE), strict=True)):
            values = [row[column] for row in summary if row["method"] == method]
            positions = [y + (i - 0.5) * (height + 0.04) for y in range(len(presets))]
            bars = ax.barh(positions, values, height, color=color, label=method)
            labels = [number.format(value) for value in values]
            ax.bar_label(bars, labels, padding=4, color=TEXT, fontsize=9)
        ax.set_title(title, loc="left", fontsize=10, color=TEXT)
        ax.margins(x=0.12)
        ax.set_xlim(left=0)
        style_axes(ax, grid="x")
        ax.tick_params(labelsize=9)
    axes[0].set_yticks(range(len(presets)), presets)
    axes[0].invert_yaxis()
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper left", ncols=2, frameon=False, labelcolor=TEXT)
    save_figure(fig, path, top=0.92)


# One run of both stages, shared by the tuning, Q2 and Q3


class SearchTask(NamedTuple):
    instance: Path
    settings: Settings  # with the rule, the operators and the temperatures
    budget: Budget
    seed: int
    archive_file: Path | None = None  # where to keep the archive, if it is needed again


def _search_run(task: SearchTask) -> tuple[dict, list[dict]]:
    """The quality of the archive that a run returns, and its progress log."""
    indexed, instance_data = _load(task.instance)
    settings = task.settings
    weights = load_weights(WEIGHTS_FILE)
    adaptive = settings.operators == "adaptive"
    start = time.perf_counter()
    result = solve(indexed, settings, weights, settings.accept, adaptive, task.budget, task.seed)
    seconds = time.perf_counter() - start
    members = result.archive.members
    for member in members:
        require_valid(instance_data, Timetable.from_snapshot(indexed, member.placements))
    if task.archive_file:
        solver = {"rule": settings.accept, "operators": settings.operators, "seed": task.seed}
        solver |= {"budget": f"{task.budget.amount:g} {task.budget.unit}"}
        data = archive_to_json(indexed, result.archive, weights, solver)
        task.archive_file.parent.mkdir(parents=True, exist_ok=True)
        task.archive_file.write_text(json.dumps(data), encoding="utf-8")
    quality = {
        "hypervolume": round(hypervolume(m.objectives for m in members), 5),
        "best_score": round(max(score(m.objectives, weights.default) for m in members), 6),
        "archive_size": len(members),
        "seconds": round(seconds, 1),
    }
    return quality, result.log


# Tuning: the start temperature of each acceptance rule


def run_tune(quick: bool, workers: int | None, instance: Path | None) -> None:
    """The chosen values go into config/solver.yaml by hand."""
    config, workers, folder = _load_config("tune", quick, workers, instance)
    base = load_settings(SOLVER_FILE)
    budget = Budget(config["iterations"], "iterations")
    tasks = [
        SearchTask(
            path,
            replace(
                base,
                accept=variant["rule"],
                operators=variant["operators"],
                temperature={variant["rule"]: (start, start / 100)},
            ),
            budget,
            seed,
        )
        for variant in config["variants"]
        for start in variant["start_temperatures"]
        for path in config["instances"]
        for seed in range(config["seeds"])
    ]
    rows = [
        {
            "rule": task.settings.accept,
            "operators": task.settings.operators,
            "start_temperature": task.settings.temperature[task.settings.accept][0],
            "instance": task.instance.stem,
            "seed": task.seed,
            **quality,
        }
        for task, (quality, _) in zip(tasks, _run_all(_search_run, tasks, workers), strict=True)
    ]
    summary = _summarize_tune(rows)
    _print_table(summary)
    _write_csv(folder / "tuning_runs.csv", rows)
    _write_csv(folder / "tuning.csv", summary)


def _summarize_tune(rows: list[dict]) -> list[dict]:
    """One row per variant and temperature; the highest mean hypervolume of a variant is chosen."""
    summary = []
    for rule, operators in _distinct((row["rule"], row["operators"]) for row in rows):
        variant = {"rule": rule, "operators": operators}
        all_runs = [r for r in rows if (r["rule"], r["operators"]) == (rule, operators)]
        table = []
        for start in _distinct(row["start_temperature"] for row in all_runs):
            runs = [r for r in all_runs if r["start_temperature"] == start]
            means = {f"mean_{m}": statistics.mean(r[m] for r in runs) for m in MEASURES}
            table.append({**variant, "start_temperature": start, "runs": len(runs), **means})
        highest = max(row["mean_hypervolume"] for row in table)
        for row in table:
            row["chosen"] = int(row["mean_hypervolume"] == highest)
            for measure in MEASURES:
                row[f"mean_{measure}"] = round(row[f"mean_{measure}"], 5)
        summary += table
    return summary


# Q2: do adaptive operator weights beat fixed uniform weights?


def run_operators(quick: bool, workers: int | None, instance: Path | None) -> None:
    config, workers, folder = _load_config("operators", quick, workers, instance)
    base = replace(load_settings(SOLVER_FILE), accept="sweep")
    budget = Budget(config["iterations"], "iterations")
    tasks = [
        SearchTask(path, replace(base, operators=operators), budget, seed)
        for path in config["instances"]
        for seed in range(config["seeds"])
        for operators in ("adaptive", "uniform")
    ]
    results = _run_all(_search_run, tasks, workers)
    rows = [
        {"instance": t.instance.stem, "operators": t.settings.operators, "seed": t.seed, **quality}
        for t, (quality, _) in zip(tasks, results, strict=True)
    ]
    summary = _summarize_operators(rows)
    _print_table(summary)
    _write_csv(folder / "q2_operators.csv", rows)
    _write_csv(folder / "q2_summary.csv", summary)
    shown = config["instances"][0]
    logs = [
        log
        for t, (_, log) in zip(tasks, results, strict=True)
        if (t.instance, t.settings.operators) == (shown, "adaptive")
    ]
    _plot_weights(logs, shown.stem, folder / "figures/q2_weights.png")


def _summarize_operators(rows: list[dict]) -> list[dict]:
    """Adaptive minus uniform, paired by instance and seed: per preset and over all instances."""
    summary = []
    presets = _distinct(row["instance"].split("_")[0] for row in rows)
    for preset in (*presets, "all"):
        runs = [r for r in rows if preset == "all" or r["instance"].startswith(preset)]
        for measure in MEASURES:
            values = {(r["instance"], r["seed"], r["operators"]): r[measure] for r in runs}
            pairs = _distinct((r["instance"], r["seed"]) for r in runs)
            adaptive = np.array([values[(*pair, "adaptive")] for pair in pairs])
            uniform = np.array([values[(*pair, "uniform")] for pair in pairs])
            summary.append(
                {
                    "preset": preset,
                    "measure": measure,
                    "pairs": len(pairs),
                    "mean_adaptive": round(adaptive.mean(), 5),
                    "mean_uniform": round(uniform.mean(), 5),
                    **_mean_difference(adaptive, uniform),
                    "adaptive_wins": int((adaptive > uniform).sum()),
                }
            )
    return summary


def _mean_difference(a: np.ndarray, b: np.ndarray) -> dict:
    """Mean of a - b with its 95% interval; a[i] and b[i] are a pair."""
    low, high = bootstrap_interval(a - b)
    return {
        "mean_difference": round((a - b).mean(), 5),
        "ci_low": round(low, 5),
        "ci_high": round(high, 5),
    }


def bootstrap_interval(differences: np.ndarray) -> tuple[float, float]:
    """95% interval of the mean: the middle 95% of the means of 10,000 random resamples."""
    rng = np.random.default_rng(0)
    means = rng.choice(differences, (10_000, len(differences))).mean(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    return low, high


def _plot_weights(logs: list[list[dict]], instance: str, path: Path) -> None:
    """Operator weights over time, one panel per operator: every run and their mean."""
    proposals = [row["proposals"] / 1000 for row in logs[0]]
    fig, axes = plt.subplots(
        1, len(OPERATORS), figsize=(11, 3), sharex=True, sharey=True, facecolor="white"
    )
    for ax, name in zip(axes, OPERATORS, strict=True):
        runs = np.array([[row[f"w_{name}"] for row in log] for log in logs])
        ax.plot(proposals, runs.T, color=BLUE, linewidth=0.6, alpha=0.3)
        ax.plot(proposals, runs.mean(axis=0), color=BLUE, linewidth=2)
        ax.axhline(1 / len(OPERATORS), color=MUTED_TEXT, linewidth=1, linestyle=(0, (4, 3)))
        ax.set_title(name, loc="left", fontsize=10, color=TEXT)
        style_axes(ax)
        ax.tick_params(labelsize=9)
    axes[0].set_ylim(bottom=0)  # shared, so only after all lines are drawn
    axes[0].set_ylabel("operator weight", color=TEXT)
    fig.supxlabel("proposals (thousands)", color=TEXT, fontsize=10)
    fig.suptitle(
        f"Adaptive weights on {instance}: mean of {len(logs)} runs (thick) and single runs (thin); "
        "dashed: uniform weights",
        x=0.01,
        ha="left",
        color=TEXT,
        fontsize=10,
    )
    save_figure(fig, path)


# Q3: under equal time, which acceptance rule is best?


def run_acceptance(quick: bool, workers: int | None, instance: Path | None) -> None:
    config, workers, folder = _load_config("acceptance", quick, workers, instance)
    path = config["instances"][0]
    base = load_settings(SOLVER_FILE)
    longest = max(config["seconds"])
    # The rules take turns, so that a slow moment of the computer hits all of them.
    tasks = [
        SearchTask(
            path,
            replace(base, accept=rule),
            Budget(seconds, "seconds"),
            seed,
            _archive_file(folder, path, seed) if (rule, seconds) == ("sweep", longest) else None,
        )
        for seconds in config["seconds"]
        for seed in range(config["seeds"])
        for rule in RULES
    ]
    rows = [
        {
            "instance": task.instance.stem,
            "limit_s": task.budget.amount,
            "rule": task.settings.accept,
            "seed": task.seed,
            "proposals": log[-1]["proposals"],
            **quality,
        }
        for task, (quality, log) in zip(tasks, _run_all(_search_run, tasks, workers), strict=True)
    ]
    summary = _summarize_acceptance(rows)
    _print_table(summary)
    _write_csv(folder / "q3_acceptance.csv", rows)
    _write_csv(folder / "q3_summary.csv", summary)
    _plot_acceptance(rows, folder / "figures/q3_acceptance.png")


def _archive_file(folder: Path, instance: Path, seed: int) -> Path:
    """Where Q3 keeps the archives of its longest `sweep` runs for Q4. Too large to commit."""
    runs = RUNS_DIR / "q3" if folder == RESULTS_DIR else folder / "q3"
    return runs / f"{instance.stem}_sweep_{seed}.json"


def _summarize_acceptance(rows: list[dict]) -> list[dict]:
    """Every pair of rules under every time limit, paired by seed."""
    summary = []
    for seconds in _distinct(row["limit_s"] for row in rows):
        for measure in MEASURES:
            values = {
                rule: np.array(
                    [r[measure] for r in rows if (r["limit_s"], r["rule"]) == (seconds, rule)]
                )
                for rule in RULES
            }
            for a, b in combinations(RULES, 2):
                summary.append(
                    {
                        "limit_s": seconds,
                        "measure": measure,
                        "rule_a": a,
                        "rule_b": b,
                        "pairs": len(values[a]),
                        "mean_a": round(values[a].mean(), 5),
                        "mean_b": round(values[b].mean(), 5),
                        **_mean_difference(values[a], values[b]),
                        "a_wins": int((values[a] > values[b]).sum()),
                    }
                )
    return summary


def _plot_acceptance(rows: list[dict], path: Path) -> None:
    """Both measures against the time limit: every run (dots) and the mean per rule (line)."""
    limits = _distinct(row["limit_s"] for row in rows)
    titles = ("Set of timetables: hypervolume", "Best single timetable: weighted score")
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.8), facecolor="white")
    for ax, measure, title in zip(axes, MEASURES, titles, strict=True):
        for rule, color in zip(RULES, (BLUE, ORANGE, AQUA), strict=True):
            runs = [r for r in rows if r["rule"] == rule]
            means = [statistics.mean(r[measure] for r in runs if r["limit_s"] == s) for s in limits]
            ax.scatter(
                [r["limit_s"] for r in runs],
                [r[measure] for r in runs],
                s=14,
                color=color,
                alpha=0.35,
                linewidths=0,
            )
            ax.plot(limits, means, color=color, linewidth=2, marker="o", markersize=6, label=rule)
        ax.set_xscale("log")
        ax.set_xticks(limits, [f"{s} s" for s in limits])
        ax.minorticks_off()
        ax.set_title(title, loc="left", fontsize=10, color=TEXT)
        style_axes(ax)
        ax.tick_params(labelsize=9)
    fig.supxlabel("time limit per run", color=TEXT, fontsize=10)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper left", ncols=3, frameon=False, labelcolor=TEXT)
    save_figure(fig, path, top=0.92)


# Q4: what does each wish cost the others?


def run_tradeoff(quick: bool, workers: int | None, instance: Path | None) -> None:
    """Uses the archives that Q3 has kept; they are all validated again. Needs no processes."""
    config, _, folder = _load_config("acceptance", quick, workers, instance)
    path = config["instances"][0]
    indexed, instance_data = _load(path)
    weights = load_weights(WEIGHTS_FILE)
    found = set()
    for seed in range(config["seeds"]):
        file = _archive_file(folder, path, seed)
        if not file.exists():
            raise SystemExit(f"{file.as_posix()} is missing: run `experiment acceptance` first")
        for data in json.loads(file.read_text(encoding="utf-8"))["timetables"]:
            timetable = Timetable.from_json(indexed, data)
            require_valid(instance_data, timetable)
            found.add(evaluate(timetable, weights.names))
    # Members of one archive never dominate each other, but members of two archives may.
    front = sorted(o for o in found if not any(dominates(other, o) for other in found))
    rows = [_best_for(indexed, front, weights, vector) for vector in weights.sweep]
    _print_table(rows)
    _write_csv(folder / "q4_tradeoffs.csv", rows)
    chosen = max(range(len(front)), key=lambda i: score(front[i], weights.default))
    heading = f"{len(front)} alternative timetables for {path.stem}"
    named = [dict(zip(weights.names, o, strict=True)) for o in front]
    plot_tradeoff(named, chosen, heading, folder / "figures/tradeoff.png")


def _best_for(
    indexed: IndexedInstance, front: list[Objectives], weights: Weights, vector: Sequence[float]
) -> dict:
    """The best timetable for one weight vector, and how far everybody walks in it."""
    best_values = max(front, key=lambda o: score(o, vector))
    best = dict(zip(weights.names, best_values, strict=True))
    highest = max(vector)
    favored = "balanced" if min(vector) == highest else weights.names[vector.index(highest)]
    # The walks of docs/formulation.md, section 4, in units of the room coordinates.
    steps = len(indexed.instance.groups) * indexed.n_days * (indexed.n_periods - 1)
    return {
        "favored": favored,
        **{name: round(value, 4) for name, value in best.items()},
        "default_score": round(score(best_values, weights.default), 4),
        "student_distance": round((1 - best["student_walk"]) * indexed.max_distance * steps),
        "teacher_distance": round(
            (1 - best["teacher_walk"]) * indexed.max_distance * indexed.n_events
        ),
    }
