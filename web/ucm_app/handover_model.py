"""One hand-over shown on the model (#350).

The Organisation view's *Hand-over network* tab picks a pair of
performers (who hands work to whom) and asks for the Model view; the
Model view then draws the model with that hand-over's activities and arcs
highlighted, each arc counted, the rest dimmed, under a chip that says
what is shown and clears it.

The chosen pair is the plain session key :data:`KEY` (no widget owns
it): ``{"from": performer, "to": performer}``, the names as the hand-over
network shows them (pseudonyms when the privacy step is on, since the
network is mined from the protected log). It is dropped when another log
opens (``projects_log._accept_log_bytes``), by *Clear*, and by the Model
view when the pair is no longer in the network (a filter changed) or the
network cannot be had. It is not saved in a project.

Nothing is kept in a module variable.
"""
from __future__ import annotations

from typing import Any, Callable, Optional, Tuple

import streamlit as st

from ucm_app import mining as _mining
from ucm_app.inputs import OpenLog
from ucm_app.logio import _arg_fingerprint

#: The pair shown on the model: ``{"from": …, "to": …}``.
KEY = "ho_on_model"
#: The picker's widget, in the Organisation view.
PICK = "ho_model_pick"


def network(log: OpenLog, mined, noise_threshold: float, prune_spec: Tuple,
            resource_attribute: str, cost_columns: Tuple,
            clock_calendar_json: str):
    """The hand-over network the Organisation view shows, through the same
    cached function with the same arguments, so the two agree."""
    paths = mined.get("repaired_paths")
    fp = _arg_fingerprint(sorted(paths.items()) if paths else None)
    return _mining._handover_network(
        log.log_bytes, log.log_kind, log.csv_columns, noise_threshold,
        log.filter_spec, prune_spec, resource_attribute, fp, paths,
        log.log_hash, cost_columns, clock_calendar_json)


def _pair_text(source: str, target: str) -> str:
    return f"{source} → {target}"


def picker(net) -> None:
    """In the *Hand-over network* tab: the pairs of performers, most
    hand-offs first, and *Show on the model*."""
    edges = sorted(net.edges.values(),
                   key=lambda e: (-e.count, e.source, e.target))
    if not edges:
        return
    # The options are the pairs as text: a widget's value survives the
    # reruns as it is shown.
    pairs = {_pair_text(e.source, e.target): (e.source, e.target)
             for e in edges}
    counts = {_pair_text(e.source, e.target): e.count for e in edges}
    options = list(pairs)
    ss = st.session_state
    shown = ss.get(KEY) or {}
    if ss.get(PICK) not in pairs:
        # A pair from another log or filter: start from the one on the
        # model, else the busiest.
        current = _pair_text(shown.get("from"), shown.get("to"))
        ss[PICK] = current if current in pairs else options[0]
    c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
    pick = c1.selectbox(
        "Show one hand-over on the model", options, key=PICK,
        format_func=lambda p: (f"{p} · {counts[p]:,} "
                               f"hand-off{'s' if counts[p] != 1 else ''}"),
        help="Opens the Model view with the activities handing over and "
             "receiving, and the arcs between them, highlighted and "
             "counted; the rest of the model is dimmed.")
    if c2.button("Show on the model", icon=":material/route:",
                 key="ho_model_go", width="stretch"):
        source, target = pairs[pick]
        ss[KEY] = {"from": source, "to": target}
        ss["goto_view"] = "Model"
        st.rerun()


def _clear() -> None:
    st.session_state.pop(KEY, None)


def chip(handover: Callable[[], Any], jucm: bytes,
         split_attribute: Optional[str]) -> Optional[Tuple[Tuple, str]]:
    """In the Model view, above the diagram: what is highlighted, with
    *Clear*. Returns ``(pairs, title)`` for the renderer, or ``None`` when
    nothing is to be highlighted. A pair that is gone is dropped with a
    note."""
    ss = st.session_state
    shown = ss.get(KEY)
    if not shown:
        return None
    source, target = shown.get("from"), shown.get("to")
    name = _pair_text(source, target)
    gone = None
    edge = None
    if split_attribute:
        gone = "the model is split by an attribute"
    else:
        try:
            edge = handover().edges.get((source, target))
        except Exception:
            edge = None
        if edge is None:
            gone = "it is not in the hand-over network of the log as now " \
                   "filtered"
    if gone:
        _clear()
        st.info(f"The hand-over **{name}** is no longer highlighted: "
                f"{gone}.", icon=":material/info:")
        return None
    pairs = tuple(sorted(edge.activity_pairs.items()))
    where = _mining._pairs_on_model(jucm, pairs)
    n, k = where["count"], where["edges"]
    text = (f":material/route: **Hand-over {name}**: {n:,} "
            f"hand-off{'s' if n != 1 else ''} on {k:,} "
            f"edge{'s' if k != 1 else ''} of the model")
    if where["n_maps"] > 1 and where["maps"]:
        text += " · on " + ", ".join(f"*{m}*" for m in where["maps"])
    with st.container(key="ho_model_chip", border=True):
        c1, c2 = st.columns([5, 1], vertical_alignment="center")
        c1.markdown(text)
        c2.button("Clear", icon=":material/close:", key="ho_model_clear",
                  on_click=_clear, width="stretch")
        notes = ["The rest of the model is dimmed; the heat-map is off "
                 "while a hand-over is shown. Each arc's number is the "
                 "hand-offs that walk it."]
        if where["unplaced"]:
            u = where["unplaced"]
            notes.append(f"{u:,} hand-off{'s' if u != 1 else ''} run "
                         "where the picture cannot place them (behind a "
                         "stub with several plug-ins).")
        st.caption(" ".join(notes))
    return pairs, f"Hand-over {name}"
