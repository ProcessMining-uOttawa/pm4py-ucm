"""The view registry and the view bar (V7, #187).

Every view of the app is one :class:`View` entry: its name (also the
``active_view`` value a project saves), its icon, and the group it sits in
on the bar. The bar is drawn from the registry, so a new view, the GRL ones
first, is a new entry rather than a change to the shell.

The bar sits at the top of the main area and is always visible: one
segmented control per group on a wide window, and two dropdowns (group,
then view) on a phone, where Streamlit collapses the sidebar. The open view
is the plain session key ``view``, never a widget's own key, so a project
restore, a ``goto_view`` request (Pin to a dashboard, an Export menu entry)
and the bar's two layouts all agree on it.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, MutableMapping, Tuple

# Streamlit is imported inside the functions that draw: the registry itself
# stays importable without it (the CI tests run without Streamlit).


@dataclass(frozen=True)
class View:
    """One view of the app."""

    #: The view's name: shown on the bar and saved as ``active_view``.
    name: str
    #: A Material icon, ``:material/<name>:``.
    icon: str
    #: The bar group it belongs to (one of :data:`GROUPS`).
    group: str
    #: What the view needs before it can show anything. Recorded for the
    #: Next-steps guide (#194); every view needs a log today, and the app
    #: shows the bar only once one is loaded.
    needs: Tuple[str, ...] = ("log",)


#: The bar's groups, left to right. "Goals (GRL)" joins once a GRL view
#: exists (an empty group is not drawn).
GROUPS: Tuple[str, ...] = ("Process (UCM)", "Analytics")

#: The views, in bar order. The names are identifiers: they are what a
#: project stores as ``active_view``, so renaming one needs a migration.
VIEWS: Tuple[View, ...] = (
    View("Model", ":material/route:", "Process (UCM)"),
    View("Scenarios", ":material/movie:", "Process (UCM)"),
    View("Family", ":material/groups:", "Process (UCM)"),
    # Who does the work (#198). Needs a performer attribute; the view says
    # where to set one when the log has none chosen.
    View("Organisation", ":material/apartment:", "Process (UCM)",
         ("log", "performers")),
    View("Dashboards", ":material/insights:", "Analytics"),
)

DEFAULT = "Model"

#: Views that were merged into another one, as ``{old name: (view, tab)}``:
#: a project or request naming the old view opens the view on that tab
#: (#199: Compare is now the Family view's Compare tab).
ALIASES: Dict[str, Tuple[str, str]] = {"Compare": ("Family", "Compare")}
_BY_NAME: Dict[str, View] = {v.name: v for v in VIEWS}

#: Session keys of the bar's widgets (not settings: the open view itself is
#: the plain key ``view``).
_WIDE_KEY = "viewbar_wide"
_NARROW_KEY = "viewbar_narrow"
_GROUP_KEY = "viewbar_group"
_PICK_KEY = "viewbar_view"
#: The view the bar showed when last drawn. A project restore or a
#: ``goto_view`` can change the view on a run that never draws the bar; the
#: browser may then send the bar's old value back as if it were a click,
#: which the callbacks recognise and ignore (a real click picks something
#: other than what was shown).
_SHOWN_KEY = "viewbar_shown"


def names() -> List[str]:
    """Every view's name, in bar order."""
    return [v.name for v in VIEWS]


def in_group(group: str) -> List[str]:
    """The names of the views in ``group``, in bar order."""
    return [v.name for v in VIEWS if v.group == group]


def groups() -> List[str]:
    """The groups that have at least one view."""
    return [g for g in GROUPS if in_group(g)]


def group_of(name: str) -> str:
    return _BY_NAME[name].group


def label(name: str) -> str:
    """The view's name with its icon, for the bar."""
    v = _BY_NAME.get(name)
    return f"{v.icon} {name}" if v else name


def current(state: MutableMapping) -> str:
    """The open view: the session's ``view`` if it names a view, else the
    default (an unknown name, say from a project saved by a newer app, falls
    back rather than failing)."""
    v = state.get("view")
    if v in ALIASES:
        v, tab = ALIASES[v]
        # The view reads (and consumes) the tab it should open on.
        state["view"] = v
        state[f"_view_tab::{v}"] = tab
    return v if v in _BY_NAME else DEFAULT


def apply_request(state: MutableMapping) -> None:
    """Consume a ``goto_view`` request (Pin to a dashboard, an Export menu
    entry), set by a control further down the page on the previous run."""
    if "goto_view" in state:
        req = state.pop("goto_view")
        if req in _BY_NAME or req in ALIASES:
            state["view"] = req


def _seg_key(group: str) -> str:
    return f"viewbar::{group}"


def _picked_segment(key: str) -> None:
    import streamlit as st

    ss = st.session_state
    pick = ss.get(key)
    if pick is None:
        # A click on the selected segment deselects it: keep the view open.
        ss[key] = current(ss)
    elif pick != ss.get(_SHOWN_KEY):
        ss["view"] = pick


def _picked_group() -> None:
    import streamlit as st

    ss = st.session_state
    group = ss.get(_GROUP_KEY)
    shown = ss.get(_SHOWN_KEY)
    if (group in groups() and group_of(current(ss)) != group
            and not (shown in _BY_NAME and group_of(shown) == group)):
        ss["view"] = in_group(group)[0]


def _picked_view() -> None:
    import streamlit as st

    ss = st.session_state
    pick = ss.get(_PICK_KEY)
    if pick in _BY_NAME and pick != ss.get(_SHOWN_KEY):
        ss["view"] = pick


