# JSON formats

Days, periods and meeting numbers count from 0. All ids are strings. The rules (H1–H6) and symbols are
defined in [formulation.md](formulation.md). Small examples: `tests/fixtures/tiny_instance.json` and
`tests/fixtures/tiny_timetable.json`.

## Instance

One school. Files are named `{preset}_s{seed}.json`; that name without `.json` is the *instance name*.

| Key | Content |
|---|---|
| `meta` | `preset`, `seed`, `generator_version`, `days`, `periods` (per day) |
| `rooms` | list of `id`, `kind` (`classroom` or `lab`), `x`, `y` |
| `groups` | list of `id`, `home_room` (a room id) |
| `teachers` | list of `id` |
| `courses` | list of `id`, `subject`, `teacher`, `groups` (1 or 2 group ids), `meetings` (per week), `needs_lab` |
| `windows` | list of `course`, `first`, `last`: preferred periods of an important course, both ends included |
| `far_pairs` | list of `[course, course]`: better on different days |
| `close_pairs` | list of `[course, course]`: better back to back |
| `limits` | `max_same_course_per_day` (H4), `max_group_periods` and `max_teacher_periods` (H5) |

The generator writes one far pair and one close pair per group, in the order of `groups`. Two groups that
share both electives can draw the same close pair; it is then listed twice.

Generated ids: `G01` groups, `R01` classrooms, `L01` labs, `T01` teachers, `C001` courses.

## Timetable

| Key | Content |
|---|---|
| `instance` | name of the instance this timetable belongs to |
| `events` | list of `id`, `course`, `meeting`, `day`, `period`, `room`; one entry per meeting of each course |
| `self_study` | list of `group`, `day`, `period`, `room`; one entry per slot in which a group has no class |
| `objectives` | informational: the values of the objectives in use, by name |
| `solver` | informational: `rule`, `operators`, `seed`, `budget` (for example `200000 iterations`), `elapsed_s` |

An event is identified by `course` and `meeting`; its `id` is the readable form `{course}-{meeting}`. The
validator ignores `id`, `objectives` and `solver`, and the last two may be missing.

## Archive

The output of `timetable solve`: the best alternatives it found, none of which dominates another.

| Key | Content |
|---|---|
| `instance` | name of the instance |
| `chosen` | position in `timetables` (from 0) of the one with the best score under `default` in `config/weights.yaml` |
| `timetables` | list of timetables in the format above |

`timetable validate` checks every timetable of an archive. `timetable evaluate` and `timetable view` use the
chosen one unless `--index` is given; `timetable view --tradeoff` draws the whole archive. The pictures count
periods from 1, because people do.

`solve` also writes a progress log next to the archive (`.csv` instead of `.json`) with one row per segment of
proposals: `proposals` so far, `feasible_share` and `accepted_share` of the segment, the weight `w_...` of each
operator during the segment, `archive_size`, and `best_score` under the default weights. A proposal that
changes nothing counts as feasible but not as accepted.

## Violation codes

`timetable validate` recomputes every rule from the two files and prints one line per violation.

| Code | Meaning |
|---|---|
| `H1_PERSON_CLASH` | a teacher or group has two classes in one slot, or a group has two self-study entries in one slot |
| `H2_MISSING_MEETING` | a meeting of a course is not placed |
| `H2_DUPLICATE_MEETING` | a meeting of a course is placed more than once |
| `H3_ROOM_CLASH` | a room is used twice in one slot, by classes or self-study |
| `H4_SAME_COURSE_DAY` | a course meets too often on one day |
| `H5_DAILY_LOAD` | a group or teacher has too many class periods on one day |
| `H6_ROOM_KIND` | a lab course outside a lab, or another course in a lab |
| `SS_MISSING` | a group has neither a class nor self-study in a slot |
| `SS_DURING_CLASS` | a group has self-study while it is in class |
| `REF_UNKNOWN` | the timetable names an instance, course, meeting, room, group or slot that does not exist |

The validator does not check which free room a self-study group gets, because that is a choice of the solver
and not a hard rule.

`timetable evaluate` prints the objectives of a valid timetable. It derives self-study again by the rule in
section 3 of [formulation.md](formulation.md) and does not read the `self_study` list of the file.
