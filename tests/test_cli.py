"""The command line from end to end, in a copy of the files it needs."""

import csv
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

from timetabling.cli import main
from timetabling.experiments import (
    _best_for,
    _summarize_acceptance,
    _summarize_operators,
    _summarize_tune,
    bootstrap_interval,
)
from timetabling.objectives import evaluate
from timetabling.search import load_weights

SMALL = "data/instances/small_s1.json"
TINY = ("--instance", "tiny_instance.json", "--timetable", "tiny_timetable.json")


@pytest.fixture
def timetable(tmp_path, monkeypatch, capsys):
    """Run `timetable ...` in a temporary folder; gives the exit code and the printed text."""
    shutil.copytree("config", tmp_path / "config")
    shutil.copytree("data", tmp_path / "data")
    shutil.copytree("tests/fixtures", tmp_path, dirs_exist_ok=True)
    shutil.copy("tests/fixtures/weights.yaml", tmp_path / "config")  # the defaults, not the user's
    monkeypatch.chdir(tmp_path)

    def run(*arguments):
        monkeypatch.setattr(sys, "argv", ["timetable", *arguments])
        with pytest.raises(SystemExit) as stop:
            main()
        return stop.value.code, capsys.readouterr().out

    return run


def rows(path):
    with Path(path).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def test_generate_rebuilds_the_committed_instances(timetable):
    before = {path.name: path.read_bytes() for path in Path("data/instances").iterdir()}
    shutil.rmtree("data")
    assert timetable("generate", "--all")[0] == 0
    assert {path.name: path.read_bytes() for path in Path("data/instances").iterdir()} == before


def test_solve_validate_evaluate_view(timetable):
    files = ("--instance", SMALL, "--timetable", "runs/a.json")
    code, _ = timetable(
        "solve", "--instance", SMALL, "--iterations", "3000", "--seed", "1", "--out", "runs/a.json"
    )
    assert code == 0
    archive = json.loads(Path("runs/a.json").read_text(encoding="utf-8"))
    n = len(archive["timetables"])
    assert len(rows("runs/a.csv")) == 2  # segments of 2000 and 1000 proposals

    assert timetable("validate", *files) == (0, f"VALID: {n} of {n} timetables valid\n")

    code, text = timetable("evaluate", *files)
    assert code == 0
    assert text.startswith(f"timetable {archive['chosen']} of {n}\n")
    claimed = archive["timetables"][archive["chosen"]]["objectives"]["time_fit"]
    assert f"time_fit       {claimed:.6f}\n" in text
    assert timetable("evaluate", *files, "--index", "0")[1].startswith(f"timetable 0 of {n}\n")

    for subject in (("--group", "G01"), ("--teacher", "T01"), ("--room", "L01")):
        assert timetable("view", *files, *subject, "--out", "week.html")[0] == 0
        assert f"Week of {subject[0][2:]} {subject[1]} in small_s1" in Path("week.html").read_text()
    assert timetable("view", *files, "--tradeoff", "--out", "tradeoff.png")[0] == 0
    assert Path("tradeoff.png").exists()


