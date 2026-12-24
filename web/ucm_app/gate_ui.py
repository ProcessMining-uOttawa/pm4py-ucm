"""The cost screen and the replay gate (out of the app script by #315).

Before mining, the screen reads the log once and says when a log would
take minutes, or not finish, with the reason and the remedy; mining waits
for the user's word (``mine_ok_fp``). The gate then asks before the
metrics that replay the log on the model, or the pruning of infrequent
paths, spend a second pass over it (``replay_choice``). Both stop the run
(``ui._end_run``) while they wait, as they did in the script.

The script hands in what it settled (:class:`Inputs`) and takes back what
mining needs (:class:`Gate`). Nothing is kept in a module variable: the
module is imported once and shared by every session.
"""
from __future__ import annotations

import traceback
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

import pandas as pd
import streamlit as st

from ucm_app.constants import _TABLE_KINDS
from ucm_app.logdata import (
    _ranked_activities, _replay_estimate, _replay_estimate_split,
    _screen_log, _screen_split)
from ucm_app.logio import (
    _arg_fingerprint, _csv_start_caption, _html_escape_min)
from ucm_app.mining import _wants_traversal
from ucm_app.projects_restore import _apply_filter_spec_to_state
from ucm_app.ui import _end_run


class Inputs(NamedTuple):
    """What the script settled before the screen."""
    log_bytes: bytes
    log_kind: str
    log_name: str
    csv_columns: Any
    filter_spec: Tuple
    file_hash: str
    split_attribute: Optional[str]
    noise_threshold: float
    overlay_nodes: Tuple
    overlay_edges: Tuple
    prune_spec_wanted: Tuple
    late: int          # starts after their completion (a table log)


class Gate(NamedTuple):
    """What mining takes from the screen and the gate."""
    prune_spec: Tuple      # the infrequent paths' pruning, if allowed
    replay_ok: bool        # the replay-based metrics may run
    metrics_wanted: bool   # the overlay asks for replay-based metrics
    replay_fp: str         # what the replay choice was made on


def screen_fingerprint(inp: Inputs) -> str:
    """What the consent to mine is given on: the log, how it is read (its
    kind and column mapping, worksheet included: another mapping can change
    every trace), its filters and the split. The noise threshold is not in
    it: a slider move must not ask again for consent the log already has."""
    return _arg_fingerprint(inp.file_hash, inp.log_kind, inp.csv_columns,
                            inp.filter_spec, inp.split_attribute or "")


def replay_fingerprint(inp: Inputs) -> str:
    """What the replay choice is made on: the screen's identity and the
    noise threshold (another model, another replay)."""
    return _arg_fingerprint(screen_fingerprint(inp), inp.noise_threshold)


