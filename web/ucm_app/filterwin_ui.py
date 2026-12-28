"""The Filter the log… window (V7, #190; moved out of the app script by
#312), beside its logic in :mod:`ucm_app.filterwin`, which has no Streamlit
in it.

A window over a DRAFT of the filters: a live summary of what the draft
keeps, one tab per kind of filter in the order they apply, and nothing
mined until "Apply & re-mine". The draft is a plain session dict
(``_fw.DRAFT``); each widget is seeded from it before it is drawn and
writes back through its on_change, because Streamlit drops the state of a
widget it does not draw, and only the open tab's widgets are drawn.

The app script uses the names at the end of this module. What it knows of
the log reaches the window as one mapping (``ctx``): the log's bytes, kind,
columns and hash, the rename map, the base specification, the activities
and the span of dates. Nothing is kept in a module variable: the draft and
every widget's value are in the session.

The cached functions are imported by name from :mod:`ucm_app.logdata`, as
the script imported them, so that ``tools/cache_audit.py`` reads the calls.
"""
from __future__ import annotations

import secrets
from datetime import date
from pathlib import Path
from typing import Any, Dict

import pandas as pd
import streamlit as st

from pm4py_ucm.util import privacy as _privacy_lib

from ucm_app import calwin as _calwin
from ucm_app import filterwin as _fw
from ucm_app import guide_ui as _guideui
from ucm_app import windows as _win
from ucm_app.logdata import (
    _activity_counts,
    _case_attribute_info,
    _case_start_histogram,
    _duration_percentiles,
    _endpoint_counts,
    _filter_counts,
    _log_filter_options,
    _privacy_columns,
    _privacy_mapping,
    _repeat_stats,
    _trace_length_stats,
    _variant_filter_options,
)
from ucm_app.constants import _NONE_OPT, _RES_OTHER
from ucm_app.logio import _arg_fingerprint, _safe_download_name
from ucm_app.ui import _image


def _fw_draft() -> Dict[str, Any]:
    return st.session_state.setdefault(
        _fw.DRAFT, {"filters": {}, "activity_cap": None, "variant_cap": None})


def _fw_set(key: str, value) -> None:
    """Set (or, for ``None``, clear) one draft filter."""
    flt = _fw_draft()["filters"]
    if value is None:
        flt.pop(key, None)
    else:
        flt[key] = value


def _fw_seed(widget_key: str, value) -> None:
    """Seed a window widget from the draft unless it is already drawn."""
    if widget_key not in st.session_state:
        st.session_state[widget_key] = value


#: The Privacy tab's "Smallest group" field (#264): the draft of the
#: project setting ``cfg_privacy_min_group``.
_FW_MIN_GROUP = _win.draft_key("filter", "cfg_privacy_min_group")

#: Every widget key the window uses, so Reset / Cancel / reopening can drop
#: them and the next draw re-seeds from the draft.
_FW_WIDGETS = ("fw_arank", "fw_excl", "fw_search", "fw_show", "fw_attr",
               "fw_from", "fw_to", "fw_cyc", "fw_vrank", "fw_vpct",
               "fw_starts", "fw_ends", "fw_len", "fw_req", "fw_reqmode",
               "fw_forbid", "fw_rep_on", "fw_rep_keep", "fw_rep_within",
               "fw_rep_acts", "fw_priv_on", "fw_priv_cases", "fw_priv_res",
               "fw_priv_roles", "fw_priv_time", "fw_priv_attrs",
               "fw_priv_jitter", _FW_MIN_GROUP)


def _fw_drop_widgets() -> None:
    for _k in _FW_WIDGETS:
        st.session_state.pop(_k, None)
    for _k in [k for k in st.session_state if str(k).startswith("fw_tbl::")]:
        st.session_state.pop(_k, None)


def _filter_open() -> None:
    """Seed the draft from the committed filters (the rail button)."""
    ss = st.session_state
    ss[_fw.DRAFT] = {
        "filters": dict(ss.get(_fw.COMMITTED) or {}),
        "activity_cap": ss.get("_activity_cap"),
        "variant_cap": ss.get("_variant_cap"),
        "min_group": _min_group(),
    }
    ss.setdefault(_fw.TAB, _fw.TAB_IDS[0])
    _fw_drop_widgets()


def _min_group() -> int:
    """The export check's smallest group (#264): a setting of the project,
    edited in the Privacy tab, not a filter (changing it re-mines
    nothing)."""
    try:
        return max(1, int(st.session_state.get(
            "cfg_privacy_min_group") or _privacy_lib.MIN_GROUP))
    except (TypeError, ValueError):
        return _privacy_lib.MIN_GROUP


def _filter_reset() -> None:
    st.session_state[_fw.DRAFT] = {
        "filters": {}, "activity_cap": None, "variant_cap": None,
        "min_group": _fw_draft().get("min_group") or _min_group()}
    _fw_drop_widgets()


def _filter_apply() -> None:
    ss = st.session_state
    d = _fw_draft()
    ss[_fw.COMMITTED] = _fw.coerce(d["filters"])
    ss["cfg_privacy_min_group"] = max(
        1, int(d.get("min_group") or _min_group()))
    for _key, _val in (("_activity_cap", d["activity_cap"]),
                       ("_variant_cap", d["variant_cap"])):
        if _val:
            ss[_key] = _val
        else:
            ss.pop(_key, None)
    ss.pop(_fw.DRAFT, None)
    _fw_drop_widgets()


def _filter_cancel() -> None:
    st.session_state.pop(_fw.DRAFT, None)
    _fw_drop_widgets()


def _fw_summary(counts, totals) -> None:
    """The live summary: cases kept with a bar, then events, activities,
    variants as "kept of all"."""
    c, e, a, v = counts
    tc, te, ta, tv = totals
    pct = (100.0 * c / tc) if tc else 0.0
    st.html(
        '<div class="pm-fw-sum">'
        '<div class="pm-fw-sum__cases">'
        f'<div class="pm-fw-bar"><div style="width:{pct:.1f}%"></div></div>'
        f'<span><b>{c:,} of {tc:,} cases</b> kept ({pct:.0f}%)</span></div>'
        f'<span><b>{e:,} of {te:,}</b> events</span>'
        f'<span><b>{a:,} of {ta:,}</b> activities</span>'
        + (f'<span><b>{v:,} of {tv:,}</b> variants</span>' if v <= tv else
           # Trimming to a window cuts cases short, which makes new
           # sequences: more variants than the whole log, not "246 of 164".
           f'<span><b>{v:,}</b> variants (whole log: {tv:,})</span>')
        + '</div>'
        '<style>'
        '.pm-fw-sum{display:flex;flex-wrap:wrap;gap:6px 22px;align-items:end;'
        'border:1px solid var(--pm-border);border-radius:10px;'
        'padding:10px 14px;font-size:14px;color:var(--pm-ink)}'
        '.pm-fw-sum__cases{flex:1 1 260px;min-width:220px}'
        '.pm-fw-bar{height:10px;border-radius:5px;background:var(--pm-hover);'
        'overflow:hidden;margin-bottom:4px}'
        '.pm-fw-bar>div{height:100%;background:#e0473c;border-radius:5px}'
        '</style>')


def _fw_table_edited(tbl_key: str, rows) -> None:
    """A tick or untick in the activities table (a callback, so the summary
    above is recomputed with it on the same run)."""
    ed = st.session_state.get(tbl_key) or {}
    excl = set(_fw_draft()["filters"].get("exclude_activities") or ())
    for i, chg in (ed.get("edited_rows") or {}).items():
        if "keep" not in chg or int(i) >= len(rows):
            continue
        (excl.discard if chg["keep"] else excl.add)(rows[int(i)])
    _fw_set("exclude_activities", tuple(sorted(excl)) or None)
    st.session_state.pop("fw_excl", None)