def test_invalid_timetable_gives_exit_code_1_and_no_picture(timetable):
    path = Path("tiny_timetable.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    data["events"].pop()
    path.write_text(json.dumps(data), encoding="utf-8")
    for command in (
        ("validate", *TINY),
        ("evaluate", *TINY),
        ("view", *TINY, "--group", "G01", "--out", "week.png"),
        ("view", *TINY, "--tradeoff", "--out", "week.png"),
    ):
        code, text = timetable(*command)
        assert code == 1
        assert "H2_MISSING_MEETING" in text
    assert not Path("week.png").exists()


def test_view_of_an_unknown_group(timetable):
    result = timetable("view", *TINY, "--group", "G77", "--out", "week.png")
    assert result == (1, "tiny_s0 has no group G77\n")


def test_quick_experiments_do_not_touch_results(timetable):
    for name in ("initial", "operators"):
        assert timetable("experiment", name, "--quick", "--workers", "4")[0] == 0
    assert not Path("results").exists()
    assert len(rows("runs/quick/q1_initial.csv")) == 2 * 2  # methods x seeds
    runs = rows("runs/quick/q2_operators.csv")
    assert [(r["instance"], r["operators"], r["seed"]) for r in runs] == [
        ("large_s1", "adaptive", "0"),
        ("large_s1", "uniform", "0"),
        ("large_s1", "adaptive", "1"),
        ("large_s1", "uniform", "1"),
    ]
    assert Path("runs/quick/figures/q2_weights.png").exists()


def test_tradeoff_uses_the_archives_of_the_acceptance_experiment(timetable):
    code, _ = timetable("experiment", "tradeoff", "--quick")
    assert "run `experiment acceptance` first" in code

    options = ("--quick", "--workers", "4", "--instance", SMALL)
    assert timetable("experiment", "acceptance", *options)[0] == 0
    runs = rows("runs/quick/q3_acceptance.csv")
    assert [(r["instance"], r["limit_s"], r["rule"], r["seed"]) for r in runs] == [
        ("small_s1", "1", rule, seed) for seed in "01" for rule in ("sweep", "single", "dominance")
    ]
    assert len(rows("runs/quick/q3_summary.csv")) == 2 * 3  # measures x pairs of rules
    assert Path("runs/quick/figures/q3_acceptance.png").exists()

    assert timetable("experiment", "tradeoff", *options)[0] == 0
    table = {row["favored"]: row for row in rows("runs/quick/q4_tradeoffs.csv")}
    assert list(table) == ["balanced", *load_weights(Path("config/weights.yaml")).names]  # the copy
    best = max(table.values(), key=lambda row: float(row["default_score"]))
    assert best["default_score"] == table["balanced"]["default_score"]
    assert Path("runs/quick/figures/tradeoff.png").exists()
    assert not Path("results").exists()


def test_walks_are_converted_back_to_distances(tiny):
    weights = load_weights(Path("tests/fixtures/weights.yaml"))
    objectives = evaluate(tiny, weights.names)
    other = (0.9, 0.8, 0.9, 0.1, 0.9)
    favor_teachers = (0.1, 0.1, 0.1, 0.6, 0.1)
    row = _best_for(tiny.indexed, [other, objectives], weights, favor_teachers)
    assert row["favored"] == "teacher_walk"
    assert row["teacher_walk"] == 0.6
    # Worked out by hand at the top of test_objectives.py.
    assert (row["student_distance"], row["teacher_distance"]) == (320, 140)


def test_rules_are_compared_by_seed():
    values = {"sweep": (0.3, 0.5), "single": (0.2, 0.3), "dominance": (0.4, 0.4)}
    summary = _summarize_acceptance(
        [
            {"limit_s": 10, "rule": rule, "seed": s, "hypervolume": v[s], "best_score": 0.5}
            for s in (0, 1)
            for rule, v in values.items()
        ]
    )
    table = {(r["measure"], r["rule_a"], r["rule_b"]): r for r in summary}
    assert len(table) == 6
    first = table["hypervolume", "sweep", "single"]
    assert (first["mean_a"], first["mean_b"], first["mean_difference"]) == (0.4, 0.25, 0.15)
    assert (first["ci_low"], first["ci_high"], first["a_wins"]) == (0.1, 0.2, 2)
    assert table["hypervolume", "sweep", "dominance"]["a_wins"] == 1


def test_bootstrap_interval():
    assert bootstrap_interval(np.array([0.3, 0.3, 0.3])) == pytest.approx((0.3, 0.3))
    # 400 values with mean 1 and standard deviation 2: mean +- 1.96 * 2 / sqrt(400).
    differences = np.array([-1.0, 3.0] * 200)
    assert bootstrap_interval(differences) == pytest.approx((1 - 0.196, 1 + 0.196), abs=0.01)
    assert bootstrap_interval(differences) == bootstrap_interval(differences)


def test_operators_are_compared_in_pairs():
    def run(instance, seed, operators, hypervolume):
        values = {"hypervolume": hypervolume, "best_score": 0.5}
        return {"instance": instance, "seed": seed, "operators": operators, **values}

    summary = _summarize_operators(
        [
            run("small_s1", 0, "adaptive", 0.30),
            run("small_s1", 0, "uniform", 0.20),
            run("large_s1", 0, "uniform", 0.13),  # the order of the rows does not matter
            run("large_s1", 0, "adaptive", 0.10),
        ]
    )
    table = {(row["preset"], row["measure"]): row for row in summary}
    assert table["small", "hypervolume"]["mean_difference"] == 0.1
    assert table["large", "hypervolume"]["mean_difference"] == -0.03
    overall = table["all", "hypervolume"]
    assert (overall["pairs"], overall["mean_difference"], overall["adaptive_wins"]) == (2, 0.035, 1)
    assert (overall["ci_low"], overall["ci_high"]) == (-0.03, 0.1)
    assert table["all", "best_score"]["mean_difference"] == 0


def test_tuning_chooses_the_highest_mean_hypervolume_of_each_variant():
    def run(rule, start, hypervolume, best_score, operators="adaptive"):
        values = {"hypervolume": hypervolume, "best_score": best_score}
        return {"rule": rule, "operators": operators, "start_temperature": start, **values}

    summary = _summarize_tune(
        [
            run("sweep", 0.1, 0.2, 0.9),
            run("sweep", 0.1, 0.4, 0.9),
            run("sweep", 0.3, 0.5, 0.1),
            run("sweep", 0.3, 0.3, 0.1),
            run("single", 0.1, 0.1, 0.5),
            run("single", 0.3, 0.05, 0.6),
            run("sweep", 0.1, 0.9, 0.5, "uniform"),
            run("sweep", 0.3, 0.8, 0.5, "uniform"),
        ]
    )
    chosen = [r for r in summary if r["chosen"]]
    assert [(r["rule"], r["operators"], r["start_temperature"]) for r in chosen] == [
        ("sweep", "adaptive", 0.3),
        ("single", "adaptive", 0.1),
        ("sweep", "uniform", 0.1),
    ]
    assert summary[0]["mean_hypervolume"] == 0.3
