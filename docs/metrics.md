# Metric definitions (the semantic contract)

This document is the precise specification of every quantitative metric
`pm4py-ucm` computes from an event log: the activity, edge, process and
choice statistics shown in the performance overlays
([`algo/performance.py`](../pm4py_ucm/algo/performance.py)), the
family statistics reports
([`algo/discovery/families/stats.py`](../pm4py_ucm/algo/discovery/families/stats.py))
and the replay-based traversal counts
([`algo/traversal.py`](../pm4py_ucm/algo/traversal.py)). The per-case
dashboard metrics have their own contract, [`dashboards.md`](dashboards.md);
how to produce an overlay or a report is in
[`model_families.md`](model_families.md).

It is the *contract* the validation suite
([`tests/test_metric_validation.py`](../tests/test_metric_validation.py))
enforces: every definition below is pinned by a test with hand-computed
numbers and, where an external authority exists, reconciled against
pm4py. If you change a definition here, a test will change with it — on
purpose.

Notation: `n` is a count; a *case* is one process instance (trace); an
*event* is one activity execution; a *directly-follows pair* `(a, b)` is
an adjacency where `b` is the next event after `a` in the same case.

---

## 1. The log model

A log is a table with, per event:

| Column (default key)        | Meaning                                            |
|-----------------------------|----------------------------------------------------|
| `case:concept:name`         | case (trace) identifier                            |
| `concept:name`              | activity name                                      |
| `time:timestamp`            | **completion** timestamp of the event              |
| `start_timestamp` *(opt.)*  | **start** timestamp of the event                   |

Two log kinds follow from whether `start_timestamp` is present:

* **Interval log** — both `start_timestamp` and `time:timestamp` are
  present. Every event has a duration, so activity *service times* are
  defined and edge waiting is measured completion→**start**.
* **Single-timestamp log** — only `time:timestamp`. Events are
  instantaneous; service times are undefined (and omitted, never
  faked), and edge waiting is measured completion→**completion**.

