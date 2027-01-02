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
| Does a gap between two groups hold for each kind of case? | `compare_cohorts` | `CohortComparison`, with a `CohortGap` per value and its two `CohortSide`s |
| What changed since a date? | `compare_periods` | `PeriodComparison`, with two `PeriodSummary`s, its `PeriodStepChange`s and `PeriodMixChange`s |
| When does work pile up, and for whom? | `analyse_workload` | `Workload`, with a `WorkloadSeries` per role and its `WorkloadPeriod`s |
| Which activities are worth studying for automation? | `screen_automation` | `AutomationScreening`, with its `AutomationCandidate`s and their `AutomationTrait`s |
| Does a changed model keep the routes required, and none forbidden? | `check_redesign`, `find_route` | `RedesignCheck` with its `RouteRuleResult`s; `RouteFound` |
| How to show a change to people? | `draw_change_picture` | `ChangePicture`, with its two `ChangePictureCase`s |
| What to hand to someone who approves a change? | `make_decision_record`, `read_decision_record`, `decision_record_changes`, `log_fingerprint` | `DecisionRecord`: JSON with a version, and a page to read |

A change is stated with `CapWait`, `Faster` and `AtMostTimes`, what the steps
wait for with `Needs` and `Dependencies`, a named set of changes with
`Proposal`, and a decision about a route with `RouteRule`. The cases of a
group are chosen with `cases_with`, `case_values`, `cases_by_value` and
`cases_without_value`, and `busiest_periods` reads a `WorkloadSeries`.

**Experimental.** `pm4py_ucm.EXPERIMENTAL` lists these names. Until the trial
of #385, a name, an argument or a field of an answer may change in a minor
release; the changelog says so when it does, and a test holds the present
signatures.

Three kinds of statement are kept apart: what the log **shows**, what is
**computed from an assumption** that someone stated, and what has to be
**asked** of the people who do the work. No function recommends anything.

Runnable examples, with two exercises:
[`improvement_tutorial.ipynb`](../demo/improvement_tutorial.ipynb), on logs
of two and three cases and on the claims sample. Tests with answers worked
out by hand:
[`test_improvement_api.py`](../tests/test_improvement_api.py),
[`test_improvement_api_more.py`](../tests/test_improvement_api_more.py) and,
for the record, [`test_decision_record.py`](../tests/test_decision_record.py).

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
several are (by the recorded times: working time puts a weekend at one
instant); when none is, two activities, the last one ended and the next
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

## 7. `compare_cohorts`

```python
again = pm4py_ucm.cases_with(log, "Close Assessment_Human", times=2)
once = set(log["case:concept:name"].astype(str)) - set(again)
got = pm4py_ucm.compare_cohorts(log, once, again, by="Product_Group",
                                cost_columns=["FixedCost", "ResourceCost"])
```

Two groups of cases, `a` and `b`, given by their case ids: medians of the
case duration, costs per case, and with `by` the same within each value of a
case attribute. A gap overall can come from the mix of cases alone: cases
that loop may be slower only because the loop is taken by a slow kind of
case.

- The groups must not share a case. Case ids are compared as text; two that
  read the same are refused. A case of neither group is in no figure.
- `overall` is a `CohortGap`, and `within` has one per value of `by`, the
  most frequent first. Its sides `a` and `b` are `CohortSide`s: `cases`,
  `measured` (those with a readable duration, which `median_s` is over) and
  `cost_per_case` (the total cost over all the cases of the side; `None`
  when none has a price, with `priced` the cases that have one).
- `b_minus_a_s` and `b_minus_a_cost` are `None` when a side has no figure.
  `direction` is 1, -1 or 0, where a gap below 5 % of the smaller median is
  none. `comparable` says whether both sides have enough measured cases.
- `verdict`, with `by`: `persists`, `reverses` or `disappears` in every value
  that can be compared, `varies`, `no_gap` (none overall), or
  `cannot_be_judged`. **That a gap persists says that this attribute does
  not explain it, and no more**: another one, or something the log lacks,
  still may.
- `without_value` counts the cases of either group without a value of `by`.

To choose the cases: `cases_with(log, activity, times=1)` gives those that
perform an activity at least so many times. `case_values(log, attribute)`
gives each case's value, in the groups that are compared (ranges for a
number with many values, *Other* for rare ones, one spelling of a value);
`cases_by_value` and `cases_without_value` turn it into groups of case ids.
A case without a value is in no group.

## 8. `compare_periods`

```python
got = pm4py_ucm.compare_periods(log, "2026-03-01", target_s=20 * 86400,
                                final_activities=["Close Claim"])
print(got.before.median_s, got.after.median_s, got.verdict, got.already)
```

