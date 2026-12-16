"""The *Filter the log…* window (#190): its pure helpers, the five
time-window modes, and the order the filters apply in."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))

from ucm_app import filterwin as fw  # noqa: E402  (no streamlit)
from pm4py_ucm.util.timing import TIME_MODES, filter_time_window  # noqa: E402


def _log(rows):
    """rows: (case, activity, timestamp) — a minimal pm4py DataFrame."""
    df = pd.DataFrame(rows, columns=["case:concept:name", "concept:name",
                                     "time:timestamp"])
    df["time:timestamp"] = pd.to_datetime(df["time:timestamp"], utc=True)
    return df


# Window: January. Case a ends inside, b is inside, c starts inside,
# d is outside, e spans the whole window.
LOG = _log([
    ("a", "X", "2023-12-20"), ("a", "Y", "2024-01-10"),
    ("b", "X", "2024-01-05"), ("b", "Y", "2024-01-20"),
    ("c", "X", "2024-01-25"), ("c", "Y", "2024-02-10"),
    ("d", "X", "2024-03-01"), ("d", "Y", "2024-03-05"),
    ("e", "X", "2023-12-01"), ("e", "Y", "2024-02-20"),
])
LO, HI = "2024-01-01 00:00:00", "2024-01-31 23:59:59"


def _cases(df):
    return sorted(df["case:concept:name"].unique())


@pytest.mark.parametrize("mode,expected", [
    ("traces_contained", ["b"]),
    ("traces_intersecting", ["a", "b", "c", "e"]),
    ("case_started", ["b", "c"]),
    ("case_completed", ["a", "b"]),
])
def test_time_modes_select_the_right_cases(mode, expected):
    assert _cases(filter_time_window(LOG, LO, HI, mode)) == expected


def test_trim_keeps_only_the_events_inside():
    out = filter_time_window(LOG, LO, HI, "events")
    assert sorted(out["time:timestamp"].dt.strftime("%m-%d")) == [
        "01-05", "01-10", "01-20", "01-25"]


def test_started_uses_the_earliest_start_on_an_interval_log():
    df = LOG.copy()
    # Case c's first activity started in December: it did not start in
    # January, although its first completion is in January.
    df["start_timestamp"] = df["time:timestamp"]
    df.loc[(df["case:concept:name"] == "c") & (df["concept:name"] == "X"),
           "start_timestamp"] = pd.Timestamp("2023-12-28", tz="UTC")
    assert _cases(filter_time_window(df, LO, HI, "case_started")) == ["b"]


def test_unknown_mode_is_refused():
    with pytest.raises(ValueError):
        filter_time_window(LOG, LO, HI, "around")


def test_the_window_knows_every_library_mode():
    assert set(fw.TIME_MODES) == set(TIME_MODES)
    for mode in TIME_MODES:
        svg = fw.time_mode_svg(mode)
        assert svg.startswith("<svg") and svg.endswith("</svg>")


def _pipelines():
    """The app's ``_apply_log_filters`` and the exporter's emitted
    ``apply_log_filters``, both exec'd from source: ``ucm_app.logdata``
    imports Streamlit, which CI does not install."""
    import typing
    import pm4py
    from sessions import codegen
    src = (Path(__file__).resolve().parent.parent / "web" / "ucm_app"
           / "logdata.py").read_text(encoding="utf-8")
    app_ns = {"pd": pd, "pm4py": pm4py, **vars(typing)}
    exec(compile(src[src.index("def _apply_rename("):
                     src.index("def _filter_summary(")],
                 "<logdata slice>", "exec"), app_ns)
    h = codegen._HELPERS
    gen_ns = {"pd": pd, "pm4py": pm4py}
    exec(compile(h[h.index("def apply_rename("):h.index("def resource_params(")],
                 "<codegen._HELPERS>", "exec"), gen_ns)
    return app_ns["_apply_log_filters"], gen_ns["apply_log_filters"]


@pytest.mark.parametrize("which", [0, 1], ids=["app", "export"])
def test_time_window_applies_before_the_variant_ranks(which):
    """Variant ranks are counted on the cases in the window, as the window's
    Variants tab shows them (before #190 the window came last) — in the app
    and in the exported script alike."""
    _apply_log_filters = _pipelines()[which]
    rows = []
    # Outside the window: 5 cases of X,Y. Inside: 1 of X,Z and 2 of X,W.
    for i in range(5):
        rows += [(f"o{i}", "X", "2023-06-01"), (f"o{i}", "Y", "2023-06-02")]
    rows += [("i0", "X", "2024-01-03"), ("i0", "Z", "2024-01-04")]
    for i in (1, 2):
        rows += [(f"i{i}", "X", "2024-01-05"), (f"i{i}", "W", "2024-01-06")]
    spec = tuple(sorted({
        "time_from": LO, "time_to": HI, "time_mode": "traces_contained",
        "variant_ranks": (1, 1)}.items()))
    # The top variant in January is X,W: both its cases are kept.
    assert _cases(_apply_log_filters(_log(rows), spec)) == ["i1", "i2"]


def test_coerce_reads_a_json_round_tripped_spec():
    got = fw.coerce({"activity_ranks": [1, 50], "exclude_activities": ["B", "A"],
                     "attr_expr": "  x  ", "time_from": "2024-01-01 00:00:00",
                     "time_to": "2024-01-31 23:59:59", "time_mode": "bogus",
                     "rename_map": [["a", "b"]], "variant_cap": [1, 2, []]})
    assert got == {"activity_ranks": (1, 50),
                   "exclude_activities": ("A", "B"), "attr_expr": "x",
                   "time_from": "2024-01-01 00:00:00",
                   "time_to": "2024-01-31 23:59:59",
                   "time_mode": fw.DEFAULT_TIME_MODE}


def test_an_old_project_keeps_its_time_mode():
    for mode in ("traces_contained", "traces_intersecting"):
        assert fw.coerce({"time_from": LO, "time_to": HI,
                          "time_mode": mode})["time_mode"] == mode


def test_build_spec_matches_the_pre_190_spec_shape():
    spec = fw.build_spec({"b": "B", "a": "A"}, ("X",),
                         (1, 20, [["activity_ranks", [1, 5]]]),
                         {"duration_pct": (0, 90)})
    assert spec == (
        ("activity_cap", ("X",)),
        ("duration_pct", (0, 90)),
        ("rename_map", (("a", "A"), ("b", "B"))),
        ("variant_cap", (1, 20, (("activity_ranks", (1, 5)),))),
    )
    hash(spec)
    assert fw.build_spec(None, None, None, None) == ()


def test_badges_and_populations():
    spec = fw.build_spec({"a": "A"}, None, (1, 5, ()), {
        "activity_ranks": (1, 9), "exclude_activities": ("Q",),
        "time_from": LO, "time_to": HI, "time_mode": "events",
        "variant_ranks": (1, 3)})
    assert fw.badges(spec) == {"privacy": 0, "cleaning": 0,
                               "activities": 2, "cases": 0,
                               "time": 1, "cycle": 0, "variants": 2}
    assert fw.n_filters(spec) == 5
    # The Activities tab ranks the log after the rename (and ƒ, absent here).
    assert [k for k, _ in fw.before(spec, fw.stage("activities"))] == [
        "rename_map"]
    # The variant ranks are counted after the one-click variant reduction.
    assert "variant_cap" in dict(fw.before(spec, fw.stage("variants")))
    # The Variants tab ranks everything but its own ranks.
    assert "variant_ranks" not in dict(fw.before(spec, 6))
    assert "time_mode" in dict(fw.before(spec, 6))


def test_small_helpers():
    assert fw.clamp_range((1, 500), 40) is None          # covers everything
    assert fw.clamp_range((5, 500), 40) == (5, 40)
    assert fw.clamp_range(None, 10) is None
    assert fw.matches(["Check data", "Pay", "check fee"], "CHECK") == (
        "Check data", "check fee")
    assert fw.matches(["a"], "  ") == ()
    spec = {"activity_ranks": (2, 3), "exclude_activities": ("C",)}
    assert [fw.why_out(r, a, spec) for r, a in
            ((1, "A"), (2, "B"), (3, "C"), (4, "D"))] == [
        "rank < 2", "", "excluded", "rank > 3"]
    assert fw.cumulative_share([3, 1]) == (75.0, 100.0)
    assert fw.human_duration(30) == "30 s"
    assert fw.human_duration(3 * 86400) == "3.0 d"


# ---- the Cases (ƒ) tab: a filter must not silently empty the log -----------

ATTRS = {"case:Channel": ("enumeration", ("Email", "Online", "Phone")),
         "case:age": ("integer", ())}


@pytest.mark.parametrize("text,needle", [
    ('attr("amount") > 500', 'No case attribute "amount"'),
    ('attr("Channel") == "Web"', 'No case has "Channel" = "Web"'),
    ('attr("Channel") != "Web"', 'No case has "Channel" = "Web"'),
    ('attr("Channel") > 3', '"Channel" is categorical'),
    ('attr("age") == "old"', '"age" is numeric'),
    ('contains("Nope")', 'No activity "Nope"'),
])
def test_predicate_problems_name_the_mistake(text, needle):
    from pm4py_ucm.algo.dashboards import parse_formula, predicate_problems
    probs = predicate_problems(parse_formula(text), activities=["A"],
                               attributes=ATTRS)
    assert any(needle in p for p in probs), probs


def test_a_sound_predicate_has_no_problem():
    from pm4py_ucm.algo.dashboards import parse_formula, predicate_problems
    text = ('attr("age") > 40 and attr("Channel") == "Email" '
            'or contains("A") and duration() > 2')
    assert predicate_problems(parse_formula(text), activities=["A"],
                              attributes=ATTRS) == []


INFO = ({"name": "Channel", "type": "enumeration", "distinct": 3,
         "missing_pct": 0.0,
         "values": (("Email", 300), ("Online", 200), ("Phone", 10))},
        {"name": "amount", "type": "integer", "distinct": 90,
         "missing_pct": 2.0, "min": 1.0, "median": 512.5, "max": 9000.0})


def test_examples_are_built_from_the_log_and_pass_the_check():
    from pm4py_ucm.algo.dashboards import parse_formula, predicate_problems
    ex = fw.example_formulas(INFO, ["Register", "Verify"], 15.8,
                             starts=(("Register", 90), ("Online", 10)),
                             ends=(("Close", 70), ("Reject", 30)))
    texts = [t for _, t in ex]
    assert 'ends_with("Close", "Reject")' in texts
    assert 'starts_with("Online")' in texts
    assert 'starts_with("Register") and not ends_with("Close")' in texts
    assert 'attr("Channel") == "Email"' in texts
    assert 'attr("amount") > 512' in texts
    assert "duration() > 16" in texts
    for t in texts:
        assert predicate_problems(
            parse_formula(t), activities=["Register", "Verify", "Online",
                                          "Close", "Reject"],
            attributes=fw.attribute_map(INFO)) == [], t


def test_examples_on_a_log_without_attributes():
    ex = fw.example_formulas((), ["A"], None)
    assert [t for _, t in ex] == ['count("A") >= 2']
    ex = fw.example_formulas((), ["A", "B", "C", "D"], None)
    assert 'contains("C")' in [t for _, t in ex]


def test_attribute_table_shows_values_or_range():
    rows = {r["attribute"]: r for r in fw.attribute_table(INFO)}
    assert rows["Channel"]["kind"] == "categorical"
    assert "Email (300)" in rows["Channel"]["values / range"]
    assert rows["amount"]["kind"] == "numeric"
    assert "median 512" in rows["amount"]["values / range"]


# ---- the Python export, end to end ------------------------------------------

_CLAIMS = (Path(__file__).resolve().parent.parent / "web" / "samples"
           / "ClaimsPaymentLog.zip")

#: Every filter the window sets, with a new time mode, as a saved project
#: stores it (JSON lists).
_SPEC = [
    ["collapse_repeats", [None, 3600, "merge", []]],
    ["start_activities", ["Register Claim"]],
    ["end_activities", ["Close Claim"]],
    ["length_range", [3, 60]],
    ["forbid_activities", ["Reject Claim"]],
    ["exclude_activities", ["Close Claim"]],
    ["attr_expr", "duration() > 3"],
    ["time_from", "2022-10-01 00:00:00"], ["time_to", "2023-01-31 23:59:59"],
    ["time_mode", "case_started"],
    ["duration_pct", [10, 90]],
    ["variant_ranks", [1, 20]],
]


@pytest.mark.skipif(not _CLAIMS.exists(), reason="bundled sample not present")
@pytest.mark.parametrize("mode", ["case_started", "case_completed", "events"])
def test_exported_script_filters_the_log_as_the_app_does(tmp_path, mode):
    """A session's filters → generate_script → the script's own read_log and
    apply_log_filters, on the real sample: the same cases and events as the
    app's _apply_log_filters on the same log."""
    import importlib.util
    from sessions import LogRef, ProjectDoc, generate_script
    spec = [[k, mode] if k == "time_mode" else [k, v] for k, v in _SPEC]
    doc = ProjectDoc(log=LogRef(source="sample", name=_CLAIMS.name,
                                kind="zip", sha256=""),
                     config={"filter_spec": spec})
    script = tmp_path / "pipeline.py"
    script.write_text(generate_script(doc, out_dir=str(tmp_path / "o")),
                      encoding="utf-8")
    sp = importlib.util.spec_from_file_location("gen_pipeline", script)
    gen = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(gen)

    log = gen.read_log(str(_CLAIMS))
    exported = gen.apply_log_filters(log, gen.FILTER_SPEC)
    app_filters = _pipelines()[0]
    from ucm_app.filterwin import coerce
    app_spec = tuple(sorted(coerce(dict(spec)).items()))
    in_app = app_filters(log, app_spec)
    assert 0 < exported["case:concept:name"].nunique() < log[
        "case:concept:name"].nunique()
    assert _cases(exported) == _cases(in_app)
    assert len(exported) == len(in_app)


@pytest.mark.skipif(not _CLAIMS.exists(), reason="bundled sample not present")
def test_exported_script_runs_with_the_new_filters(tmp_path):
    """The whole emitted script — read, filter, mine, write — completes."""
    import subprocess
    from sessions import LogRef, ProjectDoc, generate_script
    doc = ProjectDoc(log=LogRef(source="sample", name=_CLAIMS.name,
                                kind="zip", sha256=""),
                     config={"filter_spec": _SPEC})
    script = tmp_path / "pipeline.py"
    script.write_text(generate_script(doc, out_dir=str(tmp_path / "o")),
                      encoding="utf-8")
    import os
    # This checkout's package, not whichever pm4py-ucm is installed.
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parent.parent))
    proc = subprocess.run([sys.executable, str(script), str(_CLAIMS)],
                          capture_output=True, text=True, env=env)
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert (tmp_path / "o" / "model.jucm").exists()


