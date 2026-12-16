"""The interface of Next steps (#194, moved out of the app script by #312):
the window with its journey and cards, the panel a view or a window ends
with, and what a card's button does. The rules, the facts and the cards'
texts are in :mod:`ucm_app.guide`, which has no Streamlit in it.

The app script uses the three names at the end of this module. The facts
are handed in: the window gets this run's, and the panel reads those the
script kept from the run before (``_guide_facts_last``, with what they
are about in ``_guide_facts_for``), since a window is drawn before the
script computes this run's.

Nothing is kept in a module variable: the module is imported once and
shared by every session.
"""
from __future__ import annotations

from typing import Callable, Optional, Tuple

import streamlit as st

from ucm_app import decomp as _decomp
from ucm_app import filterwin as _fw
from ucm_app import guide as _guide
from ucm_app.constants import _SAVE_OPEN


def _guide_inline(ctx: str, here: Optional[str] = None, *,
                  advised: Optional[Tuple] = None,
                  on_leave: Optional[Callable[[], None]] = None) -> None:
    """🧭 Next steps here (#194): the cards of this view or window — those
    that apply now with their evidence and button, then the others in one
    line each — from the facts the last run computed (nothing new is
    computed here). ``here`` is the window it is drawn in: a card that
    opens another tab of the same window switches tab in place.

    ``advised`` is given by the Split window: what the advisor has just
    run on. That window opens before this run's facts exist, so its panel
    shows only for facts about the same filter, log and columns, with the
    advisor's verdict replaced by the one of this run (or by none)."""
    ss = st.session_state
    facts = ss.get("_guide_facts_last")
    about = ss.get("_guide_facts_for")
    # Those of the open log only: a window drawn in the run that opens
    # another log would otherwise read the last log's.
    if not facts or not about or about[1] != ss.get("log_hash"):
        return
    if advised is not None:
        if about != advised:
            return
        facts = dict(facts, split_verdict=_guide.verdict_for(
            ss.get("_guide_split_verdict"), advised))
    rows = _guide.context_cards(facts, ctx)
    if not rows:
        return
    now = [x for x in rows if x[1] == "now"]
    other = [x for x in rows if x[1] != "now"]
    label = (f"🧭 Next steps here · {len(now)} suggested" if now
             else "🧭 Next steps here")
    with st.container(key=f"guide_here_{ctx}"):
        with st.expander(label, expanded=False):
            for r, status, text in now + other:
                a = r.action
                c1, c2 = st.columns([4, 1.3], vertical_alignment="center")
                mark = {"now": "", "done": ":green[:material/check:] ",
                        "later": ":gray[:material/schedule:] "}[status]
                c1.markdown(f"{mark}**{r.title}** — {text}"
                            if status == "now" else
                            f"{mark}{r.title} — :gray[{text}]")
                key = f"guide_here_{ctx}_{r.id}"
                if here and a.window == here and a.tab:
                    # Another tab of this window: switch in place.
                    c2.button(a.label, key=key, width="stretch",
                              type="tertiary" if status != "now"
                              else "secondary",
                              on_click=ss.__setitem__, args=(_fw.TAB, a.tab))
                elif here and a.window == here:
                    c2.caption("this window")
                elif here and a.view == here and not a.window:
                    c2.caption("this view")
                elif here not in _guide.WINDOWS:
                    # A view runs after the sidebar. Change its widget
                    # values in the callback, before the next full run.
                    c2.button(a.label, key=key, width="stretch",
                              type="tertiary" if status != "now"
                              else "secondary", on_click=_leave_and_do,
                              args=(r.id, facts))
                elif c2.button(a.label, key=key, width="stretch",
                               type="tertiary" if status != "now"
                               else "secondary"):
                    if on_leave is not None:
                        on_leave()
                    _leave_and_do(r.id, facts)
                    st.rerun()
            if here and here in _guide.WINDOWS:
                st.caption("A button that opens another window or view "
                           "leaves this one; changes not applied are "
                           "dropped.")


def _leave_and_do(rule_id: str, facts) -> None:
    st.session_state.pop(_SAVE_OPEN, None)
    _guide_do(rule_id, facts)


def _guide_do(rule_id: str, facts) -> None:
    """A card's button: set what the rule sets, then ask for its view and
    window (opened on the next run, where each window has its opener)."""
    ss = st.session_state
    act = _guide.rule_by_id(rule_id).action
    for k, v in (act.set(facts) if act.set else {}).items():
        ss[k] = v
        if f"_keep::{k}" in ss:          # a sticky widget's mirror
            ss[f"_keep::{k}"] = v
    if act.tab:
        ss[_fw.TAB] = act.tab
    if act.window == "decomp":
        _decomp.open_window(ss, ss.get("cfg_decomp_preset", "auto"))
        ss["cfg_decomp_preset"] = "Custom"
    elif act.window:
        ss[f"_{act.window}_requested"] = True
    if act.view:
        ss["goto_view"] = act.view


