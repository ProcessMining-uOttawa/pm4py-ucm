"""The *Data quality* expander under the log's card (#348).

What reading the log did to it — rows left out and why, values changed,
columns kept under a standard name — and what the log holds that a user
should know before mining (duplicate rows, start and end rows, repeats,
overlaps, events without a performer), one line per note with its count.
The notes are ``pm4py_ucm.util.data_quality.data_quality_report``, the same
the exported Python pipeline prints; the app reads them through the cached
``logdata._data_quality``, keyed on every input of the read.

Where a filter is the remedy, the note's button is the button of the Next
steps card that applies it (``guide`` context ``quality``): the remedy's
logic stays in one place. The cards of that context whose condition holds
and that no note already points to follow the notes.

Expanded the first time a log (by its hash) is opened in the session,
collapsed when it is opened again. Nothing is kept in a module variable.
"""
from __future__ import annotations

from typing import Any, Mapping, Optional, Sequence

import streamlit as st

from ucm_app import guide as _guide
from ucm_app import guide_ui as _guideui
from ucm_app.inputs import OpenLog
from ucm_app.logdata import _data_quality

#: The guide's context whose cards the report shows.
CONTEXT = "quality"
#: A note's remedy → the Next steps card whose button applies it.
REMEDY_RULE = {"repeated_events": "collapse_repeats"}
#: The log hashes whose report has been shown in this session.
SEEN = "_dq_seen"
#: The log hash the report was last drawn for, and whether it opens.
SHOWN_FOR = "_dq_for"
EXPANDED = "_dq_expanded"


def expanded_for(ss, log_hash: str) -> bool:
    """Whether the report opens: on every run of the first visit to a log
    in this session, not when the log is opened again later."""
    if ss.get(SHOWN_FOR) != log_hash:
        seen = ss.setdefault(SEEN, set())
        ss[SHOWN_FOR] = log_hash
        ss[EXPANDED] = log_hash not in seen
        seen.add(log_hash)
    return bool(ss.get(EXPANDED))


def title(notes: Sequence[Any]) -> str:
    n = len(notes)
    return (f"Data quality · {n} note{'s' if n != 1 else ''}" if n
            else "Data quality")


def _cards(facts: Optional[Mapping[str, Any]]):
    """``{rule id: (rule, status, text)}`` of the context's cards."""
    if not facts:
        return {}
    try:
        return {r.id: (r, s, t)
                for r, s, t in _guide.context_cards(facts, CONTEXT)}
    except Exception:              # a missing fact never breaks the panel
        return {}


def _open_columns() -> None:
    st.session_state["_cols_requested"] = True


def draw(slot, log: OpenLog, performer: str) -> None:
    """The app script's one call: the report of the open ``log`` (its
    unfiltered read, cached on every input) in ``slot``, with this run's
    Next steps facts when they are about this log. Never raises."""
    ss = st.session_state
    try:
        notes = _data_quality(log.log_bytes, log.log_kind, log.csv_columns,
                              log.log_hash, performer or "")
        about = ss.get("_guide_facts_for")
        facts = (ss.get("_guide_facts_last")
                 if about and about[1] == log.log_hash else None)
        with slot:
            panel(notes, facts, log.log_hash)
    except Exception:              # the report must never break the app
        pass


def panel(notes: Sequence[Any], facts: Optional[Mapping[str, Any]],
          log_hash: str) -> None:
    """The expander, drawn where the caller is (the slot under the card).
    ``facts`` are this run's Next steps facts, or None."""
    ss = st.session_state
    cards = _cards(facts)
    claimed = {REMEDY_RULE[x.remedy] for x in notes
               if x.remedy in REMEDY_RULE}
    extra = [(r, t) for rid, (r, s, t) in cards.items()
             if s == "now" and rid not in claimed]
    label = title(list(notes) + extra)
    with st.expander(label, expanded=expanded_for(ss, log_hash),
                     icon=":material/fact_check:"):
        if not notes and not extra:
            st.caption("The log was read as is: nothing to report.")
            return
        offered = set()        # one button per remedy, on its first note
        for x in notes:
            st.markdown(x.message)
            rid = REMEDY_RULE.get(x.remedy)
            if x.remedy in offered:
                continue
            offered.add(x.remedy)
            if rid and rid in cards:
                rule, status, text = cards[rid]
                if status == "done":
                    st.caption(f":green[:material/check:] {text}")
                else:
                    st.button(rule.action.label, key=f"dq_{x.code}",
                              on_click=_guideui._leave_and_do,
                              args=(rid, facts),
                              help=f"{rule.title}: {rule.why}")
            elif x.remedy == "columns":
                st.button("Log columns & costs…", key=f"dq_{x.code}",
                          on_click=_open_columns,
                          help="Change the column mapping or the performer "
                               "attribute.")
        for rule, text in extra:
            st.markdown(f"**{rule.title}** — {text}")
            st.button(rule.action.label, key=f"dq_card_{rule.id}",
                      on_click=_guideui._leave_and_do,
                      args=(rule.id, facts), help=rule.why)