# ---- save → reopen, through the real project file ----------------------------

def test_filters_survive_a_saved_bundle_and_its_restore():
    """The spec the window commits → a project bundle (the real serialiser,
    JSON inside a zip, with the log) → the app's own restore code → the
    spec rebuilt from the restored state: identical, new time mode, ƒ, the
    one-click reductions and the rename included."""
    from sessions import LogRef, ProjectDoc
    from sessions.io import load, save_bundle
    from tests.test_session_param_drift import _restore
    committed = {
        "collapse_repeats": (("Save",), 30.0, "merge", ("cost",)),
        "exclude_activities": ("Close Claim",),
        "attr_expr": 'attr("Channel") == "Online"',
        "time_from": "2022-11-01 00:00:00", "time_to": "2023-04-13 23:59:59",
        "time_mode": "case_completed",
        "duration_pct": (5, 95), "variant_ranks": (1, 21),
    }
    spec = fw.build_spec({"Pay": "Payment"}, ("Register", "Pay"),
                         (1, 40, (("activity_ranks", (1, 9)),)), committed)
    doc = ProjectDoc(log=LogRef(source="upload", name="claims.csv",
                                kind="csv", sha256=""),
                     config={"filter_spec": [list(p) for p in spec]})
    reopened, log = load(save_bundle(doc, "claims.csv", b"case,act\n"))
    assert log is not None
    ss, _pr = _restore(reopened.config)
    # The harness stubs the app's _as_hashable (test_quick_reductions runs
    # the real one on the variant cap's base), so compare the cap's bounds
    # here and everything else exactly.
    assert ss["_variant_cap"][:2] == (1, 40)
    rebuilt = fw.build_spec(ss.get("rename_map_applied"),
                            ss.get("_activity_cap"), None,
                            ss.get(fw.COMMITTED))
    assert rebuilt == tuple(p for p in spec if p[0] != "variant_cap")
    assert ss[fw.COMMITTED]["time_mode"] == "case_completed"