def _fw_exclude_hits(names, keep_only: bool) -> None:
    """*Exclude matches* / *Keep only matches* (callbacks)."""
    hits = set(_fw.matches(names, st.session_state.get("fw_search", "")))
    excl = set(_fw_draft()["filters"].get("exclude_activities") or ())
    excl = (set(names) - hits) if keep_only else (excl | hits)
    _fw_set("exclude_activities", tuple(sorted(excl)) or None)
    st.session_state.pop("fw_excl", None)


def _fw_activities_tab(ctx, dspec) -> None:
    d = _fw_draft()
    flt = d["filters"]
    pop_spec = _fw.before(dspec, _fw.stage("activities"))
    acts = _activity_counts(ctx["log_bytes"], ctx["log_kind"],
                            ctx["csv_columns"], pop_spec, ctx["file_hash"])
    n = len(acts)
    if not n:
        st.info("No activities to filter.")
        return
    names = [a for a, _ in acts]
    if d["activity_cap"]:
        _cap = d["activity_cap"]
        cc1, cc2 = st.columns([3, 1], vertical_alignment="center")
        cc1.caption(f"One-click reduction: the {len(_cap):,} most frequent "
                    "activities as they stood when it was applied.")
        cc2.button("Remove", key="fw_acap_rm", icon=":material/close:",
                   width="stretch",
                   on_click=lambda: _fw_draft().update(activity_cap=None))

    left, right = st.columns([1.15, 1], gap="medium")
    with left:
        cum = _fw.cumulative_share(x for _, x in acts)
        _fw_seed("fw_arank", tuple(flt.get("activity_ranks") or (1, n)))
        lo, hi = st.session_state["fw_arank"]
        lo, hi = max(1, min(lo, n)), max(1, min(hi, n))
        share = cum[hi - 1] - (cum[lo - 2] if lo > 1 else 0.0)
        st.markdown(f"**Keep the most frequent activities:** ranks "
                    f"{lo}–{hi} = **{share:.1f}%** of events")
        _curve = pd.DataFrame({"rank": range(1, n + 1), "share": cum})
        _curve["kept"] = _curve["rank"].between(lo, hi)
        import altair as alt
        _base = alt.Chart(_curve).encode(
            x=alt.X("rank:Q", title="activity rank (1 = most frequent)",
                    scale=alt.Scale(domain=[1, max(n, 2)], nice=False)),
            y=alt.Y("share:Q", title="% of events",
                    scale=alt.Scale(domain=[0, 100])))
        _chart = (
            _base.transform_filter("datum.kept").mark_area(
                color="#e0473c", opacity=0.15)
            + _base.mark_line(color="#e0473c")
            + alt.Chart(pd.DataFrame({"r": [hi]})).mark_rule(
                color="#e0473c", strokeDash=[4, 3]).encode(x="r:Q"))
        st.altair_chart(_chart.properties(height=150), width="stretch")
        if n > 1:
            def _on_arank():
                _fw_set("activity_ranks",
                        _fw.clamp_range(st.session_state["fw_arank"], n))
            st.slider("Activities by frequency rank", 1, n, key="fw_arank",
                      on_change=_on_arank, label_visibility="collapsed",
                      help="Rank 1 = most frequent. Drag the ends to keep the "
                           "most frequent, the least frequent, or a middle "
                           "band.")
    with right:
        _fw_seed("fw_search", "")
        q = st.text_input("Find activities", key="fw_search",
                          placeholder="part of a name", icon=":material/search:")
        hits = _fw.matches(names, q)
        if q.strip():
            st.caption(f"{len(hits):,} match{'es' if len(hits) != 1 else ''}")
        b1, b2 = st.columns(2)
        b1.button("Exclude matches", key="fw_ex_m", width="stretch",
                  disabled=not hits, on_click=_fw_exclude_hits,
                  args=(names, False))
        b2.button("Keep only matches", key="fw_keep_m", width="stretch",
                  disabled=not hits, on_click=_fw_exclude_hits,
                  args=(names, True))

        def _on_excl():
            _fw_set("exclude_activities",
                    tuple(sorted(st.session_state["fw_excl"])) or None)
        _fw_seed("fw_excl", [a for a in names
                             if a in set(flt.get("exclude_activities") or ())])
        st.multiselect("Excluded by hand", options=names, key="fw_excl",
                       on_change=_on_excl, placeholder="none",
                       help="Dropped from every trace, whatever their rank. "
                            "Remove a chip to bring one back.")

    # The table: never every row at once — it scrolls in a fixed height and
    # the chips and the search narrow it.
    spec_now = dict(_fw.build_spec(None, d["activity_cap"], None, flt))
    rows = []
    for r, (a, x) in enumerate(acts, start=1):
        why = _fw.why_out(r, a, spec_now)
        rows.append({"keep": not why, "#": r, "activity": a, "events": x,
                     "why out": why})
    _fw_seed("fw_show", "All")
    show = st.segmented_control("Show", ["All", "Kept", "Out"], key="fw_show",
                                label_visibility="collapsed")
    if show == "Kept":
        rows = [r for r in rows if r["keep"]]
    elif show == "Out":
        rows = [r for r in rows if not r["keep"]]
    if q.strip():
        rows = [r for r in rows if r["activity"] in set(hits)]
    n_kept = sum(1 for r in rows if r["keep"])
    st.caption(f"Showing {len(rows):,} of {n:,} · {n_kept:,} kept · sorted by "
               "frequency. Untick a row to exclude it; tick an excluded one "
               "to bring it back (rows out by rank follow the slider).")
    _tbl_key = "fw_tbl::" + _arg_fingerprint(
        tuple(r["activity"] for r in rows), tuple(r["keep"] for r in rows))
    if rows:
        st.data_editor(
            pd.DataFrame(rows), key=_tbl_key, hide_index=True,
            width="stretch", height=min(36 * (len(rows) + 1) + 3, 320),
            disabled=["#", "activity", "events", "why out"],
            on_change=_fw_table_edited,
            args=(_tbl_key, [r["activity"] for r in rows]),
            column_config={
                "keep": st.column_config.CheckboxColumn("", width=40),
                "#": st.column_config.NumberColumn(width=50),
                "events": st.column_config.ProgressColumn(
                    "events", format="%d", min_value=0,
                    max_value=max(x for _, x in acts)),
            },
        )


#: Where the ƒ language is documented in full.
_FORMULA_DOC_URL = ("https://github.com/ProcessMining-uOttawa/pm4py-ucm/"
                    "blob/main/web/README.md#the-ƒ-custom-formula-language")


def _fw_formula_reference() -> None:
    """The ƒ language at a glance (``formula.REFERENCE``), with a link to
    its full description. Shared by the filter window and the dashboards
    view, so the two never describe different languages."""
    from pm4py_ucm.algo.dashboards.formula import REFERENCE
    for title, rows in REFERENCE:
        st.markdown(f"**{title}**")
        st.markdown("\n".join(
            ["| Write | To get |", "|---|---|"]
            + [f"| `{syn}` | {what} |" for syn, what in rows]))
    st.caption("Names are case-sensitive and quoted. Activities and "
               "attributes must exist in the log; the filter says so when "
               f"they do not. [Full description]({_FORMULA_DOC_URL}).")


