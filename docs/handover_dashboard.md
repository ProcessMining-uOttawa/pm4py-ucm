# The hand-over dashboard

*Design note — built (unreleased, on the branch of issue #161). Held to the
code by [`test_handover.py`](../tests/test_handover.py) and the
`TestHandoverColumns` class of
[`test_dashboards.py`](../tests/test_dashboards.py).*

The hand-over network ([`metrics.md` §10](metrics.md#10-hand-over-of-work-performer-network))
says who hands work to whom. This note is about putting that knowledge on
a dashboard: as a pinned picture, as per-case metrics the existing widget
shapes can chart, and as a proposed dashboard of its own. It also settles
where a pinned widget lands, which the first pin left to chance.

## 1. What a dashboard can do with hand-overs

Every dashboard number is **per case, then aggregated**
([`dashboards.md` §3](dashboards.md#3-the-computation-model)): a widget
computes one value per case, filters, segments and aggregates. A
performer-pair figure (Ann hands to Bob 120 times) is not per case, so it
does not become a metric; it is the network's own picture, which is
pinned as a widget instead. What *is* per case, and therefore charts with
every existing shape, is how much a case changes hands and what that
costs it:

| metric | per-case value | result |
|---|---|---|
| `handovers` | hand-offs between different performers on the model edges the case walks | count |
| `handoverKept` | model edges where the same performer did both activities (folded self-loops) | count |
| `handoverPerformers` | distinct performers among the case's events that have one | count |
| `handoverSingle` | 1 when the case has no hand-off | percent |
| `handoverMaxDelay` | the case's longest hand-over delay | time |
| `handoverTotalDelay` | the sum of the case's hand-over delays | time |

The definitions are those of the network: a hand-off is a covering pair
of the partial order the case's replay induces, self-loops are kept work,
delays run from the handing event's completion to the receiving event's
start (its completion without start timestamps). A negative delay, which a
parallel branch can produce, counts as zero in the per-case maximum and
sum. A case the network did not count — no fitting or aligned path — has
**no value** in any of the six, so it leaves the denominators, exactly as
a case without a behavioural variant leaves that axis. A case with no
hand-off has no delay (missing), but a hand-off count of 0 and
`handoverSingle` of 1.

A general "performer pair" segment axis was considered and rejected: a
case has many pairs, and a segment axis must give a case one value. One
pair per case *is* well defined and is the one a decision maker asks
about: the pair of the case's **longest hand-over delay**. It is the
case attribute `slowest hand-over` (values "Ann → Bob", most frequent
first; a case without a delay has none), usable as a segment axis and a
filter like any attribute, with each value's hand-offs and median delay
in its hover text. Segmenting *cases* by it says between whom cases wait
longest; segmenting the longest delay by it says what each of those
queues costs; crossing it with a period or a case attribute says whether
a queue is building up and whom it hits. The network widget, with its
hover text and table, still shows every pair.

## 2. The per-case columns

`build_fact_table(log, handover=net)` takes a mined
`HandoverNetwork` and adds five per-case buffers to the table —
`ho_n`, `ho_kept`, `ho_perf` (`uint16`), `ho_maxd`, `ho_sumd` (`uint32`,
whole seconds) — read from the network's new `case_stats`, one
`CaseHandover` per counted case. The dtype's maximum is the missing
sentinel, as for every integer column. `FactTable.handover` says the
columns are there, and the payload's `log.handover` carries the flag to
the client; both engines read the columns the same way and the parity
test runs the six metrics through both.

The catalog entries carry `needsHandover`. Like the interval-only
metrics, they stay **visible** in the composer when the table has no
network, greyed with the reason ("mine it under Hand-over of work in the
Model view"), so a reader learns what the dashboard could show rather
than finding a hole.

## 3. Mined on request, used wherever asked

The network is mined on request, because its second replay of every
distinct sequence is not free on a large log and most sessions never need
it. The dashboards follow one rule, `_handover_wanted`: the network is
mined for them when the user asked for it in the Model view this session,
**or** a saved dashboard already uses it — the bridge's snapshot of the
island's registry names a `handover` widget or a `handover*` metric. So a
resumed project with a pinned network or a hand-over KPI gets its data
without a visit to the Model view, and a session that never asked pays
nothing. When the rule says no and a resource attribute is set, the
Dashboards view offers the same **Mine the hand-over network** button
as the Model view.

One cached network serves everything: the Model view's section, the
fact-table columns, the proposed dashboard and the pinned widget's SVG
(`_handover_network`, keyed on the mine's inputs and a fingerprint of the
aligned paths the mine kept). The exported script mirrors the rule: it
mines the network when any dashboard pins it or reads a `handover*`
metric, and hands it to both `build_fact_table` and `write_dashboard`.

## 4. The proposed dashboard

`suggest_dashboards` gains a sixth dashboard, **Hand-over of work**,
proposed only when the table carries the columns and at least two cases
were counted
([`dashboard_suggestions.md` §2.2](dashboard_suggestions.md#22-what-is-proposed-and-when)).
In the proposer's usual order — name what matters, then show everything:

| Widget | Condition |
|---|---|
| the network (pinned `handover` widget) | always |
| avg hand-offs per case, single-performer cases, avg performers per case (KPI) | always |
| P90 longest hand-over delay (KPI, switched-off baseline target) | some hand-off has a delay |
| cases by slowest hand-over (bar) | some hand-off has a delay |
| avg longest delay by slowest hand-over (bar, switched-off baseline target) | some hand-off has a delay |
| P90 longest delay, slowest hand-over × *period* (heatmap) | a delay and a period |
| cases, slowest hand-over × the strongest case attribute (heatmap) | a delay and an attribute that separates the cases |
| avg hand-offs per case by *period* (line) | a period exists |
| avg total delay, and avg hand-offs, by the strongest case attribute (bar) | an attribute separates the cases |
| hand-offs per case (histogram); avg hand-offs per case by resource (bar) | always; 2–24 resources open cases — last, since ten widgets reach the page |

The order is the decision maker's: after the headline numbers come the
widgets that **locate** a problem (which hand-over, what it costs, since
when, for whom), before the ones that describe the spread.

Each widget's `why` is written from the numbers ("A case changes hands
2.4 times on average"; "31% of cases never change hands"), and the
dashboard's own `why` states the coverage, since the counts describe the
counted cases only.

## 5. Where a pin lands

Before this note, *Pin to dashboard* appended the widget to whichever
dashboard the island had active, which the host could neither see nor
choose. A `pending_pin` now carries a `dashboard` entry:

- `{"id": …}` — an existing dashboard, by the id the island gave it;
- `{"name": …}` — a new dashboard of that name, which the pin creates;
- absent — the active dashboard, as before.

The island resolves it in `_applyPendingPin`: by id, then by name among
the saved set (a target deleted since the host listed it becomes a new
dashboard of that name rather than landing somewhere unexpected), else a
new entry; it switches to that dashboard, then appends the widget. In the
app both pin popovers, the model's and the network's, carry a **Pin to**
selector listing the dashboards the bridge last saw in the island, with
*New dashboard: Hand-over of work* (or *Process model*) first. The list
comes from `dashboards_snapshot`, which the bridge refreshes on every
run, so a dashboard made a moment ago is offered. The read-only export
has no pins and ignores the field.

## 6. Not built

- Clicking a performer on the pinned network to filter the dashboard to
  the cases it touched. The widget's SVG carries an anchor per performer
  (`#pm-performer-<name>`), but a "cases touched by performer" filter
  needs a per-case multi-valued column the fact table does not have.
- Hand-over counts in the family statistics, the issue's optional item.
- A performer-pair axis, rejected above.
