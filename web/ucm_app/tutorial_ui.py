"""The tutorial's interface (#293, moved out of the app script by #309): the
purple button, the mission strip above the view, the window, the start
page's invitation, and the tick that checks the running mission once per
run. The missions and the learner's state are in :mod:`ucm_app.tutorial`,
which has no Streamlit in it.

The app script uses the names at the end of this module and nothing else.
What the tutorial asks of the app is handed in as a :class:`Host`; this
module does not import the app script.

Nothing here is kept in a module variable: the module is imported once and
shared by every session, so a learner's state is in the session
(``st.session_state``), never in a global. Widget keys start with ``tut_``;
the session keys are listed in ``docs/tutorial.md``.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import html
import time
import uuid
from typing import (Any, Callable, Dict, Mapping, NamedTuple, Optional, Set,
                    Tuple)

import streamlit as st

from ucm_app import filterwin as _fw
from ucm_app import guide as _guide
from ucm_app import logdata as _logdata
from ucm_app import mining as _mining
from ucm_app import tutorial as _tut
from ucm_app import views as _views
from ucm_app.constants import _BRIDGES_INLINE
from ucm_app.logio import _arg_fingerprint
from ucm_app.mining import _handover_flag
from ucm_app.ui import _embed_html


class Host(NamedTuple):
    """What the tutorial's interface asks of the app script. The script
    builds one per run from its own functions."""
    #: Open a bundled sample by its label (as the start page does).
    open_sample: Callable[[str], None]
    #: The bundled sample the open log IS ("" for any other log).
    sample_label: Callable[[], str]
    #: The Next steps facts at a point of the run (``guide.Run``).
    guide_facts: Callable[[_guide.Run], Dict[str, Any]]
    #: Draw a picture with a text alternative: ``picture(data, alt)``.
    picture: Callable[..., None]
    #: The theme in force, "light" or "dark".
    theme: str


# The tutorial's progress kept in this browser (web/tutorial_bridge/, #299).
# Guarded on its own: without it the tutorial works, for the session.
try:
    import tutorial_bridge as _tutbridge
    _TUTBRIDGE_OK = True
except Exception:  # pragma: no cover
    _tutbridge = None
    _TUTBRIDGE_OK = False


#: The text of a progress file waiting to be taken in by the tutorial (from
#: a project being opened), and whether this browser's copy was read.
_TUT_PENDING, _TUT_BROWSER_READ = "_tut_pending", "_tut_browser_read"


def _tut_bridge_rev(save: str, clear: str) -> Dict[str, Any]:
    """The order of this session's bridge renders: its id, and a number
    that grows whenever what is to be kept (or cleared) changes."""
    ss = st.session_state
    sid = ss.setdefault("_tut_sid", uuid.uuid4().hex[:12])
    mark = hashlib.sha256(f"{clear}|{save}".encode("utf-8")).hexdigest()
    if ss.get("_tut_rev_for") != mark:
        ss["_tut_rev_for"] = mark
        ss["_tut_rev"] = int(ss.get("_tut_rev") or 0) + 1
    return {"session": sid, "seq": int(ss.get("_tut_rev") or 0)}


def _tut_other_tab_reset(value) -> bool:
    """A reset made in another tab of this browser (the bridge says so):
    this session forgets its progress too, once per reset. Without that,
    the next thing done here would write the reset progress back."""
    ss = st.session_state
    token = _tutbridge.reset_token(value)
    if not token or token in (ss.get("_tut_reset_ack"), ss.get("_tut_clear")):
        return False
    ss["_tut_reset_ack"] = token
    _tut_forget()
    return True


def _tut_forget() -> None:
    """Forget the learner's progress in this session, for a reset made here
    or in another tab: a new state, nothing of the last mission, of the
    last file loaded or of the name typed, and a new, empty uploader. What
    says which reset it was (``_tut_clear``, ``_tut_reset_ack``) is the
    caller's; the views seen per log are kept."""
    ss = st.session_state
    ss["_tut"] = _tut.new_state()
    for k in ("_tut_just_done", "_tut_loaded", "_tut_loaded_n", "tut_name"):
        ss.pop(k, None)
    ss["_tut_upload_n"] = int(ss.get("_tut_upload_n") or 0) + 1