def _fw_check_formula(text: str, attrs, activities, starts=None, ends=None):
    """``(ok, problems)`` for an ƒ filter: a parse error, or anything that
    would make it select nothing (see ``predicate_problems``). A filter that
    is not ok is never applied: it would empty the log."""
    from pm4py_ucm.algo.dashboards import parse_formula, predicate_problems
    from pm4py_ucm.algo.dashboards.formula import FormulaError
    try:
        ast = parse_formula(text)
    except FormulaError as exc:
        return False, [f"Does not read as a formula: {exc}"]
    probs = predicate_problems(ast, activities=activities, attributes=attrs,
                               starts=starts, ends=ends)
    return not probs, probs


def _fw_set_formula(text: str, attrs, activities, starts=None,
                    ends=None) -> None:
    """Validate first, then set the draft — in a callback, so the summary at
    the top of the window counts the result on the same run."""
    text = (text or "").strip()
    d = _fw_draft()
    if not text:
        d.pop("attr_problems", None)
        _fw_set("attr_expr", None)
        return
    ok, probs = _fw_check_formula(text, attrs, activities, starts, ends)
    if ok:
        d.pop("attr_problems", None)
        _fw_set("attr_expr", text)
    else:
        d["attr_problems"] = (text, probs)
        _fw_set("attr_expr", None)


def _fw_cases_tab(ctx, dspec) -> None:
    flt = _fw_draft()["filters"]
    pop = _fw.before(dspec, _fw.stage("cases"))
    # Arguments spelled out: tools/cache_audit.py cannot see through *args.
    info = _case_attribute_info(ctx["log_bytes"], ctx["log_kind"],
                                ctx["csv_columns"], pop, ctx["file_hash"])
    attrs = _fw.attribute_map(info)
    acts = [a for a, _ in _activity_counts(
        ctx["log_bytes"], ctx["log_kind"], ctx["csv_columns"], pop,
        ctx["file_hash"])]
    q = _duration_percentiles(ctx["log_bytes"], ctx["log_kind"],
                              ctx["csv_columns"], pop, ctx["file_hash"])
    starts, ends = _endpoint_counts(ctx["log_bytes"], ctx["log_kind"],
                                    ctx["csv_columns"], pop, ctx["file_hash"])
    examples = _fw.example_formulas(info, acts,
                                    (q[50] / 86400.0) if q else None,
                                    starts=starts, ends=ends)

    s_acts = [x for x, _ in starts]
    e_acts = [x for x, _ in ends]

    def _on_attr():
        _fw_set_formula(st.session_state.get("fw_attr", ""), attrs, acts,
                        s_acts, e_acts)

    def _use(text):
        st.session_state["fw_attr"] = text
        _fw_set_formula(text, attrs, acts, s_acts, e_acts)

    # A formula restored from a project or kept from an earlier draft is
    # checked against this log too: one naming a missing attribute would
    # keep no case.
    if flt.get("attr_expr") and "fw_attr" not in st.session_state:
        ok, _p = _fw_check_formula(flt["attr_expr"], attrs, acts, s_acts,
                                   e_acts)
        if not ok:
            _fw_set_formula(flt["attr_expr"], attrs, acts, s_acts, e_acts)
            st.rerun(scope="fragment")
    _fw_seed("fw_attr", flt.get("attr_expr")
             or (_fw_draft().get("attr_problems") or ("",))[0])
    h1, h3, h2 = st.columns([2.4, 1.1, 1.1], vertical_alignment="bottom")
    h1.markdown("**Keep the cases where (ƒ)**")
    with h3.popover("ƒ reference", icon=":material/menu_book:",
                    width="stretch",
                    help="Every function and operator of the ƒ language, "
                         "with examples."):
        _fw_formula_reference()
    with h2.popover("Attributes", icon=":material/list:", width="stretch",
                    help="The case attributes of this log, their kind and "
                         "their values or range; the activities cases "
                         "start and end with."):
        if info:
            st.dataframe(pd.DataFrame(_fw.attribute_table(info)),
                         hide_index=True, width="stretch",
                         column_config={"values / range": st.column_config.
                                        TextColumn(width="large")})
            st.caption('Categorical: attr("Name") == "value" (or !=). '
                       'Numeric: attr("Name") > 500, <, >=, <=. Counted on '
                       "the whole log: this tab comes first.")
        else:
            st.caption("This log has no case attributes: use duration(), "
                       'contains("Activity"), count("Activity"), '
                       'starts_with / ends_with("Activity", …) or '
                       "time_between(a, b).")
        if starts or ends:
            st.markdown("**Start and end activities** (cases)")
            _n = max(len(starts), len(ends))
            st.dataframe(pd.DataFrame({
                "cases start with": [f"{a} ({n:,})" for a, n in starts]
                + [""] * (_n - len(starts)),
                "cases end with": [f"{a} ({n:,})" for a, n in ends]
                + [""] * (_n - len(ends))}),
                hide_index=True, width="stretch")
            st.caption('starts_with("A", "B") is true when a case starts '
                       "with any of them (at its earliest start); ends_with "
                       "likewise at its latest completion. A tie counts "
                       "every activity at that instant.")
    st.text_area(
        "Keep the cases where (ƒ)", key="fw_attr", on_change=_on_attr,
        height=90, label_visibility="collapsed",
        placeholder=(examples[0][1] if examples else 'duration() > 5'),
        help="Keep the cases whose ƒ expression is true — the grammar of a "
             "custom dashboard metric. Categorical attribute: "
             'attr("Name") == "Value" (or !=). Numeric: attr("Name") > 500. '
             'With any value: has_value("Name"). '
             'Combine with and / or / not; functions duration() (days), '
             'count("Act"), contains("Act"), starts_with("A", "B", …), '
             'ends_with("Y", "Z", …), time_between(a, b). Evaluated on the '
             "case as recorded, before the Activities tab drops anything. "
             "Press Ctrl+Enter or click outside to check it. Empty keeps "
             "every case.")
    bad = _fw_draft().get("attr_problems")
    if bad and bad[0] == (st.session_state.get("fw_attr") or "").strip():
        st.error("Not applied — fix this first:\n\n"
                 + "\n".join(f"* {p}" for p in bad[1]),
                 icon=":material/error:")
    elif flt.get("attr_expr"):
        st.caption(":material/check: Applied in the draft (see the counts "
                   "above).")
    if examples:
        st.caption("Examples from this log — click one to use it:")
        with st.container(horizontal=True, gap="small"):
            for i, (what, text) in enumerate(examples):
                st.button(f"`{text}`", key=f"fw_ex_{i}",
                          help=f"Keeps {what}.",
                          on_click=_use, args=(text,), type="tertiary")


def _fw_kept(ctx, pop, extra) -> str:
    """The words "keeps N of M cases" for one cleaning filter on its own
    (``extra`` added to the tab's population ``pop``)."""
    base = dict(pop)
    total = _filter_counts(ctx["log_bytes"], ctx["log_kind"],
                           ctx["csv_columns"], tuple(sorted(base.items())),
                           ctx["file_hash"])[0]
    base.update(extra)
    kept = _filter_counts(ctx["log_bytes"], ctx["log_kind"],
                          ctx["csv_columns"], tuple(sorted(base.items())),
                          ctx["file_hash"])[0]
    pct = 100.0 * kept / total if total else 0.0
    return f"keeps **{kept:,} of {total:,} cases** ({pct:.0f}%)"


# ---- Privacy (#186) ----------------------------------------------------------

#: The Privacy tab's switches → their widget keys.
_FW_PRIV_KEYS = {"cases": "fw_priv_cases", "resources": "fw_priv_res",
                 "roles": "fw_priv_roles", "time_shift": "fw_priv_time"}
_PRIV_LABEL = {"keep": "keep", "drop": "drop", "pseudonymise": "pseudonymise",
               "bin": "bin (numbers)", "numbers": "keep numbers only"}


