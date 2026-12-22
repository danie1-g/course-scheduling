# Experiments

The four questions of PLAN.md, section 2, answered with measured numbers. The raw and summarized numbers are in
`results/`, and `timetable experiment <name>` reruns each experiment (see the README for the commands).

All schools are synthetic. Parameters were tuned on three schools (`*_s0`) that are not used below. **Every timetable
behind these numbers passed the independent validator.** Two measures are used:

- *Hypervolume* rates a whole set of alternatives: the share of all conceivable quality levels (the unit cube of the
  five wishes) that at least one timetable in the set reaches.
- *Weighted score* rates the best single timetable: the mean of the five wishes.

Intervals are 95% bootstrap intervals of paired differences.

## Q1. How often does the simple greedy method fail, and does tabu search fix it?

Greedy placement gets stuck often; tabu search never did, and it is just as fast.

| School | Classes a week | Greedy failures | Tabu failures | Median time (tabu) |
|---|---|---|---|---|
| small | 162 | 19 of 100 | 0 of 100 | 0.02 s |
| medium | 324 | 45 of 100 | 0 of 100 | 0.05 s |
| large | 540 | 56 of 100 | 0 of 100 | 0.08 s |

![Failures and time of the first stage](../results/figures/q1_initial.png)

## Q2. Do adaptive operator weights beat fixed uniform weights?

Barely, and only if the temperature is right. Over 9 schools with 5 seeds each and 500,000 proposals per run:

| Start temperature | Hypervolume: adaptive minus uniform | Adaptive better in | Weighted score: adaptive minus uniform |
|---|---|---|---|
| 0.0009 (first tuning) | −0.0076 [−0.0137, −0.0017] | 16 of 45 | +0.0013 [−0.0015, +0.0041] |
| 0.00009 (final tuning) | +0.0092 [+0.0032, +0.0157] | 29 of 45 | +0.0017 [−0.0015, +0.0050] |

The experiment was run twice, because the first tuning had not tried low enough temperatures, and the sign changed.
Both settings have the same best temperature on the tuning schools. For the best single timetable there is no
measurable difference in either case. Adaptive weights are the default, but the evidence for them is weak.

![Operator weights over time](../results/figures/q2_weights.png)

The weights themselves are clear: swapping two rooms earns the highest weight, swapping two periods the lowest.

## Q3. Which acceptance rule is best under equal time?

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

![Quality against time for the three rules](../results/figures/q3_acceptance.png)

## Q4. What does each wish cost the others?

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

## Notes on the runs

- The lowest start temperature that was tested won for every rule, so a lower one may be slightly better still.
- In Q3 the computer slowed down during the long runs: 300 s gave only about 3 times as many proposals as 60 s. The
  rules took turns, so this affects all of them alike.
- Q3 and Q4 use one large school, and Q4 shows the best timetables found, which are not proven to be optimal.