@st.fragment
def _run_tutorial_bridge() -> None:
    """Render the invisible tutorial bridge (#299): the browser keeps a
    copy of the learner's progress, read back once after a page load. A
    fragment for the reason given above; the progress it reads goes into
    the session at once, and shows at the app's next run."""
    ss = st.session_state
    s = ss.get("_tut")
    save = _tut.dump(s).decode("ascii") if _tut.has_progress(s) else ""
    value = _tutbridge.sync_progress(
        save=save, clear_token=ss.get("_tut_clear", ""),
        have=bool(ss.get(_TUT_BROWSER_READ)),
        reset_ack=ss.get("_tut_reset_ack", ""),
        **_tut_bridge_rev(save, ss.get("_tut_clear", "")))
    if not ss.get(_BRIDGES_INLINE) and ss.get("_opening"):
        st.rerun()      # a click came in with the bridge's answer: see above
    if not ss.get(_BRIDGES_INLINE):
        # Imported here: projects_ui imports this module.
        from ucm_app.projects_ui import _take_waiting_dashboards_answer
        _take_waiting_dashboards_answer()
    if _tut_other_tab_reset(value):
        if not ss.get(_BRIDGES_INLINE):
            st.rerun()                  # the button and the strip follow
        return
    stored = _tutbridge.text(value)
    if stored and not ss.get(_TUT_BROWSER_READ):
        ss[_TUT_BROWSER_READ] = True
        try:
            other = _tut.load(stored.encode("ascii"))
        except (ValueError, UnicodeError):
            return                      # damaged: the next write replaces it
        if "_tut" not in ss:
            ss["_tut"] = _tut.new_state()
        _tut.adopt(ss["_tut"], other, own=True)


#: Set by the tutorial's "Check again": the number of dashboards the app
#: knew of then. The bridge's next answer is compared with it.
_TUT_RECHECK = "_tut_recheck"


_TUT_CSS = """
<style>
/* The tutorial is purple, in a few shades (--pm-tut-*): no other part of
   the app uses it. */
.st-key-tut_strip{background:var(--pm-tut-bg,#f5effc);
  border:2px solid var(--pm-tut-bd,#6b36a8);border-radius:10px;
  padding:10px 14px}
.st-key-tut_strip .pm-tut-k,.st-key-tut_invite .pm-tut-k,
.pm-tut-k{color:var(--pm-tut-fg,#4a2380);font-weight:700}
.pm-tut-big{font-size:1.15rem}
[class*="st-key-tut_go_"] button,[class*="st-key-tut_small_"] button{
  border-color:var(--pm-tut-bd,#6b36a8);color:var(--pm-tut-fg,#4a2380)}
[class*="st-key-tut_main_"] button{
  background:var(--pm-tut-fill,#6b36a8);color:var(--pm-tut-on,#fff);
  border-color:var(--pm-tut-fill,#6b36a8);font-weight:600}
[class*="st-key-tut_main_"] button:hover{
  background:var(--pm-tut-fg,#4a2380);color:var(--pm-tut-on,#fff);
  border-color:var(--pm-tut-fg,#4a2380)}
[class*="st-key-tut_ans_"] button{min-height:44px}
[class*="st-key-tut_ans_"][class*="-right"] button{
  border:2px solid var(--pm-tut-bd,#6b36a8);
  background:var(--pm-tut-mid,#e4d6f5);color:var(--pm-tut-fg,#4a2380);
  font-weight:600;opacity:1}
[class*="st-key-tut_m_"] button{justify-content:flex-start;text-align:left;
  min-height:0;padding:2px 6px}
[class*="st-key-tut_m_"] button>div{justify-content:flex-start;width:100%}
[class*="st-key-tut_m_"][class*="-done"] button p,
[class*="st-key-tut_m_"][class*="-active"] button p{
  color:var(--pm-tut-fg,#4a2380)}
[class*="st-key-tut_m_"][class*="-active"] button{
  background:var(--pm-tut-mid,#e4d6f5)}
.st-key-tut_invite,.st-key-tut_continue,.st-key-tut_cases{
  background:var(--pm-tut-bg,#f5effc);
  border:1px solid var(--pm-tut-bd,#6b36a8);border-radius:10px;
  padding:12px 16px}
</style>"""


def state(create: bool = True):
    """The learner's progress: a plain dict in the session."""
    ss = st.session_state
    if "_tut" not in ss and create:
        ss["_tut"] = _tut.new_state()
    return ss.get("_tut")


def facts(host: "Host", run: Optional[_guide.Run] = None
          ) -> Dict[str, Any]:
    """The facts the missions read, for this run: those of 🧭 Next steps
    and the tutorial's own (``tutorial.facts``, which is pure). Here: what
    the script holds at this point of the run (``run``; none on the start
    page) and what the session holds, the two things a run records (the
    view it shows, the dashboard mission's baseline), and the lists,
    computed only when wanted. No log: nothing but that."""
    ss = st.session_state
    if "log_bytes" not in ss:
        return {"has_log": False}
    try:
        guide_facts = dict(host.guide_facts(run))
    except Exception:
        return {"has_log": True, "log_name": ss.get("log_name")}
    file_hash = run.log.log_hash
    spec = dict(run.log.filter_spec or ())
    m = run.mined or {}
    fit = m.get("fit") or {}
    progress = state(create=False) or {}
    view = _views.current(ss)
    seen = _tut_note_view(file_hash, view)
    # Read before the view bar, where this run has not gathered the
    # dashboards yet: the bridge's last snapshot is in the session.
    stored = _guide.dashboards_in(ss.get("dashboards_snapshot"))
    before = _tut_arm_dashboards(
        progress, file_hash, _tut.dashboards_count(guide_facts, stored), view)
    lists, handover = _tut_lists(progress, run, view)
    return _tut.facts(
        guide_facts, log_hash=file_hash, log_name=ss.get("log_name"),
        sample=host.sample_label(),
        # The replay's own two counts: with *Drop the cases on removed
        # paths* the map is mined and replayed on fewer cases than the
        # log holds.
        replay_total=fit.get("total_cases"),
        replay_fitting=fit.get("fitting_cases"),
        saved_hash=ss.get("_tut_saved_hash"), views_seen=seen,
        dashboards_stored=stored, dashboards_before=before,
        variant_ranks=spec.get("variant_ranks"),
        privacy=spec.get("pseudonymise"),
        performer_attr=run.resource_attribute,
        working_clock=bool(run.clock_calendar_json),
        lists=lists, handover=handover)