def _privacy_in_use() -> set:
    """Columns other settings rely on (split, family, a custom performer
    attribute): they may be pseudonymised but not dropped or binned."""
    ss = st.session_state
    used = set()
    if ss.get("cfg_split_attr") not in (None, _NONE_OPT):
        used.add(str(ss["cfg_split_attr"]))
    used.update(str(a) for a in ss.get("cfg_family_attrs") or ())
    if ss.get("cfg_resource_choice") == _RES_OTHER:
        used.update(a.strip() for a in str(
            ss.get("cfg_resource_custom", "")).split(",") if a.strip())
    return used


def _privacy_switch(log, old, new, filters: Dict[str, Any]) -> Dict[str, Any]:
    """``filters`` restated for a change of the privacy step from ``old`` to
    ``new`` (``log`` = (bytes, kind, csv_columns, file_hash))."""
    if old == new:
        return dict(filters)
    old_map = _privacy_mapping(log[0], log[1], log[2], old or (), log[3])
    new_map = _privacy_mapping(log[0], log[1], log[2], new or (), log[3])
    out = _fw.carry_filters(filters, old_map, new_map)
    if new:
        out["pseudonymise"] = new
    else:
        out.pop("pseudonymise", None)
    return out


def _fw_priv_set(ctx, new) -> None:
    """Put a new privacy setting in the draft, carrying the ƒ condition and
    the time window across, and let their widgets re-seed."""
    d = _fw_draft()
    flt = d["filters"]
    log = (ctx["log_bytes"], ctx["log_kind"], ctx["csv_columns"],
           ctx["file_hash"])
    carried = _privacy_switch(log, flt.get("pseudonymise"), new, flt)
    if carried.get("attr_expr") != flt.get("attr_expr") or any(
            carried.get(k) != flt.get(k) for k in ("time_from", "time_to")):
        d["priv_carried"] = True
    flt.clear()
    flt.update(carried)
    d.pop("attr_problems", None)
    for k in ("fw_attr", "fw_from", "fw_to"):
        st.session_state.pop(k, None)


def _fw_priv_changed(ctx) -> None:
    """Any Privacy control changed: rebuild the setting from the widgets."""
    ss = st.session_state
    if not ss.get("fw_priv_on"):
        _fw_priv_set(ctx, None)
        return
    defaults = dict(_fw.PRIVACY_DEFAULTS)
    cur = dict(_fw_draft()["filters"].get("pseudonymise") or defaults)
    new = {k: bool(ss.get(w, defaults[k])) for k, w in _FW_PRIV_KEYS.items()}
    new["attributes"] = dict(cur.get("attributes") or ())
    # Each case moved by its own random weeks: a seed drawn once, when it
    # is turned on, and kept, so the same settings give the same shifts.
    new["case_jitter"] = int(ss.get("fw_priv_jitter") or 0)
    new["seed"] = int(cur.get("seed") or 0) or (secrets.randbelow(2 ** 31 - 1)
                                               + 1)
    # A table edit: the rows it was drawn with are in the draft.
    names = _fw_draft().get("priv_rows") or ()
    numeric = set(_fw_draft().get("priv_numeric") or ())
    used = _privacy_in_use()
    cost = set(ss.get("cfg_cost_cols") or ())
    notes = []
    for i, change in ((ss.get("fw_priv_attrs") or {}).get(
            "edited_rows") or {}).items():
        i = int(i)
        if "Action" not in change or i >= len(names):
            continue
        col, how = names[i], change["Action"]
        how = next((k for k, v in _PRIV_LABEL.items() if v == how), how)
        if col in cost and how not in ("keep", "numbers"):
            how = "numbers"
            notes.append(f"`{col}` is a cost: its numbers are kept, and "
                         "anything else is left out.")
        if how == "bin" and col not in numeric:
            how = "pseudonymise"
            notes.append(f"`{col}` is not numeric: pseudonymised instead "
                         "of binned.")
        if how in ("drop", "bin", "numbers") and col in used:
            how = "pseudonymise"
            notes.append(f"`{col}` is used by a split, the family or the "
                         "performers: pseudonymised instead.")
        new["attributes"][col] = how
    _fw_draft()["priv_notes"] = notes
    _fw_priv_set(ctx, _fw.coerce_privacy(new))


def _fw_min_group_changed() -> None:
    _fw_draft()["min_group"] = max(
        1, int(st.session_state.get(_FW_MIN_GROUP) or 1))


