"""Stage 2 as a whole, adaptive weights, budgets and the configuration files."""

import json
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from timetabling.acceptance import RULES, dominates
from timetabling.objectives import evaluate, score
from timetabling.search import (
    Budget,
    _progress,
    archive_to_json,
    load_settings,
    load_weights,
    solve,
    sweep_vectors,
    update_weights,
)
from timetabling.timetable import Timetable
from validator.check import find_violations

SETTINGS = load_settings(Path("config/solver.yaml"))
WEIGHTS = load_weights(Path("tests/fixtures/weights.yaml"))
W_COLUMNS = ("w_move", "w_swap_slots", "w_swap_rooms", "w_swap_places", "w_tidy_teacher_day")


def run(indexed, rule="sweep", adaptive=True, seed=0, budget=None, settings=SETTINGS):
    budget = budget or Budget(9000, "iterations")
    return solve(indexed, settings, WEIGHTS, rule, adaptive, budget, seed)


@pytest.mark.parametrize("rule", RULES)
def test_every_archive_member_is_valid_and_has_the_objectives_it_claims(small, rule):
    instance = json.loads(json.dumps(asdict(small.instance)))
    result = run(small, rule)
    members = result.archive.members
    assert len(members) > 1
    for member in members:
        timetable = Timetable.from_snapshot(small, member.placements)
        assert find_violations(instance, timetable.to_json()) == []
        assert evaluate(timetable, WEIGHTS.names) == member.objectives
    assert not any(dominates(a.objectives, b.objectives) for a in members for b in members)


@pytest.mark.parametrize("rule", ["sweep", "single"])
def test_weighted_rules_improve_the_weighted_score(small, rule):
    result = run(small, rule)
    best = max(score(m.objectives, WEIGHTS.default) for m in result.archive.members)
    assert best > score(result.start, WEIGHTS.default) + 0.05


@pytest.mark.parametrize("rule", RULES)
def test_same_seed_and_iterations_same_archive(small, rule):
    hashes = [run(small, rule, seed=seed).archive.hash() for seed in (3, 3, 4)]
    assert hashes[0] == hashes[1] != hashes[2]


def test_archive_cap_holds_during_a_search(small):
    result = run(small, settings=replace(SETTINGS, archive_max=10))
    assert len(result.archive.members) <= 10
    assert max(row["archive_size"] for row in result.log) == 10


def test_unknown_rule_is_rejected(small):
    with pytest.raises(ValueError, match="unknown acceptance rule"):
        run(small, "magic")


def test_progress_log(small):
    log = run(small).log
    # 9000 proposals: four full segments of 2000 and the rest.
    assert [row["proposals"] for row in log] == [2000, 4000, 6000, 8000, 9000]
    assert all(0 <= r["accepted_share"] <= r["feasible_share"] <= 1 for r in log)
    assert [row["best_score"] for row in log] == sorted(row["best_score"] for row in log)
    assert [log[0][w] for w in W_COLUMNS] == [0.2] * 5
    assert [log[-1][w] for w in W_COLUMNS] != [0.2] * 5


def test_uniform_operators_keep_equal_weights(small):
    assert all(row[w] == 0.2 for row in run(small, adaptive=False).log for w in W_COLUMNS)


def test_update_weights_by_hand():
    # Average rewards 3, 1, 0, 0, 0, so the shares are 3/4 and 1/4.
    new = update_weights(
        [0.2] * 5, [30, 10, 0, 0, 0], [10, 10, 10, 10, 0], rho=0.2, min_weight=0.05
    )
    assert new == pytest.approx([0.31, 0.21, 0.16, 0.16, 0.16])


def test_operator_weights_sum_to_1_and_stay_above_the_minimum():
    weights = [0.2] * 5
    for _ in range(200):  # only the first operator ever earns something
        weights = update_weights(weights, [100, 0, 0, 0, 0], [100] * 5, rho=0.2, min_weight=0.05)
        assert sum(weights) == pytest.approx(1)
        assert min(weights) >= 0.05 / (1 + 5 * 0.05)
    assert weights[0] > 0.7


def test_operator_weights_become_uniform_without_any_reward():
    weights = [0.6, 0.1, 0.1, 0.1, 0.1]
    for _ in range(100):
        weights = update_weights(weights, [0] * 5, [10] * 5, rho=0.2, min_weight=0.05)
    assert weights == pytest.approx([0.2] * 5)


def test_parts_of_an_iteration_budget_add_up():
    parts = [list(_progress(Budget(1000, "iterations"), part, 6)) for part in range(6)]
    assert sum(len(part) for part in parts) == 1000
    for part in parts:
        assert part[0] == 0 and part == sorted(part) and part[-1] < 1


def test_time_budget_is_kept(small):
    result = run(small, budget=Budget(0.3, "seconds"))
    assert result.log[-1]["proposals"] > 0
    progress = list(_progress(Budget(0.1, "seconds"), 0, 2))
    assert progress == sorted(progress) and progress[-1] < 1


def test_weights_must_sum_to_1(tmp_path):
    text = Path("tests/fixtures/weights.yaml").read_text(encoding="utf-8")
    bad = tmp_path / "weights.yaml"
    bad.write_text(text.replace("time_fit: 0.2", "time_fit: 0.3"), encoding="utf-8")
    with pytest.raises(ValueError, match="sum to 1"):
        load_weights(bad)


def test_the_configured_weights_are_valid():
    weights = load_weights(Path("config/weights.yaml"))
    assert len(weights.sweep) == len(weights.names) + (len(weights.names) > 1)


def test_unknown_objectives_are_refused(tmp_path):
    text = Path("tests/fixtures/weights.yaml").read_text(encoding="utf-8")
    bad = tmp_path / "weights.yaml"
    bad.write_text(text.replace("home_study", "lunch_break"), encoding="utf-8")
    with pytest.raises(ValueError, match="unknown objectives"):
        load_weights(bad)


def test_sweep_vectors():
    five = [(0.2,) * 5] + [tuple(0.6 if i == j else 0.1 for i in range(5)) for j in range(5)]
    assert sweep_vectors(5) == five  # exactly the vectors used for the results
    seven = sweep_vectors(7)
    assert len(seven) == 8 and all(sum(v) == pytest.approx(1) for v in seven)
    assert [v.index(max(v)) for v in seven[1:]] == list(range(7))
    assert sweep_vectors(1) == [(1.0,)]


def test_a_chosen_set_of_objectives_is_used(small, tmp_path):
    path = tmp_path / "weights.yaml"
    path.write_text("default: {teacher_gaps: 0.5, daily_balance: 0.3, time_fit: 0.2}\n")
    weights = load_weights(path)
    result = solve(small, SETTINGS, weights, "sweep", True, Budget(3000, "iterations"), 0)
    for member in result.archive.members:
        timetable = Timetable.from_snapshot(small, member.placements)
        assert evaluate(timetable, weights.names) == member.objectives
    data = archive_to_json(small, result.archive, weights, {})
    assert list(data["timetables"][0]["objectives"]) == [
        "teacher_gaps",
        "daily_balance",
        "time_fit",
    ]