# ---- the UI order is the order the tool applies ------------------------------

def _read_order(src: str, func: str):
    """The spec keys in the order ``func`` first reads them."""
    import re
    body = src[src.index(f"def {func}("):]
    body = body[:body.index("\n    return df\n")]
    seen = []
    for k in re.findall(r'spec\.get\(\s*"([a-z_]+)"', body):
        if k not in seen:
            seen.append(k)
    return seen


def test_tabs_follow_the_order_filters_apply_in():
    """The window's tabs, the stage table, the app's _apply_log_filters and
    the exported apply_log_filters all agree on one order."""
    from sessions import codegen
    stages = [t[3] for t in fw.TABS]
    assert stages == sorted(stages), "tabs out of stage order"
    # A tab's filters apply after the previous tab's and no later than its
    # own stage (Cleaning spans two: Repeated events, then the case filters).
    prev = -1
    for tid, _icon, _label, stage, keys in fw.TABS:
        for k in keys:
            if k in fw.ORDER and k != "variant_cap":
                assert prev < fw.ORDER[k] <= stage, (tid, k)
        prev = stage
    assert fw.ORDER["collapse_repeats"] == fw.REPEATS_STAGE
    root = Path(__file__).resolve().parent.parent
    app = _read_order((root / "web" / "ucm_app" / "logdata.py")
                      .read_text(encoding="utf-8"), "_apply_log_filters")
    gen = _read_order(codegen._HELPERS, "apply_log_filters")
    assert app == gen, (app, gen)
    ranks = [fw.ORDER[k] for k in app if k in fw.ORDER]
    assert ranks == sorted(ranks), f"applied out of order: {app}"
    assert [t[0] for t in fw.TABS] == ["privacy", "cleaning", "cases",
                                       "activities",
                                       "time", "cycle", "variants"]