def _fw_privacy_tab(ctx, dspec) -> None:
    """Pseudonymise case IDs, people and chosen attributes (#186), first,
    on the whole log."""
    ss = st.session_state
    d = _fw_draft()
    cur = d["filters"].get("pseudonymise")
    rows, have = _privacy_columns(ctx["log_bytes"], ctx["log_kind"],
                                  ctx["csv_columns"], ctx["file_hash"])
    st.markdown("**Pseudonymise** — numbered names instead of case IDs, "
                "people and chosen attributes")
    st.caption("Applied first, on the whole log: every view, export and "
               "bundle then shows only pseudonyms. *Case 1* is the first "
               "case to start, *Resource 1* the busiest. Pseudonymisation is "
               "**not anonymisation**: a rare path, a small group or an exact "
               "duration can still point to a person.")
    _fw_seed("fw_priv_on", bool(cur))
    _fw_seed(_FW_MIN_GROUP, int(d.get("min_group") or _min_group()))
    c_on, c_k = st.columns([1.6, 1], vertical_alignment="bottom")
    c_on.toggle("Pseudonymise this log", key="fw_priv_on",
                on_change=_fw_priv_changed, args=(ctx,))
    c_k.number_input(
        "Smallest group (export check)", min_value=1, max_value=1000,
        step=1, key=_FW_MIN_GROUP, on_change=_fw_min_group_changed,
        help="When you save a bundle or export the log, **Save…** lists "
             "what the file contains and flags attribute values and "
             "variants shared by fewer cases than this. It changes what is "
             "flagged, never the log. Saved in the project.")
    if not ss.get("fw_priv_on"):
        return
    opts = dict(cur or _fw.PRIVACY_DEFAULTS)
    # Seeded in the run that draws them (see _fw_repeats_section).
    for k, w in _FW_PRIV_KEYS.items():
        _fw_seed(w, bool(opts.get(k)))
    c1, c2 = st.columns(2)
    c1.checkbox(f"Case IDs → *Case 1 … Case {have['cases']:,}*",
                key="fw_priv_cases", on_change=_fw_priv_changed, args=(ctx,),
                help="Numbered by when each case starts (after any "
                     "per-case shift).")
    n_res, n_roles = have["resources"], have["roles"]
    c1.checkbox("Resources → *Resource 1 …*"
                + (f" ({n_res:,})" if n_res else " (none in this log)"),
                key="fw_priv_res", on_change=_fw_priv_changed, args=(ctx,),
                disabled=not n_res,
                help="`org:resource`, numbered by events, busiest first. "
                     "A performer attribute of your own: pseudonymise it "
                     "in the table below.")
    c2.checkbox("Roles → *Role 1 …*"
                + (f" ({n_roles:,})" if n_roles else " (none in this log)"),
                key="fw_priv_roles", on_change=_fw_priv_changed, args=(ctx,),
                disabled=not n_roles,
                help="`org:role`. Roles are often fine to share, and "
                     "useful to the reader.")
    c2.checkbox("Shift dates by whole weeks", key="fw_priv_time",
                on_change=_fw_priv_changed, args=(ctx,),
                help="Every timestamp moves so the first event falls in the "
                     "week of 3 January 2000. Durations, orderings and "
                     "weekdays stay exactly the same.")
    _fw_seed("fw_priv_jitter", int(opts.get("case_jitter") or 0))
    c2.number_input(
        "…and each case by a random ± weeks (0 = off)", min_value=0,
        max_value=_fw.MAX_CASE_JITTER, step=1, key="fw_priv_jitter",
        on_change=_fw_priv_changed, args=(ctx,),
        help="Each case moves by its own whole number of weeks between −N "
             "and +N, every event of the case by the same amount: its "
             "order, durations and waits stay the same, but knowing one "
             "case's real date no longer reveals the others. Cases are "
             "numbered by their shifted start.")
    if int(ss.get("fw_priv_jitter") or 0):
        c2.caption(":material/warning: Blurs what compares cases over "
                   "calendar time: arrivals and throughput per week, trends, "
                   "workload (cases in progress together), and what the "
                   "time window selects.")

    cost = set(ss.get("cfg_cost_cols") or ())
    # A cost read as text can hold a word, even a name: it is listed.
    shown = sorted((r for r in rows if r[0] not in cost or not r[2]),
                   key=lambda r: r[0].lower())
    if shown:
        acts = dict(opts.get("attributes") or ())
        d["priv_rows"] = [r[0] for r in shown]
        d["priv_numeric"] = [r[0] for r in shown if r[2]]
        table = pd.DataFrame({
            "Attribute": [r[0] for r in shown],
            "Level": [r[1] for r in shown],
            "Values": [r[3] for r in shown],
            "Examples": [r[4] for r in shown],
            "Action": [_PRIV_LABEL[acts.get(r[0], "keep")] for r in shown]})
        st.markdown("**Other attributes**" + (
            " — the numbers of the cost columns ("
            + ", ".join(f"`{c}`" for c in sorted(cost)) + ") are kept"
            if cost else ""))
        st.data_editor(
            table, key="fw_priv_attrs", hide_index=True, width="stretch",
            disabled=["Attribute", "Level", "Values", "Examples"],
            on_change=_fw_priv_changed, args=(ctx,),
            column_config={"Action": st.column_config.SelectboxColumn(
                "Action", options=list(_PRIV_LABEL.values()),
                required=True, width="small",
                help="keep · drop the column · pseudonymise its values "
                     "(name 1, 2 … by frequency) · bin numbers into five "
                     "ranges · keep numbers only, for amounts among which "
                     "someone typed a word")},
            height=min(36 * (len(shown) + 1) + 3, 320))
    for note in d.get("priv_notes") or ():
        st.caption(":material/info: " + note)

    cur = d["filters"].get("pseudonymise")
    if not cur:
        st.caption("Nothing is pseudonymised with these choices.")
        return
    mapping = _privacy_mapping(ctx["log_bytes"], ctx["log_kind"],
                               ctx["csv_columns"], cur, ctx["file_hash"])
    if d.get("priv_carried"):
        st.caption(":material/sync_alt: The ƒ condition and the time window "
                   "are restated in the new values.")
    per = mapping[~mapping["column"].isin(
        ("(time shift)", "(case shift)"))].groupby(
        "column", sort=False).size()
    _names = {"case:concept:name": "case IDs", "org:resource": "resources",
              "org:role": "roles"}
    parts = [f"{n:,} {_names.get(c, f'`{c}` values')}"
             for c, n in per.items()]
    o = dict(cur)
    dropped = sum(1 for _c, a in o.get("attributes") or () if a == "drop")
    binned = sum(1 for _c, a in o.get("attributes") or () if a == "bin")
    if dropped:
        parts.append(f"{dropped} column{'s' if dropped > 1 else ''} dropped")
    if binned:
        parts.append(f"{binned} binned")
    if mapping.attrs.get("weeks"):
        parts.append(f"dates moved {mapping.attrs['weeks']:+,} weeks")
    if mapping.attrs.get("case_jitter"):
        parts.append(f"each case moved within ±{mapping.attrs['case_jitter']}"
                     " weeks")
    _note = _calwin.shift_note(ss.get(_calwin.KEY), mapping.attrs.get("weeks"),
                               mapping.attrs.get("case_jitter"))
    if _note:
        st.caption(":material/event_busy: " + _note)
    if mapping.attrs.get("case_jitter") and (
            d["filters"].get("time_from") or d["filters"].get("time_to")):
        st.caption(":material/date_range: The time window keeps its dates: "
                   "with each case moved by its own amount, it now selects "
                   "cases by their shifted dates.")
    st.caption("Pseudonymised: " + " · ".join(parts) + ".")
    m1, m2 = st.columns([1, 2], vertical_alignment="center")
    m1.download_button(
        "Mapping (.csv)", data=mapping.to_csv(index=False).encode("utf-8"),
        file_name=_safe_download_name(
            Path(ctx["log_name"]).stem + "-pseudonym-mapping", ".csv"),
        mime="text/csv", icon=":material/key:", on_click="ignore",
        key="fw_priv_map", width="stretch")
    m2.caption("Original → pseudonym, to re-identify findings yourself. "
               "Keep it apart: it is never put in a project, a bundle or "
               "an export.")


