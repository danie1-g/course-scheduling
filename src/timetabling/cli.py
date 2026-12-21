"""Command line entry point: `timetable <subcommand>`. Run it from the repo root."""

import argparse
import json
import sys
from pathlib import Path

import yaml

from timetabling.generator import generate_instance
from timetabling.instance import save_instance
from validator.check import find_violations

PRESETS_FILE = Path("config/instance_presets.yaml")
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


def cmd_validate(args: argparse.Namespace) -> int:
    instance = json.loads(args.instance.read_text(encoding="utf-8"))
    timetable = json.loads(args.timetable.read_text(encoding="utf-8"))
    violations = find_violations(instance, timetable)
    for violation in violations:
        print(f"{violation.code}: {violation.message}")
    if violations:
        print(f"INVALID: {len(violations)} violation(s)")
        return 1
    print(
        f"VALID: {len(timetable['events'])} events, "
        f"{len(timetable['self_study'])} self-study periods"
    )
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

    validate = commands.add_parser("validate", help="check every hard rule of a timetable")
    validate.add_argument("--instance", type=Path, required=True)
    validate.add_argument("--timetable", type=Path, required=True)
    validate.set_defaults(run=cmd_validate)

    args = parser.parse_args()
    sys.exit(args.run(args))