def render_bar(guide=None) -> str:
    """Draw the view bar in the current container; return the open view.

    Each widget's key is seeded from ``view`` before it is drawn, so the
    widgets pass no default and always show the open view, whichever
    layout or request last changed it. ``guide(layout)``, when given, draws
    the 🧭 Next steps button as the bar's last group ("wide") and under the
    dropdowns on a narrow window ("narrow").
    """
    import streamlit as st

    ss = st.session_state
    cur = current(ss)
    ss["view"] = cur
    ss[_SHOWN_KEY] = cur
    st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)
    with st.container(key=_WIDE_KEY, horizontal=True, gap="medium"):
        for group in groups():
            key = _seg_key(group)
            ss[key] = cur if group_of(cur) == group else None
            st.segmented_control(
                group, options=in_group(group), format_func=label,
                key=key, on_change=_picked_segment, args=(key,),
                width="content")
        if guide is not None:
            with st.container(key="viewbar_guide"):
                st.markdown('<p class="pm-vb-label">Guide</p>',
                            unsafe_allow_html=True)
                guide("wide")
    with st.container(key=_NARROW_KEY):
        g1, g2 = st.columns(2)
        ss[_GROUP_KEY] = group_of(cur)
        g1.selectbox("Group", options=groups(), key=_GROUP_KEY,
                     on_change=_picked_group)
        ss[_PICK_KEY] = cur
        # Plain names: a selectbox shows ":material/…:" literally.
        g2.selectbox("View", options=in_group(group_of(cur)), key=_PICK_KEY,
                     on_change=_picked_view)
        if guide is not None:
            guide("narrow")
    return cur


#: CSS for the bar: one layout per window width. The wide bar wraps on a
#: laptop; below 640 px the dropdowns replace it.
CSS = """
      .st-key-viewbar_wide { margin-bottom: 4px; }
      .st-key-viewbar_wide [data-testid="stWidgetLabel"] p {
        font-size: 11px; text-transform: uppercase; letter-spacing: .06em;
        color: var(--pm-muted);
      }
      /* The open view in green rather than the theme's red: red already
         marks the primary actions on every page, and the bar is
         navigation, not an action. The --pm-view-* tokens follow the
         light / dark theme (see _TOKENS_LIGHT / _TOKENS_DARK).

         Two markups, since requirements.txt allows any Streamlit 1.x from
         1.57 and Streamlit Cloud installs the newest when it rebuilds:
         up to some release after 1.57 an option is a button whose test id
         says whether it is the open one; by 1.68 it is a toggle carrying
         data-variant, with data-selected / data-hovered set on it. The
         attribute is doubled in the second form to outrank Streamlit's own
         selected-and-hovered rule. */
      .st-key-viewbar_wide [data-testid="stBaseButton-segmented_controlActive"],
      .st-key-viewbar_wide [data-variant="segmented_control"][data-selected][data-selected]:not([data-disabled]) {
        background: var(--pm-view-bg, #e3f1e7);
        color: var(--pm-view-fg, #1e6b3a);
        border-color: var(--pm-view-bd, #2e8b57);
        font-weight: 600;
      }
      .st-key-viewbar_wide [data-testid="stBaseButton-segmented_control"]:hover,
      .st-key-viewbar_wide [data-variant="segmented_control"][data-hovered]:not([data-selected]):not([data-disabled]) {
        color: var(--pm-view-fg, #1e6b3a);
        border-color: var(--pm-view-bd, #2e8b57);
      }
      /* The guide's group: a label like the segmented controls' and one
         button in the --pm-guide-* amber, so it stands out from the
         navigation without looking like a view. */
      /* Label and button measured against the segmented controls: a
         24 px label, 4 px, then a 32 px control. */
      .st-key-viewbar_guide .pm-vb-label {
        font-size: 11px; text-transform: uppercase; letter-spacing: .06em;
        color: var(--pm-muted); margin: 0 0 4px 0; line-height: 24px;
        height: 24px;
      }
      .st-key-viewbar_guide [data-testid="stMarkdownContainer"] p {
        margin-bottom: 0;
      }
      .st-key-guide_btn_wide { margin-top: 4px; }
      [class*="st-key-guide_btn"] button {
        min-height: 32px; height: 32px; padding: 0 14px;
        background: var(--pm-guide-bg, #ffcf33);
        color: var(--pm-guide-fg, #3d2a00);
        border-color: var(--pm-guide-bd, #d9a400);
        font-weight: 600;
      }
      [class*="st-key-guide_btn"] button:hover {
        background: var(--pm-guide-hover, #ffd95c);
        color: var(--pm-guide-fg, #3d2a00);
        border-color: var(--pm-guide-bd, #d9a400);
      }
      /* The tutorial's button (#295): purple, the tutorial's own colour
         (--pm-tut-*), used by nothing else in the app. */
      [class*="st-key-tut_btn"] button {
        min-height: 32px; height: 32px; padding: 0 14px;
        background: var(--pm-tut-bg, #f5effc);
        color: var(--pm-tut-fg, #4a2380);
        border-color: var(--pm-tut-bd, #6b36a8);
        font-weight: 600;
      }
      [class*="st-key-tut_btn"] button:hover {
        background: var(--pm-tut-mid, #e4d6f5);
        color: var(--pm-tut-fg, #4a2380);
        border-color: var(--pm-tut-bd, #6b36a8);
      }
      .st-key-viewbar_narrow { display: none; }
      @media (max-width: 640px) {
        .st-key-viewbar_wide { display: none !important; }
        .st-key-viewbar_narrow { display: block; }
      }
"""