def _fw_repeats_section(ctx, dspec) -> None:
    """*Repeated events* (#184): collapse runs of one activity in a case to
    their first or last event, or merge them — applied right after the
    rename, before every other filter."""
    flt = _fw_draft()["filters"]
    pop = _fw.before(dspec, _fw.REPEATS_STAGE)
    cur = flt.get("collapse_repeats")
    st.markdown("**Repeated events** — the same activity several times in "
                "a row")
    # Every repeat in the log, whatever the settings: the scope's options.
    rows_all, *_rest = _repeat_stats(
        ctx["log_bytes"], ctx["log_kind"], ctx["csv_columns"], pop,
        ctx["file_hash"], None, None)
    interval = _rest[-1]
    if not rows_all and not cur:
        st.caption("No activity repeats consecutively in any case of this "
                   "log: nothing to collapse.")
        return
    st.caption("A form saved three times, a status written on every poll, a "
               "double click logged twice: such runs become self-loops on "
               "the map and inflate frequencies and rework. Applied first, "
               "right after the rename. On an interval log, overlapping "
               "events are concurrency, not a repeat.")
    removable = {a: n for a, _r, n, _c in rows_all}
    cost_cols = tuple(st.session_state.get("cfg_cost_cols") or ())

    def _on_change():
        ss = st.session_state
        if not ss.get("fw_rep_on"):
            _fw_set("collapse_repeats", None)
            return
        within = ss.get("fw_rep_within")
        _fw_set("collapse_repeats", _fw.coerce_repeats((
            tuple(ss.get("fw_rep_acts") or ()) or None,
            None if within is None else float(within),
            ss.get("fw_rep_keep") or "first", cost_cols)))

    _fw_seed("fw_rep_on", bool(cur))
    st.toggle("Collapse repeated events", key="fw_rep_on",
              on_change=_on_change,
              help="A run is consecutive events of one activity in a case. "
                   "Each run becomes one event.")
    if not st.session_state.get("fw_rep_on"):
        n_ev = sum(removable.values())
        st.caption(f"{len(removable):,} activit"
                   f"{'y repeats' if len(removable) == 1 else 'ies repeat'}"
                   f" in a row; collapsing would remove up to {n_ev:,} "
                   "events.")
        return
    # Seeded here, in the run that draws them: a value seeded while the
    # section was folded (toggle off) reached the segmented control as no
    # selection at all.
    _fw_seed("fw_rep_keep", cur[2] if cur else "first")
    _fw_seed("fw_rep_within",
             int(cur[1]) if cur and cur[1] is not None else None)
    _fw_seed("fw_rep_acts", list(cur[0] or ()) if cur else [])
    k1, k2 = st.columns([3, 2], vertical_alignment="bottom")
    k1.segmented_control(
        "Keep", list(_fw.REPEAT_KEEP), key="fw_rep_keep", required=True,
        format_func=_fw.REPEAT_KEEP.get, on_change=_on_change,
        help="**First** / **Last**: the run's first or last event, as "
             "recorded. **Merge**: one event with the first event's "
             "performer and attributes, from the first start to the last "
             "completion" + (", the cost columns summed" if cost_cols
                             else "") + ".")
    k2.number_input("Only when each follows within (s)", min_value=0,
                    step=1, key="fw_rep_within", on_change=_on_change,
                    placeholder="any gap",
                    help="Seconds from one event's completion to the next "
                         "one's start. Empty = any gap; a threshold keeps "
                         "genuine rework done later.")
    opts = list(removable)
    for a in st.session_state.get("fw_rep_acts") or ():
        if a not in removable:
            opts.append(a)
    st.multiselect("Only these activities", opts, key="fw_rep_acts",
                   placeholder="every activity",
                   format_func=lambda a: (f"{a} · {removable[a]:,} repeats"
                                          if a in removable else a),
                   on_change=_on_change,
                   help="Collapsing a genuinely repeated activity is a "
                        "modelling choice: restrict it to the activities "
                        "whose repeats are noise.")
    cur = _fw_draft()["filters"].get("collapse_repeats")
    if not cur:
        return
    rows, n_cases_hit, n_ev, n_cases, _iv = _repeat_stats(
        ctx["log_bytes"], ctx["log_kind"], ctx["csv_columns"], pop,
        ctx["file_hash"], cur[0], cur[1])
    gone = sum(r[2] for r in rows)
    if not gone:
        st.caption("With these settings nothing repeats: no event is "
                   "removed.")
        return
    pct_e = 100.0 * gone / n_ev if n_ev else 0.0
    pct_c = 100.0 * n_cases_hit / n_cases if n_cases else 0.0
    note = ""
    if cur[2] == "merge":
        note = (" Merged events sum " + ", ".join(f"`{c}`" for c in cur[3])
                + "." if cur[3] else "")
        if not interval:
            note += (" This log has no start timestamps, so a merged event "
                     "is timed at its run's last event.")
    st.caption(f"Removes **{gone:,} of {n_ev:,} events** ({pct_e:.1f}%) in "
               f"**{n_cases_hit:,} of {n_cases:,} cases** ({pct_c:.0f}%)."
               + note)
    with st.expander(f"Per activity ({len(rows)})",
                     icon=":material/table_rows:"):
        st.dataframe(
            [{"Activity": a, "Runs": r, "Events removed": e, "Cases": c}
             for a, r, e, c in rows],
            hide_index=True, width="stretch")


def _fw_cleaning_tab(ctx, dspec) -> None:
    """Whole cases by how they start and end, their length, and the
    activities they contain (#185) — on the case as recorded."""
    flt = _fw_draft()["filters"]
    pop = _fw.before(dspec, _fw.stage("cleaning"))
    _fw_repeats_section(ctx, dspec)
    # Arguments spelled out: tools/cache_audit.py cannot see through **kw.
    starts, ends = _endpoint_counts(ctx["log_bytes"], ctx["log_kind"],
                                    ctx["csv_columns"], pop, ctx["file_hash"])
    acts = [a for a, _ in _activity_counts(
        ctx["log_bytes"], ctx["log_kind"], ctx["csv_columns"], pop,
        ctx["file_hash"])]

    def _picked(key, widget):
        def cb():
            v = tuple(sorted(st.session_state.get(widget) or ()))
            _fw_set(key, v or None)
            if key == "require_activities":
                _fw_set("require_mode", (st.session_state.get("fw_reqmode")
                                         or "any") if v else None)
        return cb

    # ---- complete cases ------------------------------------------------
    st.markdown("**Complete cases** — keep the cases that start and end "
                "with the usual activities")
    st.caption("Logs cut by an extraction window hold cases that begin or "
               "stop mid-process: they add spurious paths at the start and "
               "end points and shorten cycle times. A case starts with the "
               "activity at its earliest start and ends with the one at its "
               "latest completion (on a tie, every activity at that "
               "instant). Empty = no condition.")
    s_count, e_count = dict(starts), dict(ends)
    c1, c2 = st.columns(2)
    _fw_seed("fw_starts", list(flt.get("start_activities") or ()))
    _fw_seed("fw_ends", list(flt.get("end_activities") or ()))
    c1.multiselect("Starts with any of", [a for a, _ in starts],
                   key="fw_starts", placeholder="any start",
                   format_func=lambda a: f"{a} · {s_count.get(a, 0):,} cases",
                   on_change=_picked("start_activities", "fw_starts"))
    c2.multiselect("Ends with any of", [a for a, _ in ends],
                   key="fw_ends", placeholder="any end",
                   format_func=lambda a: f"{a} · {e_count.get(a, 0):,} cases",
                   on_change=_picked("end_activities", "fw_ends"))
    if flt.get("start_activities") or flt.get("end_activities"):
        st.caption("On its own, this " + _fw_kept(ctx, pop, {
            k: flt[k] for k in ("start_activities", "end_activities")
            if flt.get(k)}) + ".")
    if len(starts) == 1 and len(ends) == 1:
        st.caption(f"Every case starts with *{starts[0][0]}* and ends with "
                   f"*{ends[0][0]}*: this log has no truncated cases.")

    # ---- trace length --------------------------------------------------
    st.markdown("**Trace length** — events per case")
    lo, med, hi = _trace_length_stats(ctx["log_bytes"], ctx["log_kind"],
                                      ctx["csv_columns"], pop,
                                      ctx["file_hash"])
    if hi > lo:
        def _on_len():
            v = tuple(int(x) for x in st.session_state["fw_len"])
            _fw_set("length_range", None if v == (lo, hi) else v)
        want = flt.get("length_range") or (lo, hi)
        _fw_seed("fw_len", (max(lo, min(want[0], hi)),
                            max(lo, min(want[1], hi))))
        st.slider("Events per case", lo, hi, key="fw_len", on_change=_on_len,
                  label_visibility="collapsed",
                  help="Drop one-event fragments (raise the low end) or "
                       "runaway cases (lower the high end).")
        st.caption(f"From {lo:,} to {hi:,} events per case, median "
                   f"{med:,.0f}."
                   + (" This " + _fw_kept(ctx, pop, {
                       "length_range": flt["length_range"]}) + "."
                      if flt.get("length_range") else ""))
    else:
        st.caption(f"Every case has {lo:,} event(s).")

    # ---- with / without --------------------------------------------------
    st.markdown("**Cases with / without an activity** — whole cases")
    st.caption("Keeps or drops whole cases, e.g. the cases that were "
               "escalated, or those never reopened. (Excluding an activity "
               "in the Activities tab removes its events instead and lets "
               "the case flow around them.)")
    w1, w2 = st.columns([3, 1], vertical_alignment="bottom")
    _fw_seed("fw_req", list(flt.get("require_activities") or ()))
    _fw_seed("fw_reqmode", flt.get("require_mode") or "any")
    w1.multiselect("Keep only the cases that contain", acts, key="fw_req",
                   placeholder="no condition",
                   on_change=_picked("require_activities", "fw_req"))

    def _on_mode():
        if _fw_draft()["filters"].get("require_activities"):
            _fw_set("require_mode", st.session_state.get("fw_reqmode")
                    or "any")
    w2.segmented_control("of them", ["any", "all"], key="fw_reqmode",
                         on_change=_on_mode)
    if flt.get("require_activities"):
        st.caption("This " + _fw_kept(ctx, pop, {
            "require_activities": flt["require_activities"],
            "require_mode": flt.get("require_mode") or "any"}) + ".")
    _fw_seed("fw_forbid", list(flt.get("forbid_activities") or ()))
    st.multiselect("Drop the cases that contain any of", acts,
                   key="fw_forbid", placeholder="no condition",
                   on_change=_picked("forbid_activities", "fw_forbid"))
    if flt.get("forbid_activities"):
        st.caption("This " + _fw_kept(ctx, pop, {
            "forbid_activities": flt["forbid_activities"]}) + ".")


