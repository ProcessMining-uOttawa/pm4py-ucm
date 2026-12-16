"""Accessibility changes that followed the audit (docs/accessibility.md).

Colour palettes for the dashboards and for the model's heat-map, text that
meets the contrast minimum, names on the model picture and on the
controls that lacked one, and targets of at least 24 px.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd
import pytest

import pm4py_ucm
from pm4py_ucm.algo.dashboards.view import dashboard_html
from pm4py_ucm.algo.dashboards import build_fact_table
from pm4py_ucm.visualization.ucm.variants import classic as c

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "web"))          # the ``sessions`` package
ASSETS = ROOT / "pm4py_ucm" / "algo" / "dashboards" / "assets"
APP = ROOT / "web" / "ucm_app" / "app.py"
#: The app's static text, in files since #311.
APP_ASSETS = ROOT / "web" / "ucm_app" / "assets"
_T0 = pd.Timestamp("2026-01-05 09:00")


# ---- contrast arithmetic (WCAG 2.x) ---------------------------------------

def _lum(hex_colour: str) -> float:
    h = hex_colour.lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    out = []
    for i in (0, 2, 4):
        v = int(h[i:i + 2], 16) / 255
        out.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
    return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]


def _contrast(a: str, b: str) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(rgb)


# ---- the model's heat-map palettes ----------------------------------------

def test_the_standard_palette_is_unchanged():
    assert c.heat_flag("sojourn_mean_time") is True
    assert c.heat_flag("frequency") is False
    assert c.heat_kind("sojourn_mean_time", True) == "time"
    assert c._heat_color(1.0, "time") == "#7f1414"
    assert c._heat_color(1.0, "count") == "#14378c"


@pytest.mark.parametrize("palette", ["cvd", "grey"])
def test_an_alternative_palette_uses_one_ramp_for_every_kind(palette):
    kinds = [c.heat_kind(m, c.heat_flag(m, palette))
             for m in ("sojourn_mean_time", "frequency", "cost_total")]
    assert kinds == [f"time@{palette}", f"count@{palette}", f"cost@{palette}"]
    for t in (0.0, 0.5, 1.0):
        assert len({c._heat_color(t, k) for k in kinds}) == 1
        assert len({c._heat_fill_color(t, k) for k in kinds}) == 1
    # Not the standard colours.
    assert c._heat_color(1.0, kinds[0]) != c._heat_color(1.0, "time")


@pytest.mark.parametrize("palette", ["cvd", "grey"])
def test_an_alternative_ramp_darkens_steadily(palette):
    """Lightness alone orders the values: it survives a colour-vision
    deficiency and a greyscale print."""
    kind = "count@" + palette
    lums = [_lum(c._heat_color(t / 10, kind)) for t in range(11)]
    assert all(a > b for a, b in zip(lums, lums[1:]))
    fills = [_lum(c._heat_fill_color(t / 10, kind)) for t in range(11)]
    assert all(a > b for a, b in zip(fills, fills[1:]))
    # The hottest contour is a strong line on a white page.
    assert _contrast(c._heat_color(1.0, kind), "#ffffff") >= 7


def test_an_unknown_palette_falls_back_to_the_standard_colours():
    assert c.heat_flag("frequency", "sepia") is False
    assert c.heat_kind("frequency", "@sepia") == "count"
    assert c._heat_color(1.0, "count@sepia") == c._heat_color(1.0, "count")


def test_the_model_picture_is_drawn_in_the_chosen_palette():
    rows = []
    for i in range(30):
        rows += [(f"c{i}", "Quick", 0), (f"c{i}", "Slow", 1), (f"c{i}", "End", 50)]
    log = pd.DataFrame([{
        "case:concept:name": cid, "concept:name": act,
        "time:timestamp": _T0 + pd.Timedelta(hours=h)} for cid, act, h in rows])
    ucm = pm4py_ucm.discover_ucm_inductive(
        log, parameters={"resource_attribute": False})
    pm4py_ucm.annotate_performance(ucm, log, node_metrics=["frequency"],
                                   edge_metrics=["frequency"])
    try:
        from pm4py_ucm.visualization.ucm.svg import model_to_svg
        std = model_to_svg(ucm, "bpmn", heatmap=True, node_metric="frequency",
                           edge_metric="frequency")
        cvd = model_to_svg(ucm, "bpmn", heatmap=True, node_metric="frequency",
                           edge_metric="frequency", heat_palette="cvd")
    except Exception as exc:  # no dot binary
        pytest.skip(f"graphviz unavailable: {exc}")
    blues = {c._heat_color(t, "count") for t in (0.0, 1.0)}
    navy = {c._heat_color(t, "count@cvd") for t in (0.0, 1.0)}
    assert any(x in std for x in blues) and not any(x in std for x in navy)
    assert any(x in cvd for x in navy) and not any(x in cvd for x in blues)


def test_the_app_offers_the_three_heat_palettes_and_saves_the_choice():
    src = APP.read_text(encoding="utf-8")
    # The palettes' names are in ui.py since the Model view left the
    # script (#313): the views and the overlay window share them.
    shared = (APP.parent / "ui.py").read_text(encoding="utf-8")
    m = re.search(r"_HEAT_PALETTE_LABELS = \{(.*?)\}", shared, re.S)
    assert set(re.findall(r'"(\w+)":', m.group(1))) == set(c.HEAT_PALETTES)
    # The window is its own module since #312.
    window = (APP.parent / "overlay_ui.py").read_text(encoding="utf-8")
    assert 'key="ovl_palette"' in window              # the window's control
    assert '"overlay_heat_palette": _heat_palette_now()' in src   # saved
    from sessions.registry import param_ids
    assert "overlay_heat_palette" in param_ids()


def test_the_exported_script_renders_in_the_saved_palette():
    from sessions.codegen import generate_script
    from sessions.schema import LogRef, ProjectDoc
    doc = ProjectDoc(log=LogRef(source="sample", name="Sample.zip",
                                kind="zip", sha256=""),
                     config={"overlay_heatmap": True,
                             "overlay_nodes": ["frequency"],
                             "overlay_heat_palette": "grey"})
    src = generate_script(doc)
    assert "OVERLAY_HEAT_PALETTE = 'grey'" in src
    assert '"heat_palette": OVERLAY_HEAT_PALETTE' in src


# ---- the dashboards' palettes ----------------------------------------------

_CSS = (ASSETS / "dash-styles.css").read_text(encoding="utf-8")


def _tokens(selector_fragment: str) -> dict:
    """The custom properties of the first rule whose selector list
    contains ``selector_fragment`` (a selector's last line)."""
    i = _CSS.index(selector_fragment + " {")
    body = _CSS[i:_CSS.index("}", i)]
    return dict(re.findall(r"(--[\w-]+):\s*(#[0-9a-fA-F]{3,8})", body))


_LIGHT = _tokens("\n.pm-dash")
_BLOCKS = {
    ("light", "default"): {},
    ("dark", "default"): _tokens('\n.pm-dash[data-theme="dark"]'),
    ("light", "cvd"): _tokens('\n.pm-dash[data-palette="cvd"]'),
    ("dark", "cvd"): _tokens('\n.pm-dash[data-theme="dark"][data-palette="cvd"]'),
    ("light", "contrast"): _tokens('\n.pm-dash[data-palette="contrast"]'),
    ("dark", "contrast"): _tokens(
        '\n.pm-dash[data-theme="dark"][data-palette="contrast"]'),
}


def _resolved(theme: str, palette: str) -> dict:
    out = dict(_LIGHT)
    if theme == "dark":
        out.update(_BLOCKS[("dark", "default")])
    if palette != "default":
        out.update(_BLOCKS[("light", palette)])
        if theme == "dark":
            out.update(_BLOCKS[("dark", palette)])
    return out


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("palette", ["default", "cvd", "contrast"])
def test_dashboard_text_meets_the_contrast_minimum(theme, palette):
    t = _resolved(theme, palette)
    pairs = [("--ink", "--card"), ("--ink-2", "--card"), ("--muted", "--card"),
             ("--faint", "--card"), ("--muted", "--paper"),
             ("--faint", "--paper"), ("--garnet", "--card"),
             ("--met-fg", "--met-bg"), ("--risk-fg", "--risk-bg"),
             ("--missed-fg", "--missed-bg"), ("--on-garnet", "--garnet-fill")]
    low = {f"{fg} on {bg}": round(_contrast(t[fg], t[bg]), 2)
           for fg, bg in pairs if _contrast(t[fg], t[bg]) < 4.5}
    assert low == {}


def test_the_colour_blind_palette_does_not_rest_on_green_against_red():
    """Met and missed differ on the blue-yellow axis and in lightness."""
    for theme in ("light", "dark"):
        t = _resolved(theme, "cvd")

        def rgb(name):
            h = t[name].lstrip("#")
            return [int(h[i:i + 2], 16) for i in (0, 2, 4)]
        met, missed = rgb("--met-fg"), rgb("--missed-fg")
        assert met[2] > met[0] and missed[0] > missed[2]      # blue vs orange
        assert abs((met[2] - (met[0] + met[1]) / 2)
                   - (missed[2] - (missed[0] + missed[1]) / 2)) > 100


def test_the_page_opens_in_the_palette_it_is_given():
    log = pd.DataFrame([{
        "case:concept:name": f"c{i}", "concept:name": a,
        "time:timestamp": _T0 + pd.Timedelta(hours=h)}
        for i in range(4) for h, a in enumerate(("A", "B"))])
    table = build_fact_table(log, log_name="t")
    assert re.search(r'"palette":\s*"cvd"', dashboard_html(table, palette="cvd"))
    assert re.search(r'"palette":\s*null', dashboard_html(table))


def test_the_dashboard_script_applies_saves_and_exports_the_palette():
    ui = (ASSETS / "dash-ui.js").read_text(encoding="utf-8")
    engine = (ASSETS / "dash-engine.js").read_text(encoding="utf-8")
    assert re.findall(r'\["(\w+)", "[^"]+"\]', engine[
        engine.index("export const PALETTES"):engine.index("];",
        engine.index("export const PALETTES"))]) == ["default", "cvd", "contrast"]
    assert 'this.root.setAttribute("data-palette", this.palette)' in ui
    assert "this._reg.palette = this.palette; this._save();" in ui
    assert ui.count("cfg.palette = this.palette;") == 2      # both exports
    assert '"aria-label": "Colour palette"' in ui


def test_the_palette_travels_with_the_saved_dashboards():
    from sessions.dashboards import unwrap_registry, wrap_registry
    reg = {"active": "d1", "palette": "contrast",
           "dashboards": [{"id": "d1", "name": "D", "specs": [], "filters": []}]}
    assert unwrap_registry(wrap_registry(reg))["palette"] == "contrast"


# ---- names, targets, small text ---------------------------------------------

def test_dashboard_selects_have_names():
    ui = (ASSETS / "dash-ui.js").read_text(encoding="utf-8")
    for name in ("Dashboard", "Model notation", "Colour palette"):
        assert f'"aria-label": "{name}"' in ui


def test_widget_tools_are_at_least_24_px():
    i = _CSS.index(".pm-w__tool {")
    rule = _CSS[i:_CSS.index("}", i)]
    assert "min-width: 24px" in rule and "min-height: 24px" in rule


def test_the_apps_small_grey_text_meets_the_contrast_minimum():
    src = APP.read_text(encoding="utf-8")
    light = src[src.index('_TOKENS_LIGHT = """'):src.index('_TOKENS_DARK = """')]
    tok = dict(re.findall(r"(--pm-[\w-]+):\s*(#[0-9a-fA-F]{6})", light))
    for fg in ("--pm-muted", "--pm-faint"):
        for bg in ("--pm-card", "--pm-rail", "--pm-paper"):
            assert _contrast(tok[fg], tok[bg]) >= 4.5, (fg, bg)


def test_the_light_theme_primary_colour_carries_white_text():
    cfg = (ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
    block = cfg[cfg.index("[theme.light]"):]
    colour = re.search(r'^primaryColor = "(#[0-9a-fA-F]{6})"', block, re.M).group(1)
    assert _contrast(colour, "#ffffff") >= 4.5
    assert _contrast(colour, "#f1efeb") >= 4.5            # as text, on the rail


def test_the_model_viewer_names_the_picture_and_takes_the_keyboard():
    src = APP.read_text(encoding="utf-8")
    tpl = (APP_ASSETS / "svg_viewer.html").read_text(encoding="utf-8")
    assert 'document.documentElement.lang = "en"' in tpl
    assert "document.title = label" in tpl
    assert 's.setAttribute("aria-label", label)' in tpl
    assert "stage.tabIndex = 0" in tpl
    assert 'stage.addEventListener("keydown"' in tpl
    assert 'stage.addEventListener("focusin"' in tpl
    assert 'link.setAttribute("aria-label"' in tpl
    # The label is embedded as a JSON string, closing tags defused.
    ui = (ROOT / "web" / "ucm_app" / "ui.py").read_text(encoding="utf-8")
    assert '.replace("__LABEL_JSON__", _json.dumps(str(label))' in ui
    # The tools are no longer drawn at 55 % opacity (their text read 2.84:1).
    assert "opacity: .55" not in tpl


def test_the_bridge_frames_declare_a_language_and_a_title():
    for part in ("dashboards_bridge", "recent_bridge",
                 "tutorial_bridge"):
        html = (ROOT / "web" / part / "frontend" / "index.html").read_text(
            encoding="utf-8")
        assert '<html lang="en">' in html and "<title>" in html


# ---- the overlay window shows the palette it is choosing --------------------

def _overlay_ns():
    """``_ovl_chip_css``, ``_heat_colour`` and ``_overlay_preview_svg`` cut
    out of the window's source (``overlay_ui.py`` since #312; cut out
    rather than imported, so that this file needs no Streamlit)."""
    from typing import List, Optional
    src = (APP.parent / "overlay_ui.py").read_text(encoding="utf-8")
    code = src[src.index("def _ovl_chip_css("):
               src.index('@st.dialog("Performance overlay"')]
    ns = {"Optional": Optional, "List": List,
          "_HEAT_PALETTE_WORDS": {"cvd": "", "grey": ""},
          "_OVERLAY_GROUPS": {"nodes": [("Time", ["sojourn_mean_time"], [])]}}
    exec(compile(code, "<overlay slice>", "exec"), ns)      # noqa: S102
    return ns


@pytest.mark.parametrize("palette", ["cvd", "grey"])
def test_the_overlay_preview_is_drawn_in_the_chosen_palette(palette):
    ns = _overlay_ns()
    std = ns["_overlay_preview_svg"]("sojourn_mean_time", "frequency", True)
    alt = ns["_overlay_preview_svg"]("sojourn_mean_time", "frequency", True,
                                     palette)
    kind = "count@" + palette
    # Standard: red activities, blue edges. Alternative: the model's own
    # ramp, on the boxes' fills and contours and along the edges.
    assert "#e57368" in std and "#2b6cb0" in std
    assert "#e57368" not in alt and "#2b6cb0" not in alt
    for level in (0.2, 0.6, 1.0):
        assert c._heat_fill_color(level, kind) in alt
    for level in (0.1, 0.8, 1.0):
        assert c._heat_color(level, kind) in alt
    # With the heat-map off the sketch is the same plain one in any palette.
    assert ns["_overlay_preview_svg"]("frequency", "frequency", False, palette) \
        == ns["_overlay_preview_svg"]("frequency", "frequency", False)


@pytest.mark.parametrize("palette, colour", [
    ("standard", "#c0392b"), ("cvd", "#00204d"), ("grey", "#000000")])
def test_the_first_pick_is_coloured_in_the_chosen_palette(palette, colour):
    css = _overlay_ns()["_ovl_chip_css"](
        "nodes", ["sojourn_mean_time"], False, palette)
    assert f"background:{colour} !important" in css


def test_the_window_draws_its_picks_and_preview_in_the_palette_being_chosen():
    src = (APP.parent / "overlay_ui.py").read_text(encoding="utf-8")
    assert '_ovl_pal = ss.get("ovl_palette", "standard")' in src
    assert "_ovl_chip_css(side, picks, has_costs, _ovl_pal)" in src
    assert "_overlay_preview_svg(n1, e1, heat, _ovl_pal)" in src


def test_the_palette_is_called_colour_deficiency_safe():
    src = APP.read_text(encoding="utf-8")
    engine = (ASSETS / "dash-engine.js").read_text(encoding="utf-8")
    shared = (APP.parent / "ui.py").read_text(encoding="utf-8")
    assert '"cvd": "Colour-deficiency safe (yellow to navy)"' in shared
    assert '["cvd", "Colour-deficiency safe"]' in engine
    # Every module of the app: the views left the script (#313), and a
    # check on the script alone would not see the word come back in one.
    modules = [p.read_text(encoding="utf-8")
               for p in sorted(APP.parent.glob("*.py"))]
    assert len(modules) > 20
    for text in (*modules, engine,
                 (ASSETS / "dash-ui.js").read_text(encoding="utf-8")):
        assert not re.search(r"colou?r[- ]?blind", text, re.I)


# ---- names and text alternatives (#260) -----------------------------------

def test_the_narrow_toolbar_hides_its_words_from_sight_only():
    """Below 760 px the Model toolbar drops its buttons' words, which
    would wrap one letter per line. ``display: none`` also took the
    buttons' names away from a screen reader: the words are clipped."""
    src = (APP_ASSETS / "app.css").read_text(encoding="utf-8")
    start = src.index("@container (max-width: 760px)")
    rule = src[start:src.index(".pm-log--empty", start)]
    assert "display: none" not in rule and "display:none" not in rule
    assert "clip-path" in rule and "white-space: nowrap" in rule


def test_the_app_draws_no_picture_without_a_text_alternative():
    """``st.image`` writes an ``<img>`` with no ``alt``; the app's
    ``_image`` writes one (empty for a decorative picture)."""
    for path in sorted(APP.parent.glob("*.py")):
        # Any ``.image(``: the rail's logo was drawn with a column's own
        # (``_lc[1].image``) and slipped past a search for ``st.image(``.
        calls = re.findall(r"[\w\]\)]\.image\(",
                           path.read_text(encoding="utf-8"))
        assert not calls, (path.name, calls)