def _tut_note_view(log_hash: str, view: str) -> Set[str]:
    """Record that this run shows ``view`` on this log, and return the
    views seen on it (``tutorial.facts`` puts them in order). The view counts as seen now: the guide notes it once
    the bar is drawn, after the tick, and the strip would say "not detected
    yet" on the very view the mission asked for until the next click."""
    seen = st.session_state.setdefault("_tut_views", {}).setdefault(
        log_hash, set())
    seen.add(view)
    return seen


def _tut_arm_dashboards(state: Mapping[str, Any], log_hash: str, count: int,
                        view: str) -> Optional[int]:
    """While the dashboard mission runs, keep its baseline
    (``tutorial.dashboard_baseline``) in the session and return the count
    it wants one more than; ``None`` for any other mission."""
    if state.get("active") != "dashboard":
        return None
    ss = st.session_state
    d = ss["_tut_dash"] = _tut.dashboard_baseline(
        ss.get("_tut_dash"), log_hash=log_hash, count=count,
        on_dashboards_view=view == "Dashboards")
    return d["before"]


def _tut_lists(state, run: _guide.Run, view: str
               ) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """``(ranked lists, hand-over lists)``, each ``None`` when it is not
    computed. The ranked lists cost a pass over the log: only while a
    mission with questions is running, and on the cases the map is about
    (without those the infrequent paths dropped), like the overlay."""
    if not _tut.wants_lists(state):
        return None, None
    ss = st.session_state
    m = run.mined or {}
    lists = handover = None
    # Looked up at each call, by their own names: a test may replace
    # them, and tools/cache_audit.py reads calls by name.
    _tutorial_log_facts = _logdata._tutorial_log_facts
    _handover_network = _mining._handover_network
    try:
        lists = _tutorial_log_facts(
            run.log.log_bytes, run.log.log_kind, run.log.csv_columns,
            run.log.filter_spec or (), run.log.log_hash,
            tuple(run.cost_columns or ()),
            str(run.resource_attribute or ""),
            str(run.clock_calendar_json or ""),
            tuple(m.get("dropped_case_ids") or ()))
    except Exception:
        pass
    # The hand-over questions read the network the Organisation view
    # draws: only once that view asked for it (it is then cached), or in
    # the run that shows it. The view asks further down, after the tick:
    # without the second condition the strip above it said, in that run,
    # that the question could not be asked, and nothing ran the app again.
    # The network is the one the view is about to draw, mined once.
    try:
        if ((ss.get(_handover_flag(run.log.log_hash)) or view == "Organisation")
                and m.get("jucm")
                and not run.split_attribute
                and str(run.resource_attribute or "").strip()):
            paths = m.get("repaired_paths")
            handover = _tut.handover_facts(_handover_network(
                run.log.log_bytes, run.log.log_kind, run.log.csv_columns,
                run.noise_threshold, run.log.filter_spec, run.prune_spec,
                run.resource_attribute,
                _arg_fingerprint(sorted(paths.items()) if paths else None),
                paths, run.log.log_hash, run.cost_columns,
                run.clock_calendar_json))
            import sys as _s, hashlib as _h
            try:
                _n = _handover_network(
                    run.log.log_bytes, run.log.log_kind, run.log.csv_columns,
                    run.noise_threshold, run.log.filter_spec, run.prune_spec,
                    run.resource_attribute,
                    _arg_fingerprint(sorted(paths.items()) if paths else None),
                    paths, run.log.log_hash, run.cost_columns,
                    run.clock_calendar_json)
                print("DIAG edges=%r" % ([(e.source, e.target, e.count) for e in list(_n.top_edges())[:6]],), file=_s.stderr)
                _log, _tree = _mining._model_tree(
                    run.log.log_bytes, run.log.log_kind, run.log.csv_columns,
                    run.noise_threshold, run.log.filter_spec, run.log.log_hash,
                    run.prune_spec)
                _t = str(_tree)
                print("DIAG tree sha=%s len=%d noise=%r filter=%r prune=%r rows=%d paths=%d fp=%s" % (
                    _h.sha256(_t.encode()).hexdigest()[:12], len(_t),
                    run.noise_threshold, run.log.filter_spec, run.prune_spec,
                    len(_log), len(paths or {}),
                    _h.sha256(repr(sorted((paths or {}).items())).encode()).hexdigest()[:12]),
                    file=_s.stderr)
                print("DIAG tree=%s" % _t[:3000], file=_s.stderr)
                import numpy as _np, pandas as _pd, pm4py as _pm, os as _o
                _cpu = ""
                try:
                    _c = open("/proc/cpuinfo").read()
                    _cpu = [l for l in _c.splitlines() if l.startswith("model name")][0] + " avx512f=%s" % ("avx512f" in _c)
                except Exception:
                    pass
                from pm4py_ucm.algo.discovery import miner as _mi
                print("DIAG cpu=%r numpy=%s pandas=%s pm4py=%s miner_env=%r seed=%r" % (
                    _cpu, _np.__version__, _pd.__version__, _pm.__version__,
                    _o.environ.get(_mi.MINER_ENV_VAR), _o.environ.get("PYTHONHASHSEED")), file=_s.stderr)
            except Exception:
                import traceback; traceback.print_exc()
    except Exception:
        pass
    return lists, handover


