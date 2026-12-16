"""The facts the tutorial's missions read (#294, #306): the ranked lists
of the questions, computed from the log, and what a run observed as one
mapping (:func:`facts`).

Reached through :mod:`ucm_app.tutorial`. Pure (no Streamlit).
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, Mapping, Optional, Sequence

from ucm_app.tutorial_catalogue import by_id, performers_hidden

# ---- facts --------------------------------------------------------------------

def log_facts(df, cost_columns: Iterable[str] = (),
              resource_attribute: Optional[str] = None,
              calendar: Any = None) -> Dict[str, Any]:
    """The ranked lists the questions read, from the log as the filters
    leave it. The activity numbers are ``compute_performance_stats``'s, the
    source of the Performance overlay, so the answers are the map's own.
    Each list is optional: a failure leaves it out."""
    out: Dict[str, Any] = {}
    if df is None or not len(df):
        return out
    try:
        from pm4py_ucm.algo.performance import compute_performance_stats
        stats = compute_performance_stats(
            df, cost_columns=list(cost_columns) or None,
            resource_attribute=resource_attribute or None, calendar=calendar)
    except Exception:
        return out

    def top(rows, n=4):
        rows = [(str(k), float(v)) for k, v in rows
                if v is not None and float(v) > 0]
        rows.sort(key=lambda r: (-r[1], r[0]))
        # A tie for the first place has no single right answer.
        if len(rows) > 1 and rows[0][1] == rows[1][1]:
            return ()
        return tuple(rows[:n])

    act = stats.activity
    key = ("median_time" if any("median_time" in e for e in act.values())
           else "sojourn_median_time")
    out["tut_slowest"] = top((a, e.get(key)) for a, e in act.items())
    if calendar is not None and out["tut_slowest"]:
        # On the working clock (a calendar is given only then): the same
        # activity around the clock, for the question that compares them.
        try:
            name, working = out["tut_slowest"][0]
            wall = compute_performance_stats(df).activity[name].get(key)
            if wall is not None and float(wall) > 0:
                out["tut_slowest_clocks"] = (name, working, float(wall))
        except Exception:
            pass
    out["tut_frequent"] = top((a, e.get("frequency")) for a, e in act.items())
    out["tut_costliest"] = top(
        (a, e.get("cost_total")) for a, e in act.items())
    perf = stats.performers
    out["tut_performers"] = top((p, e.get("events")) for p, e in perf.items())
    out["tut_performer_cost"] = top(
        (p, e.get("cost")) for p, e in perf.items())
    return out


def handover_facts(net) -> Dict[str, Any]:
    """The hand-over questions' lists, from the network the Organisation
    view draws (``pm4py_ucm.discover_handover``): the most frequent
    hand-overs, and among those the one with the longest median delay."""
    out: Dict[str, Any] = {}
    try:
        edges = list(net.top_edges())[:4]
    except Exception:
        return out

    def label(e):
        return f"{e.source} \u2192 {e.target}"

    if len(edges) >= 2 and edges[0].count != edges[1].count:
        out["tut_handover"] = tuple((label(e), float(e.count)) for e in edges)
    timed = sorted((e for e in edges if e.median_delay is not None),
                   key=lambda e: (-float(e.median_delay), label(e)))
    if len(timed) >= 2 and timed[0].median_delay != timed[1].median_delay:
        out["tut_handover_slow"] = (tuple(label(e) for e in timed[1:]),
                                    label(timed[0]))
    return out


# What a run observed, as the facts the missions read (#306). Pure: the app
# gathers the inputs, and writes what a run records (the view it shows, the
# dashboard mission's baseline) in steps of its own before calling `facts`.

def wants_lists(state: Optional[Mapping[str, Any]]) -> bool:
    """Whether the ranked lists are needed: only while a mission with
    questions runs, since they cost a pass over the log."""
    running = by_id((state or {}).get("active") or "")
    return running is not None and bool(running.questions)


def dashboards_count(guide_facts: Mapping[str, Any], stored: int) -> int:
    """The dashboards there are: the larger of Next steps' count and the
    count in the browser's last snapshot (``stored``). The tutorial looks
    before the view bar, where a run has not gathered its dashboards yet."""
    return max(int(guide_facts.get("dashboards") or 0), int(stored or 0))


def dashboard_baseline(previous: Optional[Mapping[str, Any]], *,
                       log_hash: str, count: int,
                       on_dashboards_view: bool) -> Dict[str, Any]:
    """The next baseline of the dashboard mission, which wants one more
    dashboard than there were: ``before`` follows the count until the
    Dashboards view shows (a dashboard is added there), then is kept.
    Another log starts again. ``previous`` is left as it is."""
    if not previous or previous.get("log") != log_hash:
        d = {"log": log_hash, "armed": False, "before": count}
    else:
        d = dict(previous)
    if not d["armed"]:
        d["before"] = count
        d["armed"] = bool(on_dashboards_view)
    return d


def facts(guide_facts: Mapping[str, Any], *, log_hash: str,
          log_name: Optional[str], sample: str, replay_total: Optional[int],
          replay_fitting: Optional[int], saved_hash: Optional[str],
          views_seen: Iterable[str], dashboards_stored: int,
          dashboards_before: Optional[int],
          variant_ranks: Optional[Sequence[Any]], privacy: Any,
          performer_attr: Optional[str], working_clock: bool = False,
          lists: Optional[Mapping[str, Any]] = None,
          handover: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """The facts the missions read, for an open log: those of Next steps
    (``guide_facts``, copied) and the tutorial's own.

    - ``log_hash``, ``log_name``: the open log. ``sample``: the bundled
      sample it is ("" for any other log).
    - ``replay_total``, ``replay_fitting``: the replay's two counts, not
      the log's case count (with *Drop the cases on removed paths* the map
      is mined and replayed on fewer cases). No total, or zero: no replay,
      and neither ``fit_total`` nor ``fit_cases`` is a fact. A total
      without a fitting count reads as no case fitting.
    - ``saved_hash``: the log whose project was last saved in this
      session. ``ever_saved`` is about this log and this session: Next
      steps counts a project opened as saved, the Save mission does not.
    - ``views_seen``: the views seen on this log, the one this run shows
      included (Next steps keeps its own, on any log).
    - ``dashboards_stored``: see :func:`dashboards_count`.
      ``dashboards_before``: the baseline (:func:`dashboard_baseline`)
      while the dashboard mission runs, else ``None`` (not a fact then).
    - ``variant_ranks``, ``privacy``: ``variant_ranks`` and
      ``pseudonymise`` of the filter in force; ``performer_attr``: the
      performer attribute. ``working_clock``: durations are counted in
      the business calendar's working time.
    - ``lists``, ``handover``: the ranked lists (:func:`log_facts`) and the
      hand-over lists (:func:`handover_facts`) when the app computed them
      (:func:`wants_lists`), added last and in that order.
    """
    f = dict(guide_facts)
    f.setdefault("log_name", log_name)
    f["sample"] = sample
    if replay_total:
        f["fit_total"] = int(replay_total)
        f["fit_cases"] = int(replay_fitting or 0)
    f["ever_saved"] = bool(log_hash) and saved_hash == log_hash
    f["variant_top"] = bool(variant_ranks) and int(variant_ranks[0]) == 1
    f["privacy_performers"] = performers_hidden(privacy, performer_attr)
    f["working_clock"] = bool(working_clock)
    f["views_seen"] = tuple(sorted(views_seen))
    f["dashboards"] = dashboards_count(f, dashboards_stored)
    if dashboards_before is not None:
        f["dashboards_before"] = dashboards_before
    if lists:
        f.update(lists)
    if handover:
        f.update(handover)
    return f