def _fw_time_tab(ctx, dspec) -> None:
    flt = _fw_draft()["filters"]
    dmin, dmax = ctx["dmin"], ctx["dmax"]
    if not (dmin and dmax and dmin != dmax):
        st.info("The log's timestamps do not span more than one day, so "
                "there is no window to choose.")
        return
    lo_d, hi_d = date.fromisoformat(dmin), date.fromisoformat(dmax)

    def _from_spec(key, default):
        v = flt.get(key)
        try:
            return date.fromisoformat(str(v)[:10]) if v else default
        except ValueError:
            return default

    def _clear_dates():
        # No dates, no time filter: the mode chosen is kept as the draft's
        # preference only, so that a mode picked next is the one a new
        # range takes (the mode left with the filters used to win).
        draft = _fw_draft()
        if "time_mode" in draft["filters"]:
            draft["mode"] = draft["filters"].pop("time_mode")
        for key in ("time_from", "time_to"):
            _fw_set(key, None)

    def _whole():
        _clear_dates()
        st.session_state["fw_from"], st.session_state["fw_to"] = lo_d, hi_d
    c1, c2, c3 = st.columns([1, 1, 0.55], vertical_alignment="bottom")
    c3.button("Whole log", key="fw_whole", width="stretch",
              icon=":material/all_inclusive:", on_click=_whole)

    def _on_dates():
        f = st.session_state.get("fw_from") or lo_d
        t = st.session_state.get("fw_to") or hi_d
        if f > t:
            f, t = t, f
        st.session_state["fw_from"], st.session_state["fw_to"] = f, t
        if (f, t) == (lo_d, hi_d):
            _clear_dates()
        else:
            _fw_set("time_from", f.strftime("%Y-%m-%d 00:00:00"))
            _fw_set("time_to", t.strftime("%Y-%m-%d 23:59:59"))
            _fw_set("time_mode", _fw_draft()["filters"].get(
                "time_mode", _fw_draft().get("mode", _fw.DEFAULT_TIME_MODE)))
    _fw_seed("fw_from", _from_spec("time_from", lo_d))
    _fw_seed("fw_to", _from_spec("time_to", hi_d))
    f = c1.date_input("From", key="fw_from", min_value=lo_d, max_value=hi_d,
                      on_change=_on_dates)
    t = c2.date_input("To", key="fw_to", min_value=lo_d, max_value=hi_d,
                      on_change=_on_dates)
    rows, unit = _case_start_histogram(
        ctx["log_bytes"], ctx["log_kind"], ctx["csv_columns"],
        _fw.before(dspec, _fw.stage("time")), ctx["file_hash"])
    if rows:
        import altair as alt
        _h = pd.DataFrame(rows, columns=["period", "cases"])
        _h["period"] = pd.to_datetime(_h["period"])
        _h["label"] = _h["period"].dt.strftime(
            "%b %Y" if unit == "month" else "%Y-%m-%d")
        _f, _t = pd.Timestamp(f or lo_d), pd.Timestamp(t or hi_d)
        _h["in window"] = (_h["period"] >= _f - pd.Timedelta(
            days=31 if unit == "month" else 7 if unit == "week" else 1)) & (
            _h["period"] <= _t)
        st.altair_chart(
            alt.Chart(_h).mark_bar().encode(
                x=alt.X("label:O", title=None, sort=None,
                        axis=alt.Axis(labelAngle=0, labelOverlap=True)),
                y=alt.Y("cases:Q", title="cases"),
                color=alt.Color("in window:N", legend=None, scale=alt.Scale(
                    domain=[True, False], range=["#e0473c", "#cfc9bf"])),
                tooltip=[alt.Tooltip("period:T", title=unit),
                         alt.Tooltip("cases:Q", format=",")],
            ).properties(height=150),
            width="stretch")
        st.caption(f"Cases starting per {unit}; red = in the window.")

    st.markdown("**Which cases count as “in the window”?**")
    cur = flt.get("time_mode") or _fw_draft().get("mode") \
        or _fw.DEFAULT_TIME_MODE

    def _pick(mode):
        _fw_draft()["mode"] = mode
        if _fw_draft()["filters"].get("time_from") \
                or _fw_draft()["filters"].get("time_to"):
            _fw_set("time_mode", mode)
    # Cards of a fixed width in a row that wraps: five side by side on a
    # wide window, fewer per row on a narrow one, one per row on a phone.
    with st.container(horizontal=True, gap="small"):
        for mode, (title, gloss, new) in _fw.TIME_MODES.items():
            with st.container(border=True, width=152,
                              key=f"fw_card_{mode}"):
                _image(_fw.time_mode_svg(mode))
                st.button(title, key=f"fw_mode_{mode}", width="stretch",
                          type="primary" if mode == cur else "secondary",
                          on_click=_pick, args=(mode,))
                st.caption(gloss + (" · *new*" if new else ""))
    st.caption(
        "Red = kept. *Inside*, *touching* and *trim* are pm4py's "
        "contained, intersecting and events modes. *First* / *last event* "
        "select on the case's earliest start or latest recorded event — "
        "which says when the case was last seen, not that it finished: "
        "a case still open when the log was extracted ends there too. "
        "Keeping only finished cases (those that reach an end activity) "
        "is a separate filter, planned for the Cleaning tab (#185).")


def _fw_cycle_tab(ctx, dspec) -> None:
    flt = _fw_draft()["filters"]
    if not (ctx["dmin"] and ctx["dmax"] and ctx["dmin"] != ctx["dmax"]):
        st.info("Every case has the same duration in a log whose timestamps "
                "span one day at most, so there is nothing to band.")
        return

    def _on_cyc():
        v = tuple(st.session_state["fw_cyc"])
        _fw_set("duration_pct", None if v == (0, 100) else
                (int(v[0]), int(v[1])))
    _fw_seed("fw_cyc", tuple(flt.get("duration_pct") or (0, 100)))
    lo, hi = st.slider(
        "Cycle-time percentile (case duration)", 0, 100, key="fw_cyc",
        step=1, on_change=_on_cyc,
        help="Keep cases by end-to-end cycle time (earliest start to latest "
             "completion). 0 = fastest, 100 = slowest: 0–10 keeps the "
             "fastest 10% of cases, 90–100 the slowest 10%.")
    q = _duration_percentiles(ctx["log_bytes"], ctx["log_kind"],
                              ctx["csv_columns"], _fw.before(dspec, _fw.stage("cycle")),
                              ctx["file_hash"])
    if q:
        st.caption(
            f"Keeps cases lasting **{_fw.human_duration(q[lo])}** to "
            f"**{_fw.human_duration(q[hi])}** (the whole range: "
            f"{_fw.human_duration(q[0])} to {_fw.human_duration(q[100])}; "
            f"median {_fw.human_duration(q[50])}). Measured on the cases "
            "the earlier tabs keep.")