def _tut_ask() -> None:
    st.session_state["_tut_requested"] = True


def button(layout: str) -> None:
    """The purple Tutorial button, beside 🧭 Next steps (#295)."""
    s = state(create=False)
    done, total = _tut.counts(s or {})
    label = f"Tutorial · {done} of {total}" if done else "Tutorial"
    st.button(label, icon=":material/school:", key=f"tut_btn_{layout}",
              width="stretch" if layout == "narrow" else "content",
              on_click=_tut_ask,
              help="Short missions on the insurance claims sample, each "
                   "checked by the app. Separate from Next steps.")


def start(mission_id: str, host: "Host") -> None:
    """Start a mission: it shows above the view. With no log open, every
    mission but the three that are about opening one opens its sample. A
    log that is open is never replaced here: the strip says so and offers
    the sample, with a warning (the work on that log may not be saved)."""
    ss = st.session_state
    m = _tut.by_id(mission_id)
    if m is None:
        return
    s = state()
    if s.get("active") and s["active"] != mission_id:
        _tut.leave(s)
    _tut.start(s, mission_id)
    ss["_tut_collapsed"] = False
    ss.pop("_tut_just_done", None)
    if mission_id == "dashboard":
        ss.pop("_tut_dash", None)
        ss["dash_bridge_nonce"] = int(ss.get("dash_bridge_nonce", 0)) + 1
    if mission_id not in _tut.OPENS_ITS_LOG and "log_bytes" not in ss:
        host.open_sample(m.log)


def _tut_go(mission_id: str) -> None:
    """A mission's button: open its window and view (the guide's doors)."""
    ss = st.session_state
    m = _tut.by_id(mission_id)
    if m is None or m.action is None:
        return
    act = m.action
    if act.tab:
        ss[_fw.TAB] = act.tab
    if act.window:
        ss[f"_{act.window}_requested"] = True
    if act.view and "log_bytes" in ss:
        ss["goto_view"] = act.view
    _tut.record(state(), m.id, "show_me", act.label)


def _tut_answer(index: int, choice: str) -> None:
    _tut.answer(state(), st.session_state.get("_tut_facts_last") or {},
                index, choice)


def _tut_skip(host: "Host") -> None:
    nxt = _tut.skip(state())
    if nxt:
        start(nxt, host)


def _tut_check() -> None:
    """"Check again": the run this click starts looks again, and the
    dashboards bridge reads the browser's dashboards anew (it only does so
    when asked: the same nonce as the Save window's refresh)."""
    ss = st.session_state
    ss["_tut_check"] = True
    ss["dash_bridge_nonce"] = int(ss.get("dash_bridge_nonce", 0)) + 1


def _tut_leave() -> None:
    _tut.leave(state())
    st.session_state.pop("_tut_just_done", None)


def _tut_position(m) -> str:
    ms = _tut.stage_missions(m.stage)
    return (f"{_tut.stage_label(m.stage)} {ms.index(m) + 1} of {len(ms)}")


def tick(facts) -> None:
    """Once per run, before anything of the tutorial is drawn: keep this
    run's facts for the answer buttons, note what the app detects, and
    complete the running mission when its state holds and its questions
    are answered. Then the browser's copy (#299), so that it holds what
    this run found."""
    ss = st.session_state
    ss["_tut_facts_last"] = facts
    pending = ss.pop(_TUT_PENDING, None)
    if pending:
        try:
            _tut.adopt(state(), _tut.load(pending.encode("ascii")))
        except (ValueError, UnicodeError):
            pass                        # not ours to report: the project opened
    s = state(create=False)
    checking = ss.pop("_tut_check", False)
    ss.pop(_TUT_RECHECK, None)
    if s:
        had = set(_tut.earned(s))
        finished = _tut.refresh(s, facts)
        if finished:
            s["active"] = None
            ss["_tut_just_done"] = finished
            new = [b_[1] for b_ in _tut.BADGES
                   if b_[0] in _tut.earned(s) and b_[0] not in had]
            ss["_tut_new_badge"] = new[0] if new else None
            ss["_tut_celebrate"] = time.time()
            try:
                st.toast(f"{_tut.praise(s)} Mission complete: "
                         f"{_tut.by_id(finished).title}",
                         icon=":material/celebration:")
            except Exception:
                pass
        elif checking and s.get("active"):
            # "Check again" and still nothing: what the browser holds (the
            # dashboards) reaches the app after this run. Its bridge runs
            # the app once more if that has changed.
            ss[_TUT_RECHECK] = int(facts.get("dashboards") or 0)
    if _TUTBRIDGE_OK:
        ss[_BRIDGES_INLINE] = True
        try:
            _run_tutorial_bridge()
        except Exception:  # a bridge hiccup must never break the app
            pass
        finally:
            ss.pop(_BRIDGES_INLINE, None)


