# Formulation: weekly high-school timetabling with self-study

This document is the complete specification of the problem and the solver. Code comments refer to the rule
names (H1–H6) and objective names used here.

The solver is assembled from published building blocks (section 6). It is an application and a comparison of
known techniques, not a new method, and nothing in this repo should claim otherwise.

---

## 1. The problem in plain language

A school week has 5 days with 8 periods each. Every class of students (a *group*) has a fixed curriculum:
some courses belong to one group, some electives are attended by two groups together. Each meeting of a
course needs one period and one room. When a group has no class, it still has to be somewhere, so it gets a
supervised *self-study* period in a room, ideally its own home room.

A timetable must never break a hard rule (nobody in two places at once, no room used twice, and so on).
Among timetables that keep all the rules, some are nicer than others: demanding subjects at good hours,
related subjects close together, little walking for students, little walking for teachers, self-study at
home. These wishes conflict. The clearest conflict: if every group stays in its home room, the teachers
walk all day; if every teacher stays in one room, the students walk all day.

## 2. Data

| Symbol | Code name | Meaning |
|---|---|---|
| D | `days` | days, 0..4 |
| P | `periods` | periods per day, 0..7 (`n_periods` = 8) |
| t = (d, p) | `slot` | a slot; 40 per week |
| G | `groups` | student groups; h(g) is the home room of group g |
| F | `teachers` | teachers |
| R | `rooms` | rooms with coordinates and a kind: `classroom` or `lab` |
| C | `courses` | courses; each has one teacher, a set of 1 or 2 groups, a number of weekly meetings, `needs_lab` |
| E | `events` | one event per meeting of each course |
| δ(r, r') | `distance` | Euclidean distance between two rooms; δ_max is the largest one |
| [a_c, b_c] | `window` | preferred periods of an *important* course c |
| Far, Close | `far_pairs`, `close_pairs` | unordered pairs of courses that share a group |

The *people* of an event are its groups and its teacher. Students are not modeled individually.

## 3. Decisions and hard rules

**Decision:** for each event e, a slot t(e) and a room r(e).

| Rule | Statement |
|---|---|
| **H1** No person clash | Two events in the same slot have no person in common (group or teacher). |
| **H2** Complete | Every event is placed exactly once. |
| **H3** No room clash | A room holds at most one event or one self-study group per slot. |
| **H4** Same course per day | A course meets at most `max_same_course_per_day` = 2 times on one day. |
| **H5** Daily load | A group has at most `max_group_periods` = 7 class periods per day; a teacher has at most `max_teacher_periods` = 6. |
| **H6** Room kind | A course with `needs_lab` meets in a lab; any other course meets in a classroom. |

### Self-study is derived, not searched

After all events are placed, each group g that is idle in slot t gets one self-study period in that slot. The
room is chosen by a fixed rule, group by group in id order: the home room h(g) if it is free, otherwise the
free room nearest to h(g) (ties: lowest room id). Any room kind is allowed. Self-study counts for H3 only.

**A room always exists if |R| ≥ |G|.** In slot t let n be the number of events. Each event keeps at least one
group busy, so at most |G| − n groups are idle, while |R| − n ≥ |G| − n rooms are free. The generator
guarantees |R| ≥ |G|, so deriving self-study can never fail. A property test checks this.

## 4. Objectives

Objectives, each in [0, 1], all maximized. 1 means the wish is met perfectly. Because they share the same
scale, no per-instance normalization is needed. Seven are implemented. `config/weights.yaml` chooses which ones
are used and how much each one matters; by default these are the first five, and every result in this
repository uses exactly these five. Let k be the number of objectives in use.

**`time_fit`: important courses at good hours.** For an event e of an important course c in period p, the
deviation is v(e) = max(0, a_c − p, p − b_c), and the worst possible deviation is
v_max(c) = max(a_c, (|P| − 1) − b_c). Over all events of important courses:

$$\text{time\_fit} = 1 - \operatorname{mean}_e \frac{v(e)}{v_{max}(c)}$$

**`spacing`: some courses apart, some together.** For an event e and another course B, gap(e, B) is the number
of periods strictly between e and the nearest meeting of B **on the same day**, or |P| − 1 if B does not meet
that day. So the gap ranges from 0 (back to back) to |P| − 1 (different days). For a pair (A, B), let M be the
events of the course with fewer weekly meetings (tie: lower id) and compare each of them with the other
course. Each such event contributes one term:

- far pair: gap / (|P| − 1), so different days are best;
- close pair: 1 − gap / (|P| − 1), so back to back is best and different days are worst.

`spacing` is the mean of all terms.

**`student_walk`: little walking for students.** Every group is in some room in every period (class or
self-study). Let W_G be the total distance walked between consecutive periods, over all groups and days:

$$\text{student\_walk} = 1 - \frac{W_G}{\delta_{max}\,|G|\,|D|\,(|P|-1)}$$

**`teacher_walk`: little walking for teachers.** For each teacher and day, take the rooms of that teacher's
events in time order, skipping free periods, and add up the distances between successive rooms. With W_F the
total over all teachers and days:

$$\text{teacher\_walk} = 1 - \frac{W_F}{\delta_{max}\,|E|}$$

**`home_study`: self-study at home.** The share of self-study periods that take place in the group's own home
room.

**`daily_balance`: the same load every day** (not used by default). For a group with daily class counts
n_1, …, n_|D|, the spread is max_d n_d − min_d n_d. The smallest possible spread m is 0 if the group's weekly
classes divide evenly by |D|, else 1, and the largest is the H5 limit L for groups. The group's term is
1 − (spread − m) / max(L − m, 1); `daily_balance` is the mean over all groups.

**`teacher_gaps`: few free periods between a teacher's classes** (not used by default). For every teacher and
day with n ≥ 2 classes, the gaps are the free periods between the first and the last class, at most |P| − n.
With the totals over all such teacher-days:

$$\text{teacher\_gaps} = 1 - \frac{\sum \text{gaps}}{\sum (|P| - n)}$$

Empty cases (no important course, no pairs, no self-study, no teacher-day with two classes) give 1.

**Dominance:** x dominates y if x is at least as good on all k objectives and strictly better on at least one.
**Weighted score:** score(x, w) = Σ w_i s_i(x), with w_i ≥ 0 and Σ w_i = 1 (`config/weights.yaml`).
**Quality of a set of timetables:** hypervolume with reference point (0, …, 0), i.e. the share of the unit
cube [0, 1]^k dominated by at least one member. Estimated with 100,000 fixed random points (seed 0), the same
points for every method, so comparisons are paired.

## 5. Solver

Two stages: first find any timetable that keeps the hard rules, then improve it while never leaving the
feasible region. All randomness comes from one `random.Random(seed)`.

### 5.1 Stage 1: a first feasible timetable

Put all events in a queue in random order. Repeat until the queue is empty (success) or `init_max_iterations`
= 20 · |E| is reached (failure):

1. Take the first event e from the queue.
2. For each of the 40 slots, build one option: a random free room of the right kind, or, if none is free, a
   random room of the right kind whose occupant must leave. The option's *ejection set* contains every event
   that clashes with e under H1 or H3 in that slot. If H4 or H5 would still be broken that day, add
   randomly chosen events of the same course (H4) or the same person (H5) on that day until they hold.
3. Pick an option according to the method, place e, and move the ejected events to the back of the queue.

| Method | Choice in step 3 |
|---|---|
| `greedy` | Only options with an empty ejection set, chosen at random. If there is none, e goes to the back of the queue. Stops early (failure) after a full pass over the queue without a placement. |
| `tabu` | The option with the smallest ejection set, ties at random. When an event is ejected from a slot, returning it to that slot is forbidden for `tabu_tenure` = 50 iterations. If every option is forbidden, e goes to the back of the queue. |

### 5.2 Stage 2: improvement with adaptive operator selection

```
x ← stage 1 result;  A ← {x}                       # A: archive of mutually non-dominated timetables
while budget left:
    j ← operator drawn with probability w_j
    x' ← operator j applied to x
    if x' breaks a hard rule: reward 0; continue
    if accept(x, x'):  x ← x'
        offer x' to A                              # keep if no member dominates or equals it; drop members it dominates
    reward for j: 3 if x' entered A, 1 if accepted and changed the objectives, else 0
    every `segment` = 2000 proposals: update w (below)
return A
```

**Operators.** Each proposes one small change; any proposal that breaks a hard rule is discarded.

| Operator | Change |
|---|---|
| `move` | A random event goes to a random slot and a random room. |
| `swap_slots` | Two random events exchange slots and keep their rooms. |
| `swap_rooms` | Two random events exchange rooms and keep their slots. |
| `swap_places` | Two random events exchange both slot and room. |
| `tidy_teacher_day` | For a random teacher and day with at least 2 events: keep the times and reassign the rooms these events use now so that the teacher's walk is shortest. Exact, by trying all orders (at most 6! = 720 because of H5). |

**Adaptive weights.** At the end of each segment, q_j = (total reward of j) / (proposals by j), scaled so that
Σ q_j = 1 (uniform if all are 0). Then w_j ← (1 − ρ) w_j + ρ q_j with ρ = 0.2, each w_j is raised to at least
0.05, and the weights are rescaled to sum to 1. Discarded proposals count as uses, so an operator that mostly
proposes impossible changes loses weight. The `uniform` setting switches this off (w_j = 0.2).
`adaptive` is the default because of question Q2 (`results/q2_summary.csv`), but the advantage is small and depends
on the temperature: with a start temperature of 0.0009 instead of 0.00009, `uniform` had the higher hypervolume.

**Archive.** At most `archive_max` = 200 members. When it is full, a random member leaves, but never one that is
the best member for any weight vector in the sweep list.

**Temperature.** T = T_start · (T_end / T_start)^progress, where progress is the used share of the iteration or
time budget (of the current segment of the sweep, for `sweep`).

**Three acceptance rules**, compared in the experiments. Everything else is shared.

| Rule | Energy change ΔE | Accept |
|---|---|---|
| `single` | score(x, w) − score(x', w) for the user's weights w | if ΔE ≤ 0, else with probability exp(−ΔE / T) |
| `sweep` | the same, but the budget is split evenly over a list of weight vectors (balanced, plus one per objective with weight 0.6 on it and 0.4 / (k − 1) on each of the others, which is 0.1 for k = 5). Each part starts from the archive member with the best score under its own vector | same |
| `dominance` | (number of members of A ∪ {x, x'} that dominate x' minus the number that dominate x) / (size of that set) | same |

Default: `sweep`, because users need a set of alternatives as well as one good timetable. Question Q3
(`results/q3_summary.csv`) supports it: `sweep` has the highest hypervolume under equal time, while `single` finds a
slightly better single timetable.

## 6. Building blocks and sources

- The problem and the two-stage solver: H. Li, R. Sun, T. Gao, "Personalized High School Timetabling with
  Self-Study Arrangements by Adaptive Multi-Objective Neighborhood Optimization", SSRN preprint, 2024,
  https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4757706. This specification makes its definitions
  precise and changes some of them.
- Adaptive operator weights: S. Ropke, D. Pisinger, "An Adaptive Large Neighborhood Search Heuristic for the
  Pickup and Delivery Problem with Time Windows", Transportation Science 40(4), 2006.
- Dominance-based acceptance: K. I. Smith, R. M. Everson, J. E. Fieldsend, "Dominance Measures for
  Multi-Objective Simulated Annealing", IEEE Congress on Evolutionary Computation, 2004.
- Tabu search: F. Glover, "Tabu Search, Part I", ORSA Journal on Computing 1(3), 1989.
- Hypervolume: E. Zitzler, L. Thiele, "Multiobjective Optimization Using Evolutionary Algorithms: A
  Comparative Case Study", PPSN V, 1998.

## 7. Parameters

All in `config/solver.yaml`. The starting values come from a quick sizing test and are tuned only on the
tuning instances (`*_s0`), never on the instances used for results.

The start temperatures were tuned with five values per acceptance rule and the highest mean hypervolume decided
(`results/tuning.csv`). The lowest value won for all three rules, so the best temperature may be lower still, but
for `single` and `sweep` the last step down changed little. The same value is best for `sweep` with `uniform`
operators, so question Q2 compares both settings at their best tested temperature.

| Parameter | Default |
|---|---|
| `max_same_course_per_day` / `max_group_periods` / `max_teacher_periods` | 2 / 7 / 6 (stored in the instance) |
| `init_max_iterations` / `tabu_tenure` | 20 · number of events / 50 |
| `segment` / `rho` / `min_weight` | 2000 / 0.2 / 0.05 |
| `reward_archive` / `reward_accept` | 3 / 1 |
| `T_start`, `T_end` for `single` and `sweep` | 0.00009, 0.0000009 (score units) |
| `T_start`, `T_end` for `dominance` | 0.0015, 0.000015 |
| `archive_max` | 200 |
| default budget | 500,000 proposals |

## 8. Simplifications

- Groups are indivisible, rooms have no capacity, and teachers are available all week.
- Preferences (windows, far and close pairs) are drawn at random by the generator; a real school would
  collect them with a questionnaire.
- Distances are straight lines between room coordinates.
