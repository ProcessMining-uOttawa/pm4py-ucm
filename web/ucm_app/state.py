"""Session-state helpers: project-restore slots, seeded choices and the
"sticky" mirror that keeps a main-area widget's value across view switches.

Moved verbatim from ``web/streamlit_app_v6.py`` (V7 groundwork, #196).
"""
from __future__ import annotations

import streamlit as st

from ucm_app.constants import _CSV_AUTOPICK, _NONE_OPT
from ucm_app.logio import _csv_sheet, _csv_start_col


# ---- Resume a saved project (see docs/sessions.md) -------------------------
# Restoring a widget has two channels, to avoid Streamlit's "default value but
# also set via Session State API" warning:
#   * widgets that pass NO value=/default= (selectbox/radio index, key-only
#     multiselects, the variant sliders) — seed the widget's key directly;
#   * widgets that DO pass value=/default= — seed a restore slot
#     (``_project_restore``) that the widget reads via ``_rv`` as its default,
#     so its own key is never API-set.

def _rv(key, default):
    """The restored default for a widget from a loaded project (else
    ``default``). Consumed once (popped) the first time the widget renders, so
    a later re-render — e.g. re-enabling the filter — starts from the real
    default rather than re-restoring the loaded value."""
    return st.session_state.get("_project_restore", {}).pop(key, default)


def _seed_choice(key, options, default):
    """Give a keyed selectbox/radio its default *through session_state*, so the
    widget itself passes no ``index=``.

    Streamlit warns — "created with a default value but also had its value set
    via the Session State API" — when a widget both receives a default and has
    its key written by the app. A restored project writes exactly those keys,
    so every choice widget the restore path seeds has to take its default this
    way instead. The warning is only a warning (session_state wins, so the
    restore does apply), but it is emitted on every load and it marks a real
    ambiguity about which value is in force.

    Also clamps: a value that is no longer among ``options`` falls back to
    ``default``. Without that a project saved when an option existed — a
    metric the current log does not offer, a strategy whose dependency is now
    missing — would make Streamlit raise on load rather than degrade.
    """
    if st.session_state.get(key) not in options:
        st.session_state[key] = default


def _sticky(key, factory, options=None):
    """Make a **main-area** widget's value survive leaving and returning to its
    view.

    Streamlit discards the ``session_state`` of any keyed widget that is *not
    rendered* on a run, so a config widget in the Family or Compare view (which
    only renders while that view is open) resets to its default every time you
    navigate away and back. Sidebar widgets are immune because they render on
    every run; these are not.

    The fix is to mirror the value into a ``_keep::`` key we own (a plain
    ``session_state`` entry is never garbage-collected). Call this **before** the
    widget — which must then pass **no** ``value=``/``index=``/``default=`` (it
    reads the seeded key instead, so there is no "set via Session State API"
    clash) — and :func:`_sticky_save` **after**.

    ``factory`` supplies the value on the very first render only (so a project
    restore's :func:`_rv` is consumed exactly once); ``options``, when given,
    clamps a restored value to what the current log actually offers.
    """
    ss = st.session_state
    keep = f"_keep::{key}"
    if key not in ss:
        ss[key] = ss[keep] if keep in ss else factory()
    if options is not None:
        cur = ss[key]
        if isinstance(cur, (list, tuple)):
            valid = [x for x in cur if x in options]
            ss[key] = valid if valid else list(factory() or [])
        elif cur not in options:
            ss[key] = factory()
    return ss[key]


def _sticky_save(key):
    """Remember a sticky widget's current value (see :func:`_sticky`)."""
    ss = st.session_state
    if key in ss:
        ss[f"_keep::{key}"] = ss[key]


def _sticky_get(key, default):
    """Read a sticky main-area widget's value from *any* view.

    When the widget's owning view isn't rendered this run, Streamlit has
    dropped its ``session_state`` key — but the ``_keep::`` mirror survives
    (see :func:`_sticky`). Prefer that mirror so a save/gather done from
    another view (e.g. the sidebar while the Model view is open) still sees
    the Family view's real values rather than the widget defaults."""
    ss = st.session_state
    # The widget's own key is the live value whenever it exists: Streamlit
    # keeps it while the widget renders, and a click updates it BEFORE the
    # rerun, so a gather in the sidebar (which runs earlier in the script
    # than the Model view's _sticky_save) reads what the user just set, not
    # the previous run's mirror: a settings file saved right after ticking
    # the hand-over heat-map used to say it was off.
    if key in ss:
        return ss[key]
    keep = f"_keep::{key}"
    if keep in ss:
        return ss[keep]
    return default


def _sticky_seed(key, value):
    """Seed a sticky main-area widget from a project restore so the value
    survives until (and through) the first render of its view — even one that
    isn't the active view on load. Writes the durable ``_keep::`` mirror that
    :func:`_sticky` reads on first render; the raw widget key would be garbage
    collected before the view is ever opened."""
    st.session_state[f"_keep::{key}"] = value


def _seed_csv_state(cols, fh):
    """Apply a table's column mapping: the applied value and the mapping
    panel's widgets, so the panel does not open on "unapplied changes".
    Used by a project restore and by the Open window's column step."""
    ss = st.session_state
    ss["applied_csv_columns"] = tuple(cols)
    ss["csv_seeded_for_hash"] = f"{fh}:{_csv_sheet(cols)}"
    # The eighth (worksheet) is optional too: absent means the first.
    if _csv_sheet(cols):
        ss["csv_sheet"] = _csv_sheet(cols)
    # The sixth element (day-first) is optional: older projects saved five.
    for (key, _, with_none), val in zip(_CSV_AUTOPICK, list(cols)[:5]):
        ss[key] = val if val else (_NONE_OPT if with_none else val)
    ss["csv_dayfirst"] = bool(cols[5]) if len(cols) > 5 else False
    # The seventh (start timestamp) is optional too: absent means none.
    ss["csv_start"] = _csv_start_col(cols) or _NONE_OPT