Each case is in the period in which it **started**: before `change` (from
`since`, if given) or from it on.

- **Cases not finished yet** are not left out, which would make any recent
  period look fast. A case still open lasts *at least* as long as it was
  seen (the Kaplan-Meier estimate), and so does a case of the earlier period
  still open at the change. `PeriodSummary.open` counts them, and `across`
  those of the earlier period that both ways of working may have handled.
- `median_s` is `None` when less than half of the cases are known to have
  ended; `within_target` (a share of the period's cases) when no case was
  followed as long as `target_s`.
- `verdict` is `longer`, `shorter`, `no_clear_difference` or
  `cannot_be_judged` (fewer than 30 cases in a period), and `p` the
  probability that chance alone gives as much. `already` is the same
  comparison between the two halves of the earlier period: something may
  have been moving before the date.
- `steps` has a `PeriodStepChange` for each wait (`kind` `wait`, two
  activities), each activity's work (`work`) and the share of cases that
  perform it (`share`): `before` and `after` are medians in seconds, or
  shares, on the first time in each case, and `n` the cases measured.
- `interval` is `False` for a log without start times, and for one whose
  start column has nothing readable: a wait then includes the work of the
  step that follows, and no `work` is listed.
- `mix` lists the attributes whose mix of cases changed (`PeriodMixChange`),
  of the `attributes` looked at: the cases themselves may be of other kinds.
- `per_week` is the cases started per week observed: from `since` (without
  it, from the first case started) to `change`, and from `change` to the
  last event of the log, whether or not a case started near either end.
- With `calendar`, the work of a step is counted on the calendar of who did
  it (a shift of a role or a resource), as in `find_hotspots`; waits and
  case durations on that of the process.
- **A difference in time is not the effect of what happened on that date.**

## 9. `analyse_workload`

```python
work = pm4py_ucm.analyse_workload(log, by="org:role", every="week")
for week in pm4py_ucm.busiest_periods(work.loads[0], 3):
    print(week.begins, week.arrived, week.started, week.waiting)
```

An event is a piece of work. It *arrives* when the step before it in its
case ends (the first of a case, when it starts), *starts*, and *ends*.
`Workload.loads` has a `WorkloadSeries` for each value of `by` (each
activity with `by=None`), the most work waiting at its peak first.

- A `WorkloadPeriod` counts what `arrived`, `started` and `ended` in it, and
  what was `waiting` and `in_progress` **at its end**; `work_s` is the
  recorded work that ended in it, and `performers` the distinct performers
  (column `performer`) with such work.
- `every` is `day`, `week` or `month`, chosen from the length of the log by
  default. Periods are those of the wall clock in `timezone`; with
  `calendar`, waits and work are in working time.
- `trend` says whether the work waiting `grows`, `falls` or is `steady`, and
  `cannot_be_judged` with fewer than eight periods.
- **A log only has the work that was done.** What was still waiting when it
  stops is not in it: from `unsure_from` on, the periods may show less
  waiting than there was.
- Without start times, waiting includes the work, nothing is in progress,
  and `work_s` is `None` (`Workload.interval` is `False`).
- In a log that has start times, an event without a readable one has no
  measured wait and no measured work: it counts as waiting until its end,
  `untimed` says how many there are (in a period, and in the series) and
  `waiting_untimed` how many of those waiting at the end of a period, the
  waits are those of the other events, and `work_s` is `None` for a period
  in which one ended. Unknown, not zero.
- The work of a role is what its members did here, not all that they are
  employed for: this says when work piles up, not how busy people are.

## 10. `screen_automation`

```python
got = pm4py_ucm.screen_automation(log, cost_columns=["FixedCost"])
for c in got.candidates[:5]:
    print(c.activity, {t.name: t.verdict for t in c.traits})
```

For each activity performed 30 times or more, what the log shows for and
against studying its automation. **There is no score**: a frequent activity
that takes a second has nothing to give, and a sum would hide that.

| Trait | Its `value` | For |
|---|---|---|
| `volume` | its executions per case of the log | performed often |
| `effort` | its share of the recorded work | much of the work |
| `regularity` | the spread of its duration: the interquartile range over the median | always as long |
| `repetition` | the share of its cases that do it again | never done again |
| `next_step` | the share of its executions that the most frequent next step follows (the end of a case is one) | always the same |

- A verdict is `for`, `against`, `neither` or `cannot_be_judged`; the limits
  are the constants of `pm4py_ucm/algo/automation.py`.
- `total_s` and `share_of_work` (of `AutomationScreening.work_s`) are over
  the executions with a readable start, `timed` of them;
  `AutomationScreening.untimed` counts the others in the whole log. The
  total is then the least that the activity takes. Its share is of the
  *recorded* work, not of all the work: untimed executions of the activity
  can only raise it, those of other activities can only lower it, and the
  `effort` verdict is `cannot_be_judged` where they could reverse it.
  `median_s` and the regularity need 30 timed executions. All are `None` without start times, and `cost` without a cost
  column.
- Two different case ids that are the same once written as text, such as
  the number 1 and the text "1", are refused here and by `cases_with` and
  `case_values`, as by `compare_cohorts`.
  `instant` marks work so short that it may be automatic already.
- `rare` lists the activities performed too few times to be judged.
- What decides more often is not in a log: judgement, paper, exceptions
  settled by telephone. `pm4py_ucm.algo.automation.TO_ASK` words it.

## 11. `check_redesign` and `find_route`

```python
from pm4py_ucm import RouteRule

rules = [RouteRule("approved unchecked", "forbidden", ("Approve",),
                   others=True, without_before=("Check",),
                   decided_by="process owner")]
got = pm4py_ucm.check_redesign(changed, rules, present=present)
```

A `RouteRule` is what the owner of a process decided about one route:
`required`, `forbidden` or `permitted`, the `activities` in their order,
whether `others` may come between them, and with `without_before` the
activities that have not been performed when the last one is (an activity
of the route before its last cannot be among them). `decided_by`
is the role of who decided; `to_dict` and `from_dict` are what a project
stores.

`find_route(ucm, rule)` searches everything the paths of the model allow:
choices, parallel branches, loops and stubs. The answer is a `RouteFound`:
`possible`, with a shortest `run` that shows it; `impossible`; or `unknown`,
with `why` (a limit reached, or an element that the search does not know).
A run has to reach an end of the model: a case that stops in a plug-in map
whose end leads nowhere shows no route, and the answer is then `unknown`.
A stub with several plug-in maps runs each one whose condition holds, and
the search enters one at a time: a route found only through one of them is
`unknown` as well, with that run, since the model may run the others with
it. A route that does not go through such a stub keeps its answer.

- **Conditions are not evaluated.** A route that is possible may still be
  closed by the conditions of the choices it takes; they are returned in
  `conditions`, to be read. A route that is impossible is so whatever they
  say.
- `check_redesign(changed, rules, present=...)` gives a `RouteRuleResult` per
  rule: `passes`, `fails`, `inconclusive` or `not_judged` (a permitted
  route), with what the changed model answers and, if given, the present
  one. Activities are matched by name; `renamed` gives the new names.
- `removed` and `added` are the activities of one model only, and
  `broken_scenarios` the scenarios stored in the changed model that no
  longer run to their end.
- The check is about the order and the choice of activities. Who may do
  what is `check_authorisation`, and time is `estimate_change`.

## 12. `draw_change_picture`

```python
picture = pm4py_ucm.draw_change_picture(
    log, [Faster("Verify", 2 * 86400)], says=["Verify takes 2 days less"],
    dependencies=stated, target_s=5 * 86400)
open("change.svg", "w", encoding="utf-8").write(picture.svg)
```

One case that the change helps and one that it does not, before and after,
on a time scale, with what holds the second where it is. It is for people
who will not read a table. The arguments are those of `estimate_change`,
with `says`, the change in words.

- `svg` is the picture, as text: the function writes no file.
- `gains` and `unchanged` are `ChangePictureCase`s: how long the case lasted
  and would last, what is saved at its steps, what holds it (`held`), and
  how many cases have the same kind of outcome (`of`). Either is `None`
  when no such case can be drawn.
- The times are those of two real cases, counted from their start. No case
  id and no date is written.
- In a log with start times, a step without one is drawn as a diamond at
  its end, and its text says that its start is not recorded.
- Only cases whose estimate is exact and whose start is known are drawn:
  `ValueError` when there is none.

## 13. `make_decision_record`: what a comparison rests on, to share

```python
record = pm4py_ucm.make_decision_record(
    log, [Proposal("quicker check", (Faster("Verify", seconds=2 * DAY),)),
          Proposal("quicker approval", (Faster("Authorize", seconds=2 * DAY),))],
    dependencies=stated, target_s=5 * DAY)
record.conclusion            # "Change 1 brings more cases to the deadline, if …"
open("record.json", "w", encoding="utf-8").write(record.to_json())
open("record.html", "w", encoding="utf-8").write(record.to_html())
```

For someone who approves a change without having done the analysis
(issue #387, milestone A). The arguments are those of `compare_changes`,
with one proposal or more, and:

| Argument | What it is |
|---|---|
| `route_rules` | The project setting of that name: what was decided about routes, carried into the record |
| `selection` | Which cases the log holds, when not all |
| `next_action` | What is to be done next |
| `log_name` | The name of the log |
| `with_text` | The permission to keep text typed by a person: the names of the proposals and of the rules, who confirmed or decided, the reasons, `selection`, `next_action` and `log_name`. `False` by default: the proposals are then *Change 1*, *Change 2* |
| `created_utc` | When the record is made; now by default |

`DecisionRecord.data` is the document, as plain values:

| Key | What it holds |
|---|---|
| `format`, `version`, `created_utc`, `made_with` | `pm4py-ucm-decision-record`, 1, and the versions |
| `question`, `conclusion`, `check` | The question, the answer with how it is known, and the check that could still change it, with whether it was made |
| `log`, `cases`, `clock`, `target` | The fingerprint of the events and the last day of the log; the cases, those evaluated in every change and those left out; the clock; the target in seconds |
| `changes`, `dependencies` | The changes in words and as values; what was confirmed, and the activities with nothing confirmed |
| `results` | Before any change, then each change and all together on the shared cases: time saved at the steps, gained at the end, cases brought on time, each as `least` and `most`; cases helped, partly helped, not helped and with a range only; what takes up the time saved |
| `examples` | For each change, a case that gains and one that does not, with their picture (`picture_svg`), or why there is none |
| `statements` | What the record says, each with a `status`: `observed`, `computed from an assumption`, `approved` or `unknown` |
| `limits`, `route_rules`, `next_action` | What the figures do not show; the rules carried; the next action |
| `digests`, `content_sha256` | A digest of each input, and of the document itself |

- **Totals and two examples only.** No case id and no date of a case, with
  or without `with_text`. Names of activities come from the log and are
  kept: give a log whose names may be shown.
- **An unknown is not a zero.** A figure that is not known is a range, or
  `None`, and the page writes *unknown*.
- **`to_json()`** is the record for programs, durations in seconds.
  **`to_html()`** is a page to read: no script, nothing fetched, a text for
  each picture, and a word, not a colour, for how each statement is known.
- **`read_decision_record(text)`** gives the record back, and raises a
  `ValueError` for a file that is not one, was altered or cut, or comes from
  a later version.
- **`decision_record_changes(record, log, proposals, ...)`**, with the
  arguments of `make_decision_record`, lists what has changed since: the log
  or the chosen cases, the target, the changes compared, what the steps wait
  for, the rules on routes, the clock. Empty: the record still describes
  these inputs. The record itself is never changed; it says what was known
  then. A proposal under another name is the same change.
- **`log_fingerprint(log)`** is the digest of the events (case, activity,
  time, start) that the record keeps. It does not depend on the order of the
  rows or on the file. It is **no anonymisation**: two records of the same
  events have the same one.

Not in milestone A: the picture of the routes beside the figures, the
status *not decided yet* of a rule and what an approval covers, and how far
a check of a redesign searched.

## 14. What the figures do not show

- **Missing starts.** Without start times a wait holds the next step's work,
  no working time is ranked, and no reason for waiting is judged.
- **Parallel work.** Days saved at a step are not days gained at the end: a
  step moves only as far as everything it waits for allows.
- **Causes.** A hot spot is a place to look at, a supported reason is a
  pattern, and an estimate keeps everything else as observed: no queue forms
  or empties elsewhere, nobody works faster because a step went away, and
  quality is not looked at.
- **The cases that are not there.** An estimate is about the cases observed,
  not about those of next year, and a workload about the work that was done.
- **Verdicts need cases.** A difference between two groups or two periods of
  a few cases can be read and is not judged: `cannot_be_judged` is an answer.
- **A difference is not a cause**, between two groups, two periods or two
  proposals.

## 15. Where else these are offered, and what comes next

The MCP server offers them rounded and paged, with the settings of a project
(its clock, cost columns, target, dependencies and route rules). Nine have a
tool of their name: `find_hotspots`, `explain_waiting`, `estimate_change`,
`compare_changes`, `compare_cohorts`, `compare_periods`, `analyse_workload`,
`screen_automation` and `check_redesign`. The others are parts of these:

- `find_late_places` is in the answer of the tool `find_hotspots` when the
  project has a target;
- the candidates of `propose_dependencies` come with the answers of
  `estimate_change` and `compare_changes`;
- `draw_change_picture` is the tool `export_change_picture`;
- `make_decision_record` is the tool `export_decision_record`, which writes
  both forms of the record;
- `find_route` is what `check_redesign` runs for each rule;
- the tool `compare_cohorts` takes groups by what the cases did or are, which
  `cases_with`, `case_values`, `cases_by_value` and `cases_without_value`
  give here.

The web app does not offer them yet (#384).

What comes next in #383 is the shared project operations: the settings in
effect, the cases chosen, and where a result comes from, with one projection
of case attributes used by every interface.
