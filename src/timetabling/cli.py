"""Command line entry point: `timetable <subcommand>`. Run it from the repo root."""

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import yaml

from timetabling.acceptance import RULES
from timetabling.experiments import (
    run_acceptance,
    run_initial,
    run_operators,
    run_tradeoff,
    run_tune,
)
from timetabling.generator import generate_instance
from timetabling.instance import load_instance, save_instance
from timetabling.objectives import evaluate, score
from timetabling.search import Budget, archive_to_json, load_settings, load_weights, solve
from timetabling.timetable import IndexedInstance, Timetable
from timetabling.view import PLOTTED, build_grid, plot_tradeoff, write_grid
from validator.check import find_violations

PRESETS_FILE = Path("config/instance_presets.yaml")
SOLVER_FILE = Path("config/solver.yaml")
WEIGHTS_FILE = Path("config/weights.yaml")
INSTANCE_DIR = Path("data/instances")


def cmd_generate(args: argparse.Namespace) -> int:
    config = yaml.safe_load(PRESETS_FILE.read_text(encoding="utf-8"))
    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
    for preset, size in config["presets"].items():
        for seed in config["seeds"]:
            instance = generate_instance(preset, seed, size["groups"], size["labs"])
            path = INSTANCE_DIR / f"{instance.name}.json"
            save_instance(instance, path)
            n_events = sum(c.meetings for c in instance.courses)
            print(
                f"{path.as_posix()}: {len(instance.groups)} groups, {len(instance.rooms)} rooms, "
                f"{len(instance.teachers)} teachers, {n_events} events"
            )
    return 0


