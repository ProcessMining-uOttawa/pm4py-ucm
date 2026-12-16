"""The tutorial's engine (#296, #301): the learner's state, a plain dict,
and what happens to it. A mission starts, is answered, skipped or left, and
is completed when its state holds and its questions are answered right;
each step is a timestamped event.

Reached through :mod:`ucm_app.tutorial`. Pure (no Streamlit).
"""
from __future__ import annotations

import datetime as _dt
import uuid
from typing import Any, Dict, Mapping, Optional, Tuple

from ucm_app.tutorial_catalogue import (
    ALL,
    Facts,
    Mission,
    ask,
    by_id,
    detected,
    on_log,
    stage_label,
    stage_missions)

# ---- the learner's state ------------------------------------------------------

#: The events of the activity log (#301).
EVENTS = ("opened", "detected", "answered", "show_me", "skipped", "left",
          "completed")


def _now(now: Optional[_dt.datetime] = None) -> str:
    t = now or _dt.datetime.now(_dt.timezone.utc)
    return t.astimezone(_dt.timezone.utc).isoformat(timespec="seconds")


def new_state() -> Dict[str, Any]:
    return {"v": 1, "learner": uuid.uuid4().hex[:12], "name": "",
            "done": {}, "events": [], "active": None, "answers": {},
            "detected": []}


def record(state: Dict[str, Any], mission_id: str, event: str,
           detail: str = "", now: Optional[_dt.datetime] = None) -> None:
    m = by_id(mission_id)
    state["events"].append({
        "id": uuid.uuid4().hex[:16], "t": _now(now), "mission": mission_id,
        "stage": stage_label(m.stage) if m else "", "event": event,
        "detail": str(detail)})


def start(state: Dict[str, Any], mission_id: str, now=None) -> None:
    if by_id(mission_id) is None:
        return
    state["active"] = mission_id
    state["answers"] = {}
    state["detected"] = [d for d in state.get("detected", [])
                         if d != mission_id]
    record(state, mission_id, "opened", now=now)


def leave(state: Dict[str, Any], now=None) -> None:
    if state.get("active"):
        record(state, state["active"], "left", now=now)
    state["active"] = None


def skip(state: Dict[str, Any], now=None) -> Optional[str]:
    """Skip the running mission; returns the next one's id."""
    cur = state.get("active")
    if not cur:
        return None
    record(state, cur, "skipped", now=now)
    state["active"] = None
    nxt = next_mission(state, after=cur)
    return nxt.id if nxt else None


def is_done(state: Mapping[str, Any], mission_id: str) -> bool:
    return mission_id in (state.get("done") or {})


def answer(state: Dict[str, Any], f: Facts, index: int, choice: str,
           now=None) -> Optional[bool]:
    """Record an answer to question ``index`` of the running mission;
    ``True`` when it is the right one."""
    m = by_id(state.get("active") or "")
    got = ask(m, f, index) if m and index < len(m.questions) else None
    if not got:
        return None
    ok = str(choice) == got[1]
    record(state, m.id, "answered",
           f"q{index + 1}: {choice} ({'right' if ok else 'wrong'})", now=now)
    state.setdefault("answers", {})[str(index)] = {
        "choice": str(choice), "right": ok}
    return ok


def solved(state: Mapping[str, Any], m: Mission, f: Facts, index: int
           ) -> bool:
    """Whether question ``index`` is answered right **on the facts as they
    are now**: the choice kept is compared with today's right answer, so
    an answer given before a filter changed the numbers does not stand."""
    given = (state.get("answers") or {}).get(str(index)) or {}
    got = ask(m, f, index)
    # Right when it was given, and still right: a wrong choice that the
    # log later makes right is not an answer.
    return (bool(got) and bool(given.get("right"))
            and str(given.get("choice")) == got[1])


def refresh(state: Dict[str, Any], f: Facts, now=None) -> Optional[str]:
    """Called on every run: note a state the app has just detected, and
    complete the running mission once its state holds and every question
    is answered right. Returns the id of a mission completed now."""
    m = by_id(state.get("active") or "")
    if m is None:
        return None
    found = detected(m, f)
    # On the mission's own sample only: a rename or a filter on another
    # log is not this mission's work.
    if found is None or not on_log(f, m.log):
        return None
    if m.done is not None and m.id not in state.setdefault("detected", []):
        state["detected"].append(m.id)
        record(state, m.id, "detected", found, now=now)
    if all(solved(state, m, f, i) for i in range(len(m.questions))):
        # Match progress.merge: the summary ends at first completion.
        # The history still records each subsequent replay.
        state["done"].setdefault(m.id, _now(now))
        record(state, m.id, "completed", now=now)
        return m.id
    return None


def counts(state: Mapping[str, Any]) -> Tuple[int, int]:
    return sum(1 for m in ALL if is_done(state, m.id)), len(ALL)


def completed(state: Mapping[str, Any]) -> bool:
    """Every mission of the catalogue as it is now is done (#346): a
    mission added later is not done until it is done too."""
    done, total = counts(state)
    return total > 0 and done == total


def completed_at(state: Mapping[str, Any]) -> Optional[str]:
    """When the tutorial was completed: the first completion of the last
    mission done (an ISO time in UTC), or ``None`` while one is left."""
    if not completed(state):
        return None
    return max(state["done"][m.id] for m in ALL)


def stage_counts(state: Mapping[str, Any], stage: str) -> Tuple[int, int]:
    ms = stage_missions(stage)
    return sum(1 for m in ms if is_done(state, m.id)), len(ms)


def next_mission(state: Mapping[str, Any], after: Optional[str] = None
                 ) -> Optional[Mission]:
    """The first mission not done, looking after ``after`` first."""
    ids = [m.id for m in ALL]
    order = list(ALL)
    if after in ids:
        i = ids.index(after) + 1
        order = order[i:] + order[:i]
    return next((m for m in order if not is_done(state, m.id)
                 and m.id != after), None)


_PRAISE = ("Well done!", "Nicely done!", "Great work!", "Excellent!",
           "You got it!", "Spot on!")


def praise(state: Mapping[str, Any]) -> str:
    """A word of congratulation, varied with the missions done."""
    return _PRAISE[counts(state)[0] % len(_PRAISE)]
