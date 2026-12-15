# Data quality: what reading a log did to it

*Guide (V7, #348). Held to by `tests/test_data_quality.py` and
`tests/test_v7_data_quality.py`.*

A reader handles awkward data without a word: a row without a case id is
left out, `001` is kept as text, a time zone is folded into UTC, a start
after its own completion is counted from the completion. The data-quality
report says so, one note per kind with its count, so that the numbers the
app shows can be read with what they rest on.

## In the app

Under the log's card in the rail, the **Data quality** expander. Its header
gives the number of notes. It opens by itself the first time a log is
opened in the session, and stays available, folded, when the log is opened
again. With nothing to say, it says the log was read as is.

The counts are taken on the whole log as read, before any filter, while it
is read (the raw table is profiled before it is formatted, which changes
it), and are cached with the log on every input of the read: the file, its
kind, the whole column mapping (worksheet, day-first, start column) and the
performer attribute.

## The notes

| Code | Says | Remedy |
|---|---|---|
| `no_case`, `no_activity`, `no_timestamp`, `unreadable_timestamp` | Rows left out, and why: no case id, no activity, no timestamp, a timestamp that could not be read as a date. | |
| `ids_as_text` | Case ids kept as written, as text: `001` and `1` are two cases, a case named `NA` is kept. Counted once per id. | |
| `time_zones` | Timestamps whose time zone is not the usual one, or that have none while others do: all are read in UTC. | |
| `month_first`, `day_first` | Dates such as `03/06/2024`, whose day and month could swap, and how they were read; with dates such as `13/06/2024` that only read day-first, the note says the file was probably written day-first. | Log columns & costs… |
| `no_start`, `late_starts` | With a start column: events without a readable start, and starts after their completion. Both are kept and timed from the completion. | |
| `sub_second` | Timestamps with fractions of a second: kept, and used to order the events of a case. | |
| `columns_mapped` | Columns read under the standard names and not kept under their own. | |
| `columns_replaced` | Columns of the file named like a standard one but not mapped: dropped, or replaced by the column mapped there. | |
| `duplicate_rows` | Rows equal to an earlier row in every column. | Repeated events |
| `start_end_rows` | An activity's start recorded as a row of its own (`lifecycle:transition` *start* beside *complete*): the activity counts twice. | Repeated events |
| `repeats` | Back-to-back repeats of an activity in a case: a self-loop on the map. | Repeated events |
| `overlaps` | On an interval log, successions where an activity started before the one before it ended: that wait counts as 0 ([`metrics.md`](metrics.md)). | |
| `no_performer` | Events without the performer attribute (with several attributes, without any of them). | Log columns & costs… |

Only what the reader can tell is reported: a start and an end written as
two rows without a lifecycle column cannot be told from rework, and is
counted among the repeats.

**Remedies.** *Repeated events* is the button of the Next steps card
*Collapse repeated events* (Filter the log… › Cleaning), shown once, on the
first note that has it; it says what is done once the filter is on. The
Next steps cards *Keep complete cases* and *Merge near-duplicate
activities* follow the notes when their condition holds: they are the
cards of the context `quality` ([`next_steps.md`](next_steps.md)), so the
logic of a remedy stays in one place.

## In Python

```python
import pandas as pd, pm4py, pm4py_ucm

raw = pd.read_csv("events.csv", dtype={"Ticket": str})
profile = pm4py_ucm.profile_table(raw, "Ticket", "Step", "When")
raw["When"] = pd.to_datetime(raw["When"], errors="coerce", utc=True)
log = pm4py.format_dataframe(raw, case_id="Ticket", activity_key="Step",
                             timestamp_key="When")
notes = pm4py_ucm.data_quality_report(log, profile, performer="org:resource")
print(pm4py_ucm.format_data_quality(notes))
```

Each note is a `DataQualityNote(code, message, count, remedy)`. Without a
profile (an XES log, any pm4py DataFrame) only what the log holds is
reported. The exported pipeline ([`code_export.md`](code_export.md)) reads
its log with `read_log(..., report=notes)` and prints the report, the same
notes as the app's.