def _fw_variants_tab(ctx, dspec) -> None:
    d = _fw_draft()
    flt = d["filters"]
    if d["variant_cap"]:
        _vc = d["variant_cap"]
        vc1, vc2 = st.columns([3, 1], vertical_alignment="center")
        vc1.caption(f"One-click reduction: the {int(_vc[1]):,} most frequent "
                    "variants as they stood when it was applied (it keeps "
                    "those cases, so filtering further cannot widen it).")
        vc2.button("Remove", key="fw_vcap_rm", icon=":material/close:",
                   width="stretch",
                   on_click=lambda: _fw_draft().update(variant_cap=None))
    n, cum = _variant_filter_options(
        ctx["log_bytes"], ctx["log_kind"], ctx["csv_columns"],
        _fw.before(dspec, _fw.stage("variants")), ctx["file_hash"])
    if n <= 1:
        st.info("The cases the earlier tabs keep follow "
                f"{'one variant' if n == 1 else 'no variant'}: nothing to "
                "rank.")
        return
    want = flt.get("variant_ranks") or (1, n)
    want = (max(1, min(want[0], n)), max(1, min(want[1], n)))
    if tuple(st.session_state.get("fw_vrank", want)) != want or \
            max(st.session_state.get("fw_vrank", (1, 1))) > n:
        st.session_state.pop("fw_vrank", None)
    _fw_seed("fw_vrank", want)
    _fw_seed("fw_vpct", cum[want[1] - 1] if want[0] == 1 else None)

    def _hi_for(pct):
        for i, c in enumerate(cum):
            if c >= pct:
                return i + 1
        return n

    def _on_vrank():
        lo, hi = st.session_state["fw_vrank"]
        st.session_state["fw_vpct"] = cum[hi - 1] if lo == 1 else None
        _fw_set("variant_ranks", _fw.clamp_range((lo, hi), n))

    def _on_vpct():
        p = st.session_state.get("fw_vpct")
        if p is None:
            return
        st.session_state["fw_vrank"] = (1, _hi_for(float(p)))
        _fw_set("variant_ranks",
                _fw.clamp_range(st.session_state["fw_vrank"], n))
    v1, v2 = st.columns([2, 1], vertical_alignment="bottom")
    v1.slider("Variants by frequency rank", 1, n, key="fw_vrank",
              on_change=_on_vrank,
              help="A variant is a distinct ordered activity sequence; rank "
                   "1 = most frequent. Ranked on the cases the earlier tabs "
                   "keep.")
    v2.number_input("…or the top variants covering (% of cases)",
                    min_value=0.0, max_value=100.0, step=0.5, key="fw_vpct",
                    on_change=_on_vpct,
                    help="Snaps the slider so the most frequent variants "
                         "cover at least this share of cases. Blank when "
                         "the low handle is not at rank 1.")
    lo, hi = st.session_state["fw_vrank"]
    st.caption(f"{n:,} variants among the cases the earlier tabs keep; "
               f"ranks {lo}–{hi} cover "
               f"{(cum[hi - 1] - (cum[lo - 2] if lo > 1 else 0)):.1f}% of "
               "them.")


_FW_TAB_FN = {"privacy": _fw_privacy_tab,
              "cleaning": _fw_cleaning_tab,
              "activities": _fw_activities_tab, "cases": _fw_cases_tab,
              "time": _fw_time_tab, "cycle": _fw_cycle_tab,
              "variants": _fw_variants_tab}


@st.dialog("Filter the log", width="large", on_dismiss=_filter_cancel)
def _filter_window(ctx) -> None:
    ss = st.session_state
    d = _fw_draft()
    # Shifting the dates (Privacy, #186) moves the span the Time tab offers.
    _dpriv = d["filters"].get("pseudonymise") or ()
    if _dpriv != (ctx.get("privacy") or ()):
        try:
            _o = _log_filter_options(
                ctx["log_bytes"], ctx["log_kind"], ctx["csv_columns"],
                tuple(sorted((ctx["rename_map"] or {}).items())),
                ctx["file_hash"], _dpriv)
            ctx = {**ctx, "dmin": _o[1], "dmax": _o[2], "privacy": _dpriv}
        except Exception:
            pass
    dspec = _fw.build_spec(ctx["rename_map"], d["activity_cap"],
                           d["variant_cap"], d["filters"])
    st.caption(
        f"{ctx['log_name']}: {ctx['n_acts']:,} activities. Applied before "
        "mining, in the order of the tabs; nothing is re-mined until "
        "**Apply & re-mine**.")
    try:
        counts = _filter_counts(ctx["log_bytes"], ctx["log_kind"],
                                ctx["csv_columns"], dspec, ctx["file_hash"])
        totals = _filter_counts(ctx["log_bytes"], ctx["log_kind"],
                                ctx["csv_columns"], ctx["base_spec"],
                                ctx["file_hash"])
        _fw_summary(counts, totals)
        if counts[0] == 0:
            st.warning("These filters keep no case: there would be nothing "
                       "to mine.", icon=":material/block:")
    except Exception as exc:          # a bad ƒ or a broken log
        counts = None
        st.warning(f"Could not count what these filters keep: {exc}")
    badges = _fw.badges(dspec)
    nav, body = st.columns([1, 3.3], gap="medium")
    with nav:
        for tid, icon, label, _stage, _keys in _fw.TABS:
            n_on = badges.get(tid, 0)
            st.button(label + (f"  :green-badge[{n_on}]" if n_on else ""),
                      key=f"fw_nav_{tid}", icon=icon, width="stretch",
                      type="secondary" if ss.get(_fw.TAB) == tid
                      else "tertiary",
                      on_click=ss.__setitem__, args=(_fw.TAB, tid))
    with body:
        _FW_TAB_FN.get(ss.get(_fw.TAB), _fw_activities_tab)(ctx, dspec)
    st.divider()
    f1, _gap, f2, f3 = st.columns([1, 1.4, 1, 1.3])
    f1.button("Reset all", key="fw_reset", icon=":material/restart_alt:",
              width="stretch", on_click=_filter_reset,
              help="Clear every filter in this window (and the one-click "
                   "reductions). Nothing changes until Apply.")
    if f2.button("Cancel", key="fw_cancel", width="stretch"):
        _filter_cancel()
        st.rerun()
    if f3.button("Apply & re-mine", key="fw_apply", type="primary",
                 width="stretch", disabled=bool(counts) and counts[0] == 0):
        _filter_apply()
        st.rerun()
    # The tab list reads as navigation, like the view bar: left-aligned,
    # the open tab in the view bar's green, hover tinted green, not red.
    st.html(
        "<style>"
        "[class*='st-key-fw_nav_'] button,"
        "[class*='st-key-fw_nav_'] button > div"
        "{justify-content:flex-start;text-align:left}"
        "[class*='st-key-fw_nav_'] button:hover"
        "{color:var(--pm-view-fg,#1e6b3a)}"
        "[class*='st-key-fw_mode_'] button[kind='primary']"
        "{background:var(--pm-view-bg,#e3f1e7);color:var(--pm-view-fg,#1e6b3a);"
        "border-color:var(--pm-view-bd,#2e8b57);font-weight:600}"
        "[class*='st-key-fw_card_'] button p{font-size:13px;line-height:1.25}"
        "[class*='st-key-fw_nav_'] button[kind='secondary']"
        "{background:var(--pm-view-bg,#e3f1e7);color:var(--pm-view-fg,#1e6b3a);"
        "border-color:var(--pm-view-bd,#2e8b57);font-weight:600}"
        "</style>")
    _guideui.inline("filter", here="filter", on_leave=_filter_cancel)


# ---- what the app script uses --------------------------------------------------
window = _filter_window
open_drafts = _filter_open
min_group = _min_group
privacy_switch = _privacy_switch
formula_reference = _fw_formula_reference
