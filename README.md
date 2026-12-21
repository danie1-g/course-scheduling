# course-scheduling

Finds weekly high-school timetables that never break a hard rule and shows the trade-offs between them. For
school timetablers, and for anyone who wants to see how much each part of such a solver is really worth.

## Demo

One group's week in a small synthetic school ([HTML version](results/timetable_G01.html)):

![Week of group G01](results/figures/timetable_G01.png)

The alternatives for a large school (20 groups, 540 class periods a week). Up means that teachers walk less, right
means that students walk less, and darker means better hours for demanding subjects. No point is best at everything:

![Student walking against teacher walking](results/figures/tradeoff.png)

## Problem and approach

A school week has 5 days with 8 periods. Every group of students has a fixed list of courses, and some electives are
shared by two groups. Each class needs a period and a room. When a group has no class, it has a supervised
self-study period, ideally in its own home room.

Some rules must never be broken: nobody can be in two places at once and no room can be used twice. Among the
timetables that keep the rules, some are nicer than others, and the wishes pull in different directions. If every
group stays in its home room, the teachers walk all day; if every teacher stays in one room, the students do. So the
tool does not return one "optimal" timetable. It returns a set of alternatives, none of which is better than another
in every respect, and marks the one that fits the user's weights best.

**Hard rules**

| | |
|---|---|
| H1 | No group or teacher has two classes in the same period. |
| H2 | Every class is placed exactly once. |
| H3 | A room holds one class or one self-study group at a time. |
| H4 | A course meets at most 2 times a day. |
| H5 | At most 7 class periods a day for a group and 6 for a teacher. |
| H6 | Lab courses meet in labs, all others in classrooms. |

**Wishes**, each measured from 0 to 1 (1 is perfect)

| | |
|---|---|
| `time_fit` | Important courses are at their preferred hours. |
| `spacing` | Some pairs of courses are on different days, others back to back. |
| `student_walk` | Groups walk little between periods. |
| `teacher_walk` | Teachers walk little between their classes. |
| `home_study` | Self-study takes place in the group's own home room. |

**Solver**

1. *Find any valid timetable.* Classes are placed one by one. If a class fits nowhere, tabu search removes the few
   classes in its way and places them again later.
