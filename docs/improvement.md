# Improvement analyses in Python

*Guide (experimental, #383). Held to by
[`test_improvement_api.py`](../tests/test_improvement_api.py), whose answers
are worked out by hand.*

Where a process loses time, why cases wait at one place, and what a stated
change would do to the cases observed. These are the analyses behind the MCP
server's tools of the same names ([`mcp_server.md`](mcp_server.md)), as
functions of `pm4py_ucm`:

| Question | Function | Returns |
|---|---|---|
| Where do time, cost and rework go? | `find_hotspots` | `Hotspots`, with a `HotspotRanking` per measure and its `HotspotPlace`s |
| Where are the late cases when the deadline passes? | `find_late_places` | `LatePlaces` |
| Why do cases wait between two activities? | `explain_waiting` | `WaitingExplanation`, with its `WaitingReason`s |
| What would a stated change do? | `estimate_change` | `Estimate` |
| Which of several changes is ahead? | `compare_changes` | `ChangeComparison`, with a `ProposalChoice` and its `ProposalOutcome`s |
| What might each step wait for? | `propose_dependencies` | a dictionary of candidates |

A change is stated with `CapWait`, `Faster` and `AtMostTimes`, what the steps
wait for with `Needs` and `Dependencies`, and a named set of changes with
`Proposal`.

**Experimental.** `pm4py_ucm.EXPERIMENTAL` lists these names. Until the trial
of #385, a name, an argument or a field of an answer may change in a minor
release; the changelog says so when it does, and a test holds the present
signatures.

Three kinds of statement are kept apart: what the log **shows**, what is
**computed from an assumption** that someone stated, and what has to be
**asked** of the people who do the work. No function recommends anything.

Runnable examples, with two exercises:
[`improvement_tutorial.ipynb`](../demo/improvement_tutorial.ipynb), on logs
of two and three cases and on the claims sample.

## 1. What every function takes and returns

- **The log** is a pandas table with PM4Py's column names
  (`case:concept:name`, `concept:name`, `time:timestamp`, and
  `start_timestamp` for an interval log), or a PM4Py `EventLog`, which is
  converted. `case_id_col` names another case column. The log given is never
  changed: an `EventLog` is converted from copies of its events.
- **Durations are in seconds**, given and returned. With `calendar` (a
  `BusinessCalendar`, or the dictionary a project stores), they are seconds of
  working time; a deadline of five working days of eight hours is
  `5 * 8 * 3600`. One exception: the `median_s`, `p90_s` and `total_s` of
  `explain_waiting` are always on the wall clock, where `calendar` only
  serves two of the reasons.
- **A number given must be one**: a missing value (`NaN`) or an infinite one,
  as an empty cell of a table of parameters gives, is refused with a
  `ValueError`.
- **Costs** are the sum of `cost_columns` for each event, in the log's own
  unit. An event with none of them set has no cost, which is not a cost of 0.
- **No number is rounded, and no file is written.** Rounding, paging and the
  choice of what to show belong to the interface that calls the function.
  This holds for the numeric fields. The sentences (`missing`, a reason's
  `finding`, `to_ask`) are in English, for a person, with figures rounded as
  one would say them; an interface that needs other words writes them from
  the numeric fields, such as a reason's `figures`.
- **What is unknown is not zero**: it is `None`, or a text that says what the
  log lacks. Each section below says where.
- The functions import neither Streamlit nor the MCP SDK.

## 2. `find_hotspots`

```python
hot = pm4py_ucm.find_hotspots(log, cost_columns=["FixedCost", "ResourceCost"])
for place in hot.rankings["waiting_time"].places[:3]:
    print(place.name, place.value / 86400, place.share, place.cases)
```

`Hotspots.rankings` has one `HotspotRanking` per measure, always all seven;
its `places` are `HotspotPlace`s, the largest total first:

| Measure | Unit | A place is | Its total |
|---|---|---|---|
| `waiting_time` | seconds | two activities, one right after the other | the waits between them |
| `service_time` | seconds | an activity | the time from start to end of its executions |
| `cost` | cost | an activity | the cost of its executions |
| `repetitions` | executions | an activity | its executions beyond the first in a case |
| `volume` | executions | an activity | its executions |
| `handover_delay` | seconds | two performers | the delay of the hand-overs between them |
| `performer_time` | seconds | a performer | the service time of the events it performed |

- Places are ranked by their **total**, since a long wait in few cases can
  matter less than a moderate one in all of them. `median` and `p90` are per
  occurrence, and `None` for a measure that is a count.
- A place's `share` is of its measure's `HotspotRanking.total`, the sum over the
  places of that measure. Measures are never added to one another, and a
  share of one says nothing about another.
- `occurrences` are executions, successions or hand-overs; `cases` are the
  distinct cases with at least one. For a repetition, `cases` perform the
  activity and `repeating_cases` repeat it.
- A measure that the log cannot give has no places, and `missing`
  says what it would take: start times for `service_time` and
  `performer_time`, a cost column, a column of performers. Hand-overs of
  which none has a delay that can be read are missing too; a delay measured
  as 0 is not.
- `overlaps` counts the occurrences where the next step began before this
  one ended. They waited for nothing and count as 0
  ([`metrics.md`](metrics.md) §3).
- `Hotspots.interval` is `False` for a log without start times. A wait then
  runs to the next completion and includes that step's work.
- `resource_attribute` is the column of performers (`org:role` by default).
  With `tree`, the process tree the model was mined from, hand-overs are
  counted along the replayed model, as `discover_handover` does; without it,
  between consecutive events. `ucm` adds to each place the `id` of the
  elements of that model.

## 3. `find_late_places`

```python
late = pm4py_ucm.find_late_places(log, 20 * 86400,
                                  final_activities=["Close Claim"])
```

For each finished case that lasts longer than `target_s`, the place where it
is at that moment: the activity under way, and the one begun first when
several are; when none is, two activities, the last one ended and the next
to begin. A step without a start time is not known to be under way. **It is
not where the time was lost**, which may be earlier. `LatePlaces.places` is a list of
`(place, cases)`, the most cases first.

A case is finished when it ends with one of `final_activities`; without them,
every case is. Unfinished cases are counted apart, with those already past
the deadline (`unfinished_late`), and have no place.

## 4. `explain_waiting`

```python
why = pm4py_ucm.explain_waiting(log, "Approve Funding", "Prepare for Funding",
                                calendar=cal)
for reason in why.reasons:
    print(reason.name, reason.verdict, reason.finding)
```

It takes the cases where `target` comes right after `source` (`ValueError`
when none does) and looks for the pattern that each usual reason would leave:

| Reason | Supported when |
|---|---|
| `calendar` | more of the wait is outside working hours than of any period (it needs `calendar`) |
| `batches` | the starts come in groups after quiet times, while the arrivals are even |
| `capacity` | a case waits longer when more cases are already waiting there |
| `performer` | the wait differs with who performs the next step |
| `case_attributes` | the wait differs with an attribute of the case, as recorded at its first event |

Each `WaitingReason` has a `verdict`: `supported`, `not_supported` (the log had
enough to show it, and does not) or `cannot_be_judged` (too few waits, a
missing column, a faint pattern). The thresholds are the constants at the top
of `pm4py_ucm/algo/waiting.py`; they ask for a large effect, since with
thousands of cases a tiny one is significant and explains nothing. `figures`
holds the numbers behind the verdict.

- **Supported is a pattern, not a proof.** A queue goes with long waits when a
  step lacks capacity, and also when something else holds every case. Each
  `finding` says what else would look the same.
- `to_ask` words what no log can tell: a rule, a third party, work that
  nobody recorded.
- Fewer than 30 cases that waited: nothing is judged. Without start times,
  nothing is judged either, since slow work would look like a queue.
- A case that waits here several times is judged on its first wait. The
  totals (`median_s`, `p90_s`, `total_s`, in wall-clock seconds) are over
  every wait, and are `None` when no wait can be read.

## 5. `estimate_change`

```python
from pm4py_ucm import CapWait, Dependencies, Needs

stated = Dependencies({"Fund": Needs(("Verify", "Authorize")),
                       "Verify": Needs(), "Authorize": Needs()},
                      confirmed_by="process owner")
est = pm4py_ucm.estimate_change(
    log, [CapWait("Verify", "Fund", 86400)], dependencies=stated,
    target_s=5 * 86400)
```

Arithmetic on the cases' own times, not a simulation. Each case's steps move
earlier, as far as what each step waits for allows, and everything else stays
as observed.

**The changes**, applied together:

| Change | Meaning |
|---|---|
| `CapWait(source, target, seconds)` | what the wait observed between the two, right after one another, has beyond `seconds` is cut |
| `Faster(activity, seconds=…)` or `share=…` | the activity takes that much less, or that share of its time less (0 to 1); it needs start times |
| `AtMostTimes(activities, times)` | each is performed at most `times` times in a case: 0 removes it, 1 removes its repetitions |

**What a step waits for is stated, never guessed.** `Dependencies.needs` maps
an activity to its `Needs`: the activities whose last execution must have
ended (`()` for a step that waits for nothing in the process) and, if any, a
time since the case began (`not_before_s`). An activity may be among its own
needs: an execution then waits for the one before it, and the first for the
others only. A need that a case did not perform is ignored there; a step
left with none waits for nothing in that case, and stays where it is. They
count only with
`confirmed_by`, the role of who said so (spaces alone are no role). `propose_dependencies(tree)` reads
candidates from a process tree for that person to confirm: the tree was mined
from the order of the events, which is not a reason.

**Every pair is (least, most).** Where a step has no confirmed dependency, has
no start time, or began before what it is said to need, the case is scheduled
twice, as early and as late as what is missing allows. The two are equal when
every case could be estimated.

| Field | Meaning |
|---|---|
| `cases` | a table with one row per case: its `outcome`, `before_s`, `saved_s`, `gain_least_s`, `gain_most_s`, what holds it (`step`, `held_by`), and more |
| `outcomes` | cases by outcome: `becomes_on_time`, `gains_still_late`, `gains_was_on_time`, `gains` (no target), `no_gain`, `bounded` (a range only), and those not evaluated: `unfinished`, `unreadable`, `endpoint_removed`, `circular` |
| `evaluated`, `untouched` | the cases every total is of; those of them that the change does not reach |
| `saved_s` | seconds cut at the steps changed |
| `gain_s` | seconds gained at the end of the cases: less than `saved_s` wherever something else holds a case |
| `late_before`, `becomes_on_time` | with `target_s`: cases surely late, and those that become on time |
| `held` | `(step, what it still waits for, cases)` |
| `unconfirmed`, `no_start`, `contradicted` | the activities behind a range: nothing confirmed, no start time, or a statement that the log contradicts |
| `removed`, `unpriced`, `cost_saved`, `cost_recorded` | executions removed and their recorded cost; `cost_saved` is `None` when some have no cost |
| `start_unknown`, `maybe_late` | cases whose first event has no start: they lasted at least `before_s` |

In a log with start times, a case whose first event has none began at an
unknown time, and is never counted as surely on time;
`starts_when_recorded=True` says that cases begin when their first event is
recorded. In a log without any start time, it is taken so: a case begins
with its first completion, `start_unknown` is 0, and a case can be counted
as on time.

## 6. `compare_changes`

```python
from pm4py_ucm import Faster, Proposal

choice = pm4py_ucm.compare_changes(log, [
    Proposal("quick check", (Faster("Verify", 2 * 86400),)),
    Proposal("quick approval", (Faster("Authorize", 2 * 86400),)),
], dependencies=stated, target_s=5 * 86400)
print(choice.observed.ahead)
```

Each proposal is estimated as above, and all of them together (`"all
together"`, unless `together=False`), **on the cases that can be evaluated in
every one** (`shared`): a proposal must not look better because its hard cases
dropped out. `estimates` keeps each proposal on its own cases.

- `measure` says what the choice rests on: `on_time` (cases brought within
  `target_s`) or, without a target, `gain` (seconds gained at the end).
- `observed` is a `ProposalChoice`: its `outcomes` are one `ProposalOutcome`
  per proposal, on the shared cases.
- `observed.ahead` names a proposal only when its least is above the most of
  every other, so whatever remains to be confirmed. It is empty otherwise, and
  `observed.tied` says when the figures are exact and equal. With no shared
  case (`shared` is 0) there is nothing to compare: none is ahead, and
  nothing is tied.
- `proposed` takes the candidates of `propose_dependencies`. `supposed` is
  then the choice if they were all true, which is not a finding, and `decides`
  lists the missing statements that alone keep the choice open: what to ask
  first.

## 7. What the figures do not show

- **Missing starts.** Without start times a wait holds the next step's work,
  no working time is ranked, and no reason for waiting is judged.
- **Parallel work.** Days saved at a step are not days gained at the end: a
  step moves only as far as everything it waits for allows.
- **Causes.** A hot spot is a place to look at, a supported reason is a
  pattern, and an estimate keeps everything else as observed: no queue forms
  or empties elsewhere, nobody works faster because a step went away, and
  quality is not looked at.
- **The cases that are not there.** An estimate is about the cases observed,
  not about those of next year.

## 8. Where else these are offered, and what comes next

The MCP server offers them rounded and paged, with the settings of a project
(its clock, cost columns, target and dependencies). Four have a tool of
their name: `find_hotspots`, `explain_waiting`, `estimate_change` and
`compare_changes`. `find_late_places` is part of the answer of the tool
`find_hotspots` when the project has a target, and the candidates of
`propose_dependencies` come with the answers of `estimate_change` and
`compare_changes`. The web app does not offer them yet (#384).

Not public yet, in `pm4py_ucm.algo`: `cohorts`, `periods`, `workload`,
`automation`, `redesign` and `change_picture`. They follow in #383, with the
shared project operations: the settings in effect, the cases chosen, and
where a result comes from.