@pytest.mark.parametrize("which", [0, 1], ids=["app", "export"])
def test_the_formula_sees_the_case_as_recorded(which):
    """ƒ comes before the activity filters: excluding an activity does not
    change what contains / starts_with / ends_with say about a case."""
    apply = _pipelines()[which]
    log = _log([("a", "Start", "2024-01-01"), ("a", "Mid", "2024-01-02"),
                ("a", "End", "2024-01-03"),
                ("b", "Mid", "2024-01-01"), ("b", "End", "2024-01-02")])
    spec = tuple(sorted({"attr_expr": 'starts_with("Start") and '
                                      'ends_with("End")',
                         "exclude_activities": ("Start", "End")}.items()))
    out = apply(log, spec)
    assert _cases(out) == ["a"]
    assert sorted(out["concept:name"]) == ["Mid"]


# ---- which data a log's dashboards belong to (#353) ------------------------------

def test_protected_data_has_its_own_dashboards_key():
    """Without the privacy step the dashboards are kept under the file's
    hash, as before. With it they are another set; other privacy
    settings or another column mapping are another set again; and the
    original one is found again when the step goes off."""
    step = fw.coerce_privacy(dict(fw.PRIVACY_DEFAULTS))
    cols = ("case", "step", "end")
    plain = fw.dashboards_key("h1", {}, cols)
    assert plain == "h1" == fw.dashboards_key("h1", None, None)
    assert fw.dashboards_key("h1", {"time_from": "2026-01-01"}, cols) == "h1"
    protected = fw.dashboards_key("h1", {"pseudonymise": step}, cols)
    assert protected.startswith("h1-p") and protected != plain
    assert fw.dashboards_key("h1", {"pseudonymise": step}, list(cols)) \
        == protected
    other = dict(fw.PRIVACY_DEFAULTS)
    other["roles"] = not other.get("roles")
    assert fw.dashboards_key(
        "h1", {"pseudonymise": fw.coerce_privacy(other)}, cols) != protected
    assert fw.dashboards_key("h1", {"pseudonymise": step},
                             ("Ticket", "step", "end")) != protected
    assert fw.dashboards_key("h2", {"pseudonymise": step}, cols) != protected



def test_a_protected_definition_carries_an_opaque_mark_of_its_data():
    """Load definition (in the page) applies a file only on the data it
    was made on (#353). The mark is the host's, derived from the
    dashboards' key: the same for the same protected data, another for
    another mapping, and naming neither the file's hash nor the step."""
    step = fw.coerce_privacy(dict(fw.PRIVACY_DEFAULTS))
    key = fw.dashboards_key("abcdef0123456789", {"pseudonymise": step},
                            ("case", "step", "end"))
    other = fw.dashboards_key("abcdef0123456789", {"pseudonymise": step},
                              ("Ticket", "step", "end"))
    mark = fw.definition_scope(key)
    assert mark == fw.definition_scope(key) != fw.definition_scope(other)
    assert mark.startswith("v1:") and "abcdef" not in mark
