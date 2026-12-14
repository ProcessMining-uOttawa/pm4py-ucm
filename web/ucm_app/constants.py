"""Constants of the app: bundled samples, column auto-pick rules, table kinds.

Moved verbatim from ``web/streamlit_app_v6.py`` (V7 groundwork, #196).
"""
from __future__ import annotations

from pathlib import Path


#: The ``web/`` directory (this package's parent).
_WEB_DIR = Path(__file__).resolve().parent.parent

_SAMPLES_DIR = _WEB_DIR / "samples"
#: One-line description per bundled sample (keyed by its display label — the
#: filename without extension), shown in the sample picker.
_SAMPLE_DESCRIPTIONS = {
    "ClaimsPaymentLog": "synthetic insurance claims-payment process (XES)",
    "IssueTrackerSyntheticLog": "synthetic software issue-tracking workflow (XES)",
    "devlog": "real AI-assisted developer-activity log over two periods, rich case attributes (CSV)",
    "Procure-to-Pay": "purchasing process with start and complete timestamps, roles and resources (CSV)",
    "RefundProcess": "customer refund process across three channels (CSV)",
    "CitizenJourneys": "2000 citizens using 55 Greek government services "
                       "(synthetic)",
    "ClaimsWide": "400 insurance claims, one row per claim with a "
                  "timestamp column per milestone: a wide table to convert "
                  "(CSV)",
}

#: What each bundled sample shows, as tags in the Open window (#188). Checked
#: against the files by tests/test_open_window.py.
_SAMPLE_FEATURES = {
    "ClaimsPaymentLog": ("roles", "resources", "costs", "start+complete",
                         "case attributes"),
    "CitizenJourneys": ("roles", "start+complete", "case attributes"),
    "ClaimsWide": ("wide table", "resources", "start+complete",
                   "case attributes"),
    "devlog": ("resources", "case attributes"),
    "IssueTrackerSyntheticLog": ("roles", "resources"),
    "Procure-to-Pay": ("roles", "resources", "start+complete"),
    "RefundProcess": ("resources", "channel attribute"),
}
_LOGO_PATH = _WEB_DIR / "assets" / "logo.png"
_DISPLAY_WIDTH_PX = 1100
_NONE_OPT = "(none)"

# The Simulation section's highlight modes: ``{identifier: label}``. The KEY is
# what the widget carries and what a saved project stores (registry param
# ``simulation_mode``); the label is display only, applied through the radio's
# ``format_func`` — the same identifiers-not-labels rule as ``_VIEWS`` /
# ``active_view``. Defined up here because ``_apply_project_config`` validates
# a loaded project against it, and that runs long before the views are built.
_SIM_MODES = {"coverage": "Coverage", "compare": "Compare A vs B"}

# (session key, candidate names, include_none flag). Used by the CSV
# column auto-detection. The first five rows are, in order, the first five
# elements of ``csv_columns``; the start timestamp is the optional seventh
# (see ``_csv_mapping_tuple``).
_CSV_AUTOPICK = [
    ("csv_case",      ("case:concept:name", "case_id", "case", "caseid"),            False),
    ("csv_activity",  ("concept:name", "activity", "activityname", "event", "task"), False),
    ("csv_timestamp", ("time:timestamp", "timestamp", "time", "datetime", "date",
                       "complete timestamp", "complete_timestamp",
                       "end_timestamp", "end timestamp", "end_time", "end"),         False),
    ("csv_role",      ("org:role", "role"),                                          True),
    ("csv_resource",  ("org:resource", "resource", "user", "performer"),             True),
    ("csv_start",     ("start_timestamp", "start timestamp", "start_time",
                       "start time", "starttime", "start"),                          True),
]

# The log kinds that go through the column-mapping panel. A ``csv_columns``
# mapping applies to all three; the readers differ (see _read_table_bytes).
_TABLE_KINDS = ("csv", "xlsx", "parquet")
_TABLE_SUFFIXES = {
    ".csv": "csv", ".tsv": "csv", ".txt": "csv",
    ".xlsx": "xlsx", ".xlsm": "xlsx", ".xls": "xlsx",
    ".parquet": "parquet", ".pq": "parquet",
}
_LOG_SUFFIXES = (".xes.gz", ".xes", ".zip", ".gz") + tuple(_TABLE_SUFFIXES)


#: The stable app (the 0.9 line, from ``main``), named by a pre-release.
_STABLE_APP_URL = "https://pm4py-ucm.streamlit.app/"


def _prerelease_kind(version: str):
    """``"alpha"`` / ``"beta"`` / ``"release candidate"`` / ``"development"``
    for a PEP 440 pre-release or development version (``0.10.0a1``,
    ``0.10.0rc2``, ``0.10.0.dev3``), else ``None`` — so the app labels
    itself a pre-release exactly while the package version says so, and
    the label goes away by itself with the final release."""
    import re
    m = re.search(r"\d(a|b|rc|\.dev)\d*$", str(version or "").strip())
    if not m:
        return None
    return {"a": "alpha", "b": "beta", "rc": "release candidate",
            ".dev": "development"}[m.group(1)]


def _performer_names(attribute: str):
    """The attribute names a performer setting names: one, or a
    comma-separated list for *Other...* (the first the log has is used)."""
    return [p.strip() for p in str(attribute or "").split(",") if p.strip()]


def _performer_in_log(attribute: str, log_columns) -> bool:
    """Whether the log carries the performer attribute (any of its names)."""
    return any(p in log_columns for p in _performer_names(attribute))


def _performer_for_log(choice: str, log_columns, builtins):
    """The built-in performer to start a new log with: ``choice`` unless it
    is a built-in the log lacks while another built-in is present (org:role
    on a log with only a resource column gave a map with no components);
    ``None`` when ``choice`` stands."""
    if choice not in builtins or choice in log_columns:
        return None
    present = [b for b in builtins if b in log_columns]
    return present[0] if present else None

#: Session key set while the app itself is drawing the invisible bridges
#: (not a fragment's own run): read by the bridges' fragments in app.py
#: and in tutorial_ui.py.
_BRIDGES_INLINE = "_bridges_inline"

#: Session key set while the Save… window is to stay open (#189): set by
#: the window, dropped by its Close and by a button that leaves it, in
#: app.py and in guide_ui.py.
_SAVE_OPEN = "_save_open"

#: The performer choice (*Log columns & costs…*): the two built-in
#: attributes, and the entry that asks for another one by name.
_RES_BUILTIN = ["org:role", "org:resource"]
_RES_OTHER = "Other..."
