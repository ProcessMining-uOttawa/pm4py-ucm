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

A label is not an identity: with the privacy step on, *Resource 1* is a
pseudonym, and the original log may hold someone literally called
*Resource 1*. So the selection and the picker are bound to an **identity
scope** (:func:`scope`: the log, its sheet and column mapping, the
privacy settings and the performer attribute), kept under
:data:`SCOPE`. The picker and the chip compare it with the scope they
are drawn in (:func:`_sync`) before reading the pair: when it changed,
both are dropped, and a selection that was shown is said to be cleared,
with an invitation to choose again. Ordinary filters keep the scope, so
they keep the selection (the pair may still go, with the note above).

Nothing is kept in a module variable.
"""
from __future__ import annotations

import hashlib
from typing import Any, Callable, Optional, Tuple

import streamlit as st

from ucm_app import filterwin as _fw
from ucm_app import mining as _mining
from ucm_app.inputs import OpenLog
from ucm_app.logio import _arg_fingerprint

#: The pair shown on the model: ``{"from": …, "to": …}``.
KEY = "ho_on_model"
#: The picker's widget, in the Organisation view. Its options are the
#: pairs themselves, ``(from, to)`` tuples, so a name holding the arrow
#: shown between them cannot make two pairs one.
PICK = "ho_model_pick"
#: The identity scope :data:`KEY` and :data:`PICK` were made in
#: (:func:`scope`).
SCOPE = "ho_model_scope"


def scope(file_hash: str, committed, csv_columns,
          performer: Optional[str]) -> str:
    """The identity scope a performer's name means something in: the log
    (its hash), its sheet and column mapping, the privacy step's settings
    (through ``filterwin.dashboards_key``, as the dashboards, #353) and the
    performer attribute. The other filters are not part of it: they keep
    the people, so they keep the selection."""
    dash = _fw.dashboards_key(file_hash, committed, csv_columns)
    return hashlib.sha256(repr(
        (dash, tuple(csv_columns or ()), performer or "")).encode(
        "utf-8")).hexdigest()[:16]


def scope_of(log: OpenLog, performer: Optional[str]) -> str:
    """:func:`scope` of the open log: its filter carries the privacy
    step's settings, as the window committed them."""
    return scope(log.log_hash, dict(log.filter_spec or ()), log.csv_columns,
                 performer)


def _sync(current: str) -> None:
    """Before the picker or the chip reads the pair: when the identity
    scope changed since the pair was made, drop it and the picker's
    choice, and say so. The same label may now be someone else
    (*Resource 1*, a pseudonym, or a real name before the privacy step),
    so it is never looked up again."""
    ss = st.session_state
    before = ss.get(SCOPE)
    ss[SCOPE] = current
    if before is None or before == current:
        return
    shown = ss.pop(KEY, None)
    ss.pop(PICK, None)
    if shown:
        name = _pair_text(shown.get("from"), shown.get("to"))
        st.info(f"The hand-over **{name}** is no longer highlighted: the "
                "data's identities changed (the privacy step, the column "
                "mapping or the performer attribute), so the same name may "
                "now be someone else. Choose the hand-over again in the "
                "Organisation view's *Hand-over network* tab.",
                icon=":material/info:")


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
    """``A → B``; both names quoted when either holds an arrow, so
    ("A", "B → C") and ("A → B", "C") read differently."""
    if "→" in str(source) or "→" in str(target):
        import json
        return (f"{json.dumps(source, ensure_ascii=False)} → "
                f"{json.dumps(target, ensure_ascii=False)}")
    return f"{source} → {target}"


def picker(net, here: str) -> None:
    """In the *Hand-over network* tab: the pairs of performers, most
    hand-offs first, and *Show on the model*. ``here`` is the identity
    scope the network is mined in (:func:`scope_of`)."""
    _sync(here)
    edges = sorted(net.edges.values(),
                   key=lambda e: (-e.count, e.source, e.target))
    if not edges:
        return
    # The options are the pairs themselves, (from, to): two pairs whose
    # text would read alike (a name holding the arrow) stay two.
    counts = {(e.source, e.target): e.count for e in edges}
    options = list(counts)
    ss = st.session_state
    shown = ss.get(KEY) or {}
    if ss.get(PICK) not in counts:
        # A pair from another filter: start from the one on the model,
        # else the busiest.
        current = (shown.get("from"), shown.get("to"))
        ss[PICK] = current if current in counts else options[0]
    c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
    pick = c1.selectbox(
        "Show one hand-over on the model", options, key=PICK,
        format_func=lambda p: (f"{_pair_text(*p)} · {counts[p]:,} "
                               f"hand-off{'s' if counts[p] != 1 else ''}"),
        help="Opens the Model view with the activities handing over and "
             "receiving, and the arcs between them, highlighted and "
             "counted; the rest of the model is dimmed.")
    if c2.button("Show on the model", icon=":material/route:",
                 key="ho_model_go", width="stretch"):
        source, target = pick
        ss[KEY] = {"from": source, "to": target}
        ss["goto_view"] = "Model"
        st.rerun()


def _clear() -> None:
    st.session_state.pop(KEY, None)


def chip(handover: Callable[[], Any], jucm: bytes,
         split_attribute: Optional[str],
         here: str) -> Optional[Tuple[Tuple, str]]:
    """In the Model view, above the diagram: what is highlighted, with
    *Clear*. Returns ``(pairs, title)`` for the renderer, or ``None`` when
    nothing is to be highlighted. A pair that is gone, or made in another
    identity scope than ``here`` (:func:`scope_of`), is dropped with a
    note."""
    _sync(here)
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
                 "hand-offs that walk it; a hand-off walking several arcs "
                 "is counted on each, so the arcs' numbers do not add up "
                 "to the hand-offs above."]
        if where["unplaced"]:
            u = where["unplaced"]
            notes.append(f"{u:,} hand-off{'s' if u != 1 else ''} run "
                         "where the picture cannot place them (behind a "
                         "stub with several plug-ins).")
        st.caption(" ".join(notes))
    return pairs, f"Hand-over {name}"