def strip(facts, host: "Host") -> None:
    """The running mission (#296): a purple strip in the page's flow, above
    the view. An ordinary container: no overlay, no component."""
    ss = st.session_state
    s = state(create=False)
    if not s:
        return
    just = _tut.by_id(ss.get("_tut_just_done") or "")
    m = _tut.by_id(s.get("active") or "")
    if m is None and just is None:
        return
    st.html(_TUT_CSS)
    with st.container(key="tut_strip"):
        if m is None:
            done, total = _tut.counts(s)
            a, b = _tut.stage_counts(s, just.stage)
            st.markdown(
                f'<span class="pm-tut-k pm-tut-big">:material/celebration: '
                f"{_tut.praise(s)} Mission complete</span> &nbsp; "
                f"**{html.escape(just.title)}**", unsafe_allow_html=True)
            # Why it counted: what the app saw, and the answers given.
            got = []
            found = _tut.detected(just, facts)
            if just.done is not None and found:
                got.append(f"the app saw that {found}")
            for i, q in enumerate(just.questions):
                given = (s.get("answers") or {}).get(str(i)) or {}
                if given.get("choice"):
                    got.append(f"you answered *{given['choice']}* to "
                               f"“{_tut.question_text(q, facts)}”")
            if got:
                st.markdown(":material/check_circle: " + "; ".join(got) + ".")
            if _tut.why(just):
                st.markdown(f":material/lightbulb: **Why it matters.** "
                            f"{_tut.why(just)}")
            badge = ss.get("_tut_new_badge")
            st.markdown(
                (f":material/military_tech: **New badge: {badge}.** "
                 if badge else "")
                + f"{_tut.stage_label(just.stage)}: {a} of {b} · "
                f"{done} of {total} in all"
                + (" · the whole tutorial is done!" if done == total else ""))
            # Balloons for a badge, in the runs of the few seconds after
            # the completion and never later: the first run is often
            # replaced at once by another (a bridge's), which would take
            # them away before they are seen.
            if time.time() - float(ss.get("_tut_celebrate") or 0) < 4 and (
                    badge or done == total):
                st.balloons()
            else:
                ss.pop("_tut_celebrate", None)
            nxt = _tut.next_mission(s, after=just.id)
            with st.container(horizontal=True, gap="small"):
                if nxt is not None:
                    st.button(f"Next: {nxt.title}", key="tut_main_next",
                              icon=":material/arrow_forward:",
                              on_click=start, args=(nxt.id, host))
                st.button("All missions", key="tut_small_all",
                          on_click=_tut_ask)
                st.button("Close", key="tut_small_close",
                          on_click=_tut_leave)
            return
        collapsed = bool(ss.get("_tut_collapsed"))
        with st.container(horizontal=True, gap="small",
                          vertical_alignment="center"):
            st.markdown(
                f'<span class="pm-tut-k">Mission · '
                f"{html.escape(_tut_position(m))}</span> &nbsp; "
                f"**{html.escape(m.title)}**", unsafe_allow_html=True)
            st.space("stretch")
            st.button("Expand" if collapsed else "Collapse",
                      key="tut_small_fold",
                      on_click=ss.__setitem__,
                      args=("_tut_collapsed", not collapsed))
            st.button("Leave the tutorial", key="tut_small_leave",
                      on_click=_tut_leave)
        if collapsed:
            return
        if m.story:
            st.markdown(f"*{m.story}*")
        st.markdown(m.goal)
        wrong_log = (m.id not in _tut.OPENS_ITS_LOG
                     and not _tut.on_log(facts, m.log))
        if wrong_log:
            if facts.get("has_log"):
                st.markdown(
                    ":material/warning: This mission runs on the claims "
                    f"sample, and **{facts.get('log_name') or 'another log'}"
                    "** is open. Opening the sample replaces it in this "
                    "session: **Save…** your work first if you want to keep "
                    "it. Nothing is checked on another log.")
            st.button("Open the claims sample", key="tut_go_sample",
                      on_click=host.open_sample, args=(m.log,))
        found = None if wrong_log else _tut.detected(m, facts)
        if m.done is not None and not wrong_log:
            st.markdown(
                f":material/check_circle: Detected: {found}." if found
                else ":material/pending: Not detected yet: the app checks "
                     "this step by itself.")
        answers = s.get("answers") or {}
        open_question = False
        if found is not None and not wrong_log:
            for i, q in enumerate(m.questions):
                got = _tut.ask(m, facts, i)
                st.markdown(f"**{_tut.question_text(q, facts)}**")
                if got is None:
                    st.caption("The app cannot ask this on the log as it "
                               "is now. Skip the mission, or undo the last "
                               "change.")
                    open_question = True
                    break
                options, right = got
                given = answers.get(str(i)) or {}
                solved = _tut.solved(s, m, facts, i)
                with st.container(horizontal=True, gap="small"):
                    for k, option in enumerate(options):
                        mark = "-right" if solved and option == right else ""
                        st.button(
                            option, key=f"tut_ans_{m.id}_{i}_{k}{mark}",
                            disabled=solved, on_click=_tut_answer,
                            args=(i, option))
                if solved:
                    st.markdown(f":material/check_circle: Right: "
                                f"*{right}*.")
                    continue
                if given and given.get("right"):
                    st.markdown(
                        ":material/sync: The log has changed since you "
                        f"answered *{given.get('choice')}*: the numbers are "
                        "not the same any more. Please answer again.")
                elif given:
                    st.markdown(":material/lightbulb: " + _tut.retry(
                        str(given.get("choice")), q.hint))
                open_question = True
                break
        with st.container(horizontal=True, gap="small"):
            here = (m.action is not None and not m.action.window
                    and m.action.view == ss.get("view"))
            if m.action is not None and not here and (
                    found is None or open_question):
                st.button(m.action.label, key=f"tut_go_{m.id}",
                          icon=":material/arrow_outward:",
                          on_click=_tut_go, args=(m.id,))
            if m.done is not None and found is None and not wrong_log:
                st.button("Check again", key="tut_small_check",
                          icon=":material/refresh:",
                          on_click=_tut_check,
                          help="Done it, and the line above still says "
                               "\"not detected\"? The app looks again. "
                               "Needed for what happens inside a view, "
                               "such as adding a dashboard.")
            st.button("Skip", key="tut_small_skip", on_click=_tut_skip,
                      args=(host,))


