# course-scheduling

Finds weekly high-school timetables that never break a hard rule and shows the trade-offs between them. For
school timetablers.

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

**Wishes**, each measured from 0 to 1 (1 is perfect). The first five are used by default. Wishes can be switched
on and off, and new ones added (see [Choosing and adding wishes](#choosing-and-adding-wishes)).

| | |
|---|---|
| `time_fit` | Important courses are at their preferred hours. |
| `spacing` | Some pairs of courses are on different days, others back to back. |
| `student_walk` | Groups walk little between periods. |
| `teacher_walk` | Teachers walk little between their classes. |
| `home_study` | Self-study takes place in the group's own home room. |
| `daily_balance` | Off by default. Every group has about as many classes on each day. |
| `teacher_gaps` | Off by default. Teachers have few free periods between their classes of a day. |

**Solver**

1. *Find any valid timetable.* Classes are placed one by one. If a class fits nowhere, tabu search removes the few
   classes in its way and places them again later.
2. *Improve it.* The solver tries small changes (move a class, swap two classes, reorder a teacher's rooms), discards
   every change that breaks a hard rule, and sometimes accepts a slightly worse timetable (simulated annealing).
   Changes that have helped recently are tried more often. An archive keeps the best alternatives.

**Checking.** A separate package, [`src/validator`](src/validator/check.py), reads only the JSON files and checks
every rule again from scratch. It shares no code with the solver, and a test enforces that.

**Why it is built this way**

- *Valid first, then better.* The solver keeps the two goals apart. It first finds one timetable that keeps every
  rule, and afterwards takes only steps that keep every rule. So every timetable it holds or returns is valid, and
  the improvement never has to trade a broken rule against a wish.
- *Tabu search gets out of corners.* Placing classes one by one can end with classes that fit nowhere. Pushing out
  the few classes in the way and placing them later solves this. For a while, a pushed-out class may not return to
  the period it just left, so two classes cannot keep pushing each other out.
- *Sometimes worse, to become better.* Small changes alone soon reach a timetable that no single change improves,
  even if a better one is a few changes away. Accepting a slightly worse timetable now and then, less and less
  often as time runs out (simulated annealing), lets the search climb out of such dead ends.
- *A set of alternatives, not one answer.* The wishes cannot all be perfect at once, and how much each one matters
  is the school's decision. So the solver keeps up to 200 timetables that no other one beats in all wishes, and
  it divides its time between a balanced set of weights and one set that favors each wish. The user's weights
  then pick one timetable from this set.
- *Self-study is not searched.* Once the classes are placed, every idle group gets its home room, or the nearest
  free room. There are at least as many rooms as groups, so a free room always exists.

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

`view` also takes `--teacher T01` or `--room R01`, and writes PNG or HTML.

Run the tests, and the experiments that produce the numbers below (`--quick` runs a small smoke test instead):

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
seconds (`--seconds`) are not reproducible bit by bit.

### Choosing and adding wishes

[config/weights.yaml](config/weights.yaml) says which wishes are used and how much each one matters. Every wish
named there is used and the others are left out. The weights must be at least 0 and add up to 1:

```yaml
default: {time_fit: 0.2, spacing: 0.2, student_walk: 0.2, teacher_walk: 0.2, home_study: 0.2}
```

To use the two other built-in wishes as well, name them and share the weights again, for example:

```yaml
default: {time_fit: 0.15, spacing: 0.15, student_walk: 0.15, teacher_walk: 0.15, home_study: 0.1,
          daily_balance: 0.15, teacher_gaps: 0.15}
```

To add a wish of your own, for example "no class in the last period of the day":

1. Write a function in [src/timetabling/objectives.py](src/timetabling/objectives.py). It gets the timetable and
   `group_rooms`, the room of every group in every period with self-study included, and returns a number from 0
   to 1, where 1 means that the wish is met perfectly:

   ```python
   def free_last_period(timetable: Timetable, group_rooms: list[list[int]]) -> float:
       """Share of the days on which a group has no class in the last period."""
       n_periods = timetable.indexed.n_periods
       days = range(timetable.indexed.n_days)
       # group_event[g][slot] is the class of group g in that slot, or None for self-study.
       last = [events[d * n_periods + n_periods - 1] for events in timetable.group_event for d in days]
       return sum(event is None for event in last) / len(last)
   ```

2. Add it to `OBJECTIVES` at the end of the same file: `"free_last_period": free_last_period,`
3. Give it a weight in `config/weights.yaml`.
4. Work out its value for the tiny test school by hand (its week is drawn at the top of
   [tests/test_validator.py](tests/test_validator.py)) and add it to
   [tests/fixtures/tiny_expected.json](tests/fixtures/tiny_expected.json); the tests require one for every wish.

Everything else adapts by itself: the search, the archive, the sets of weights it divides its time between, the
hypervolume and `evaluate`. The validator needs no change, because a wish never makes a timetable invalid. A wish
that needs new data about the school, such as a teacher's free afternoon, also needs a new field in the instance
format ([docs/formats.md](docs/formats.md)) and in the generator.

## Results

All schools are synthetic, and the solver's parameters were tuned on separate schools. **Every timetable behind
these numbers passed the independent validator.**

**It always finds a valid timetable, and fast.** In 100 runs on each school size, the first stage never failed.

| School | Classes a week | Failures | Median time |
|---|---|---|---|
| small | 162 | 0 of 100 | 0.02 s |
| medium | 324 | 0 of 100 | 0.05 s |
| large | 540 | 0 of 100 | 0.08 s |

Without tabu search, placing the classes one by one gets stuck in 19, 45 and 56 of the 100 runs.

**It improves the timetable within a minute.** Default settings on the large school, means of 10 runs:

| Time | Weighted score of the best timetable | Hypervolume of all alternatives |
|---|---|---|
| 10 s | 0.805 | 0.366 |
| 60 s | 0.877 | 0.583 |
| 300 s | 0.900 | 0.686 |

The *weighted score* is the mean of the five wishes. The *hypervolume* rates the whole set of alternatives: the share
of all conceivable quality levels (the unit cube of the five wishes) that at least one returned timetable reaches.
By default the solver divides its time between six sets of weights, so that it offers good alternatives for each. If
you need only one timetable and are sure about the weights, `--accept single` gives a slightly better one (0.886
instead of 0.877 after 60 s).

**What each wish costs the others.** The best timetable for each set of weights on the large school, after 300 s. A
favored wish has weight 0.6 and the others 0.1; walks are weekly totals in units of the room coordinates.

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

- The schools are synthetic. Preferred hours and course pairs are drawn at random, so the prices above say something
  about these schools and not about a real one. Loading a public timetabling benchmark would be the next step.
- Rooms have no capacity, teachers are available all week, and a group always stays together.
- The quality numbers and prices come from one large school, and they describe the best timetables found, which are
  not proven to be optimal.
- The more wishes are used, the fewer timetables beat another one in all of them, so the archive tells fewer of
  them apart. Every wish in use is also computed again after every change, which slows each step. The results
  above use the five default wishes.
- The solver is written in plain Python and evaluates every change from scratch. Updating only what a change affects
  would allow more proposals in the same time.

## References

The problem, with its self-study periods and continuous wishes, and the two-stage solver come from this paper. This
repository is a new implementation on synthetic schools: some definitions were made precise or changed, and its
numbers cannot be compared with the paper's.

- H. Li, R. Sun, T. Gao, "Personalized High School Timetabling with Self-Study Arrangements by Adaptive
  Multi-Objective Neighborhood Optimization", SSRN preprint, 2024.
  [papers.ssrn.com/sol3/papers.cfm?abstract_id=4757706](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4757706)

The solver is built from these published techniques:

- Adaptive operator weights: S. Ropke, D. Pisinger, "An Adaptive Large Neighborhood Search Heuristic for the Pickup
  and Delivery Problem with Time Windows", Transportation Science 40(4), 2006.
- Dominance-based acceptance: K. I. Smith, R. M. Everson, J. E. Fieldsend, "Dominance Measures for Multi-Objective
  Simulated Annealing", IEEE Congress on Evolutionary Computation, 2004.
- Tabu search: F. Glover, "Tabu Search, Part I", ORSA Journal on Computing 1(3), 1989.
- Hypervolume: E. Zitzler, L. Thiele, "Multiobjective Optimization Using Evolutionary Algorithms: A Comparative Case
  Study", PPSN V, 1998.

License: [MIT](LICENSE)