def screen_and_gate(inp: Inputs) -> Gate:
    """Screen the log, then gate the replay; stops the run while either
    waits for the user."""
    log_bytes = inp.log_bytes
    log_kind = inp.log_kind
    log_name = inp.log_name
    csv_columns = inp.csv_columns
    filter_spec = inp.filter_spec
    file_hash = inp.file_hash
    split_attribute = inp.split_attribute
    noise_threshold = inp.noise_threshold
    overlay_nodes = inp.overlay_nodes
    overlay_edges = inp.overlay_edges
    prune_spec_wanted = inp.prune_spec_wanted
    _late = inp.late

    # ---- Cost screen: do not spend minutes on a log without asking -------------
    # Runs before mining because that is the only moment the choice is still
    # open. On a log with a large alphabet or near-unique cases the miner can
    # run for minutes, or not finish: one 543k-event log with 274 activities
    # did not complete in 900s. The screen is a single pass and its verdict is
    # a *reason*, not an ETA — the statistics that rank logs correctly cannot
    # time them (docs/miner_performance.md).
    try:
        _profile, _risk = _screen_log(log_bytes, log_kind, csv_columns,
                                      filter_spec, file_hash)
    except Exception as _read_exc:
        # This is the FIRST full parse of the upload. Anything the readers
        # cannot digest — an encoding, a delimiter, a mis-mapped column, a
        # damaged archive, an XES that is not one — surfaced here as a raw
        # traceback (redacted on Streamlit Cloud). Say what went wrong and
        # where to look, and stop before the views try the same parse again.
        _hints = {
            "csv": "Check the **CSV columns** mapping above (case, activity and "
                   "timestamp), and that the file is a delimited text table. "
                   "Comma, semicolon, tab and pipe delimiters and UTF-8 / "
                   "UTF-16 / Windows-1252 encodings are detected automatically.",
            "xlsx": "Check the **Excel workbook columns** mapping above (case, "
                    "activity and timestamp) and the worksheet. The sheet must "
                    "be a table with one header row; dates may be Excel dates, "
                    "text or serial numbers.",
            "parquet": "Check the **Parquet columns** mapping above (case, "
                       "activity and timestamp). The file must be a flat table "
                       "readable by pyarrow.",
            "zip": "The zip must hold one `.xes` or `.xes.gz` file (folders and "
                   "Mac `__MACOSX` entries are ignored).",
            "xes": "The file must be an XES event log — plain `.xes`, `.xes.gz` "
                   "or zipped. A CSV renamed `.xes`, or a truncated download, "
                   "cannot be read.",
        }
        st.error(
            f"**Could not read `{_html_escape_min(log_name)}`.** "
            f"{type(_read_exc).__name__}: {_read_exc}\n\n"
            f"{_hints.get(log_kind, '')}",
            icon=":material/error:")
        with st.expander("Show technical details"):
            st.code(traceback.format_exc(), language="text")
        _end_run()
    # Consent is keyed to the log and the filters — the two things the screen
    # actually measures. The noise threshold is deliberately NOT part of it:
    # it changes the mined tree, not the log's size or alphabet, so re-asking
    # after every threshold nudge would send an already-consented user back to
    # the gate instead of re-mining the log they already approved.
    # The split attribute is part of it too: a split model is screened per
    # value (#167), which is a different question with a different answer.
    # A different mapping or worksheet can change every trace.
    _screen_fp = screen_fingerprint(inp)

    # Under a split each value is mined on its own, so each value is screened
    # on its own: a log of 55 unrelated services trips the whole-log screen on
    # its alphabet although no service does. The whole-log profile still
    # feeds the counts and the mapping check below.
    _split_screen = None
    if split_attribute:
        try:
            _split_screen = _screen_split(log_bytes, log_kind, csv_columns,
                                          filter_spec, split_attribute, file_hash)
        except Exception:
            _split_screen = None        # screened as a whole log instead
    _gate_risk = _split_screen.risk if _split_screen is not None else _risk

    # activities == cases == variants means every case is one distinct symbol:
    # the tell-tale of an activity column pointing at the case id. Checked here
    # rather than inside the gate below, because the gate is skipped once the
    # user has consented to mine this log — which is exactly when a mis-mapped
    # log would otherwise sail through showing plausible, wrong counts and no
    # warning at all. The column selectors are seeded once per file hash, so a
    # wrong choice is sticky for that file and re-loading it will not reset it.
    _degenerate = (_profile.cases > 1
                   and _profile.activities == _profile.cases
                   == _profile.seq_variants)
    if _degenerate:
        _cols_txt = ""
        if log_kind in _TABLE_KINDS and csv_columns:
            _cols_txt = (f" Currently reading case from `{csv_columns[0]}`, "
                         f"activity from `{csv_columns[1]}`.")
        st.error(
            f"**All three of activities, cases and sequences are "
            f"{_profile.cases:,}.** That almost always means the *activity "
            f"column is mapped to the case id* — each case then looks like a "
            f"unique one-step sequence, and every count below is wrong."
            f"{_cols_txt} Fix it in **Log columns & costs…** in the rail.",
            icon=":material/error:",
        )

    if _gate_risk.high and st.session_state.get("mine_ok_fp") != _screen_fp:
        st.subheader("Mine a Use Case Map model")
        _full = _profile
        if filter_spec:
            _full, _ = _screen_log(log_bytes, log_kind, csv_columns, (),
                                   file_hash)

        def _of_total(now: int, total: int) -> str:
            if not filter_spec or total == now:
                return f"{now:,}"
            return f"{now:,} / {total:,}"

        g1, g2, g3, g4, g5, g6 = st.columns(6)
        g1.metric("Activities", _of_total(_profile.activities, _full.activities),
                  help="Kept / original when a log filter is active.")
        g2.metric("Cases", _of_total(_profile.cases, _full.cases))
        g3.metric("Events", _of_total(_profile.events, _full.events))
        g4.metric("Variants",
                  _of_total(_profile.seq_variants, _full.seq_variants),
                  help="Distinct activity sequences — what drives mining cost.")
        # Nothing is mined yet, so these two have no value to report.
        g5.metric("Maps", "—")
        g6.metric("Nodes", "—")

        if filter_spec:
            st.caption(
                f"Filtered log keeps {_profile.cases / max(_full.cases, 1):.0%} "
                f"of cases and "
                f"{_profile.activities / max(_full.activities, 1):.0%} of "
                "activities.")

        # Which columns these counts were read from. Shown because every number
        # on this panel is only as good as the mapping, and a wrong mapping is
        # otherwise invisible -- it produces plausible-looking counts.
        if log_kind in _TABLE_KINDS and csv_columns:
            st.caption(
                f"Read from — case: `{csv_columns[0]}` · "
                f"activity: `{csv_columns[1]}` · timestamp: `{csv_columns[2]}`"
                f"{_csv_start_caption(csv_columns, _late)}. "
                "Change these in **Log columns & costs…** in the rail."
            )

        # (The degenerate-mapping check runs above, outside this gate, so it is
        # not silenced once the user has consented to mine this log.)
        st.warning(_gate_risk.reason, icon=":material/hourglass_top:")
        if _split_screen is not None:
            # Which values, and how large: the counts above are the whole
            # log's, and the reductions below work on the whole log too.
            _big = _split_screen.high_values
            st.dataframe(
                pd.DataFrame([
                    {split_attribute: v,
                     "Cases": _split_screen.profiles[v].cases,
                     "Activities": _split_screen.profiles[v].activities,
                     "Variants": _split_screen.profiles[v].seq_variants}
                    for v in sorted(
                        _big, key=lambda v: -_split_screen.profiles[v].activities)
                ]), hide_index=True, width="stretch",
                height=min(38 + 35 * len(_big), 250))
            st.caption(
                f"The model is split by `{split_attribute}`: one model per "
                f"value, so each value is checked on its own. "
                f"{len(_big):,} of {len(_split_screen.profiles):,} values are "
                "over the limits"
                + ("." if len(_big) == len(_split_screen.profiles)
                   else "; the others mine quickly."))
        st.markdown(
            "**Reducing the log is the only remedy that keeps the model "
            "usable.** Faster miner settings exist, but on logs like this one "
            "they return a model with every activity and no control flow, "
            "which leaves nothing to cluster or synthesize scenarios from. "
            "Use **Filter the log…** in the sidebar:\n\n"
            "* **Activities by frequency rank** — drops rare activities. They "
            "disappear from the model entirely, and the alphabet shrinks.\n"
            "* **Trace variants by frequency rank** — keeps every activity but "
            "drops rare behaviour. This is usually the bigger win, because the "
            "number of distinct sequences is what drives the cost.\n\n"
            "The counts above update as you filter, so you can see what a "
            "reduction buys before committing to it."
        )

        # One-click reductions for the two conditions that trip the screen. They
        # write into the log filters (shown in the Filter the log… window) rather than a private
        # setting, so the choice is visible where filters live, survives a
        # refresh, and travels with an exported project.
        def _quick_filter(**spec) -> None:
            # Merge onto the filters already in force, never replace them. Two
            # reasons, and the second is not obvious: the variant slider's key
            # embeds a fingerprint of the *upstream* filters, so seeding it from
            # a spec that omits an active activity filter writes the value under
            # a key the live widget never reads — the variant reduction silently
            # does nothing, and the activity one is dropped from the spec that
            # gets re-seeded. Applying "keep 50 activities" then "keep 2000
            # variants" is exactly that case, and it reverted the alphabet.
            merged = {k: v for k, v in (tuple(p) for p in (filter_spec or ()))}
            merged.update(spec)
            pr: Dict[str, Any] = {}
            # ONE RULE FOR BOTH REDUCTIONS, and every bug in this gate came from
            # breaking it: a one-click reduction records *what it selected* in a
            # plain session entry, and never lives in a widget.
            #
            # Two independent reasons, each of which bit once:
            #   * a rank range is relative to a population, and any other filter
            #     moves that population — re-reading "the top 2,000 variants"
            #     after an activity reduction selected every remaining variant,
            #     so the cases it had dropped came back;
            #   * Streamlit owns widget state and may discard it on a rerun that
            #     changes nothing — answering the replay prompt was enough to
            #     reset the activity slider to its full range, which put the
            #     whole alphabet back.
            # Session entries we own are immune to the second, and naming the
            # selection is immune to the first.
            if "variant_ranks" in spec:
                _lo, _hi = spec["variant_ranks"]
                # ``base`` is this click's other filters, minus the rename
                # (already applied before it) and minus any earlier cap (so it
                # cannot nest).
                _base = tuple(sorted(
                    (k, v) for k, v in merged.items()
                    if k not in ("variant_ranks", "variant_cap", "rename_map")))
                st.session_state["_variant_cap"] = (int(_lo), int(_hi), _base)
            if "activity_ranks" in spec:
                _lo, _hi = spec["activity_ranks"]
                # Ranked on the log the gate is quoting — i.e. with the filters
                # already in force, including a variant reduction applied a
                # moment ago ("the 50 most frequent activities of 224").
                _ranked = _ranked_activities(
                    log_bytes, log_kind, csv_columns,
                    tuple(sorted(
                        (k, v) for k, v in merged.items()
                        if k != "activity_ranks")),
                    file_hash)
                st.session_state["_activity_cap"] = tuple(_ranked[_lo - 1:_hi])
            # The click's own rank range became a cap above; every other filter
            # already in force stays committed as it was (an activity rank range
            # survives a variant reduction, and the other way round).
            for _done in spec:
                merged.pop(_done, None)
            _seed = {k: v for k, v in merged.items()
                     if k not in ("variant_cap", "activity_cap")}
            _apply_filter_spec_to_state(tuple(sorted(_seed.items())), file_hash,
                                        pr)
            # Deliberately NOT consenting to mine here. The re-run re-screens the
            # reduced log: if it now passes both thresholds the gate does not
            # appear and mining just proceeds, and if the *other* condition is
            # still tripped the gate returns to offer that one too.
            st.rerun()

        _quick: List = []
        if _profile.seq_variants > 2500:
            _quick.append((
                f"Keep the 2,000 most frequent variants "
                f"(of {_profile.seq_variants:,})",
                dict(variant_ranks=(1, 2000)),
            ))
        if _profile.activities > 60:
            _quick.append((
                f"Keep the 50 most frequent activities "
                f"(of {_profile.activities:,})",
                dict(activity_ranks=(1, 50)),
            ))
        st.checkbox(
            "Skip replay-based metrics for this log",
            key="auto_metrics_off",
            help="Coverage and traversal counts require replaying the log "
                 "against the mined model, which is a second cost on top of "
                 "mining. Leave this on for a first look; the metrics can be "
                 "turned back on afterwards.",
        )

        # Every way forward on one row, all weighted the same: the reductions
        # are not lesser options than mining as-is, and on a log this size they
        # are usually the better one. A grey secondary button beside a primary
        # would say the opposite.
        _acts = _quick + [(("Mine using my filters"), None)]
        _cols = st.columns(len(_acts))
        for _i, (_label, _spec) in enumerate(_acts):
            _help = ("Apply this to the log filters (Filter the log… in the "
                     "sidebar), then re-check the log." if _spec else
                     "Mine the log as currently filtered — open Filter the log… "
                     "in the sidebar first if you want to reduce it further.")
            # Key on what the button *does*, never on its position. The row's
            # membership changes between renders — once a reduction is applied
            # its button drops out — so an index key silently re-points at a
            # different action, and the click that follows is attributed to
            # whatever now occupies that slot rather than to the button pressed.
            _key = ("gate_mine" if _spec is None
                    else "gate_quick_" + "_".join(sorted(_spec)))
            if _cols[_i].button(_label, key=_key, type="primary",
                                width="stretch", help=_help):
                if _spec is None:
                    st.session_state["mine_ok_fp"] = _screen_fp
                    st.rerun()
                _quick_filter(**_spec)

        if len(_quick) > 1:
            st.caption(
                "Both reductions apply here. Either one re-checks the log "
                "afterwards, so you can apply the second as well before mining.")
        elif _quick:
            st.caption(
                "The reduction appears in **Filter the log…** (sidebar), and "
                "mining starts once the log is under the thresholds.")
        _end_run()

    # ---- Replay gate: metrics cost a second pass over the log ------------------
    # The model itself is cheap once mined; the replay-based metrics (coverage,
    # traversal counts) are a separate pass that on a big log dominates
    # everything. Unlike mining, its cost *can* be measured — replay is close
    # to linear in cases — so this probes rather than guesses, and only asks
    # when the answer is "this will take a while". Most logs finish inside the
    # 5s probe and are never interrupted.
    # Removing infrequent paths needs the same replay (of the unpruned tree) to
    # know how often each branch is walked, so it goes through the same gate. The
    # estimate below times that unpruned tree, which is the costly one.
    _metrics_wanted = _wants_traversal(overlay_nodes, overlay_edges)
    _replay_wanted = _metrics_wanted or bool(prune_spec_wanted)
    # What the replay is for, named in the prompts below so a user who only
    # asked to remove infrequent paths is not told about "metrics".
    _replay_needs = []
    if _metrics_wanted:
        _replay_needs.append("the replay-based metrics (coverage, traversal "
                             "counts)")
    if prune_spec_wanted:
        _replay_needs.append("the removal of infrequent paths")
    _replay_what = " and ".join(_replay_needs)
    _replay_what_single = (len(_replay_needs) == 1 and not _metrics_wanted)
    _replay_fp = replay_fingerprint(inp)


    def _replay_cost() -> Dict[str, Any]:
        """The replay's measured cost: on the whole-log model, or, for a
        split model, per value on that value's own model (#167)."""
        if split_attribute:
            return _replay_estimate_split(
                log_bytes, log_kind, csv_columns, noise_threshold, filter_spec,
                split_attribute, file_hash)
        return _replay_estimate(log_bytes, log_kind, csv_columns,
                                noise_threshold, filter_spec, file_hash)


    _replay_state = st.session_state.get("replay_choice")
    _replay_choice = (_replay_state.get("choice")
                      if isinstance(_replay_state, dict)
                      and _replay_state.get("fp") == _replay_fp else None)
    # The pre-mining screen's opt-out is a standing "no" until revisited here.
    if _replay_choice is None and st.session_state.get("auto_metrics_off"):
        _replay_choice = "drop"
    _replay_ok = False

    if _replay_wanted:
        if _replay_choice == "go":
            _replay_ok = True
        elif _replay_choice in ("drop", "postpone"):
            # (C) Metrics were switched off, and a metric now needs them. Remind
            # with the estimate rather than silently showing empty counts.
            _est = _replay_cost()
            _c1, _c2 = st.columns([3, 2])
            _c1.info(
                f"{_replay_what[0].upper() + _replay_what[1:]} "
                f"{'is' if _replay_what_single else 'are'} off for this log: "
                f"{'it needs' if _replay_what_single else 'they need'} a replay "
                "of the log on the model, which should take about "
                f"**{_est['estimated_total_s']:.0f}s**.",
                icon=":material/query_stats:")
            if _c2.button("Run the replay now", key="replay_now",
                          width="stretch"):
                st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                     "choice": "go"}
                st.session_state["auto_metrics_off"] = False
                st.rerun()
            if _c2.button("Leave it off", key="replay_leave_off",
                          width="stretch"):
                st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                     "choice": "drop"}
                st.rerun()
        else:
            # (B) Undecided: measure before asking. A completed probe means the
            # real run is about as quick, so it proceeds without interrupting.
            _est = _replay_cost()
            if _est["complete"]:
                _replay_ok = True
                st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                     "choice": "go"}
            else:
                _mins = _est["estimated_total_s"] / 60.0
                _pretty = (f"{_est['estimated_total_s']:.0f} seconds"
                           if _mins < 1.5 else f"about {_mins:.0f} minutes")
                st.warning(
                    f"Replaying this log on "
                    f"{'the models of the split' if split_attribute else 'the model'}"
                    f" is estimated to take **{_pretty}** "
                    f"(measured on {_est['sampled_cases']:,} of "
                    f"{_est['total_cases']:,} cases). Roughly "
                    f"{_est['noise_rate'] * 100:.0f}% of the sampled cases did "
                    "not fit the model. The model below is already mined — the "
                    f"replay is only needed for {_replay_what}. Time metrics "
                    "such as sojourn are read straight from the log and are "
                    "computed either way.",
                    icon=":material/timer:")
                _b1, _b2, _b3 = st.columns(3)
                if _b1.button("Run the replay", width="stretch",
                              key="replay_go"):
                    st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                         "choice": "go"}
                    st.rerun()
                if _b2.button("Skip the replay", width="stretch",
                              key="replay_drop",
                              help="Leave out what needs it (the replay-based "
                                   "metrics, the removal of infrequent paths). "
                                   "The model, scenarios and exports all still "
                                   "work."):
                    st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                         "choice": "drop"}
                    st.rerun()
                if _b3.button("Not now", width="stretch", key="replay_later",
                              help="Skip for the moment. You will be asked "
                                   "again when something needs the replay."):
                    st.session_state["replay_choice"] = {"fp": _replay_fp,
                                                         "choice": "postpone"}
                    st.rerun()

    # The pruning actually in force: it needs the replay. A split model and the
    # Family / Compare models are pruned too, each from its own cases.
    prune_spec: Tuple = prune_spec_wanted if _replay_ok else ()
    return Gate(prune_spec, _replay_ok, _metrics_wanted, _replay_fp)