def _tut_mission_button(m, s, host: "Host") -> None:
    done = _tut.is_done(s, m.id)
    active = s.get("active") == m.id
    icon = (":material/check_circle:" if done else
            ":material/play_circle:" if active else
            ":material/radio_button_unchecked:")
    state = "-done" if done else "-active" if active else ""
    if st.button(m.title, key=f"tut_m_{m.id}{state}", icon=icon,
                 type="tertiary", width="stretch",
                 help=f"About {m.minutes} min"
                      + (" · done" if done else "")):
        start(m.id, host)
        st.rerun()


def _tut_browser_tz() -> Optional[_dt.tzinfo]:
    """The learner's time zone, as the browser gives it to Streamlit: its
    name, else its offset now, else ``None`` (UTC)."""
    try:
        name = getattr(st.context, "timezone", None)
        if name:
            from zoneinfo import ZoneInfo
            return ZoneInfo(str(name))
    except Exception:
        pass
    try:
        offset = getattr(st.context, "timezone_offset", None)
        if offset is not None:
            # The browser's getTimezoneOffset: minutes *behind* UTC.
            return _dt.timezone(-_dt.timedelta(minutes=int(offset)))
    except Exception:
        pass
    return None


def _tut_share(s: Mapping[str, Any], host: "Host") -> None:
    """Say on LinkedIn or Bluesky that the tutorial is completed (#346):
    shown only when every mission of the catalogue is done. The app posts
    nothing and sends nothing; it draws a card and builds two links."""
    import pm4py_ucm
    total = _tut.counts(s)[1]
    with st.container(key="tut_share"):
        st.markdown('<span class="pm-tut-k">Share that you completed the '
                    "tutorial</span>", unsafe_allow_html=True)
        card = _tut.share_card_svg(
            s, getattr(pm4py_ucm, "__version__", ""),
            _tut.completion_date(s, _tut_browser_tz()))
        text = _tut.share_text(s, long=True)
        links = _tut.share_links(_tut.share_text(s))
        left, right = st.columns([3, 2])
        with left:
            host.picture(card, alt=f"A card for a post: PM4Py-UCM tutorial "
                                   f"completed, {total} missions, with the "
                                   "journey, the seven badges, the version, "
                                   "the date and the two addresses.")
            _embed_html(_tut.share_png_island(card), height=46)
        with right:
            st.caption("Neither site takes a picture from a link: download "
                       "the image, then attach it to your post. Bluesky "
                       "opens with a short text (its posts are 300 "
                       "characters at most). LinkedIn takes only an "
                       "address (the repository, which gives the better "
                       "preview): paste the longer text below into the post. The app "
                       "posts nothing, and the image carries no name.")
            st.link_button("Share on Bluesky", links["bluesky"],
                           key="tut_go_bluesky",
                           icon=":material/open_in_new:", width="stretch",
                           help="Opens Bluesky's own compose page in a new "
                                "tab, with the text filled in.")
            st.link_button("Share on LinkedIn", links["linkedin"],
                           key="tut_go_linkedin",
                           icon=":material/open_in_new:", width="stretch",
                           help="Opens LinkedIn's own share page in a new "
                                "tab, with the repository's address.")
        st.caption("The text, for any other network (the button at its top "
                   "right copies it):")
        st.code(text, language=None, wrap_lines=True)