_GUIDE_CSS = """
<style>
/* The journey: one chip per stage, clickable. Done = green outline and a
   tick; the first stage not done = green fill; the open page = bold and
   underlined. */
[class*="st-key-guide_stage_"] button{min-height:0;padding:2px 12px;
  border-radius:14px;font-size:13px}
[class*="st-key-guide_stage_"] button p{font-size:13px}
.st-key-guide_strip [class*="-done"] button{
  color:var(--pm-view-fg,#1e6b3a);border-color:var(--pm-view-bd,#2e8b57)}
.st-key-guide_strip [class*="-current"] button{
  background:var(--pm-view-bg,#e3f1e7);color:var(--pm-view-fg,#1e6b3a);
  border-color:var(--pm-view-bd,#2e8b57);font-weight:600}
.st-key-guide_strip [class*="-open"] button p{font-weight:700;
  text-decoration:underline;text-underline-offset:3px}
.st-key-guide_stage_now button{background:var(--pm-guide-bg,#ffcf33);
  color:var(--pm-guide-fg,#3d2a00);border-color:var(--pm-guide-bd,#d9a400)}
</style>"""


_GUIDE_STATUS = {"now": ":orange-badge[Suggested now]",
                 "done": ":green-badge[:material/check: Done]",
                 "later": ":gray-badge[Not needed yet]"}


def _guide_card(rule, status: str, text: str, facts, primary: bool,
                show_stage: bool = False) -> None:
    """One card: title, stage or status, why, its evidence (or what was
    done, or when it appears), and its button."""
    with st.container(border=True, height="stretch"):
        badge = (f":gray-badge[{dict(_guide.STAGES)[rule.stage]}]"
                 if show_stage else _GUIDE_STATUS[status])
        st.markdown(f"**{rule.title}** {badge}")
        st.caption(rule.why)
        icon = {"now": ":material/fact_check:", "done": ":material/check:",
                "later": ":material/schedule:"}[status]
        st.markdown(f"{icon} {text}")
        if st.button(rule.action.label, key=f"guide_go_{rule.id}",
                     type="primary" if primary else "secondary"):
            _guide_do(rule.id, facts)
            st.rerun()


def _guide_grid(items) -> None:
    for row in range(0, len(items), 2):
        cols = st.columns(2)
        for col, item in zip(cols, items[row:row + 2]):
            with col:
                item()


@st.dialog("🧭 Next steps", width="large")
def _guide_dialog(facts, view: str) -> None:
    ss = st.session_state
    st.html(_GUIDE_CSS)
    page = ss.get("_guide_stage") or "now"
    steps = _guide.journey(facts)
    # The strip: "Suggested now", then every stage — each one opens its
    # page, so a stage already done (or never needed) can still be entered.
    with st.container(key="guide_strip", horizontal=True, gap="small"):
        st.button("Suggested now", icon="🧭", key="guide_stage_now",
                  on_click=ss.__setitem__, args=("_guide_stage", "now"))
        for sid, label, state in steps:
            mark = "✓ " if state == "done" else ""
            with st.container(key=f"guide_chip_{sid}-{state}"
                              + ("-open" if page == sid else ""),
                              width="content"):
                st.button(mark + label, key=f"guide_stage_{sid}",
                          on_click=ss.__setitem__, args=("_guide_stage", sid))
    if page == "now":
        st.caption("Suggestions from this log and what you have done so "
                   "far. Click a stage above to see all of its steps. "
                   "Nothing changes until you click a button.")
        cards = _guide.suggest(facts, 4)
        if not cards:
            st.caption("Nothing to suggest: every step that applies to this "
                       "log has been taken.")
        _guide_grid([
            (lambda c=c, i=i: _guide_card(c.rule, "now", c.evidence, facts,
                                          primary=(i == 0), show_stage=True))
            for i, c in enumerate(cards)])
    else:
        label = dict(_guide.STAGES)[page]
        st.caption(f"Every step of **{label}**: what applies now, what is "
                   "done, and when the others become useful. Each button "
                   "opens the feature, needed or not.")
        _guide_grid([
            (lambda r=r, s=s, t=t: _guide_card(r, s, t, facts,
                                               primary=False))
            for r, s, t in _guide.stage_cards(facts, page)])
    lines = _guide.VIEW_FEATURES.get(view) or ()
    if lines:
        st.markdown(f"**In the {view} view you can also**")
        st.markdown("\n".join(f"- {t}" for t in lines))
    st.markdown("**Learn**")
    st.markdown(" · ".join(f"[{t}]({u})" for t, u in _guide.LEARN))


# ---- what the app script uses --------------------------------------------------
inline = _guide_inline
dialog = _guide_dialog
do = _guide_do
