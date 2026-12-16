"""The in-app tutorial (#293): missions and case files on the claims sample.

A catalogue of missions as data (#294), like :mod:`ucm_app.guide`'s rules:

* a mission has a stage of the journey (:data:`guide.STAGES`), an
  instruction, an optional **state check** (``done``: a predicate on the
  facts the Next steps guide already computes) and optional **questions**
  with predefined answers;
* the right answer of a question is **computed** from the facts, never typed
  in: the numbers come from the same library functions the views use
  (:func:`log_facts` calls ``compute_performance_stats``, the overlay's own
  source), so a metric change cannot make a mission wrong;
* a case file (#298) is a mission with several questions, that needs
  several features together.

Everything uses one log, the claims sample (:data:`SAMPLE`), and its wide
version (:data:`WIDE`) for the table conversion.

The learner's progress is a plain dict (:func:`new_state`): what is done,
and a list of fine-grained, timestamped events (#301). It travels as a
progress file (:func:`dump` / :func:`load`, #300), lightly scrambled so that
it is not edited by accident: this is **not** a security feature.

This module is the one name to import (``from ucm_app import tutorial``).
The code is in five modules (#308), each importing only from those before
it:

* :mod:`ucm_app.tutorial_catalogue`: the missions, their questions and
  their state checks;
* :mod:`ucm_app.tutorial_facts`: the facts they read;
* :mod:`ucm_app.tutorial_engine`: the learner's state and its events;
* :mod:`ucm_app.tutorial_progress`: the progress file, merging, adoption;
* :mod:`ucm_app.tutorial_present`: the summaries, the badges, the pictures.

The app calls everything through this module, so a test that replaces a
function here replaces it for the app; the five modules call one another
directly.

Pure (no Streamlit): unit-tested on the bundled samples.
"""
from __future__ import annotations

from ucm_app.tutorial_catalogue import (
    ALL,
    CASE,
    CASE_FILES,
    FIT_TARGET,
    Facts,
    MISSIONS,
    Mission,
    OPENS_ITS_LOG,
    Question,
    SAMPLE,
    TIP_MISSIONS,
    WHY,
    WIDE,
    ask,
    by_id,
    detected,
    mission_for_tip,
    on_log,
    performers_hidden,
    question_text,
    retry,
    stage_label,
    stage_missions,
    why)
from ucm_app.tutorial_facts import (
    dashboard_baseline,
    dashboards_count,
    facts,
    handover_facts,
    log_facts,
    wants_lists)
from ucm_app.tutorial_engine import (
    EVENTS,
    answer,
    completed,
    completed_at,
    counts,
    is_done,
    leave,
    new_state,
    next_mission,
    praise,
    record,
    refresh,
    skip,
    solved,
    stage_counts,
    start)
from ucm_app.tutorial_progress import (
    MAGIC,
    adopt,
    dump,
    has_progress,
    load,
    merge)
from ucm_app.tutorial_present import (
    APP_URL,
    BADGES,
    BADGE_STAGE,
    CARD_SIZE,
    CSV_COLUMNS,
    PALETTE,
    REPO_URL,
    badges_svg,
    completion_date,
    earned,
    events_csv,
    journey_svg,
    mission_rows,
    share_card_svg,
    share_links,
    share_png_island,
    share_text,
    summary_html)

__all__ = ["ALL", "APP_URL", "BADGES", "BADGE_STAGE", "CARD_SIZE", "CASE",
           "CASE_FILES", "CSV_COLUMNS", "EVENTS", "FIT_TARGET", "Facts",
           "MAGIC", "MISSIONS", "Mission", "OPENS_ITS_LOG", "PALETTE",
           "Question", "REPO_URL", "SAMPLE", "TIP_MISSIONS", "WHY", "WIDE",
           "adopt", "answer", "ask", "badges_svg", "by_id", "completed",
           "completed_at", "completion_date", "counts", "dashboard_baseline",
           "dashboards_count", "detected", "dump", "earned", "events_csv",
           "facts", "handover_facts", "has_progress", "is_done", "journey_svg",
           "leave", "load", "log_facts", "merge", "mission_for_tip",
           "mission_rows", "new_state", "next_mission", "on_log",
           "performers_hidden", "praise", "question_text", "record", "refresh",
           "retry", "share_card_svg", "share_links", "share_png_island",
           "share_text", "skip", "solved", "stage_counts", "stage_label",
           "stage_missions", "start", "summary_html", "wants_lists", "why"]