# Closing the window runs the app again: what was loaded, reset or named
# inside shows on the Tutorial button and reaches the browser's copy.
@st.dialog("Tutorial", width="large", on_dismiss="rerun")
def dialog(host: "Host") -> None:
    ss = st.session_state
    s = state()
    st.html(_TUT_CSS)
    done, total = _tut.counts(s)
    st.caption("Short missions on one log: the insurance claims sample, and "
               "its wide-table version. Take them in any order, and leave "
               "at any time. The app checks each one for you.")
    with st.container(key="tut_count"):
        st.markdown(f'<span class="pm-tut-k">{done} of {total} done</span>',
                    unsafe_allow_html=True)
    # Fixed labels: a tab whose label changes is a new tab to Streamlit,
    # and the window would jump back to the first one after a load.
    if "log_bytes" in ss and host.sample_label() != _tut.SAMPLE:
        st.caption(
            f":material/info: The missions run on the claims sample, and "
            f"**{ss.get('log_name')}** is open. Starting one does not "
            "replace your log: the mission offers the sample, and says to "
            "save your work first. Three missions have you open a log "
            "yourself: *Open the claims sample*, *Convert the wide claims "
            "table* and the case file *A table that is not a log*.")
    tab_m, tab_j = st.tabs(["Missions", "My journey"])
    with tab_m:
        cur = _tut.by_id(s.get("active") or "") or _tut.next_mission(s)
        if cur is not None:
            with st.container(key="tut_continue"):
                running = s.get("active") == cur.id
                st.markdown(
                    f'<span class="pm-tut-k">'
                    f'{"Where you left off" if running or done else "Start here"}'
                    f" · {html.escape(_tut_position(cur))}</span>",
                    unsafe_allow_html=True)
                st.markdown(f"**{cur.title}** · about {cur.minutes} min")
                st.caption(cur.story or cur.goal)
                if st.button("Continue" if running else "Start",
                             key="tut_main_start",
                             icon=":material/play_arrow:"):
                    if running:
                        # Continue: the mission as it stands, with its
                        # answers, its events and (the dashboard mission)
                        # its baseline. Starting it again would be a new
                        # attempt. The tick checks the answers as always.
                        ss["_tut_collapsed"] = False
                    else:
                        start(cur.id, host)
                    st.rerun()
        stages = list(_guide.STAGES)
        for row in range(0, len(stages), 3):
            cols = st.columns(3)
            for col, (sid, label) in zip(cols, stages[row:row + 3]):
                a, b = _tut.stage_counts(s, sid)
                with col.container(border=True, height="stretch"):
                    st.markdown(
                        f'<span class="pm-tut-k">'
                        f"{stages.index((sid, label)) + 1} · "
                        f"{html.escape(label)}</span> &nbsp; {a} of {b}",
                        unsafe_allow_html=True)
                    for m in _tut.stage_missions(sid):
                        _tut_mission_button(m, s, host)
        a, b = _tut.stage_counts(s, _tut.CASE)
        with st.container(key="tut_cases"):
            st.markdown(f'<span class="pm-tut-k">Case files</span> &nbsp; '
                        f"{a} of {b}", unsafe_allow_html=True)
            st.caption("Longer questions on the same claims log. Each needs "
                       "several features together.")
            for row in range(0, len(_tut.CASE_FILES), 3):
                cols = st.columns(3)
                for col, m in zip(cols, _tut.CASE_FILES[row:row + 3]):
                    with col:
                        _tut_mission_button(m, s, host)
                        st.caption(m.story)
                        st.markdown(" ".join(f":gray-badge[{t}]"
                                             for t in m.features))
    with tab_j:
        host.picture(_tut.journey_svg(s, host.theme),
               alt="The tutorial as a Use Case Map: one cross per stage, "
                   f"with its missions under it. {done} of {total} done.")
        got = [b[1] for b in _tut.BADGES if b[0] in _tut.earned(s)]
        host.picture(_tut.badges_svg(s, host.theme),
               alt="Badges. Earned: " + (", ".join(got) or "none yet") + ".")
        if _tut.completed(s):
            _tut_share(s, host)
        st.markdown('<span class="pm-tut-k">Keep and share your progress'
                    "</span>", unsafe_allow_html=True)
        st.caption("Progress is kept in this browser. A saved project "
                   "carries it only when you tick *Include my tutorial "
                   "progress* in **Save…**. A progress file carries it to "
                   "another browser or computer. "
                   "The file is lightly scrambled so that it is not edited "
                   "by accident; it is not a security feature.")
        s["name"] = st.text_input(
            "Your name (optional, printed on the summary)",
            value=s.get("name") or "", key="tut_name", max_chars=80)
        c1, c2, c3 = st.columns(3)
        c1.download_button(
            "Save a progress file", data=_tut.dump(s),
            file_name="pm4py-ucm-tutorial.progress", mime="text/plain",
            key="tut_go_save", icon=":material/save:", width="stretch",
            on_click="ignore",
            help="To continue elsewhere, or as a backup.")
        c2.download_button(
            "Download a summary", data=_tut.summary_html(s),
            file_name="pm4py-ucm-tutorial-summary.html", mime="text/html",
            key="tut_go_summary", icon=":material/description:",
            width="stretch", on_click="ignore",
            help="A readable page: what was done, and when. Print it to "
                 "PDF from the browser.")
        c3.download_button(
            "Download my activity log", data=_tut.events_csv(s),
            file_name="pm4py-ucm-tutorial-log.csv", mime="text/csv",
            key="tut_go_log", icon=":material/table_rows:", width="stretch",
            on_click="ignore",
            help="One row per event (opened, answered, completed…), with "
                 "its time. The learner id is the case: logs collected "
                 "from a class open as one event log.")
        # A new uploader after a reset: the one that still held a file
        # would load it again.
        up = st.file_uploader(
            "Load a progress file…", type=None,
            key=f"tut_upload_{int(ss.get('_tut_upload_n') or 0)}")
        if up is not None:
            data = up.getvalue()
            mark = hashlib.sha256(data).hexdigest()
            try:
                other = _tut.load(data)
            except ValueError as exc:
                st.error(str(exc))
            else:
                if ss.get("_tut_loaded") != mark:
                    ss["_tut_loaded_n"] = _tut.merge(s, other)
                    ss["_tut_loaded"] = mark
                    # The name field shows the loaded name: its own kept
                    # value would write the old one back.
                    ss.pop("tut_name", None)
                    # The window only: an app rerun would close it before
                    # the line below is read.
                    st.rerun(scope="fragment")
                n = int(ss.get("_tut_loaded_n") or 0)
                st.success(f"Loaded: {n} mission{'s' if n != 1 else ''} "
                           "added to what was done here." if n else
                           "Loaded: nothing new, everything in the file was "
                           "already done here.")
        with st.popover("Reset my progress…"):
            st.caption("Forget everything done in the tutorial, in this "
                       "session and this browser. A saved progress file or "
                       "project is not touched.")
            if st.button("Reset", key="tut_small_reset"):
                _tut_forget()
                ss["_tut_clear"] = uuid.uuid4().hex     # this browser's copy
                st.rerun(scope="fragment")
    # The browser's copy, written by the window itself: what was loaded,
    # reset or named here is kept before the window says so, whether it is
    # closed or the page reloaded next. (The app's own bridge, on the main
    # path, does not run while only the window does.)
    if _TUTBRIDGE_OK:
        adopted = False
        try:
            # In a block of its own: the rule that hides a bridge hides the
            # block around it, which would otherwise be the whole window.
            with st.container():
                _save = (_tut.dump(s).decode("ascii")
                         if _tut.has_progress(s) else "")
                value = _tutbridge.sync_progress(
                    save=_save, clear_token=ss.get("_tut_clear", ""),
                    have=bool(ss.get(_TUT_BROWSER_READ)),
                    reset_ack=ss.get("_tut_reset_ack", ""),
                    key="tutorial_bridge_window",
                    **_tut_bridge_rev(_save, ss.get("_tut_clear", "")))
            if _tut_other_tab_reset(value):
                adopted = True          # the window shows the reset
            stored = _tutbridge.text(value)
            if stored and not ss.get(_TUT_BROWSER_READ):
                # The window was opened before the app had read what this
                # browser holds: take it in here, like the app's bridge.
                ss[_TUT_BROWSER_READ] = True
                adopted = _tut.adopt(s, _tut.load(stored.encode("ascii")),
                                     own=True) is not None
                ss.pop("tut_name", None)     # as after a loaded file
        except Exception:  # a bridge hiccup must never break the window
            pass
        if adopted:
            st.rerun(scope="fragment")


def invitation() -> None:
    """The start page's card (#297): an invitation, not a gate."""
    s = state(create=False)
    done, total = _tut.counts(s or {})
    st.html(_TUT_CSS)
    with st.container(key="tut_invite"):
        st.markdown('<span class="pm-tut-k">Prefer to learn by doing?</span>',
                    unsafe_allow_html=True)
        st.markdown(
            f"A tutorial on the insurance claims sample: "
            f"{len(_tut.MISSIONS)} short missions and "
            f"{len(_tut.CASE_FILES)} case files, each checked by the app. "
            "Do one, do all, or leave at any time."
            + (f" You have done {done} of {total}." if done else ""))
        st.button("Open the tutorial", key="tut_main_invite",
                  icon=":material/school:", on_click=_tut_ask)
        st.caption("Started in another browser? **Load a progress file…** "
                   "is in the tutorial, under *My journey*.")


# ---- what the app script uses --------------------------------------------------
PENDING = _TUT_PENDING
RECHECK = _TUT_RECHECK