Within a case, events are ordered by `time:timestamp`. The sort is
stable, so events of one case that share a timestamp keep their input
order (see [§7](#7-semantics-decisions)); apart from such ties, all
metrics are invariant to input row order — the computation sorts
internally.

Durations are reported in **seconds** throughout.

---

## 2. Activity metrics

Computed per distinct activity name.

| Metric                | Definition |
|-----------------------|------------|
| `frequency`           | number of events of this activity (executions). |
| `relative_frequency`  | `frequency / n_events` — share of all events (0..1). Sums to 1 across activities. |
| `case_coverage`       | number of *distinct cases* containing at least one such event. |
| `repeat_frequency`    | `frequency − case_coverage` = repeat executions (events beyond the first per case) — a **rework** indicator. |
| `mean/median/min/max/total/std/p90/p95_time` | **service time** = `completion − start`, aggregated over the activity's events that have a valid start (present and not after the event's own completion, as in [`util.timing`](../pm4py_ucm/util/timing.py)). **Interval logs only**; omitted entirely on single-timestamp logs, and for an activity none of whose events has a valid start. |
| `sojourn_mean/median/min/max/total/std/p90/p95_time` | **sojourn time** = `completion − previous event's completion` in the same case, aggregated over the activity's events. Defined on **any** timestamped log. |
| `traversal_frequency` | replay-based: how many times the *model* walks this activity — see [§9](#9-traversal-metrics-replay-on-the-model). Differs from `frequency` wherever the model over- or under-generalises. |

**Rework: three related numbers.** `repeat_frequency` above counts repeat
*executions* of an activity, so one case that redoes it five times adds
five. The dashboards measure rework per *case* instead
([`dashboards.md`](dashboards.md) §4), and the three are not
interchangeable:

| | Counts | Denominator |
|---|---|---|
| `repeat_frequency` (model overlay) | repeat executions | — (a count) |
| `actRepeats` (dashboard) | repeat executions per case, averaged | all cases; 0 for a case that skips the activity |
| `actRework` (dashboard) | cases that run the activity more than once | **cases that run it at all** |

So `actRework` answers "when this activity is performed, how often is it
redone?" and is comparable between a common activity and a rare one, while
`repeat_frequency / case_coverage` is the mean number of repeats among the
cases performing it — a different quantity whenever a case repeats more
than once. The process-level `rework` of [§4](#4-process-metrics-per-family-cell--sub-log)
is the share of cases in which *any* activity repeats.

All of these are measured on the log **as filtered**: when *Repeated
events* is on in the filter window's Cleaning tab (`collapse_repeats`,
#184), runs of one activity have already been collapsed to one event, so
the collapsed activities show no back-to-back repeats and their rework
counts only repeats separated by other activities (or, with a *within*
threshold, repeats further apart than it).

`std` is the **sample** standard deviation (`ddof = 1`) and is omitted
when the metric has fewer than two samples; `p90` / `p95` are the 90th /
95th percentiles by **linear interpolation** (numpy/pandas default).
These conventions apply to every time-aggregate in this document.

**First-event exclusion (sojourn).** A case's first event has no
predecessor, so it contributes no sojourn value. Consequently the number
of sojourn samples for an activity is
`frequency − (number of cases whose first event is that activity)`. This
identity is an enforced invariant.

Service time ≈ processing; sojourn ≈ waiting + processing attributed to
the activity (the time the case spent since its previous step). On a
single-timestamp log, sojourn is the only activity-level time available
and is the honest stand-in for "how long this step took".

Every metric in the table is an overlay metric
([`NODE_METRICS`](../pm4py_ucm/algo/performance.py)): any of them can be
selected for display, and all that the log supports are written to the
model as `perf_<metric>` metadata whatever the selection
([`model_families.md` §2](model_families.md#2-performance-overlays)).
`PerformanceStats` additionally carries the log-level
`start_activities` / `end_activities` distributions
([§4](#4-process-metrics-per-family-cell--sub-log)), which are not drawn
on the model.

---

## 3. Edge metrics (directly-follows pairs)

Computed per directly-follows pair `(a, b)` observed in the log.

> **These counts measure event *adjacency*, not flow.** On a model with
> concurrency or silent skips they do not conserve — an activity's
> outgoing edge can read a small fraction of the activity's own count,
> because the event that actually follows it belongs to a parallel
> branch. Use the **traversal metrics of [§9](#9-traversal-metrics-replay-on-the-model)**
> when you need numbers that add up.

| Metric                | Definition |
|-----------------------|------------|
| `frequency`           | number of times `b` directly follows `a` (across all cases). |
| `case_frequency`      | number of *distinct cases* in which `b` directly follows `a` at least once (`≤ frequency`). The gap `frequency − case_frequency` is rework on the handover. On the model: single-pair segments only ([§3.2](#32-aggregating-a-segment-over-several-pairs)). |
| `relative_frequency`  | `frequency / (n_events − n_cases)` — share of all directly-follows traversals. Sums to 1 across pairs. On the model: single-pair segments only. |
| `mean/median/min/max/total/std/p90/p95_time` | **waiting time** between the two events, aggregated over all occurrences of the pair. |
| `percentage`          | *(overlay only, on OR-fork branches)* this branch's share of its fork's outgoing traversals — see [§3.3](#33-branch-percentage). |
| `traversal_frequency`, `traversal_percentage` | replay-based — see [§9](#9-traversal-metrics-replay-on-the-model). |

**Waiting time depends on the log kind:**

* Interval log: `waiting = start(b) − completion(a)` — the idle gap
  between finishing `a` and starting `b`. **Excludes** `b`'s service
  time.
  When `b` has no valid start (missing, or after `b`'s own completion)
  that occurrence has no waiting sample: it still counts in `frequency`,
  and the time metrics are aggregated over the occurrences that have
  one (all absent if none has).
* Single-timestamp log: `waiting = completion(b) − completion(a)` —
  which necessarily **includes** `b`'s (unmeasurable) service time. This
  equals `b`'s sojourn value for that occurrence.

The frequency identity `Σ pair.frequency = n_events − n_cases` holds on
any log (every event except a case's first closes exactly one pair).

### 3.1 Segment attribution (how an edge maps to activity pairs)

On a UCM, an arc rarely connects two activities directly — it may pass
through routing bends, empty points, OR/AND forks and joins, and static
stubs into plug-in maps. Edge statistics are attributed by resolving
each arc to the **set** of activities reachable immediately *before* it
(walking backward through joins — all predecessor branches) and
immediately *after* it (walking forward through forks — all outgoing
branches), transparently following **static single-binding stubs** into
and out of their plug-in maps. Dynamic or multi-binding stubs stop the
walk (the mapping would be ambiguous).

The edge's statistics are then the aggregate of the directly-follows
pairs over `prevs × nexts`. This is what lets an OR-fork sitting right
after a join — the common decomposed case — still receive branch
statistics: its predecessor is the *set* of activities feeding the join.

### 3.2 Aggregating a segment over several pairs

When a segment spans more than one `(prev, next)` pair, the pair
statistics combine as:

* `frequency` — **summed** across the constituent pairs;
* `total_time` — **summed**;
* `mean_time` — **frequency-weighted** mean of the pair means
  (`Σ meanᵢ·freqᵢ / Σ freqᵢ`), *not* the arithmetic mean of the means;
* `min_time` / `max_time` — the minimum / maximum over the pairs;
* `median_time`, `std_time`, `p90_time`, `p95_time`, `case_frequency`
  and `relative_frequency` — **only kept when the segment is a single
  pair**. Medians, deviations and percentiles do not combine from
  summary statistics, and distinct cases cannot be added across pairs,
  so a multi-pair segment reports none of them rather than a wrong one.

One annotation is written per segment, on its first arc (the one leaving
the activity or the fork). An arc with no directly-follows evidence is
left unannotated unless a traversal count exists for it
([§9](#9-traversal-metrics-replay-on-the-model)) — which is the case for
a silent skip.

### 3.3 Branch percentage

On an arc leaving an OR-fork, `percentage` is the branch segment's
frequency divided by the sum of all the fork's branch segment
frequencies. Branch percentages of a fork sum to 1 (100%). Percentage is
undefined (and omitted) on arcs that do not leave an OR-fork.

### 3.4 AND-fork branches

Every case reaching an AND-fork runs **every** branch, but its
directly-follows pair lands on only one of them — whichever branch
happened to go first. Read literally, the branch counts would split the
fork's inflow (`8 + 197 = 205`) and contradict the branch activities'
own frequencies. So on an arc leaving an AND-fork, `frequency` (and
`case_frequency`, where present) is the fork's **inflow** — the sum over
its branch segments — on every branch. The waiting-time statistics stay
the branch's own.

---

## 4. Process metrics (per family cell / sub-log)

Computed per family cell in
[`compute_family_stats`](../pm4py_ucm/algo/discovery/families/stats.py);
the same definitions apply to a whole log viewed as one cell.

| Metric                     | Definition |
|----------------------------|------------|
| `n_cases`                  | distinct cases in the cell. |
| `coverage`                 | `n_cases / total cases in the family` (0..1). |
| `n_events`                 | events in the cell. |
| `n_activities`             | distinct activity names in the cell. |
| `events_per_case` (mean/median/min/max) | distribution of trace lengths. |
| `duration` (mean/median/min/max/**total**/std/p90/p95) | **case duration**, see below. |
| `rework` (`case_fraction`, `mean_repeats_per_case`) | share of cases with at least one repeated activity, and the mean per case of `Σ(count − 1)` repeat executions. |
| `start_activities` / `end_activities` | `{activity: n_cases}` — cases beginning / ending with each activity; values sum to `n_cases`. Ordered by timestamp when present, else by row order within the case. Match pm4py's `get_start_activities` / `get_end_activities`. |
| `variants`                 | behavioural variant counts + fitness, see [§5](#5-replay-metrics-variants-fitness-choices). |

**Case duration** = `latest completion − earliest start` within the
case:

* Interval log: `max(completion) − min(start_timestamp)` — the full
  wall-clock span including the first event's lead-in.
* Single-timestamp log: `max(completion) − min(completion)` (start
  defaults to completion), i.e. first-event → last-event span.
* An event whose start timestamp is missing, does not parse or lies after
  its own completion counts from its completion.

`duration.total` is the **sum** of case durations across the cell (added
because it is a headline figure for effort/throughput comparisons). Case
duration is **absent** (empty dict) when the log has no timestamps.

**This is the one definition of case duration in the package**, written
down in [`pm4py_ucm.util.timing`](../pm4py_ucm/util/timing.py). The
dashboards' `duration` metric ([`dashboards.md`](dashboards.md) §4) and
the partition advisor's duration effect size
([`model_families.md`](model_families.md)) use it too, as does the web
app's cycle-time log filter, and
`TestOneCaseDuration` holds the three to one another; the dashboards
store whole seconds, so their figure can differ by the rounding of two
timestamps. (Up to 0.9.0 the dashboards and the advisor measured first
to last *completion* on interval logs: 14.92 d against 15.07 d on the
claims sample.)

The single-timestamp case duration matches pm4py's
`get_all_case_durations` exactly (validated on the claims log, all
cases).

### 4.1 Reading a comparison between groups

Every figure that compares groups (two family members in Compare, the
members of a family report, performers in the Organisation view, a
segmented dashboard widget) is a summary of the cases in each group, and
means no more than those cases allow. Read three things beside it.

**How many cases.** Team A handled two cases that waited 9 h and 11 h;
team B handled ten that waited 2 h each. The means are 10 h and 2 h, a
ratio of five, and it rests on two cases: one more ordinary case in A
would move its mean by hours. The number of cases is shown with each
group (the *Cases* card in Compare, `n=` under each picture, the *Cases*
column in the Organisation tables, `n_cases` in the family report, the
tooltip of each bar or cell of a segmented dashboard widget); a family
leaves out groups below its minimum number of cases. When a side of
**Compare** has fewer cases than the project's *Smallest group* (*Filter
the log… › Privacy*, 5 unless changed), the view says so under its
figures, naming the side and its number of cases; it says nothing
otherwise.

**What kind of cases.** A's two cases may be the complex ones, sent to A
because A handles complex cases. The log records that they waited, not
why: a missing document, the client's own delay, a queue shared with
another team and a late timestamp all look the same. A difference between
groups is a place to look, not a finding about the people in them.

**Which clock.** A wait from Friday 16:00 to Monday 10:00 is 66 hours on
the wall clock and 2 working hours on a 09:00 to 17:00 weekday calendar
(§11.5). Compare groups on one clock, and name it when reporting:
**Compare** names the working clock under its figures when it is on.

A small group is also a privacy matter: a role held by two people, cut by
weekday and case type, can show one person's work
([`privacy.md`](privacy.md)).

---

## 5. Replay metrics (variants, fitness, choices)

These come from replaying each cell's sub-log on the cell's configured
process tree (the family skeleton with the cell's variants substituted),
via the concurrency-aware clustering
([`algo/discovery/variants/`](../pm4py_ucm/algo/discovery/variants/)).

| Metric                  | Definition |
|-------------------------|------------|
| `n_variants`            | number of **concurrency-aware** behavioural variants — traces differing only in the interleaving order inside a parallel block share a variant. |
| `n_sequence_variants`   | number of distinct activity **sequences** (the naive trace-variant count). Always `≥ n_variants`. |
| `fitness`               | fraction of cases in `[0, 1]` that replayed cleanly on the tree. `1 − fitness` is the noise share. |

**On dashboards.** The same clustering can be handed to
`build_fact_table(behaviour=…)`, which makes each case's behavioural
variant a segment axis and a filter ([`dashboards.md`](dashboards.md) §5).
The ids and their order are the clustering's own, so `v3` on a dashboard
is `v3` in the variants report; a case counted in `1 − fitness` has no
variant and is *missing* on that axis, not a segment of its own. This is
distinct from the dashboards' built-in `variant` axis, which ranks the
`n_sequence_variants` activity sequences.

**Choice metrics** (`FamilyChoice`) align OR-fork branch counts *across
cells*. The per-cell trees are anti-unified into the family skeleton
(control-flow only — resource variation does **not** split a fork), and
each cell's replay lands branch-traversal counts on the skeleton fork
identity, so "the choice after *Close Assessment*" is one comparable row
for every cell.

For each choice and each cell, `counts` is the per-branch traversal
count, or `None` when the cell never reaches the choice (distinct from a
zero — "not reached" ≠ "reached, never taken").

* **Outside-loop** fork: each conforming case picks exactly one branch,
  so the branch counts sum to the number of conforming cases reaching
  the fork (`≤ n_cases`).
* **Inside-loop** fork (`inside_loop = True`): the choice is evaluated
  once per loop iteration, so summed counts can **exceed** the case
  count.
* **Noise exclusion:** a non-conforming case (one that does not replay
  on the tree) contributes to **no** branch and lowers `fitness`; it
  never inflates a choice count.

`shared = True` marks a fork in the shared skeleton every cell can
reach; `shared = False` marks a fork living inside one variation-point
variant (only the covering cells have counts).

All variant/fitness/choice numbers are recoverable exactly from a log
generated by a known tree with fixed branch choices — this is how they
are validated ([§8](#8-validation)).

---

## 6. Aggregation-order guarantees

For any activity or pair time metric on any log:

```
min ≤ median ≤ max      and      min ≤ mean ≤ max
min ≤ p90 ≤ p95 ≤ max    and      std ≥ 0
total = mean × frequency   (to floating-point tolerance)
```

Frequency identities: `Σ activity.relative_frequency = 1`,
`Σ pair.relative_frequency = 1`, `repeat_frequency = frequency −
case_coverage`, and `case_frequency ≤ frequency`.

These are enforced invariants, not incidental.

---

## 7. Semantics decisions

Deliberate choices at the edges of the definitions. Each is pinned by a
test so a change is conscious. **These are the definitions most worth a
second opinion** — if any disagrees with how you (or a reviewer) expects
the metric to behave, change it here first and let the test follow.

| Situation | Decision | Rationale |
|-----------|----------|-----------|
| **The clock is the wall clock unless a calendar is set** (weekends, public holidays, shift/business hours) | Without a business calendar, all service, sojourn, waiting and case-duration times are **raw wall-clock** elapsed seconds: a gap spanning a weekend counts the full 48 h and more. With a calendar on the working clock (§11.5), they count working time. | Calendars are organisation- and locale-specific, so none is assumed. The wall-clock nature of the default is stated rather than implied. |
| **Overlapping activities on an interval log** (successor starts before predecessor completes) | The wait is `max(0, start(B) − completion(A))`, so **0**: the successor waited for nothing. A mean wait is over every transition measured, overlaps included as 0; it is not the mean among the transitions that did wait. How many of an edge's successions overlap is reported beside its statistics (`PerformanceStats.pair_overlaps`; `HandoverEdge.overlaps` and `HandoverNetwork.overlaps` for hand-offs), and the app says so where it shows a wait. | Until 0.10 the wait was reported negative, on the ground that the sign is information. It is, but averaged with real waits it made a delay look shorter than it is, with nothing to show why (reported by a user of a release candidate). The information is kept as a count instead of a sign. What overlaps is read from the two instants, whatever the clock the delay is counted on. Order is still by completion time, so of two overlapping activities the one that finishes first comes first. |
| **Invalid start on an interval log** (missing, unparseable, or after the event's own completion) | The event gives no service sample, and no waiting sample on the edge into it; it still counts in every frequency. An activity or edge without any valid sample shows no time metric (not a total of 0). | The same rule as the case start of [`util.timing`](../pm4py_ucm/util/timing.py) and the dashboards' service and waiting times. Up to 0.10.0a3 the overlay reported a start after completion as a **negative** service time, and an edge whose successors all lacked a start as `total_time` 0. |
| **Simultaneous (tied) timestamps** | The pair is still counted, in input row order (start timestamps do not break the tie). On a single-timestamp log the edge's wait is 0; on an interval log it is still `start(b) − completion(a)`, so it can be non-zero, and is 0 when B started before A completed (A completes at 10, B starts at 8 and completes at 10: A→B waits 0, and is counted as an overlap). | A real adjacency with no measurable gap; the log's own order is the only evidence of which came first. |
| **Single-event case** | Contributes to activity `frequency` and `case_coverage` but to no directly-follows pair. | It has no adjacency. |
| **Timezone-aware timestamps** | Supported; differences are computed in true elapsed seconds. | — |
| **First event of a case** | Excluded from sojourn (no predecessor). | Sojourn is defined relative to the previous event. |
| **Multi-pair segment median, std, percentiles, case frequency** | Dropped (reported absent); min and max are kept. | They cannot be combined from per-pair summaries without the raw samples ([§3.2](#32-aggregating-a-segment-over-several-pairs)). |
| **AND-fork branch frequency** | The fork's inflow on every branch, not the branch's own directly-follows count. | Each case runs every branch; the pair count only records which went first ([§3.4](#34-and-fork-branches)). |
| **Mixed int/float attribute values (partitioning)** | pandas dtype coercion may render `7` as `7.0`; this is a property of the frame, consistent across the vectorised and event-log paths. | Documented, not "fixed". |

---

## 8. Validation

The metrics are validated by four independent oracle strategies
([`tests/test_metric_validation.py`](../tests/test_metric_validation.py)):

1. **Hardened distinct-value oracle** — a hand-computed fixture where
   every aggregate (min, median, mean, max, total) is a *different*
   number, asserted to the exact second. This catches mean↔median and
   min↔max swaps, which a fixture with uniform timings cannot.
2. **Invariants** — the algebraic identities of §2, §3 and §6 checked
   on random logs.
3. **Metamorphic transforms** — duplicating cases scales counts/totals
   but not means/medians; shifting all timestamps is invariant; scaling
   time scales all durations; permuting rows and relabelling cases are
   invariant; concatenating disjoint logs is additive.
4. **Simulation ground truth** — logs generated from a known tree with
   fixed branch choices, loop counts and injected noise, so variant
   counts, fitness and per-branch choice counts are known by
   construction.

Where an external authority exists, the numbers are reconciled against
**pm4py**: directly-follows frequencies, performance-DFG waiting times
(mean/median/min/max/sum/**stdev**), start/end-activity distributions,
and case durations (including P90/P95/std) match `pm4py.discover_dfg`,
`pm4py.discovery.discover_performance_dfg`,
`pm4py.get_start_activities` / `get_end_activities` and
`pm4py.get_all_case_durations` (percentiles via `numpy.percentile`)
exactly — on the interval claims log
(`demo/ClaimsPaymentLog.xes`, 78k events) and on a large private
single-timestamp clinical log (617k events, 334 edges), once the
interval-vs-completion waiting semantics of §3 are accounted for. The
suite ships a pm4py differential test on a synthetic single-timestamp
log (skipped when pm4py is absent), so the reconciliation runs in CI
without any private data.

---

## 9. Traversal metrics (replay on the model)

Everything above counts **the log**: events, and pairs of events that
were adjacent in a trace. Those are the right definitions for what they
measure, but neither answers the question a reader actually asks of a
diagram — *how many cases go this way?* — and on a model with
concurrency the difference is not small.

### 9.1 Why the log-based counts don't conserve

A directly-follows pair `(a, b)` exists only when `b` immediately follows
`a` **in the trace**. Two structures break that:

* **Concurrency.** On a parallel block the activity that actually follows
  `a` is usually one from a *sibling* branch — a transition the model has
  no edge for. The traversal is counted nowhere, so `a`'s outgoing edge
  reads far less than `a` itself.
* **Silent skips.** A `tau` branch produces no event, so a choice whose
  alternative is "do nothing" has no pair to count on that side: the
  observable branch reports **100 %** no matter how rare it is.

Both were observed on a 258-case clinical log: an activity with 257
executions whose only outgoing edge read `40`; a fork with 197 inflow
whose choice split `25`/`4`; and a branch whose alternative is a silent
skip, reported at `100 %` where the true figure is `25 %` (64 of 258).

### 9.2 Definition

Traversal metrics count how often the log **walks the model**, by
replaying each case on the process tree the model was built from. A
process tree is block-structured, so a replay gives an exact count per
tree node, and the counts conserve by construction:

| Metric | Definition |
|--------|------------|
| `traversal_frequency` *(activities and edges)* | number of times the counted cases walk this element. A node inside a loop body counts once per iteration, including under **nested** loops — a loop entered `V` times whose body ran `D` times in total executes its `do` branch `D` times and its `redo` branch `D − V`. |
| `traversal_percentage` *(OR-fork branches)* | the branch's share of its fork's own traversals, rendered **with the base it divides** (`25% of 258`). |

Identities that hold by construction — each is asserted in
[`tests/test_traversal.py`](../tests/test_traversal.py):

* an activity's count equals the count on its incoming and on its
  outgoing edge;
* every branch of a **parallel** fork carries the fork's inflow (each
  case runs all of them);
* the branches of a **choice** sum to the fork's own count, so
  `traversal_percentage` over one fork sums to 100 %;
* a silent branch is counted like any other.

On a log whose cases all fit the tree, these counts are not merely
self-consistent: each activity's `traversal_frequency` equals the number
of times it was **actually observed**. That equality is checked against
both bundled sample logs and holds at every noise threshold.

Counts are attributed to model elements through provenance: every node
and connection the tree→UCM converter emits records the `id()` of the
subtree it came from. The counts are keyed by that subtree, so they
survive decomposition into plug-in maps (a stub carries the count of the
subtree it stands for).

### 9.3 Coverage — the number to report alongside

A trace only has an exact parse if it **fits** the tree, and a model
mined with a noise threshold deliberately discards infrequent behaviour.
Fit is therefore a property of *how much you simplified*, not of the
counting. On the clinical log above:

| `noise_threshold` | cases fitting exactly |
|---|---|
| 0.0 | 258 / 258 (100 %) |
| 0.1 | 191 / 258 (74 %) |
| 0.2 | 144 / 258 (56 %) |

Two strategies, selected by `repair`:

* **`repair=False`** — count only the cases that fit. Every number is a
  real observed case, but they describe the fitting sub-log alone and
  systematically under-report.
* **`repair=True`** *(default)* — additionally align each non-fitting
  case to its nearest path through the model and count that path.
  Coverage reaches the whole log. The trade-off is that a *repaired*
  path is counted rather than an observed one: for an activity the model
  treats as mandatory, alignment inserts the missing execution, so
  `traversal_frequency` can exceed the observed `frequency`. That gap is
  meaningful — it is how much the model over-claims.

`TraversalStats` reports `total_cases`, `fitting_cases`,
`repaired_cases` and `unexplained_cases` (the last three sum to the
first), `coverage` = (fitting + repaired) / total and `fitting_ratio` =
fitting / total, so a consumer can state what the numbers cover.
**`fitting_ratio` is the one to show a reader**; the web app puts it
under the model's metrics row and, below 70 %, points at the noise
threshold as the knob that changes it.

The counts themselves are `node_counts` (traversals per tree node — what
the overlay shows), `node_cases` (distinct cases walking the node at
least once) and `branch_counts` (per choice node, traversals per
branch; they sum to the choice's own `node_counts` entry).

### 9.4 Alignment is bounded

Alignment cost is not merely high, it is **unpredictable**: it follows the
model's loops and choices rather than the trace's length. On a real
2 455-case log the same model aligned a 12-event sequence in 0.05 s and a
10-event one in 26 s, so no length threshold makes it safe. Left
unbounded, that log's 893 non-fitting sequences projected to roughly ten
hours.

The repair phase is therefore bounded by wall clock —
`max_repair_seconds` overall (default 10 s) and
`max_repair_seconds_per_sequence` for any one sequence (default 1 s) —
and sequences are attempted in order of how many **cases** carry them, so
a budget that cannot cover everything is spent where it buys the most
coverage. Whatever is left unaligned is reported in
`unexplained_cases`; it is never silently attributed. Pass `None` to
either limit for the unbounded behaviour, or `repair=False` to skip
alignment entirely.

A third guard, `max_repair_sequences` (default 2 000), skips the repair
phase altogether when the log has more *distinct* non-fitting sequences
than that; `None` disables it. The shortfall is again visible as
`unexplained_cases`.

On that log the defaults bring the phase to about 10 s and lift coverage
from 51 % (fitting only) to 63 %. On the bundled samples the budget is
never reached — their alignments are milliseconds.

### 9.5 Cost

Traversal counts are a function of the *parse*, not of the trace, so the
work is deduplicated twice: once per distinct activity sequence (which is
what saves the replay itself) and again per concurrency-aware signature
(which is what the counts are keyed on) — `n_sequences` and
`n_signatures` on the result. On the clinical log, 258 cases reduce to
111 distinct sequences and 14 signatures. Alignment repair likewise runs
once per distinct non-fitting sequence. A caller that also clusters the
log into behavioural variants can replay once and pass the shared
`parses` table to `compute_traversal_stats`.

## 10. Hand-over of work (performer network)

`pm4py_ucm.discover_handover(log, resource_attribute, tree=…)` mines who
hands work to whom, how often, and with what delay. It is held to the
code by [`test_handover.py`](../tests/test_handover.py), on hand-computed
logs. Two decisions shape it (issue #161):

### 10.1 Performers

The performer of an event is the first set attribute in a priority list —
`org:resource`, then `org:role`, then `org:group` unless the caller names
others — the same rule that picks the UCM's components, so the network's
nodes are the model's components. An event with none of them set has no
performer.

### 10.2 Counted along the replayed model

A hand-off is **not** a directly-follows pair. Each case is replayed on the
process tree (§9) and the parse induces a partial order on the case's
events: a sequence orders its children, a parallel block leaves its
branches unordered, a loop chains its iterations (`do`, `redo`, `do`, …),
a chosen branch replaces its choice, and a silent branch is transparent.
A hand-off is counted on every **covering pair** of that order — exactly
the model edges the case walks. In `X -> (A || B) -> Y`, the trace
`X B A Y` hands work from X to A *and* to B, and from both to Y; the
consecutive-events definition would instead count B → A, an edge the
model does not have. Summed over performer pairs, the hand-offs on a model
edge therefore equal that edge's `traversal_frequency` (§9.2) among the
counted cases.

A non-fitting case is counted along its aligned path (§9.3, the same
`repaired_paths` the traversal counts use). An activity the alignment
inserted has no event and no performer: a pair touching it is reported as
**unattributed**, never guessed. A case with no aligned path (repair off,
budget exhausted) is **not counted** and reported as such.

`mode="trace"` gives the consecutive-events count instead, for comparison
with PM4Py's `discover_handover_of_work_network`; on a sequential model
the two modes agree.

### 10.3 Self-loops folded

A pair whose two events have the same performer is **not an edge**. It is
counted on the performer as work it **kept** (`PerformerStats.kept`), so
the diagram shows the organisation's boundaries and a node says how often
work stayed inside.

### 10.4 Delay

For each hand-off, the time from the handing event's completion to the
receiving event's **start** on an interval log (a `start_timestamp`
column), to its **completion** otherwise — the same convention as the
edge waiting times (§3). Per performer pair: mean, median, P90 (linear
interpolation, as pandas computes it), min and max, over the hand-offs
whose two timestamps are present. On a parallel block the receiving
branch can have started before the handing activity completed: that
hand-off has **no delay (0)**, and is counted in the edge's `overlaps`
(until 0.10 its delay was kept negative).

### 10.5 Coverage

`HandoverNetwork` carries `total_cases`, `fitting_cases`,
`repaired_cases`, `unexplained_cases`, the totals `handovers`, `kept` and
`unattributed`, and per performer its events, cases, hand-offs out and in.
Read the counts with the coverage, as for §9.3.

### 10.6 Per case

`HandoverNetwork.case_stats` holds, for every counted case, its hand-offs,
kept edges, distinct performers, and longest and total hand-over delay
(a receiver that started early counting as no delay, as on the edges). These are the dashboards' hand-over
columns and the `handover*` metrics; see
[`handover_dashboard.md`](handover_dashboard.md).

### 10.x Hover text on the model

Every element the overlay annotated shows its numbers on hover, in a
compact multi-line box built from the `perf_*` metadata (so the picture,
the `.jucm` and the exported dashboards agree). The order is the same
everywhere: name, counts, time, cost, who.

- **Activity**: executions, repeats (rework, when any) and cases; service
  time (sojourn time on a log without start timestamps) as mean, median,
  P90 and total; with cost columns, cost with the same four aggregates,
  labelled with the currency (`cost (CAD):`); then the **performer**
  line: the modal performer's share of the executions and the others
  (`Ann 83% (5 of 6) · 1 other: Bob 17%`; at most three named). The
  performer distribution is read from the sidebar's resource attribute
  (`annotate_performance(..., parameters={"resource_attribute": …})`;
  `None` looks for `org:resource`, `org:role`, `org:group`; `False` reads
  none) and written as `perf_performer` / `perf_other_performers`.
- **Arc**: traversals with the branch's share when it has one (or the
  directly-follows count and its share of the fork), then waiting time
  with the same four aggregates. An arc shared by several activity pairs
  combines their means and totals only, and the box says so; an arc with
  nothing before it (the path starts there) says it has no waiting time
  rather than nothing.
- **Fork**: the branches and how the cases split between them (OR-fork
  shares; an AND-fork notes every case takes every branch).
- **Component** (a performer's lane): its events and their share of the
  log, its cases, the activities it **owns** on the map and the ones it
  **also performs** elsewhere (named, up to three), and its cost and
  share of the log's cost — `perf_events` / `perf_cases` /
  `perf_activities` / `perf_cost` on the `ComponentRef`.
- **Stub** (and a plug-in's end point): the navigation ("click: Go to
  sub-map: …", "click: Back to parent map: …") is the last line of the
  same box; a static one as a sub-process — the activities inside
  (following nested static stubs), the cases entering (walked from the
  plug-in's start point to the first counted element), the service — else
  sojourn — time and the cost inside as totals and per entering case (sums
  of the plug-in's activities' totals, not a span); a dynamic one as its
  plug-ins and how the cases split between them.

With a scenario highlight on, the coverage line comes first. The app's
viewer draws the box itself (name in bold, categories in bold italic);
a downloaded SVG or a report shows the same text as the browser's plain
tooltip. The graph's own name, which browsers used to show wherever an
element had no text of its own, is no longer written into the SVG.

## 11. Cost (the log's own cost columns, or a cost model)

Stage 0 of cost analysis (issue #175) reads the costs an event log
already carries; stage 1 computes them from a cost model (§11.4). Held
to the code by [`test_cost.py`](../tests/test_cost.py) and
[`test_cost_model.py`](../tests/test_cost_model.py).

### 11.1 The cost of an event

The user names the log's **cost columns** (the web app proposes the
numeric columns whose name contains "cost" and lets the choice be
changed; `pm4py_ucm.algo.cost.detect_cost_columns`). An event's cost is
the **sum** of those columns on the event (`event_costs`). An event with
none of them set has **no cost**, never zero, so it leaves every
denominator below; a column that is set to 0 is a cost of 0.

### 11.2 Where it is aggregated

| Where | Metric | Definition |
|---|---|---|
| performance overlay (§2 style) | `cost_mean`, `cost_median`, `cost_min`, `cost_max`, `cost_std`, `cost_p90`, `cost_p95`, `cost_total` | the eight aggregates of the time metrics, over the costed executions of the activity, **event-weighted**; `std` is the sample standard deviation (absent below two executions); percentiles by linear interpolation |
| dashboards (§4 of `dashboards.md`) | `caseCost` | the sum of the case's costed events; no value for a case with none |
| dashboards | `actCost` | the sum of the activity's costed executions in the case, **case-weighted**; no value for a case that skips the activity |
| family statistics | `CellStats.cost` | the same eight aggregates of the cell's per-case cost, over the cases with a costed event; `FamilyStats.process_frame()` carries `cost_mean/median/p90/max/total` per cell |
| family statistics | `CellStats.activity[a]["cost_*"]` | the overlay's eight aggregates per execution of activity `a` within the cell (event-weighted), so the Compare view and the report can put an activity's cost in A against B |
| hand-over network (§10) | `HandoverEdge.cost`, `.cost_per_handover`, `PerformerStats.cost` | the cost of the work received (the receiving events' costs), that cost divided by the edge's hand-offs (what one hand-over pulls in; the picture colours by it, since the total only repeats the count), and the cost of a performer's own events |
| cost by performer (`cost_by`) | total, share, and the eight aggregates per event | per value of a performer attribute; share = the value's part of the log's total cost |

Costs are displayed with two decimals and thousands separators, followed
by the currency label the user gave (display only; the package never
converts currencies).

### 11.3 What this is not yet

Every stage of issue #175 is done (§11.4–§11.7).

### 11.4 The cost model (stage 1)

`pm4py_ucm.algo.cost_model.CostModel` computes a cost per event:

    cost(event) = fixed(activity) + rate(resource | role | default) × hours(event)

* **rate**: the event's own resource's hourly rate if it has one, else
  its role's, else the default rate, else 0 (IBM Process Mining's
  precedence). The resource and role are the event's own attributes
  (`org:resource` / `org:role` by default): each event is priced with the
  performer the log records for it, not with the single performer the
  model draws per activity, which is only the most frequent one.
* **fixed**: the activity's fixed cost per execution, or 0. Activities
  are named as the model shows them, after any rename.
* **hours**: the activity's *working time* when one is entered (the time
  someone actually spends on it, which replaces the measured time);
  otherwise end − start on an interval log, either around the clock or
  only the part inside the **working hours** (`WorkingHours`: one window
  a day on chosen weekdays, Monday to Friday 09:00–17:00 by default, on
  the log's clock or in a given time zone; no holidays); otherwise 0, so
  an event without a start time and without a working time costs its
  fixed part only. The model never guesses a duration from the time
  between events.
* **dates**: every row may carry a `valid_from` date. An event uses, for
  each of its keys, the latest row that started on or before the event
  (its start, else its completion); undated rows apply from the
  beginning.

`apply_cost_model` writes the result into the column `cost:model`, and the
aggregates of §11.2 read it like any cost column. *Where costs come
from* chooses the columns they read: the log's own (`log`), `cost:model`
alone (`model`), or both, summed per event (`both`). The model prices
the events before any filter and before the privacy step, so neither
changes what an event cost; a merged repeat (`collapse_repeats` with
`merge`) costs the sum of its parts.

`suggest_rates` reads rates back from a cost column: per resource, the
median of cost ÷ hours over its events that took at least a minute (60 s
included; hours counted as the model will count them); per role, the rate
most of the role's events carry, each event voting its resource's rate
(the lower one on a tie); and a resource row wherever one role the
resource works in, or a missing role, would price it differently. So
someone who works in two roles keeps their own rate in both, and the
suggested table prices the log it came from back. Names are matched in
one spelling (`pm4py_ucm.util.names.name_key`), the same in the rate
table, the suggested rates and the calendars per role and resource: a
whole number is its digits (42, `42.0` and `"42"` are one person), text
is kept as written (`"001"` and `"1"` are two), and a missing value
(`None`, `NaN`, `pd.NA`) names nobody, so the event falls back to its
role or the default. `check_cost_model`
compares the model with the log's columns: the events that agree within
0.01 or 1 % (whichever is larger), and the two totals. On the claims
sample, rates read back at 24/7 overstate the logged total about four
times (the simulator charged working hours only); with Monday to Friday
09:00–17:00 the totals agree within 0.1 %.

Every row may carry a start date, the default rate too. The **Cost
model…** window edits one undated default; dated defaults (from a rates
CSV) are shown under it and carried through Apply and *Save rates as CSV*
unchanged. The CSV writes every number exactly (the shortest text that
reads back as the same value; six significant digits had turned a fixed
cost of 12345.67 into 12345.70).

### 11.5 The business calendar and the working clock (stage 2)

`pm4py_ucm.util.timing.BusinessCalendar` says when work happens: working
ranges per weekday (`09:00-12:00, 13:00-17:00`; a weekday without one is
not worked), holidays (`first`, `last`, `name`, whole days, inclusive),
and a time zone (zoned timestamps are converted to it first; without one,
UTC; naive timestamps are taken as they are). `WorkingHours` (§11.4) is
its simplest case. Presets: Mon–Fri 09:00–17:00, the same with a lunch
break, Mon–Fri 24 h, every day 24 h. Public holidays come from the
`holidays` package (`public_holidays(country, region, years=…)`, observed
days included; `log_years` gives the years a log spans) and are kept as
ordinary dates, so a saved calendar does not change when the package is
updated; `merge_holidays` adds them without duplicating a day already
covered.

One primitive does the arithmetic: `calendar.clock(t)`, the working
seconds from a fixed Monday to `t`. Every duration the package measures
is the difference of two instants, so on the **working clock** it is the
difference of their `clock` values (an edge's wait where branches
overlap is 0 on either clock: see §3's table of decisions). Checked against a
minute-by-minute count in `tests/test_business_calendar.py`.

The working clock counts **elapsed** seconds spent inside working time.
Across a daylight-saving change of the calendar's time zone, the hour
skipped in spring is not worked and the hour repeated in autumn is worked
twice, so a calendar open every day 24 h measures exactly `end − start`
in any zone, and a night shift that spans the change is charged the hours
that really passed. (Before 0.10.0 the offset was dropped after the
conversion: in Paris the spring hour measured two and the autumn hour
none.) Naive timestamps carry no offset and are taken as wall-clock
readings, as before; zoned ones are the way to get exact hours across a
change. The minute-by-minute checks cover both changes. The correction is
counted from a fixed instant, so an instant's clock is the same alone or
in a batch (the start and the end of a duration are read separately).
Fractions of a second are kept: an always-open calendar measures exactly
`end − start`, 0.2 s included. Behind the privacy step's date shift the
calendar's holidays move with the dates (`util.privacy.translate_calendar`):
exact for the whole-log shift, a close approximation under a per-case
shift (docs/privacy.md).

Passing `calendar=` (or `parameters={"calendar": …}`) measures in working
time: the overlay's service, waiting and sojourn times
(`compute_performance_stats`, `annotate_performance`), case durations
(`case_durations`), the family statistics (`compute_family_stats`), the
hand-over delays (`discover_handover`), the performers' service time
(`performer_profile`) and every duration metric of the dashboards
(`build_fact_table(calendar=…)`: the `wdt` / `wsdt` buffers, computed in
Python so the browser does no calendar arithmetic, with the JavaScript
engine held to the Python one in `tests/test_dashboards_working_clock.py`). The results say which clock they used
(`PerformanceStats.clock`, `FamilyStats.clock`, `HandoverNetwork.clock`),
and working durations are written in hours with their unit, `work-h`
(`26.5 work-h`), never in days: a working day is not 24 hours. The
heat-map reads that unit back.

A cost model with `"hours": "calendar"` charges only the calendar's
working time; `"24/7"` charges every hour (§11.4). The time-window and
cycle-time filters stay on calendar dates and wall-clock durations.

### 11.6 Calendars per role and resource

A business calendar may also name calendars of its own for roles and
resources (`shifts`: a weekly pattern each, written on one line such as
`Mon–Fri 07:00-15:00; Sat 08:00-12:00` or `Every day 19:00-24:00,
00:00-07:00`, and whether its people are off on the holidays) and say who
follows which (`assign`: `[role | resource, name, calendar]`, read from
`org:role` / `org:resource`). An event follows its **resource's**
calendar, else its **role's**, else the process calendar, as rates do
(§11.4).

Only an event's **own time** moves to its performer's calendar: its
service time (start to completion) in the overlay, the family
statistics, *Performers at a glance* and the dashboards (a third buffer,
`wsvc`, present only then), and the hours a cost model charges.
**Waiting, sojourn, hand-over and case durations stay on the process
calendar**: they are the process's time, not one person's, and an
interval between two people's events has no single person's calendar. So
on the working clock, service plus waiting need not add up to the
sojourn when performers follow other calendars.

The holidays are one list. `process_holidays=False` keeps the process
running through them (a hospital), while the calendars marked off on the
holidays still lose those days; a calendar that works on them ignores the
list. `shifts_to_csv` / `shifts_from_csv` save and load the calendars
and the assignments as one CSV (`kind,name,calendar,working_time,
holidays`). Behind the Privacy step the assignments are translated to the
pseudonyms (`pm4py_ucm.util.privacy.translate_calendar`), in the app, in
shared bundles and in the exported script. Checked by hand in
`tests/test_role_calendars.py`.

### 11.7 Cost along the model and per scenario

**Branches.** On the arcs leaving a choice, a parallel fork or a loop,
three edge metrics price the work on that branch:

- `cost_branch_case`, the cost of the branch per case that took it
  (per **round** on a loop's redo path, written with the rounds per
  looping case: `100.00 per round · 1.5 rounds`);
- `cost_branch_total`, the cost of the branch;
- `cost_branch_share`, that cost as a share of the log's cost.

A branch is the child subtree of the fork's node in the process tree the
model was built from. Its cost is the cost of the log's events of the
activities in it (the activities' `cost_total`); an activity that appears
at several leaves is shared out by their traversal counts. The cases that
took the branch and a loop's rounds come from the replay
(`node_cases` / `node_counts`), so the metrics need the replay and costs,
and are absent without either (`COST_EDGE_METRICS`, a subset of
`TRAVERSAL_METRICS`). A cost of zero is a cost (§11.1): on a log whose
costs are all 0, every branch has a total and a per-case cost of 0, and
only the share, 0 of 0, is left out.

Only the work **on** the branch counts, not what its cases did elsewhere:
the branches of one choice can then be compared fairly, and they add up
without counting anything twice. The events of a non-fitting case that
the model has no place for are in no branch, so the shares of a fork's
branches need not reach the share of everything after it. A parallel
branch is marked `∥`: every case takes each one, so its figures are a
share of the work, not an alternative. The metadata hold plain numbers,
which the heat-map colours on the brown cost ramp.

**Scenarios.** A synthesized scenario is one behavioural variant, a
whole way through the process, so its cost is the **whole** cost of its
cases (`pm4py_ucm.algo.cost.scenario_costs`): cases, total, cost per
case, share of the log's cost, and the cost per case of each activity.
`compare_scenario_costs(a, b)` gives B − A per case, relative to A, and
the activities that make the difference (only in A, only in B, or in
both and cheaper in one), largest first, the rest folded into one row so
the rows add up to the difference. The Scenarios view's Simulation tab
shows both: a line per scenario in *Coverage*, A against B in *Compare*;
the exported script writes them as `scenario_costs.csv` and, comparing
two scenarios, `simulation_compare_costs.csv`.
Checked by hand in `tests/test_cost_along_model.py`.

## 12. Authorisation (who may do what, against who did it)

Issue #349. `pm4py_ucm.algo.authorisation` checks every event against a
table of **permissions**: rows `(activity, kind, name, permitted)`, with
`kind` `role` or `resource` and `permitted` the row's box, and the list of
the activities the table **checks**. As plain data (the project's
`permissions`): `{"rows": [[activity, kind, name, permitted], …],
"checked": [activity, …]}`. `checked` holds every activity in the table,
ticked or not, and stays when the last row of an activity goes; a dict
written before it existed checks the activities of its rows, and a row of
three elements is permitted. The table travels as a CSV with the columns
`activity,kind,name,permitted` (a CSV without `permitted` permits every
row; a line with an activity and neither kind nor name checks it with no
one permitted). Held to the code by
[`test_authorisation.py`](../tests/test_authorisation.py).

### 12.1 The status of an event

| Status | When |
|---|---|
| **permitted** | its role (`org:role`) has a ticked row for its activity, **or** its resource (`org:resource`) has one: a resource row *adds* a permission beside the roles |
| **unchecked** | its activity is not in the table (or it has no activity): it is not checked, never a violation |
| **undetermined** | its activity is checked, it has no role, and its resource has no ticked row for the activity: counted on its own, not a violation |
| **violation** | otherwise: it has a role, and neither that role nor its resource is permitted |

An **unticked** row grants nothing: it lists a role or a resource as not
permitted and keeps its activity checked. Another ticked row can still
permit one of its events (the event's resource beside its role); the
violations among its events are counted again as `exceptions` (the
exceptions the table names). An
activity checked with no ticked row at all makes every event of it with a
role a violation.

A resource seen with several roles is judged **event by event**, by the
role recorded on that event. On a log without a role column every event
is judged by its resource alone (and is undetermined when its resource
has no ticked row); the result's `notes` say so. Names are compared as
the cost model's are (`util.names.name_key`: `42`, `42.0` and `"42"` are
one person, `"001"` and `"1"` two); activities **exactly as written**,
after any rename (`" Approve "` and `"Approve"` are two activities, in
the table, the CSV and the log alike).

### 12.2 What is reported

`check_authorisation(log, permissions)` returns an `AuthorisationResult`:
every event with its status (`events`), the violating ones
(`violations`), and the summaries over the **checked** events (those not
unchecked): `by_activity` (events, violations, undetermined, share =
violations ÷ events, the permitted roles and resources), `by_role`,
`by_resource` (a missing value is `(none)`), and `by_case` (the cases
with at least one violation, with their events and the activities
concerned). `counts` holds `events`, `checked`, `permitted`,
`violations`, `exceptions`, `undetermined`, `unchecked`, `cases` and
`cases_with_violation`; `violation_share` = violations ÷ checked events,
`case_share` = cases with a violation ÷ cases. `determinate` is false
when no event could be judged (nothing checked, or every checked event
undetermined): no violation then says nothing, and the app shows a
warning, not a success.

### 12.3 Suggested permissions

`suggest_permissions(log, threshold=0.05)` lists, for each activity,
**every** role (or, with `kind="resource"`, every resource) that performs
it, and ticks those that perform at least `threshold` of its events, the
events without a value included in the denominator
(`performer_shares` gives the shares). Below the threshold a pair is
listed unticked: an exception, whose events the check reports as
violations. 5 % ticks every role that does the work as a matter of course
and leaves the odd exception unticked, which is what the check is there
to show. A log therefore does **not** pass its own suggestion in general:
20 Clerk events and one Manager event of an activity give the Manager
1/21 < 5 %, an unticked row and one violation.

### 12.4 Behind the privacy step

The permissions are typed against the real names; the log behind the
privacy step names pseudonyms. `util.privacy.translate_permissions`
translates a name on a **protected** column (the columns
`pseudonymise` protected, `mapping.attrs["protected"]`, an empty one
included) **only** through the mapping: a name the mapping does not hold
is someone the log does not have, and its row is left out, never kept
under its own name (a real `Resource 1` would otherwise grant whoever got
that pseudonym, and an original name would be written beside protected
data). Its activity stays checked. The lookup uses each original's name
as typed (`mapping.attrs["name_keys"]`: 42.0 in a numeric column is
`"42"`); a name several originals share (42 and `"42"`) grants all their
pseudonyms; without that note (a mapping read back from a file) the text
`"42.0"` is also `"42"`. Names on a column the step left alone pass
unchanged. The same rule makes the Organisation tab, the exported script
and the protected bundle agree; the bundle also records how many rows it
left out (`left_out`), which its recipient is told.

### 12.5 Where it shows

The Organisation view's *Authorisation* tab (on the log the views show:
after the filters, and behind the privacy step with the permissions
translated to the pseudonyms), the *Authorisation…* window (the table
with its *Permitted* box and the read-only *Share* of each row, *Suggest*,
a CSV, and a preview on the whole log counting the violations, the listed
exceptions and the activities not checked), the project (`permissions`),
and the exported script (`PERMISSIONS`, `run_authorisation`). Not built
yet: a mark on the model's activities, a dashboard metric, and
**separation of duties** (two activities of one case that one person must
not both perform), the natural next rule.