def cmd_solve(args: argparse.Namespace) -> int:
    settings = load_settings(SOLVER_FILE)
    weights = load_weights(WEIGHTS_FILE)
    rule = args.accept or settings.accept
    operators = args.operators or settings.operators
    if args.seconds is not None:
        budget = Budget(args.seconds, "seconds")
    else:
        budget = Budget(args.iterations or settings.iterations, "iterations")
    indexed = IndexedInstance(load_instance(args.instance))

    begin = time.perf_counter()
    result = solve(indexed, settings, weights, rule, operators == "adaptive", budget, args.seed)
    elapsed = time.perf_counter() - begin

    solver = {
        "rule": rule,
        "operators": operators,
        "seed": args.seed,
        "budget": f"{budget.amount:g} {budget.unit}",
        "elapsed_s": round(elapsed, 2),
    }
    data = archive_to_json(indexed, result.archive, weights, solver)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data), encoding="utf-8")
    log_file = args.out.with_suffix(".csv")
    with log_file.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(result.log[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(result.log)

    print(f"{result.log[-1]['proposals']} proposals in {elapsed:.1f} s")
    members, chosen = result.archive.members, data["chosen"]
    print(f"stage 1 score {score(result.start, weights.default):.6f}")
    print(f"chosen score  {score(members[chosen].objectives, weights.default):.6f}")
    print(f"archive: {len(members)} timetables, number {chosen} is chosen")
    print(f"archive hash {result.archive.hash()}")
    print(f"wrote {args.out.as_posix()} and {log_file.as_posix()}")
    return 0


def _read_timetables(path: Path) -> tuple[list[dict], int]:
    """The timetables of an archive and the chosen one; a single timetable is a list of one."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if "timetables" in data:
        return data["timetables"], data["chosen"]
    return [data], 0


def _is_valid(instance_file: Path, timetable: dict, number: int) -> bool:
    """Run the independent validator and print what it finds."""
    violations = find_violations(json.loads(instance_file.read_text(encoding="utf-8")), timetable)
    for violation in violations:
        print(f"timetable {number}: {violation.code}: {violation.message}")
    return not violations


def cmd_validate(args: argparse.Namespace) -> int:
    timetables, _ = _read_timetables(args.timetable)
    valid = [_is_valid(args.instance, timetable, i) for i, timetable in enumerate(timetables)]
    print(f"{'VALID' if all(valid) else 'INVALID'}: {sum(valid)} of {len(valid)} timetables valid")
    return 0 if all(valid) else 1


def cmd_evaluate(args: argparse.Namespace) -> int:
    timetables, chosen = _read_timetables(args.timetable)
    number = chosen if args.index is None else args.index
    # The objectives are only defined for a timetable that keeps all hard rules.
    if not _is_valid(args.instance, timetables[number], number):
        return 1
    indexed = IndexedInstance(load_instance(args.instance))
    weights = load_weights(WEIGHTS_FILE)
    objectives = evaluate(Timetable.from_json(indexed, timetables[number]), weights.names)
    print(f"timetable {number} of {len(timetables)}")
    width = max(len(name) for name in (*weights.names, "weighted score"))
    for name, value in zip(weights.names, objectives, strict=True):
        print(f"{name:<{width}} {value:.6f}")
    print(f"{'weighted score':<{width}} {score(objectives, weights.default):.6f}")
    return 0


def cmd_view(args: argparse.Namespace) -> int:
    timetables, chosen = _read_timetables(args.timetable)
    instance = load_instance(args.instance)
    if args.tradeoff:
        if not all([_is_valid(args.instance, t, i) for i, t in enumerate(timetables)]):
            return 1
        indexed = IndexedInstance(instance)
        objectives = [
            dict(zip(PLOTTED, evaluate(Timetable.from_json(indexed, t), PLOTTED), strict=True))
            for t in timetables
        ]
        heading = f"{len(timetables)} alternative timetables for {instance.name}"
        plot_tradeoff(objectives, chosen, heading, args.out)
    else:
        number = chosen if args.index is None else args.index
        if not _is_valid(args.instance, timetables[number], number):
            return 1
        kind = next(k for k in ("group", "teacher", "room") if getattr(args, k))
        item = getattr(args, kind)
        try:
            grid = build_grid(instance, timetables[number], kind, item)
        except ValueError as error:
            print(error)
            return 1
        write_grid(grid, f"Week of {kind} {item} in {instance.name}", args.out)
    return 0


def cmd_experiment(args: argparse.Namespace) -> int:
    args.experiment(args.quick, args.workers, args.instance)
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="timetable", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    generate = commands.add_parser("generate", help="build the synthetic schools")
    generate.add_argument(
        "--all",
        action="store_true",
        required=True,
        help="every preset with every seed in config/instance_presets.yaml",
    )
    generate.set_defaults(run=cmd_generate)

    solve_ = commands.add_parser("solve", help="search for good timetables")
    solve_.set_defaults(run=cmd_solve)
    solve_.add_argument("--instance", type=Path, required=True)
    solve_.add_argument("--accept", choices=RULES, help="default: config/solver.yaml")
    solve_.add_argument(
        "--operators", choices=("adaptive", "uniform"), help="default: config/solver.yaml"
    )
    budget = solve_.add_mutually_exclusive_group()
    budget.add_argument("--iterations", type=int, help="proposals; default: config/solver.yaml")
    budget.add_argument("--seconds", type=float)
    solve_.add_argument("--seed", type=int, default=0)
    solve_.add_argument("--out", type=Path, required=True, help="archive (*.json)")

    validate = commands.add_parser("validate", help="check every hard rule of a timetable")
    validate.set_defaults(run=cmd_validate)
    evaluate_ = commands.add_parser("evaluate", help="print the objectives of a timetable")
    evaluate_.set_defaults(run=cmd_evaluate)
    view = commands.add_parser("view", help="draw one week, or the trade-offs of an archive")
    view.set_defaults(run=cmd_view)
    for command in (validate, evaluate_, view):
        command.add_argument("--instance", type=Path, required=True)
        command.add_argument("--timetable", type=Path, required=True, help="one or an archive")
    for command in (evaluate_, view):
        command.add_argument(
            "--index", type=int, help="member of an archive; default: the chosen one"
        )
    subject = view.add_mutually_exclusive_group(required=True)
    subject.add_argument("--group", help="week of this group, for example G01")
    subject.add_argument("--teacher", help="week of this teacher, for example T01")
    subject.add_argument("--room", help="week of this room, for example R01")
    subject.add_argument(
        "--tradeoff", action="store_true", help="student against teacher walking, whole archive"
    )
    view.add_argument("--out", type=Path, required=True, help="*.png, or *.html for a week")

    experiment = commands.add_parser("experiment", help="run an experiment, write to results/")
    experiment.set_defaults(run=cmd_experiment)
    experiments = experiment.add_subparsers(dest="name", required=True)
    for name, function, text in (
        ("initial", run_initial, "Q1: greedy against tabu for stage 1"),
        ("tune", run_tune, "start temperature of each acceptance rule"),
        ("operators", run_operators, "Q2: adaptive against uniform operator weights"),
        ("acceptance", run_acceptance, "Q3: the three acceptance rules under equal time"),
        ("tradeoff", run_tradeoff, "Q4: price of each wish, from the archives of Q3"),
    ):
        command = experiments.add_parser(name, help=text)
        command.set_defaults(experiment=function)
        command.add_argument(
            "--quick", action="store_true", help="a small smoke test, written to runs/quick/"
        )
        command.add_argument(
            "--workers", type=int, help="parallel processes; default: config/experiments.yaml"
        )
        command.add_argument(
            "--instance", type=Path, help="only this school; default: config/experiments.yaml"
        )

    args = parser.parse_args()
    sys.exit(args.run(args))
