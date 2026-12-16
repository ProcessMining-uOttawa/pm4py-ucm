"""The rail's Decomposition setting and its *Custom decomposition* window
(``web/ucm_app/decomp.py``, #193): the spec each choice yields, the project
restore (operator rules honoured though they left the app), and the preview.
"""
import sys
from pathlib import Path

_WEB = Path(__file__).resolve().parent.parent / "web"
if str(_WEB) not in sys.path:
    sys.path.insert(0, str(_WEB))

from ucm_app import decomp as d  # noqa: E402
from ucm_app import windows as w  # noqa: E402

from pm4py_ucm.objects.ucm.conversion import decomposition as lib  # noqa: E402

ALL_ON = {k: True for k in d.OPS}


def _app_text() -> str:
    """Every module of the web app (``web/ucm_app/*.py``) as one text: what
    the app holds, wherever a piece of it lives."""
    pkg = Path(__file__).resolve().parent.parent / "web" / "ucm_app"
    return "\n".join(f.read_text(encoding="utf-8")
                     for f in sorted(pkg.glob("*.py")))


def test_constants_match_the_library():
    assert d.AUTO_DIM == lib.AUTO_DIM
    assert set(d.OPS) | {"max_leaves_per_map", "min_leaves_to_decompose",
                         "balance_ratio"} <= lib.VALID_KEYS


def test_candidate_per_choice():
    assert d.candidate({}, "off") == "off"
    auto = dict(d.candidate({}, "auto"))
    assert auto == {**ALL_ON, "max_leaves_per_map": "auto",
                    "min_leaves_to_decompose": "auto", "balance_ratio": 0.2}
    pre = dict(d.candidate({}, "Pre-set: Max=6/Min=3"))
    assert (pre["max_leaves_per_map"], pre["min_leaves_to_decompose"]) == (6, 3)
    st = {}
    w.commit(st, d.MX, 12)
    w.commit(st, d.MN, 5)
    w.commit(st, d.BR, 0.35)
    cus = dict(d.candidate(st, "Custom"))
    assert (cus["max_leaves_per_map"], cus["min_leaves_to_decompose"],
            cus["balance_ratio"]) == (12, 5, 0.35)
    # Hashable and sorted, for the mining caches.
    assert d.candidate(st, "Custom") == tuple(sorted(cus.items()))
    hash(d.candidate(st, "Custom"))


def test_custom_values_survive_on_the_keep_mirror():
    st = {}
    w.commit(st, d.MX, 9)
    del st[d.MX]                       # Streamlit-style drop of the live key
    assert dict(d.candidate(st, "Custom"))["max_leaves_per_map"] == 9


def _round_trip(choice, st):
    spec = d.candidate(st, choice)
    back = {}
    got = d.restore(back, [list(p) for p in spec] if spec != "off" else spec)
    return got, back, spec


def test_restore_round_trips_every_choice():
    st = {}
    for k, v in ((d.MX, 15), (d.MN, 2), (d.BR, 0.5)):
        w.commit(st, k, v)
    for choice in d.OPTIONS:
        got, back, spec = _round_trip(choice, st)
        assert got == choice
        assert back["applied_decomp"] == spec
        assert d.candidate(back, got) == spec


def test_restore_honours_an_operator_rule_turned_off():
    spec = dict(d.candidate({}, "auto"), on_loop=False)
    back = {}
    assert d.restore(back, list(spec.items())) == "auto"
    assert d.ops_off(back) == ["on_loop"]
    assert dict(d.candidate(back, "auto"))["on_loop"] is False
    # A later project with every rule on turns it back on.
    d.restore(back, list(d.candidate({}, "auto")))
    assert d.ops_off(back) == []


def test_a_preset_with_another_balance_is_custom():
    spec = dict(d.candidate({}, "Pre-set: Max=8/Min=4"), balance_ratio=0.4)
    back = {}
    assert d.restore(back, list(spec.items())) == "Custom"
    assert back[d.MX] == 8 and back[d.BR] == 0.4


def _outline(n_plugins, depth2=False):
    out = [{"name": "root", "depth": 0, "parent": None, "activities": 3,
            "stubs": n_plugins}]
    for i in range(n_plugins):
        out.append({"name": f"P{i} & <x>", "depth": 1, "parent": 0,
                    "activities": 4 + i, "stubs": 0})
    if depth2:
        out[1]["stubs"] = 1
        out.append({"name": "deep", "depth": 2, "parent": 1,
                    "activities": 2, "stubs": 0})
    return out


def test_summary():
    assert d.summary(_outline(0)) == "One map, nothing cut off · 3 activities"
    assert d.summary(_outline(3, depth2=True)) == (
        "Root map + 4 plug-ins · largest 6 activities · 2 levels")


def test_outline_svg_escapes_and_falls_back_when_wide():
    svg = d.outline_svg(_outline(3, depth2=True))
    assert svg.startswith("<svg") and "&amp;" in svg and "<x>" not in svg
    assert svg.count("<rect") == 1 + 5
    assert d.outline_svg(_outline(20)) is None
    assert d.outline_lines(_outline(2)).splitlines()[1].startswith("  - P0")


def test_operator_checkboxes_left_the_app():
    """No widget edits the four rules or the old expander any more; the
    window is reached from the Decomposition box."""
    src = _app_text()
    assert '"Advanced decomposition"' not in src
    assert 'key=f"decomp_{key}"' not in src
    assert "on_change=_decomp_choice_changed" in src
    assert "_decomp_window(_decomp_tree" in src
