"""The Split by attribute… window (out of the app script with #312):
the attribute a model is split by, with the advisor's suggestions.

The script runs the advisor and opens the window with its result. Nothing
of the script is read, and nothing is kept in a module variable.
"""
from __future__ import annotations

from typing import Dict

import pandas as pd
import streamlit as st

from ucm_app import guide_ui as _guideui
from ucm_app import windows as _win
from ucm_app.constants import _NONE_OPT
from ucm_app.mining import _SPLIT_MAX_VALUES


#: The settings the Split window edits, with their defaults (the draft /
#: apply pattern of ucm_app.windows).
_SPLIT_WINDOW = {"cfg_split_attr": _NONE_OPT}


def split_size(values: int) -> str:
    """How many parts an attribute gives, in words. One value is offered
    only when some cases do not have it."""
    return f"{values} values" if values > 1 else "with or without a value"


def value_note(note: str, mixed: int) -> None:
    """Which cases took a later value, or one of several
    (``PartitionAttribute.value_note``): a warning when some have several,
    since these could be in another group."""
    if note:
        (st.warning if mixed else st.caption)(note)


@st.dialog("Split by attribute", width="large")
def _split_dialog(choices: Dict[str, int], current: str, rows, advised):
    st.caption(
        "For a log that mixes several processes — many services, products "
        "or case types in one file. With a split, the Model view mines "
        "**one model per value** of the attribute, each from its own "
        "cases, under a root map with one stub per value; the decomposition "
        "applies within each value, and every map's overlay comes from "
        "exactly its own cases. Mined as one, such a log gives maps that "
        "follow no real boundary. The Scenarios view keeps the single "
        "model. Categorical case attributes with 2 to "
        f"{_SPLIT_MAX_VALUES} values are offered, and those with one value "
        "that some cases do not have.")
    if rows:
        top = rows[0]
        if top["verdict"] == "split":
            also = [r for r in rows[1:]
                    if r["verdict"] == "split" and not r["similar_to"]][:3]
            st.info(f"**Suggestion: split by `{top['attribute']}`** — this log "
                    f"{top['rationale']}."
                    + ("\n\nAlso separate along: "
                       + ", ".join(f"`{r['attribute']}` ({r['values']} values)"
                                   for r in also) + "."
                       if also else ""), icon=":material/call_split:")
        elif top["verdict"] == "split or family":
            good = [r for r in rows
                    if r["verdict"] != "weak" and not r["similar_to"]][:3]
            dupes = [r for r in rows if r["verdict"] != "weak" and r["similar_to"]]
            lines = "\n".join(f"- `{r['attribute']}` ({r['values']} values): "
                              f"{r['rationale']}" for r in good)
            st.info("**Candidates to split on** — or to compare as a "
                    "**family** in the Family view (a split shows one model "
                    f"per value side by side; a family compares them):\n{lines}"
                    + (f"\n\n{len(dupes)} more attribute"
                       f"{'s' if len(dupes) != 1 else ''} partition the cases "
                       "much like one of these (see every candidate)."
                       if dupes else ""),
                    icon=":material/call_split:")
        else:
            st.caption("**No split suggested**: no attribute separates this "
                       "log into different processes; the values share their "
                       "activities and behave alike.")
        with st.expander("Every candidate, with its evidence", expanded=False):
            st.caption(
                "*exclusive activities*: the share of the log's activities "
                "that occur under one value only — separate processes have "
                "separate vocabularies. *vocabulary per value*: how much of "
                "the alphabet an average value uses. *control flow*: how much "
                "the trace variant depends on the attribute (the partition "
                "advisor). *score*: the rank key — the gradient between "
                "candidates that share a verdict. Verdicts: **split** (separate processes), **split "
                "or family** (shared activities, routed differently: a split "
                "shows them side by side, a family compares them), **weak**. "
                "*similar to*: the better-ranked attribute this one partitions "
                "the cases like — a duplicate, not a second suggestion.")
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    else:
        st.caption("This log has no categorical case attribute with two or "
                   "more values to split on.")
    opts = [_NONE_OPT] + list(choices)
    _dk = _win.draft_key("split", "cfg_split_attr")
    if st.session_state.get(_dk) not in opts:
        st.session_state[_dk] = current if current in opts else _NONE_OPT
    st.selectbox(
        "Split by", opts, key=_dk,
        format_func=lambda a: (a if a == _NONE_OPT
                               else f"{a} ({split_size(choices[a])})"),
        help="(none) mines the whole log as one model. Opens on the "
             "advisor's top candidate while no split is set.")
    _win.buttons("split", _SPLIT_WINDOW, key_prefix="split_dlg")
    _guideui.inline("split", here="split", advised=advised)