2. *Improve it.* The solver tries small changes (move a class, swap two classes, reorder a teacher's rooms), discards
   every change that breaks a hard rule, and sometimes accepts a slightly worse timetable (simulated annealing).
   Changes that have helped recently are tried more often. An archive keeps the best alternatives.

**Checking.** A separate package, [`src/validator`](src/validator/check.py), reads only the JSON files and checks
every rule again from scratch. It shares no code with the solver, and a test enforces that.

The complete specification is in [docs/formulation.md](docs/formulation.md), the file formats are in
[docs/formats.md](docs/formats.md).

## Tech stack

Python 3.11, numpy (hypervolume, statistics), matplotlib (figures) and PyYAML (configuration); pytest and ruff for
development. The solver itself uses only the standard library. Development was assisted by AI coding tools.

## How to run

Install (Windows PowerShell; on Linux or macOS use `python3.11` and `source .venv/bin/activate`, which is untested):

```
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install -e . --no-deps
```

Find, check and look at timetables. All commands run from the root of the repository:

```
timetable generate --all
timetable solve --instance data/instances/small_s1.json --iterations 200000 --seed 0 --out runs/small_s1.json
timetable validate --instance data/instances/small_s1.json --timetable runs/small_s1.json
timetable evaluate --instance data/instances/small_s1.json --timetable runs/small_s1.json
timetable view --instance data/instances/small_s1.json --timetable runs/small_s1.json --group G01 --out runs/G01.html
timetable view --instance data/instances/small_s1.json --timetable runs/small_s1.json --tradeoff --out runs/tradeoff.png
```

`view` also takes `--teacher T01` or `--room R01`, and writes PNG or HTML. The importance of the five wishes is set in
[config/weights.yaml](config/weights.yaml).

Tests and experiments (`--quick` runs a small smoke test instead):

```
python -m pytest -q
timetable experiment initial
timetable experiment tune
timetable experiment operators
timetable experiment acceptance
timetable experiment tradeoff
```

`acceptance` takes about 25 minutes with 8 processes and `tradeoff` uses its output; the others take less than 15
minutes each. The same seed and number of iterations always give the same timetables. Runs that are limited by
seconds, as in Q3 and Q4, are not reproducible bit by bit.

## Results

All schools are synthetic. Parameters were tuned on three schools (`*_s0`) that are not used below. **Every timetable
behind these numbers passed the independent validator.** Two measures are used:

- *Hypervolume* rates a whole set of alternatives: the share of all conceivable quality levels (the unit cube of the
  five wishes) that at least one timetable in the set reaches.
- *Weighted score* rates the best single timetable: the mean of the five wishes.

Intervals are 95% bootstrap intervals of paired differences.

### Q1. How often does the simple greedy method fail, and does tabu search fix it?

Greedy placement gets stuck often; tabu search never did, and it is just as fast.

| School | Classes a week | Greedy failures | Tabu failures | Median time (tabu) |
|---|---|---|---|---|
| small | 162 | 19 of 100 | 0 of 100 | 0.02 s |
| medium | 324 | 45 of 100 | 0 of 100 | 0.05 s |
| large | 540 | 56 of 100 | 0 of 100 | 0.08 s |

![Failures and time of the first stage](results/figures/q1_initial.png)

### Q2. Do adaptive operator weights beat fixed uniform weights?

Barely, and only if the temperature is right. Over 9 schools with 5 seeds each and 500,000 proposals per run:

| Start temperature | Hypervolume: adaptive minus uniform | Adaptive better in | Weighted score: adaptive minus uniform |
|---|---|---|---|
| 0.0009 (first tuning) | −0.0076 [−0.0137, −0.0017] | 16 of 45 | +0.0013 [−0.0015, +0.0041] |
| 0.00009 (final tuning) | +0.0092 [+0.0032, +0.0157] | 29 of 45 | +0.0017 [−0.0015, +0.0050] |

The experiment was run twice, because the first tuning had not tried low enough temperatures, and the sign changed.
Both settings have the same best temperature on the tuning schools. For the best single timetable there is no
measurable difference in either case. Adaptive weights are the default, but the evidence for them is weak.

![Operator weights over time](results/figures/q2_weights.png)

The weights themselves are clear: swapping two rooms earns the highest weight, swapping two periods the lowest.

### Q3. Which acceptance rule is best under equal time?

Three rules decide whether a changed timetable is accepted. `single` follows the user's weights, `sweep` divides the
time between six sets of weights, and `dominance` uses no weights and compares with the archive. Means of 10 runs on
the large school:

| Time | Hypervolume: `sweep` | `single` | `dominance` | Weighted score: `sweep` | `single` | `dominance` |
|---|---|---|---|---|---|---|
| 10 s | **0.366** | 0.352 | 0.134 | 0.805 | **0.817** | 0.658 |
| 60 s | **0.583** | 0.540 | 0.160 | 0.877 | **0.886** | 0.671 |
| 300 s | **0.686** | 0.618 | 0.168 | 0.900 | **0.909** | 0.679 |

- `sweep` gives the best set of alternatives (at 60 s +0.042 [+0.033, +0.051] over `single`), so it stays the default.
- `single` gives the best single timetable (at 60 s +0.009 [+0.005, +0.013] over `sweep`). Use `--accept single` if
  you need only one timetable and are sure about the weights.
- `dominance`, the most elaborate rule, loses clearly on both measures. More time hardly helps it.

![Quality against time for the three rules](results/figures/q3_acceptance.png)

### Q4. What does each wish cost the others?

The best timetable for each set of weights, from the ten 300 s `sweep` runs. A favored wish has weight 0.6 and the
others 0.1; walks are weekly totals in units of the room coordinates.

| Favored | `time_fit` | `spacing` | `student_walk` | `teacher_walk` | `home_study` | Groups walk | Teachers walk |
|---|---|---|---|---|---|---|---|
| none (balanced) | 0.852 | 0.921 | 0.834 | 0.920 | 1.000 | 15,658 | 5,782 |
| `time_fit` | 0.923 | 0.769 | 0.809 | 0.907 | 1.000 | 17,988 | 6,712 |
| `spacing` | 0.845 | 0.933 | 0.822 | 0.924 | 1.000 | 16,760 | 5,510 |
| `student_walk` | 0.822 | 0.931 | 0.880 | 0.855 | 1.000 | 11,257 | 10,531 |
| `teacher_walk` | 0.796 | 0.925 | 0.743 | 0.975 | 1.000 | 24,198 | 1,792 |
| `home_study` | 0.852 | 0.921 | 0.834 | 0.920 | 1.000 | 15,658 | 5,782 |

- **Walking has a price that rises.** From the timetable that is best for teachers to the balanced one, every extra
  unit of teacher walking saves the groups about 2.1 units. From there to the one that is best for students, it saves
  only about 0.9 units. The other wishes change a little as well, so these are rough prices.
- **Self-study at home is free.** It is perfect in all six timetables.
- **Course spacing is nearly free, up to a point.** It stays above 0.92 unless good hours are favored.
- **Good hours are expensive.** Raising `time_fit` from 0.85 to 0.92 lowers `spacing` from 0.92 to 0.77.

## Limitations and next steps

- The schools are synthetic. Preferred hours and course pairs are drawn at random, so the prices in Q4 say something
  about these schools and not about a real one. Loading a public timetabling benchmark would be the next step.
- Rooms have no capacity, teachers are available all week, and a group always stays together.
- Q3 and Q4 use one large school, and Q4 shows the best timetables found, which are not proven to be optimal.
- The lowest start temperature that was tested won for every rule, so a lower one may be slightly better still.
- The solver is written in plain Python and evaluates every change from scratch. Updating only what a change affects
  would allow more proposals in the same time.
- In Q3 the computer slowed down during the long runs: 300 s gave only about 3 times as many proposals as 60 s. The
  rules took turns, so this affects all of them alike.

## References

This project applies and compares known techniques. The method is not new.

- Adaptive operator weights: S. Ropke, D. Pisinger, "An Adaptive Large Neighborhood Search Heuristic for the Pickup
  and Delivery Problem with Time Windows", Transportation Science 40(4), 2006.
- Dominance-based acceptance: K. I. Smith, R. M. Everson, J. E. Fieldsend, "Dominance Measures for Multi-Objective
  Simulated Annealing", IEEE Congress on Evolutionary Computation, 2004.
- Tabu search: F. Glover, "Tabu Search, Part I", ORSA Journal on Computing 1(3), 1989.
- Hypervolume: E. Zitzler, L. Thiele, "Multiobjective Optimization Using Evolutionary Algorithms: A Comparative Case
  Study", PPSN V, 1998.

License: [MIT](LICENSE)
