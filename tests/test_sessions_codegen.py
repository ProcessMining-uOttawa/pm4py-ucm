"""Tests for the Python code exporter (``web/sessions/codegen.py``).

Two layers, matching ``docs/code_export.md`` §8:

* **Unit** — the emitter is deterministic and Streamlit-free, so these run
  headless with no pm4py: the emitted script compiles, carries the session's
  config, and only contains the sections the session used.
* **Golden** — the killer property: run the emitted script and assert its
  ``.jucm`` is byte-identical (modulo the exporter's wall-clock timestamp) to a
  direct public-API pipeline. Needs pm4py + a bundled sample, so it is skipped
  when either is unavailable.
"""
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "web"))

from sessions import (  # noqa: E402
    LogRef,
    ProjectDoc,
    generate_notebook,
    generate_script,
)
from sessions.codegen import GENERATOR_VERSION  # noqa: E402
from sessions.registry import defaults, param_ids  # noqa: E402


def _doc(config=None, **log_over):
    log_kw = dict(source="sample", name="Sample.zip", kind="zip", sha256="")
    log_kw.update(log_over)
    return ProjectDoc(log=LogRef(**log_kw), config=config or {})


#: The environment of a generated script run as a subprocess: it imports
#: the package of THIS checkout, not whichever copy is installed.
_THIS_CHECKOUT = dict(os.environ, PYTHONPATH=str(_ROOT),
                      PYTHONIOENCODING="utf-8")


# ---------------------------------------------------------------------------
# Unit — the emitted script is valid, deterministic, and config-faithful.
# ---------------------------------------------------------------------------

def test_emitted_script_compiles():
    src = generate_script(_doc({"noise_threshold": 0.3, "notation": "bpmn"}))
    compile(src, "generated.py", "exec")  # raises SyntaxError on failure
    assert src.endswith("\n")


def test_deterministic_same_input_same_output():
    doc = _doc({"noise_threshold": 0.25, "overlay_nodes": ["frequency"]})
    assert generate_script(doc) == generate_script(doc)


def test_config_values_are_emitted():
    src = generate_script(_doc({
        "noise_threshold": 0.42,
        "min_support": 0.1,
        "notation": "bpmn",
        "resource_attribute": "org:role",
        "overlay_nodes": ["frequency", "median_time"],
        "overlay_edges": ["percentage"],
    }))
    assert "NOISE_THRESHOLD = 0.42" in src
    assert "MIN_SUPPORT = 0.1" in src
    assert 'NOTATION = \'bpmn\'' in src
    assert "OVERLAY_NODES = ['frequency', 'median_time']" in src
    assert "OVERLAY_EDGES = ['percentage']" in src


def test_decomposition_off_vs_dict():
    off = generate_script(_doc({"decomposition": "off"}))
    assert 'DECOMPOSITION = "off"' in off
    dic = generate_script(_doc({
        "decomposition": [["max_leaves_per_map", 10], ["on_loop", True]]}))
    assert "DECOMPOSITION = {'max_leaves_per_map': 10, 'on_loop': True}" in dic
    # The "auto" (shape-fit) spec carries the sentinel through verbatim, so the
    # emitted script's discover_ucm_inductive resolves it against its own tree —
    # a resumed session and its export decompose identically.
    auto = generate_script(_doc({"decomposition": [
        ["max_leaves_per_map", "auto"], ["min_leaves_to_decompose", "auto"],
        ["on_root_sequence", True]]}))
    assert "'max_leaves_per_map': 'auto'" in auto
    assert "'min_leaves_to_decompose': 'auto'" in auto
    compile(auto, "auto.py", "exec")


def test_filter_spec_and_rename_emitted():
    src = generate_script(_doc({"filter_spec": [
        ["activity_ranks", [1, 5]],
        ["rename_map", [["Register", "Intake"], ["Escalate", "Assess"]]],
    ]}))
    assert "'activity_ranks': [1, 5]" in src
    assert "'rename_map': [['Register', 'Intake'], ['Escalate', 'Assess']]" \
        in src


def test_csv_columns_emitted():
    cols = ["case", "act", "ts", "role", "res"]
    src = generate_script(_doc({}, kind="csv", csv_columns=cols))
    assert f"CSV_COLUMNS = {cols!r}" in src
    assert "LOG_KIND = 'csv'" in src


def test_family_auto_detected_from_attrs():
    without = generate_script(_doc({"family_attrs": []}))
    assert "def run_family" not in without
    with_attrs = generate_script(_doc({"family_attrs": ["country", "age"]}))
    assert "def run_family" in with_attrs
    assert "FAMILY_ATTRS = ['country', 'age']" in with_attrs
    assert "run_family(log)" in with_attrs


def test_family_include_override_flag():
    # Auto-detect can be overridden either way.
    forced_off = generate_script(
        _doc({"family_attrs": ["country"]}), include_family=False)
    assert "def run_family" not in forced_off
    forced_on = generate_script(_doc({"family_attrs": []}), include_family=True)
    assert "def run_family" in forced_on


def test_scenarios_opt_in():
    off = generate_script(_doc({}))
    assert "def run_scenarios" not in off
    on = generate_script(_doc({"scenario_strategy": "data-driven"}),
                         include_scenarios=True)
    assert "def run_scenarios" in on
    assert "SCENARIO_STRATEGY = 'data-driven'" in on
    assert "run_scenarios(log)" in on
    # Scenario clustering must pin the SAME noise-thresholded tree the app
    # uses, else discover_scenarios re-mines at noise=0 and the variant count
    # diverges from the GUI (extra variants for what the app treated as noise).
    scen_body = on[on.index("def run_scenarios"):on.index("def ", on.index(
        "def run_scenarios") + 1)]
    assert "tree = mine_tree(log)" in scen_body
    assert "noise_threshold=NOISE_THRESHOLD" in on[
        on.index("def mine_tree"):on.index("def prune_tree")]
    assert '"process_tree": tree' in scen_body
    assert "parameters=params" in scen_body


def test_simulation_emitted_only_with_the_scenarios_section():
    """The Simulation highlight is part of the scenarios pipeline: it replays
    the synthesized scenarios, so it can only exist where they do."""
    off = generate_script(_doc({"simulation_mode": "compare"}))
    assert "def run_simulation" not in off
    assert "SIMULATION_MODE" not in off

    on = generate_script(
        _doc({"simulation_mode": "compare", "simulation_a": "v1_Quick",
              "simulation_b": "v2_Analyze"}), include_scenarios=True)
    assert "def run_simulation" in on
    assert "SIMULATION_MODE = 'compare'" in on
    assert "SIMULATION_A = 'v1_Quick'" in on
    assert "SIMULATION_B = 'v2_Analyze'" in on
    # The synthesized model AND the clustering are threaded straight into the
    # simulation, so the script replays the scenarios it just built rather
    # than re-mining — and can cut the log to the selected variants, which
    # needs the case-to-variant mapping the clustering carries.
    assert "ucm_s, clustering = run_scenarios(log)" in on
    assert "run_simulation(ucm_s, clustering, log)" in on


def test_simulation_mode_is_emitted_as_an_identifier_not_a_label():
    """Same rule as the app: what is persisted (and therefore emitted) is the
    identifier. A generated script must never branch on UI wording."""
    src = generate_script(_doc({"simulation_mode": "coverage",
                                "simulation_scenarios": ["v1_Quick"]}),
                          include_scenarios=True)
    assert "SIMULATION_MODE = 'coverage'" in src
    assert "SIMULATION_SCENARIOS = ['v1_Quick']" in src
    for label in ("Compare A vs B", '"Coverage"', "'Coverage'"):
        assert label not in src, label
    assert 'SIMULATION_MODE == "compare"' in src


def test_simulation_selection_degrades_when_a_scenario_is_gone(tmp_path):
    """Static shape check for the graceful path: the emitted code resolves the
    saved selection by NAME against the run's scenarios, reports what it could
    not find, and still highlights the rest rather than raising."""
    src = generate_script(_doc({"simulation_mode": "compare"}),
                          include_scenarios=True)
    body = src[src.index("def run_simulation"):]
    _end = body.find(chr(10) + "def ")
    body = body[:_end] if _end != -1 else body
    assert "by_name = {r.scenario: r for r in results}" in body
    assert "absent = [n for n in want if n not in by_name]" in body
    assert "chosen = [by_name[n] for n in want if n in by_name]" in body
    # An unset A/B falls back to the app's own defaults rather than to None.
    assert "SIMULATION_A or results[0].scenario" in body


def test_notebook_runs_the_simulation_on_the_synthesized_model():
    nb = json.loads(generate_notebook(_doc({}), include_scenarios=True))
    src = "".join("".join(c["source"]) for c in nb["cells"])
    # The scenarios cell must BIND what the simulation cell consumes — the
    # model and the clustering both, since the sub-log export needs the
    # case-to-variant mapping.
    assert "ucm_s, clustering = run_scenarios(log)" in src
    assert "simulation = run_simulation(ucm_s, clustering, log)" in src
    assert 'preview("simulation")' in src


def test_all_sections_compile_together():
    src = generate_script(
        _doc({"family_attrs": ["country"],
              "scenario_strategy": "variant"}),
        include_scenarios=True, include_family=True)
    compile(src, "full.py", "exec")
    for fn in ("def run_model", "def run_scenarios", "def run_family",
               "def run(", "def read_log", "def apply_log_filters"):
        assert fn in src
    # The model is also exported as a standalone SVG (used by pinned-model
    # dashboard widgets and offered as a download in the app).
    assert 'model.svg' in src and "write_model_svg" in src


def test_notebook_is_a_tutorial_not_a_single_run_call():
    nb = generate_notebook(_doc({"family_attrs": ["country"]}),
                           include_scenarios=True)
    data = json.loads(nb)
    assert data["nbformat"] == 4
    code_cells = [c for c in data["cells"] if c["cell_type"] == "code"]
    assert code_cells
    joined = "\n".join("".join(c["source"]) for c in code_cells)
    compile(joined, "notebook.py", "exec")  # the whole notebook is valid Python
    # It is a tutorial: each stage is invoked where it's defined, not bundled
    # into a single `run()` at the end (the .py keeps that; the notebook spreads
    # it out for interactivity).
    assert not joined.strip().endswith("run()")
    assert "def run(" not in joined and "__main__" not in joined
    for call in ("ucm = run_model(log)", "run_scenarios(log)",
                 "run_family(log)"):
        assert call in joined, call
    # Intermediate results are shown inline, not just written to disk. The
    # model/family previews prefer the SVG (crisp, scalable) via preview().
    for shown in ("log.head()", 'preview("model")', "SVG(filename=",
                  'pd.read_csv(OUT_DIR / "variants.csv")'):
        assert shown in joined, shown
    # Interleaving: the load call appears before the family definition.
    assert joined.index("log = read_log(") < joined.index("def run_family")


def test_notebook_cells_carry_the_id_nbformat_45_requires():
    """A notebook declaring nbformat 4.5 must give every cell an ``id``.

    Jupyter patches a missing one in and warns today, but the warning says
    it will become a hard error -- and ``nbformat.validate`` only warns, so
    nothing else here would catch the omission.
    """
    data = json.loads(generate_notebook(_doc({"family_attrs": ["country"]}),
                                        include_scenarios=True))
    assert (data["nbformat"], data["nbformat_minor"]) == (4, 5)
    ids = [c.get("id") for c in data["cells"]]
    assert all(ids), "every cell needs an id when nbformat_minor >= 5"
    assert len(set(ids)) == len(ids), "cell ids must be unique"
    # nbformat's own schema: 1-64 chars of [a-zA-Z0-9-_].
    assert all(re.fullmatch(r"[a-zA-Z0-9\-_]{1,64}", i) for i in ids)


def test_notebook_ids_are_stable_across_generations():
    """Positional, not random -- the notebook must stay byte-deterministic."""
    doc = _doc({"noise_threshold": 0.25})
    assert generate_notebook(doc) == generate_notebook(doc)


def test_replay_opt_out_swaps_traversal_metrics_without_losing_the_picks():
    """A session that turned the replay off still records what it picked.

    The script keeps the picks in OVERLAY_NODES/EDGES and resolves the
    fallback at runtime, so flipping OVERLAY_REPLAY back on restores the
    conserving counts instead of silently keeping the event-based ones.
    """
    cfg = {"overlay_nodes": ["traversal_frequency", "median_time"],
           "overlay_edges": ["traversal_percentage"]}
    off = generate_script(_doc(dict(cfg, overlay_replay=False)))
    assert "OVERLAY_REPLAY = False" in off
    # The picks survive verbatim -- they are what the user asked for.
    assert "OVERLAY_NODES = ['traversal_frequency', 'median_time']" in off
    assert "OVERLAY_EDGES = ['traversal_percentage']" in off
    # Replay defaults on when a project predates the setting.
    assert "OVERLAY_REPLAY = True" in generate_script(_doc(cfg))

    # Exec the emitted helpers and check the resolution both ways.
    def resolve(src):
        ns = {"__name__": "x"}
        exec(compile(src, "gen.py", "exec"), ns)  # noqa: S102
        return ns["NODE_METRICS"], ns["EDGE_METRICS"], ns["wants_traversal"]()

    nodes, edges, wants = resolve(off)
    assert nodes == ["frequency", "median_time"]
    assert edges == ["percentage"]
    assert wants is False, "replay off must not trigger a traversal pass"

    nodes, edges, wants = resolve(generate_script(_doc(cfg)))
    assert nodes == ["traversal_frequency", "median_time"]
    assert edges == ["traversal_percentage"]
    assert wants is True


def test_replay_fallback_dedupes_when_both_metrics_collapse():
    """frequency picked alongside traversal_frequency must not double up."""
    src = generate_script(_doc({
        "overlay_nodes": ["traversal_frequency", "frequency"],
        "overlay_replay": False}))
    ns = {"__name__": "x"}
    exec(compile(src, "gen.py", "exec"), ns)  # noqa: S102
    assert ns["NODE_METRICS"] == ["frequency"]


def test_dashboards_script_supplies_behavioural_variants():
    """A dashboard segmented by behavioural variant only binds if the
    script builds the fact table with the clustering — on the tree mined at
    the app's noise threshold, so its v1, v2, ... are the app's."""
    from sessions.dashboards import wrap_registry
    reg = {"active": "d1", "dashboards": [
        {"id": "d1", "name": "Variants", "filters": [],
         "specs": [{"id": "w1", "metric": "duration", "agg": "median",
                    "viz": "bar",
                    "segment": {"rows": "attr:behavioural variant"}}]}]}
    src = generate_script(ProjectDoc(
        log=LogRef("sample", "L.zip", "zip", ""), config={},
        dashboards=wrap_registry(reg)))
    compile(src, "gen.py", "exec")
    body = src.split("def run_dashboards", 1)[1]
    assert "tree = mine_tree(df)" in body
    assert "behaviour=behaviour" in body
    # Whether the clustering runs is decided from the fields, not the text
    # (this test used to assert the text search itself was emitted; the
    # behaviour is held by test_only_a_variant_axis_makes_the_monitor_mine).
    ns = {"__name__": "gen"}
    exec(compile(src, "gen.py", "exec"), ns)  # noqa: S102
    assert ns["_reads_attribute"](ns["DASHBOARDS"], "behavioural variant")


def test_dashboards_emitted_when_the_project_carries_them():
    from sessions.dashboards import wrap_registry
    reg = {"active": "d1", "dashboards": [
        {"id": "d1", "name": "Ops", "filters": [],
         "specs": [{"id": "w1", "metric": "duration", "agg": "avg",
                    "viz": "kpi"}]}]}
    doc = ProjectDoc(log=LogRef("sample", "L.zip", "zip", ""),
                     config={}, dashboards=wrap_registry(reg))
    # Auto-detected from the presence of dashboards.
    src = generate_script(doc)
    assert "def run_dashboards" in src
    assert "run_dashboards(log, ucm)" in src
    assert "DASHBOARDS = " in src
    assert "'name': 'Ops'" in src and "build_fact_table" in src
    # All dashboards go into ONE file with a switcher (the registry is passed,
    # not one dashboard's specs), rendered read-only.
    assert 'OUT_DIR / "dashboards.html"' in src
    assert "dashboards=DASHBOARDS" in src
    assert "dashboard_{i" not in src  # not one file per dashboard
    # The mined UCM's SVG is embedded only when a dashboard pins the model.
    assert 'w.get("viz") == "model"' in src and "needs_model" in src
    assert "model_svg=model_svg" in src and "renders=renders" in src
    # A pinned hand-over network, or a hand-over metric, mines the network
    # for the page and the fact table (docs/handover_dashboard.md).
    assert 'w.get("viz") == "handover"' in src and "needs_handover" in src
    assert "handover_svg=handover_svg" in src
    assert "behaviour=behaviour, handover=handover" in src
    assert 'startswith("handover")' in src
    compile(src, "dash.py", "exec")
    # And absent when the project has none, or when explicitly excluded.
    assert "def run_dashboards" not in generate_script(_doc({}))
    assert "def run_dashboards" not in generate_script(
        doc, include_dashboards=False)


def test_generator_version_matches_package():
    text = (_ROOT / "pm4py_ucm" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    assert m, "could not find __version__ in pm4py_ucm/__init__.py"
    assert GENERATOR_VERSION == m.group(1), (
        "codegen.GENERATOR_VERSION is out of sync with the package version")


def test_every_registry_param_decides_its_export():
    """Drift guard (#204): a new registry param says how the exported script
    carries it — an ``Export`` (its CONFIG constant) or ``NotExported`` with
    the reason — so the exporter can't silently omit it."""
    from sessions.registry import REGISTRY, Export, NotExported
    for p in REGISTRY:
        assert isinstance(p.export, (Export, NotExported)), (
            f"registry param {p.id!r} has no export: give it an Export "
            f"(its CONFIG constant) or NotExported('why')")
        if isinstance(p.export, NotExported):
            assert p.export.reason.strip(), f"{p.id}: say why it is not exported"


def test_every_exported_constant_is_written_and_used():
    """Each exported parameter's constant is in the CONFIG block, and the
    pipeline code below it uses it (a constant nobody reads is a bug)."""
    from sessions.registry import REGISTRY, Export
    src = generate_script(
        _doc({"family_attrs": ["country"]}), include_scenarios=True)
    # The CONFIG block runs from its banner to the first blank-line pair;
    # the pipeline code is everything after it.
    rest = src[src.index("# --- CONFIG"):]
    block, code = rest[:rest.index("\n\n\n")], rest[rest.index("\n\n\n"):]
    for p in REGISTRY:
        if not isinstance(p.export, Export):
            continue
        name = p.export_name
        assert re.search(rf"^{name} = ", block, re.M), (
            f"{name} ({p.id}) is not in the CONFIG block")
        assert re.search(rf"\b{name}\b", code), (
            f"{name} ({p.id}) is written in CONFIG but no pipeline code "
            f"uses it")


def test_config_sections_follow_the_include_flags():
    """Scenario and family constants are written only when the script
    includes that step; the core ones always."""
    from sessions.registry import REGISTRY, Export
    by_section = {}
    for p in REGISTRY:
        if isinstance(p.export, Export):
            by_section.setdefault(p.export.section, []).append(p.export_name)
    bare = generate_script(_doc({}), include_scenarios=False,
                           include_family=False)
    full = generate_script(_doc({}), include_scenarios=True,
                           include_family=True)
    for name in by_section["core"]:
        assert re.search(rf"^{name} = ", bare, re.M)
    for sec in ("scenarios", "family"):
        for name in by_section[sec]:
            assert not re.search(rf"^{name} = ", bare, re.M), name
            assert re.search(rf"^{name} = ", full, re.M), name


def test_defaults_covers_all_ids():
    assert set(defaults()) == set(param_ids())


# ---------------------------------------------------------------------------
# Golden — the emitted script reproduces the public-API pipeline byte-for-byte.
# ---------------------------------------------------------------------------

_SAMPLE = _ROOT / "web" / "samples" / "IssueTrackerSyntheticLog.zip"


def _strip_timestamps(jucm: bytes) -> str:
    """Neutralise the exporter's wall-clock ``created`` / ``modified`` stamps —
    the only intentionally nondeterministic fields in a fresh export."""
    s = jucm.decode("utf-8")
    s = re.sub(r'created="[^"]*"', 'created="X"', s)
    s = re.sub(r'modified="[^"]*"', 'modified="X"', s)
    return s


@pytest.mark.skipif(not _SAMPLE.exists(), reason="bundled sample not present")
def test_generated_script_reproduces_reference_jucm(tmp_path):
    pm4py = pytest.importorskip("pm4py")
    import pm4py_ucm

    config = {
        "noise_threshold": 0.2, "notation": "ucm",
        "resource_attribute": "org:resource",
        "overlay_nodes": ["frequency"], "overlay_edges": ["frequency"],
    }
    doc = _doc(config, name="IssueTrackerSyntheticLog.zip")
    out = tmp_path / "gen_out"
    script = tmp_path / "pipeline.py"
    script.write_text(generate_script(doc, out_dir=str(out)), encoding="utf-8")

    proc = subprocess.run(
        [sys.executable, str(script), str(_SAMPLE)],
        capture_output=True, text=True, env=_THIS_CHECKOUT,
    )
    assert proc.returncode == 0, f"generated script failed:\n{proc.stderr}"
    gen_jucm = (out / "model.jucm").read_bytes()

    # Reference: the same public-API pipeline the script emits.
    with zipfile.ZipFile(_SAMPLE) as zf:
        member = [n for n in zf.namelist() if n.lower().endswith(".xes")][0]
        xes = tmp_path / "log.xes"
        xes.write_bytes(zf.read(member))
        log = pm4py.read_xes(str(xes))
    tree = pm4py.discover_process_tree_inductive(log, noise_threshold=0.2)
    params = {"process_tree": tree, "resource_attribute": "org:resource",
              "resource_parameters": {"min_support": 0.0}}
    ucm = pm4py_ucm.discover_ucm_inductive(
        log, parameters=params, decomposition="off")
    pm4py_ucm.annotate_performance(
        ucm, log, node_metrics=["frequency"], edge_metrics=["frequency"])
    ref = tmp_path / "ref.jucm"
    pm4py_ucm.write_ucm(ucm, str(ref))

    assert _strip_timestamps(gen_jucm) == _strip_timestamps(ref.read_bytes())


@pytest.mark.skipif(not _SAMPLE.exists(), reason="bundled sample not present")
def test_generated_simulation_matches_a_direct_api_run(tmp_path):
    """Golden, simulation edition: the emitted ``run_simulation`` must produce
    the same partition a hand-written public-API call does — so an exported
    script really does reproduce the highlight the app showed."""
    pytest.importorskip("pm4py")
    import pm4py_ucm

    doc = _doc({"noise_threshold": 0.2, "notation": "ucm",
                "scenario_strategy": "variant",
                "simulation_mode": "compare"},
               name="IssueTrackerSyntheticLog.zip")
    out = tmp_path / "gen_out"
    script = tmp_path / "pipeline.py"
    script.write_text(
        generate_script(doc, out_dir=str(out), include_scenarios=True),
        encoding="utf-8")
    proc = subprocess.run([sys.executable, str(script), str(_SAMPLE)],
                          capture_output=True, text=True, env=_THIS_CHECKOUT)
    assert proc.returncode == 0, f"generated script failed:{chr(10)}{proc.stderr}"

    # The artifacts exist and carry the A/B partition.
    assert (out / "simulation.svg").exists()
    rows = (out / "simulation_compare.csv").read_text(encoding="utf-8")
    assert "both" in rows and "neither" in rows

    # Reference: the same public API, on the model the script wrote.
    ucm_s = pm4py_ucm.read_ucm(str(out / "scenarios.jucm"))
    results = pm4py_ucm.traverse_all(ucm_s)
    assert len(results) >= 2, "sample should synthesize at least two scenarios"
    ref = pm4py_ucm.compare(ucm_s, results[0], results[1])
    got = dict(r.split(",") for r in rows.strip().splitlines()[1:])
    assert int(got["both"]) == len(ref.both)
    assert int(got["neither"]) == len(ref.neither)
    # And the printed summary names the two scenarios it actually compared.
    assert f"{results[0].scenario} vs {results[1].scenario}" in proc.stdout


def test_emitted_transform_covers_all_app_filter_keys():
    """The emitted ``apply_log_filters`` must handle every ``filter_spec`` key
    the app's ``_apply_log_filters`` reads, so a new app filter can't be silently
    dropped from generated scripts (as ``duration_pct`` — the cycle-time filter —
    nearly was). This is the §6a drift guard: the transform is inlined, so it has
    to track the app by test rather than by import."""
    # The deployed app (the one ``streamlit_app.py`` shims), not the
    # superseded V5: the function now lives in the library (#164).
    import inspect
    from pm4py_ucm.project.filters import apply_log_filters
    body = inspect.getsource(apply_log_filters)
    assert body, "could not locate _apply_log_filters in the app"
    app_keys = set(re.findall(r'spec\.get\(\s*["\']([a-z_]+)["\']', body))
    assert "duration_pct" in app_keys, "sanity: the app reads the cycle-time key"
    gen = generate_script(_doc({}))
    missing = sorted(k for k in app_keys if k not in gen)
    assert not missing, (
        f"emitted apply_log_filters is missing app filter key(s): {missing} — "
        "mirror pm4py_ucm/project/filters.py in pm4py_ucm/project/codegen.py")


def test_heatmap_config_emitted_and_wired_into_render_calls():
    src = generate_script(
        _doc({"overlay_heatmap": True, "overlay_heatmap_scope": "family",
              "overlay_nodes": ["frequency"], "family_attrs": ["c"]}),
        include_family=True)
    assert "OVERLAY_HEATMAP = True" in src
    assert "OVERLAY_HEATMAP_SCOPE = 'family'" in src
    # The heat-map reaches the rendered artifacts: the model PNG, the family
    # grid PNG, and the exported HTML report's embedded images.
    assert "parameters=model_heat_params())" in src        # model PNG
    assert "parameters=model_heat_params(family))" in src  # family grid PNG
    assert "heat=report_heat(family))" in src              # family report HTML


def test_emitted_heat_helpers_reflect_overlay_state():
    pytest.importorskip("pandas")
    pytest.importorskip("pm4py")  # the emitted script imports it at module load

    off = {"__name__": "t"}
    exec(compile(generate_script(_doc({})), "g.py", "exec"), off)
    assert off["model_heat_params"]() == {}     # heat-map off → no render params
    assert off["report_heat"](None) is None

    on = {"__name__": "t"}
    exec(compile(generate_script(_doc({
        "overlay_heatmap": True, "overlay_heatmap_scope": "global",
        "overlay_nodes": ["median_time"], "overlay_edges": ["percentage"],
    })), "g.py", "exec"), on)
    hp = on["model_heat_params"]()             # global scope needs no family
    assert hp["heatmap_node"] == ("median_time", True)   # a *_time metric
    assert hp["heatmap_edge"] == ("percentage", False)
    assert hp["heatmap_global"] is True
    assert hp["node_span"] is None and hp["edge_span"] is None  # not "family"


def test_emitted_apply_log_filters_applies_duration_pct():
    """Exec the emitted helpers and confirm ``apply_log_filters`` really applies
    the cycle-time band (keeps the fastest cases by end-to-end duration)."""
    pd = pytest.importorskip("pandas")
    pytest.importorskip("pm4py")  # the emitted script imports it at module load
    ns = {"__name__": "codegen_test"}  # not "__main__" → the CLI block is skipped
    exec(compile(generate_script(_doc({})), "gen.py", "exec"), ns)

    base = pd.Timestamp("2026-01-01", tz="UTC")
    rows = []
    for i in range(1, 11):  # 10 cases, durations 1..10 days
        cid = f"c{i:02d}"
        rows.append((cid, "A", base))
        rows.append((cid, "B", base + pd.Timedelta(days=i)))
    df = pd.DataFrame(
        rows, columns=["case:concept:name", "concept:name", "time:timestamp"])

    fastest30 = ns["apply_log_filters"](df, {"duration_pct": (0, 30)})
    assert sorted(fastest30["case:concept:name"].unique()) == \
        ["c01", "c02", "c03"]
    slowest10 = ns["apply_log_filters"](df, {"duration_pct": (90, 100)})
    assert sorted(slowest10["case:concept:name"].unique()) == ["c10"]


def test_emitted_apply_log_filters_applies_attr_expr():
    """Exec the emitted helpers and confirm ``apply_log_filters`` applies the
    ƒ attribute predicate (a categorical equality over a case attribute)."""
    pd = pytest.importorskip("pandas")
    pytest.importorskip("pm4py")
    ns = {"__name__": "codegen_test"}
    exec(compile(generate_script(_doc({})), "gen.py", "exec"), ns)

    base = pd.Timestamp("2026-01-01", tz="UTC")
    rows = []
    for i in range(1, 7):  # c01..c06, channel Web / Phone by parity
        cid = f"c{i:02d}"
        chan = "Web" if i % 2 else "Phone"
        rows.append((cid, "A", base, chan))
        rows.append((cid, "B", base + pd.Timedelta(days=1), chan))
    df = pd.DataFrame(rows, columns=[
        "case:concept:name", "concept:name", "time:timestamp", "case:channel"])

    web = ns["apply_log_filters"](df, {"attr_expr": 'attr("channel") == "Web"'})
    assert sorted(web["case:concept:name"].unique()) == ["c01", "c03", "c05"]
    notweb = ns["apply_log_filters"](
        df, {"attr_expr": 'attr("channel") != "Web"'})
    assert sorted(notweb["case:concept:name"].unique()) == ["c02", "c04", "c06"]


def test_emitted_read_log_maps_role_column_named_concept_name(tmp_path):
    """Exec the emitted ``read_log`` on a CSV whose *role* column is literally
    ``concept:name`` and whose activity is a different column. The role/resource
    rename must happen BEFORE ``format_dataframe`` so the activity copy lands in
    a real ``concept:name`` column instead of being clobbered and renamed away
    (which used to fail mining with "the specified activity column is not
    contained in the dataframe")."""
    pytest.importorskip("pandas")
    pytest.importorskip("pm4py")  # the emitted script imports it at module load
    ns = {"__name__": "codegen_test"}  # not "__main__" → the CLI block is skipped
    exec(compile(generate_script(_doc({})), "gen.py", "exec"), ns)

    csv = tmp_path / "log.csv"
    csv.write_text(
        "case:concept:name,concept:name,tool,time:timestamp\n"
        "1,EXPLORE,Read,2026-07-17T20:27:06Z\n"
        "1,BROWSE,Nav,2026-07-17T20:27:16Z\n"
        "2,EXPLORE,Read,2026-07-17T20:28:06Z\n",
        encoding="utf-8")
    out = ns["read_log"](
        str(csv), kind="csv",
        csv_columns=("case:concept:name", "tool", "time:timestamp",
                     "concept:name", None))
    # concept:name must carry the ACTIVITY (tool), and the original role values
    # must survive under org:role.
    assert "concept:name" in out.columns
    assert set(out["concept:name"]) == {"Read", "Nav"}
    assert set(out["org:role"]) == {"EXPLORE", "BROWSE"}


def test_the_selection_is_also_written_out_as_a_filtered_log():
    """The picker that chooses what to highlight also chooses what to keep, in
    the app — so an exported script must produce that artifact too, or it is
    not the faithful replay it claims to be."""
    src = generate_script(
        _doc({"simulation_mode": "coverage",
              "simulation_scenarios": ["v1_Quick", "v2_Analyze"]}),
        include_scenarios=True)
    assert "def _write_variant_log" in src
    assert "pm4py_ucm.filter_log_by_variants(log, clustering, names)" in src
    assert '"simulation_log.csv"' in src
    assert '"simulation_log.xes"' in src
    # It runs on the SAME selection that drives the highlight, not a re-derived
    # one: `want` is what the mode resolution above produced.
    assert "_write_variant_log(log, clustering, want)" in src


def test_a_selection_that_cannot_be_resolved_skips_the_log_quietly():
    """``filter_log_by_variants`` raises for an empty or unknown selection.
    In a batch script that must not take the whole pipeline down after the
    model and the highlight have already been written."""
    src = generate_script(_doc({"simulation_mode": "coverage"}),
                          include_scenarios=True)
    body = src[src.index("def _write_variant_log"):]
    assert "except ValueError as exc:" in body
    assert "no filtered log written" in body


def test_the_xes_write_cannot_lose_the_csv():
    """XES serialization is the expensive, failure-prone half. The CSV is
    written first and its failure path is separate, so a log too awkward for
    pm4py's XES writer still leaves a usable artifact."""
    src = generate_script(_doc({"simulation_mode": "coverage"}),
                          include_scenarios=True)
    body = src[src.index("def _write_variant_log"):]
    assert body.index("to_csv") < body.index("write_log_xes(")
    assert "simulation_log.xes skipped" in body



def _lead_in_log(pd):
    """Four cases that all complete A at hour 0 and B at hour 10, so their
    first-to-last-completion span is identical. A's own duration differs:
    4 h, 1 h, 3 h, 2 h — the cases last 14, 11, 13 and 12 h from earliest
    start to latest completion."""
    base = pd.Timestamp("2026-01-01", tz="UTC")
    rows = []
    for cid, lead in (("c1", 4), ("c2", 1), ("c3", 3), ("c4", 2)):
        rows.append((cid, "A", base - pd.Timedelta(hours=lead), base))
        rows.append((cid, "B", base + pd.Timedelta(hours=9),
                     base + pd.Timedelta(hours=10)))
    return pd.DataFrame(rows, columns=[
        "case:concept:name", "concept:name", "start_timestamp",
        "time:timestamp"])


def _app_apply_log_filters():
    """The app's ``_apply_log_filters`` (``ucm_app.logdata``), imported; None
    without Streamlit, which that module needs (CI's v7-app job has it)."""
    import importlib.util
    if importlib.util.find_spec("streamlit") is None:
        return None
    try:
        from ucm_app.logdata import _apply_log_filters
    except ImportError:          # Streamlit blocked, as in the plain jobs
        return None
    return _apply_log_filters


def test_cycle_time_filter_measures_earliest_start_to_latest_completion():
    """The cycle-time band ranks cases by the package's one case duration
    (pm4py_ucm.util.timing), in the app and in the generated script alike.
    Between completions these four cases are tied."""
    pd = pytest.importorskip("pandas")
    pytest.importorskip("pm4py")
    df = _lead_in_log(pd)

    ns = {"__name__": "codegen_test"}
    exec(compile(generate_script(_doc({})), "gen.py", "exec"), ns)

    appliers = [ns["apply_log_filters"]]
    app_apply = _app_apply_log_filters()
    if app_apply is not None:     # the app's own, where Streamlit is installed
        appliers.append(lambda d, spec: app_apply(d, tuple(spec.items())))
    for apply in appliers:
        fastest = apply(df, {"duration_pct": (0, 25)})
        assert list(fastest["case:concept:name"].unique()) == ["c2"]
        slowest = apply(df, {"duration_pct": (75, 100)})
        assert list(slowest["case:concept:name"].unique()) == ["c1"]
        middle = apply(df, {"duration_pct": (25, 75)})
        assert sorted(middle["case:concept:name"].unique()) == ["c3", "c4"]


def test_generated_read_log_maps_a_start_timestamp(tmp_path):
    """The seventh csv_columns element makes the exported script's log an
    interval log too, on the same clock as the completions (#153)."""
    pd = pytest.importorskip("pandas")
    pytest.importorskip("pm4py")
    ns = {"__name__": "codegen_test"}
    exec(compile(generate_script(_doc({})), "gen.py", "exec"), ns)

    csv = tmp_path / "log.csv"
    csv.write_text(
        "case,activity,start,end,start_timestamp\n"
        "c1,a,01/02/2024 09:00,01/02/2024 09:30,x\n"
        "c1,b,01/02/2024 10:00,01/02/2024 11:00,y\n",
        encoding="utf-8")
    out = ns["read_log"](
        str(csv), kind="csv",
        csv_columns=["case", "activity", "end", "", "", True, "start"])
    assert "start" not in out.columns
    assert out["start_timestamp"].iloc[0] == pd.Timestamp("2024-02-01 09:00", tz="UTC")
    service = (out["time:timestamp"] - out["start_timestamp"]).dt.total_seconds()
    assert list(service) == [1800.0, 3600.0]
    # With no start mapped the log is single-timestamp, whatever the header.
    single = ns["read_log"](
        str(csv), kind="csv", csv_columns=["case", "activity", "end", "", ""])
    assert "start_timestamp" not in single.columns


def test_split_attribute_is_emitted_and_used():
    """The Model view's split is reproduced by the script (#152)."""
    off = generate_script(_doc({}))
    assert "SPLIT_ATTRIBUTE = None" in off
    on = generate_script(_doc({"split_attribute": "service"}))
    assert "SPLIT_ATTRIBUTE = 'service'" in on
    assert "pm4py_ucm.discover_ucm_by_attribute(" in on
    compile(on, "gen.py", "exec")


def test_generated_script_runs_a_split_model(tmp_path, monkeypatch):
    """Not only emitted: run_model builds the split model, with one stub per
    value carrying that value's cases."""
    pd = pytest.importorskip("pandas")
    pytest.importorskip("pm4py")
    import pm4py_ucm
    from pm4py_ucm.objects.ucm.obj import UCM

    ns = {"__name__": "codegen_test"}
    src = generate_script(_doc({
        "split_attribute": "kind", "decomposition": "off",
        "resource_attribute": "",
        "overlay_nodes": ["traversal_frequency"],
        "overlay_edges": ["traversal_frequency"]}))
    exec(compile(src, "gen.py", "exec"), ns)
    ns["OUT_DIR"] = tmp_path
    # The pictures need Graphviz; the model is what this test is about.
    ns["_save_image"] = lambda *a, **k: None
    rows, t = [], pd.Timestamp("2024-01-01", tz="UTC")
    for n, (kind, trace) in enumerate(
            [("a", ["x", "y"])] * 4 + [("b", ["x", "z", "w"])] * 2):
        for step in trace:
            t += pd.Timedelta(minutes=5)
            rows.append({"case:concept:name": f"c{n}", "concept:name": step,
                         "time:timestamp": t, "kind": kind})
    ns["run_model"](pd.DataFrame(rows))
    back = pm4py_ucm.read_ucm(str(tmp_path / "model.jucm"))
    counts = {s.name: {m.name: m.value for m in s._metadata}
                      ["perf_branch0_traversal_frequency"]
              for s in back.maps[0].nodes if isinstance(s, UCM.Stub)}
    assert counts == {"a": "4", "b": "2"}


def test_infrequent_path_pruning_is_emitted_and_used():
    """The Infrequent paths controls are reproduced by the script: every
    tree the pipeline mines goes through ``prune_tree``."""
    off = generate_script(_doc({}), include_scenarios=True)
    assert "PRUNE_MIN_CASES = 0" in off
    assert "PRUNE_MIN_SHARE = 0.0" in off
    on = generate_script(
        _doc({"prune_min_cases": 3, "prune_min_share": 0.05,
              "family_attrs": ["country"]}),
        include_scenarios=True, include_family=True)
    assert "PRUNE_MIN_CASES = 3" in on
    assert "PRUNE_MIN_SHARE = 0.05" in on
    assert "PRUNE_DROP_CASES = False" in on
    assert (on.count("tree = mine_tree(")
            == on.count(" = prune_tree(tree, ")), (
        "a mined tree is not pruned somewhere in the pipeline")
    # The split model and the family prune each of their own trees.
    assert on.count("prune=prune_arg()") == 2
    compile(on, "gen.py", "exec")
    dropping = generate_script(
        _doc({"prune_min_share": 0.05, "prune_drop_cases": True}))
    assert "PRUNE_DROP_CASES = True" in dropping


def test_generated_script_prunes_the_model(tmp_path):
    """Not only emitted: run_model drops the rare branch, and without the
    thresholds keeps it."""
    pd = pytest.importorskip("pandas")
    pytest.importorskip("pm4py")
    import pm4py_ucm

    rows, t = [], pd.Timestamp("2024-01-01", tz="UTC")
    for n, trace in enumerate([["a", "b", "d"]] * 48 + [["a", "c", "d"]] * 2):
        for step in trace:
            t += pd.Timedelta(minutes=5)
            rows.append({"case:concept:name": f"c{n}", "concept:name": step,
                         "time:timestamp": t})
    df = pd.DataFrame(rows)

    def run(share, drop=False):
        ns = {"__name__": "codegen_test"}
        src = generate_script(_doc({
            "noise_threshold": 0.0, "decomposition": "off",
            "resource_attribute": "", "prune_min_share": share,
            "prune_drop_cases": drop,
            "overlay_nodes": ["traversal_frequency"],
            "overlay_edges": []}))
        exec(compile(src, "gen.py", "exec"), ns)
        ns["OUT_DIR"] = tmp_path
        ns["_save_image"] = lambda *a, **k: None
        ns["run_model"](df)
        back = pm4py_ucm.read_ucm(str(tmp_path / "model.jucm"))
        from pm4py_ucm.objects.ucm.obj import UCM
        return {n.resp_def.name: {m.name: m.value for m in n.metadata}
                                 .get("perf_traversal_frequency")
                for n in back.maps[0].nodes if isinstance(n, UCM.RespRef)}

    assert set(run(0.0)) == {"a", "b", "c", "d"}
    # Kept: the two rare cases are still counted, on the remaining path.
    assert run(0.1) == {"a": "50", "b": "50", "d": "50"}
    # Dropped: the model is about the other 48.
    assert run(0.1, drop=True) == {"a": "48", "b": "48", "d": "48"}


# ---------------------------------------------------------------------------
# Excel and Parquet logs (issue #162): the emitted reader mirrors the app.
# ---------------------------------------------------------------------------

def _table_log():
    pd = pytest.importorskip("pandas")
    return pd.DataFrame({
        "case": ["c1", "c1", "c2"],
        "activity": ["a", "b", "a"],
        "start": pd.to_datetime(["2024-02-01 09:00", "2024-02-01 10:00",
                                 "2024-02-02 09:00"]),
        "end": pd.to_datetime(["2024-02-01 09:30", "2024-02-01 11:00",
                               "2024-02-02 09:45"]),
    })


def _exec_generated(doc):
    pytest.importorskip("pm4py")
    ns = {"__name__": "codegen_test"}
    exec(compile(generate_script(doc), "gen.py", "exec"), ns)
    return ns


def test_table_kind_and_sheet_are_emitted():
    cols = ["case", "activity", "end", "", "", False, "start", "Events"]
    src = generate_script(_doc({}, kind="xlsx", name="log.xlsx", csv_columns=cols))
    assert "LOG_KIND = 'xlsx'" in src
    assert "CSV_COLUMNS = ['case', 'activity', 'end', '', '', False, 'start', 'Events']" in src
    src = generate_script(_doc({}, kind="parquet", name="log.parquet",
                               csv_columns=cols[:5]))
    assert "LOG_KIND = 'parquet'" in src


def test_generated_read_log_reads_a_workbook_sheet_and_a_parquet(tmp_path):
    pd = pytest.importorskip("pandas")
    pytest.importorskip("openpyxl")
    pytest.importorskip("pyarrow")
    df = _table_log()
    xlsx = tmp_path / "log.xlsx"
    with pd.ExcelWriter(xlsx, engine="openpyxl") as writer:
        pd.DataFrame({"note": ["not a log"]}).to_excel(
            writer, sheet_name="Notes", index=False)
        df.to_excel(writer, sheet_name="Events", index=False)
    pq = tmp_path / "log.parquet"
    df.to_parquet(pq, index=False)

    cols = ["case", "activity", "end", "", "", False, "start", "Events"]
    ns = _exec_generated(_doc({}, kind="xlsx", name="log.xlsx", csv_columns=cols))
    out = ns["read_log"](str(xlsx), kind="xlsx", csv_columns=cols)
    assert list(out["concept:name"]) == ["a", "b", "a"]
    service = (out["time:timestamp"] - out["start_timestamp"]).dt.total_seconds()
    assert list(service) == [1800.0, 3600.0, 2700.0]
    # The first sheet is not the log: the mapping's sheet is what is read.
    with pytest.raises(Exception):
        ns["read_log"](str(xlsx), kind="xlsx", csv_columns=cols[:7])

    out = ns["read_log"](str(pq), kind="parquet", csv_columns=cols[:7])
    assert list(out["concept:name"]) == ["a", "b", "a"]
    assert "start_timestamp" in out.columns


def test_generated_read_log_converts_excel_serial_dates(tmp_path):
    pd = pytest.importorskip("pandas")
    pytest.importorskip("openpyxl")
    df = _table_log()
    epoch = pd.Timestamp("1899-12-30")
    serial = df.copy()
    serial["start"] = (df["start"] - epoch) / pd.Timedelta(days=1)
    serial["end"] = (df["end"] - epoch) / pd.Timedelta(days=1)
    native_path, serial_path = tmp_path / "n.xlsx", tmp_path / "s.xlsx"
    df.to_excel(native_path, index=False)
    serial.to_excel(serial_path, index=False)
    cols = ["case", "activity", "end", "", "", False, "start"]
    ns = _exec_generated(_doc({}, kind="xlsx", name="n.xlsx", csv_columns=cols))
    native = ns["read_log"](str(native_path), kind="xlsx", csv_columns=cols)
    got = ns["read_log"](str(serial_path), kind="xlsx", csv_columns=cols)
    for key in ("time:timestamp", "start_timestamp"):
        assert list(got[key].dt.round("s")) == list(native[key].dt.round("s"))


def test_generated_read_log_opens_a_zip_around_a_table(tmp_path):
    """The app unwraps a zipped table on upload and the project names the
    file inside; the script accepts the zip as well."""
    import zipfile
    pytest.importorskip("pandas")
    pytest.importorskip("pyarrow")
    pq = tmp_path / "log.parquet"
    _table_log().to_parquet(pq, index=False)
    z = tmp_path / "log.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.write(pq, "exports/log.parquet")
    cols = ["case", "activity", "end", "", ""]
    ns = _exec_generated(_doc({}, kind="parquet", name="log.parquet",
                              csv_columns=cols))
    out = ns["read_log"](str(z), kind="parquet", csv_columns=cols)
    assert len(out) == 3 and "start_timestamp" not in out.columns


def test_generated_reader_matches_the_app_on_a_workbook(tmp_path):
    """Same workbook, same mapping: the exported script and the app's
    ``_format_csv_df`` produce the same events."""
    pd = pytest.importorskip("pandas")
    pytest.importorskip("openpyxl")
    from .test_upload_edge_cases import _ns
    df = _table_log()
    xlsx = tmp_path / "log.xlsx"
    df.to_excel(xlsx, index=False)
    cols = ["case", "activity", "end", "", "", False, "start"]
    ns = _exec_generated(_doc({}, kind="xlsx", name="log.xlsx", csv_columns=cols))
    script = ns["read_log"](str(xlsx), kind="xlsx", csv_columns=cols)
    app_ns = _ns()
    app = app_ns["_format_csv_df"](
        app_ns["_read_table_bytes"](xlsx.read_bytes(), "xlsx"), *cols)
    keys = ["case:concept:name", "concept:name", "time:timestamp", "start_timestamp"]
    pd.testing.assert_frame_equal(
        script[keys].reset_index(drop=True), app[keys].reset_index(drop=True))


# ---------------------------------------------------------------------------
# The hand-over section travels with the export (a 0.9.5 follow-up).
# ---------------------------------------------------------------------------

def test_cost_columns_and_currency_are_emitted():
    src = generate_script(_doc({"cost_columns": ["ResourceCost", "FixedCost"],
                                "currency": "CAD"}), include_dashboards=True,
                          include_family=True)
    assert "COST_COLUMNS = ['ResourceCost', 'FixedCost']" in src
    assert "CURRENCY = 'CAD'" in src and "def cost_params():" in src
    assert "parameters={**cost_params(), **resource_params()})" in src   # the overlay
    assert ('family, parameters={**cost_params(), "currency": CURRENCY})'
            in src)                                      # the statistics
    # The table and the hand-over read cost_columns(): COST_COLUMNS, or the
    # cost model's column when COST_MODEL prices the events (#175 stage 1).
    assert "cost_columns=cost_columns() or None, currency=CURRENCY," in src
    assert "cost_columns=cost_columns() or None," in src
    assert "calendar=calendar())" in src
    none = generate_script(_doc({}))
    assert "COST_COLUMNS = None" in none and "COST_MODEL = None" in none


def test_handover_settings_are_emitted_and_gate_the_step():
    src = generate_script(_doc({"handover_mined": True, "handover_colour": "cost",
                                "handover_min_count": 25}))
    assert "HANDOVER_MINED = True" in src
    assert "HANDOVER_COLOUR = 'cost'" in src
    assert "colour_by=HANDOVER_COLOUR" in src
    both = generate_script(_doc({"handover_mined": True, "handover_colour": "cost",
                                 "handover_min_count": 25}), include_dashboards=True)
    assert both.count("colour_by=HANDOVER_COLOUR") == 2   # the file and the dashboard
    assert "HANDOVER_MIN_COUNT = 25" in src
    assert "def run_handover(log):" in src and "    run_handover(log)" in src
    assert "min_count=HANDOVER_MIN_COUNT" in src
    # The pinned dashboard network is the whole network, heat-map included.
    src_d = generate_script(_doc({}), include_dashboards=True)
    assert "_hsvg(handover, colour_by=HANDOVER_COLOUR," in src_d
    nb = generate_notebook(_doc({}))
    assert "Hand-over of work" in nb and "run_handover(log)" in nb


def test_generated_run_handover_writes_the_picture_and_the_pairs(tmp_path):
    pd = pytest.importorskip("pandas")
    pytest.importorskip("pm4py")
    ns = {"__name__": "codegen_test"}
    src = generate_script(_doc({"handover_mined": True, "handover_min_count": 1,
                                "resource_attribute": "org:resource"}),
                          out_dir=str(tmp_path / "out"))
    exec(compile(src, "gen.py", "exec"), ns)
    stamp = pd.Timestamp("2024-01-01", tz="UTC")
    rows = []
    for cid, events in {"c1": [("A", "Ann", 0), ("B", "Bob", 2)],
                        "c2": [("A", "Ann", 0), ("B", "Ann", 1)]}.items():
        for act, perf, h in events:
            rows.append({"case:concept:name": cid, "concept:name": act,
                         "org:resource": perf,
                         "time:timestamp": stamp + pd.Timedelta(hours=h)})
    log = pd.DataFrame(rows)
    ns["OUT_DIR"].mkdir(parents=True, exist_ok=True)
    try:
        net = ns["run_handover"](log)
    except Exception as exc:  # no dot binary
        if "dot" in str(exc).lower() or "graphviz" in str(exc).lower():
            pytest.skip(f"graphviz unavailable: {exc}")
        raise
    assert net is not None and net.handovers == 1 and net.kept == 1
    assert (ns["OUT_DIR"] / "handover.svg").read_text(encoding="utf-8").startswith("<")
    csv = pd.read_csv(ns["OUT_DIR"] / "handover.csv")
    assert list(csv["from"]) == ["Ann"] and list(csv["to"]) == ["Bob"]
    # Not mined in the session: the step is skipped, nothing written.
    ns2 = {"__name__": "codegen_test"}
    exec(compile(generate_script(_doc({}), out_dir=str(tmp_path / "out2")),
                 "gen.py", "exec"), ns2)
    ns2["OUT_DIR"].mkdir(parents=True, exist_ok=True)
    assert ns2["run_handover"](log) is None
    assert not (ns2["OUT_DIR"] / "handover.svg").exists()


def test_handover_skip_names_the_split_not_the_session():
    """A hand-over mined in the session is skipped on a split model, as in
    the app, and the script says why (it used to blame the session)."""
    src = generate_script(_doc({"handover_mined": True,
                                "split_attribute": "Channel"}))
    body = src[src.index("def run_handover"):]
    body = body[:body.index("\ndef ", 1)]
    assert "if not HANDOVER_MINED:" in body
    assert "if SPLIT_ATTRIBUTE:" in body
    assert "not available on a split model" in body
    assert body.index("not mined in the session") < body.index("split model")
    compile(src, "ho.py", "exec")


# ---------------------------------------------------------------------------
# --check-targets: the exported script as a monitor (#165)
# ---------------------------------------------------------------------------

def _target_widget(wid, value, warn=None):
    target = {"on": True, "dir": "<=", "value": value}
    if warn is not None:
        target["warn"] = warn
    return {"id": wid, "title": wid, "metric": "duration", "agg": "avg",
            "viz": "kpi", "target": target}


def _monitor(tmp_path, specs, reg=None, **doc_kw):
    """A generated script with one dashboard of ``specs`` and its log: four
    cases lasting 3 and 4 days (January) and 6 and 8 days (February), mean
    5.25. Returns ``run(*args) -> CompletedProcess``."""
    import os

    import pandas as pd
    from sessions.dashboards import wrap_registry
    rows = ["case,act,ts"]
    for cid, start, days in (("c0", "2026-01-05", 3), ("c1", "2026-02-02", 6),
                             ("c2", "2026-01-05", 4), ("c3", "2026-02-02", 8)):
        t0 = pd.Timestamp(start)
        rows += [f"{cid},A,{t0}", f"{cid},B,{t0 + pd.Timedelta(days=days)}"]
    log = tmp_path / "log.csv"
    log.write_text("\n".join(rows) + "\n", encoding="utf-8")
    reg = reg or {"active": "d1", "dashboards": [
        {"id": "d1", "name": "Service", "filters": [], "specs": specs}]}
    doc = ProjectDoc(
        log=LogRef("upload", "log.csv", "csv", "",
                   csv_columns=["case", "act", "ts", "", ""]),
        config={}, dashboards=wrap_registry(reg), **doc_kw)
    out = tmp_path / "out"
    script = tmp_path / "monitor.py"
    script.write_text(generate_script(doc, out_dir=str(out)), encoding="utf-8")
    env = dict(os.environ, PYTHONPATH=str(_ROOT), PYTHONIOENCODING="utf-8")

    def run(*args):
        return subprocess.run(
            [sys.executable, str(script), str(log), *args],
            capture_output=True, text=True, encoding="utf-8", env=env,
            cwd=str(tmp_path))
    run.out = out
    run.script = script
    run.log = log
    return run


def test_check_targets_exits_1_on_a_missed_target_and_writes_the_json(tmp_path):
    pytest.importorskip("pm4py")
    run = _monitor(tmp_path, [_target_widget("easy", 6, warn=8),
                              _target_widget("strict", 2)])
    result = tmp_path / "targets.json"
    proc = run("--check-targets", "--json", str(result))
    assert proc.returncode == 1, proc.stderr
    lines = proc.stdout.splitlines()
    assert "Service    easy    ≤ 6 d  5.3 d   MET" in lines
    assert "Service    strict  ≤ 2 d  5.3 d   MISSED" in lines
    assert ("[targets] 2 target(s) over 4 case(s): FAILED (fail on breach)"
            in lines)
    data = json.loads(result.read_text(encoding="utf-8"))
    assert (data["exit_code"], data["worst_state"], data["fail_on"]) \
        == (1, "missed", "breach")
    assert (data["cases"], data["events"], data["since"]) == (4, 8, None)
    assert [(t["dashboard"], t["id"], t["goal"], t["actual"], t["state"])
            for t in data["targets"]] == [
        ("Service", "easy", "≤ 6 d", "5.3 d", "met"),
        ("Service", "strict", "≤ 2 d", "5.3 d", "missed")]
    assert data["targets"][0]["value"] == pytest.approx(5.25)
    # The page that shows why is left beside it; the model is not mined.
    assert (run.out / "dashboards.html").is_file()
    assert not (run.out / "model.jucm").exists()


def test_check_targets_since_and_fail_on(tmp_path):
    """All four cases: mean 5.25, met. February's two: mean 7, at risk,
    which fails only with --fail-on warn."""
    pytest.importorskip("pm4py")
    run = _monitor(tmp_path, [_target_widget("easy", 6, warn=8)])
    assert run("--check-targets").returncode == 0
    assert run("--check-targets", "--fail-on", "warn").returncode == 0
    feb = run("--check-targets", "--since", "2026-02-01")
    assert feb.returncode == 0, feb.stderr
    assert "Service    easy    ≤ 6 d  7.0 d   AT RISK" in feb.stdout
    assert "over 2 case(s): passed" in feb.stdout
    warn = run("--check-targets", "--since", "2026-02-01", "--fail-on", "warn")
    assert warn.returncode == 1
    assert "FAILED (fail on warn)" in warn.stdout


def test_check_targets_exits_2_when_it_cannot_check(tmp_path):
    pytest.importorskip("pm4py")
    run = _monitor(tmp_path, [_target_widget("easy", 6)])
    late = run("--check-targets", "--since", "2027-01-01")
    assert late.returncode == 2
    assert "[targets] error: no case starts on or after 2027-01-01" \
        in late.stderr
    # The other options belong to the check: alone they are a usage error,
    # not a full run that silently ignores them.
    alone = run("--since", "2026-02-01")
    assert alone.returncode == 2 and "need --check-targets" in alone.stderr
    assert not (run.out / "dashboards.html").exists()   # nothing ran


def test_check_targets_refuses_to_pass_with_no_target_switched_on(tmp_path):
    """A monitor that measured nothing must not report success."""
    pytest.importorskip("pm4py")
    off = _target_widget("easy", 6)
    off["target"]["on"] = False
    proc = _monitor(tmp_path, [off])("--check-targets")
    assert proc.returncode == 2
    assert "no target is switched on" in proc.stderr


def test_the_target_check_is_emitted_only_with_dashboards():
    plain = generate_script(_doc({}))
    assert "--check-targets" not in plain
    assert "def run_check_targets" not in plain
    assert plain.rstrip().endswith("run(args.log)")


# ---------------------------------------------------------------------------
# rc3 review (Codex): what the exported pipeline carries over
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("where,mines", [
    ("title", False),        # a widget merely called "... variant"
    ("value", False),        # a filter VALUE that spells the field
    ("segment", True),       # a widget segmented by behavioural variant
    ("filter", True),        # a dashboard filtered on one
    ("formula", True),       # a formula reading attr("behavioural variant")
])
def test_only_a_variant_axis_makes_the_monitor_mine(tmp_path, monkeypatch,
                                                    where, mines):
    """A scheduled check needs a process tree only when a dashboard reads
    behavioural variants. The script searched the text of every dashboard,
    titles included, so renaming a widget made each run mine a tree. The
    old CLI test saw no model file, which cannot see mining in memory: count
    the miner's calls instead."""
    pm4py = pytest.importorskip("pm4py")
    spec = _target_widget("w", 6)
    filters = []
    if where == "title":
        spec["title"] = "Duration, independent of behavioural variant"
    elif where == "segment":
        spec["segment"] = {"rows": "attr:behavioural variant"}
    elif where == "value":
        filters = [{"field": "attr:case:region", "op": "in",
                    "value": ["attr:behavioural variant"]}]
    elif where == "formula":
        spec.update(metric="custom", params={
            "formula": 'attr("behavioural variant") == "v1"'})
    else:
        filters = [{"field": "attr:behavioural variant", "op": "in",
                    "value": ["v1"]}]
    reg = {"active": "d1", "dashboards": [
        {"id": "d1", "name": "Service", "filters": filters, "specs": [spec]}]}
    run = _monitor(tmp_path, [spec], reg=reg)
    ns = {"__name__": "monitor"}
    exec(compile(run.script.read_text(encoding="utf-8"),  # noqa: S102
                 str(run.script), "exec"), ns)
    calls = []
    real = pm4py.discover_process_tree_inductive

    def counting(*a, **k):
        calls.append(1)
        return real(*a, **k)

    monkeypatch.setattr(pm4py, "discover_process_tree_inductive", counting)
    ns["run_check_targets"](str(run.log))
    assert bool(calls) is mines


def test_the_script_mines_with_the_selected_miner(monkeypatch):
    """Every tree goes through the library's selector, so that
    ``PM4PY_UCM_MINER=fast`` speeds the script up as it does the app. A
    pm4py-ucm without the selector (before 0.10.2) mines with PM4Py's."""
    pm4py = pytest.importorskip("pm4py")
    from pm4py_ucm.algo.discovery import miner
    src = generate_script(_doc({"family_attrs": ["country"]}),
                          include_scenarios=True, include_family=True)
    assert src.count("discover_process_tree_inductive") == 1   # the fallback
    ns = {"__name__": "pipeline"}
    exec(compile(src, "g.py", "exec"), ns)  # noqa: S102
    seen = []
    monkeypatch.setattr(miner, "discover_process_tree",
                        lambda log, **k: seen.append((log, k)) or "tree")
    assert ns["mine_tree"]("log") == "tree"
    assert seen == [("log", {"noise_threshold": ns["NOISE_THRESHOLD"]})]
    monkeypatch.setitem(sys.modules, "pm4py_ucm.algo.discovery.miner", None)
    monkeypatch.setattr(pm4py, "discover_process_tree_inductive",
                        lambda log, **k: "stock")
    assert ns["mine_tree"]("log") == "stock"


def test_the_exported_page_opens_where_the_project_was_left(tmp_path):
    """The saved registry's active dashboard and reader palette reach the
    standalone page, as the app's own export does (dash-ui.js). The script
    kept only the list: it opened the first dashboard and dropped the
    palette (#241)."""
    pytest.importorskip("pm4py")
    w = _target_widget("w", 6)
    reg = {"active": "d2", "palette": "contrast", "dashboards": [
        {"id": "d1", "name": "Overview", "filters": [], "specs": [w]},
        {"id": "d2", "name": "Detail", "filters": [], "specs": [w]}]}
    run = _monitor(tmp_path, [w], reg=reg)
    assert run("--check-targets").returncode == 0
    page = (run.out / "dashboards.html").read_text(encoding="utf-8")
    m = re.search(r'<script type="application/json" id="pm-data">(.*?)'
                  r'</script>', page, re.S)
    cfg = json.loads(m.group(1))
    assert (cfg["active"], cfg["palette"], cfg["name"]) == (
        "d2", "contrast", "Detail")
    assert [d["id"] for d in cfg["dashboards"]] == ["d1", "d2"]


def test_a_project_without_a_palette_exports_the_default(tmp_path):
    pytest.importorskip("pm4py")
    w = _target_widget("w", 6)
    run = _monitor(tmp_path, [w])
    assert run("--check-targets").returncode == 0
    page = (run.out / "dashboards.html").read_text(encoding="utf-8")
    m = re.search(r'id="pm-data">(.*?)</script>', page, re.S)
    cfg = json.loads(m.group(1))
    assert (cfg["active"], cfg["palette"]) == ("d1", None)


_NAMED_CASES = ("case,act,ts\nNA,A,2026-03-02 09:00:00\n"
                "null,A,2026-03-02 09:00:00\n001,A,2026-03-02 09:00:00\n"
                "1,A,2026-03-02 09:00:00\n,A,2026-03-02 09:00:00\n")


def test_the_exported_reader_keeps_case_ids_that_look_missing(tmp_path):
    """#234 promises textual case ids. pandas reads NA, null, N/A as
    missing even in a str column, so a case named NA was dropped. Only an
    empty cell is a missing id now."""
    pytest.importorskip("pm4py")
    run = _monitor(tmp_path, [_target_widget("w", 6)])
    run.log.write_text(_NAMED_CASES, encoding="utf-8")
    ns = {"__name__": "monitor"}
    exec(compile(run.script.read_text(encoding="utf-8"),  # noqa: S102
                 str(run.script), "exec"), ns)
    ids = ns["read_log"](str(run.log))["case:concept:name"]
    assert sorted(ids) == ["001", "1", "NA", "null"]


def test_the_app_reader_keeps_case_ids_that_look_missing():
    """The app's table reader follows the same rule as the export. (Needs
    streamlit: CI's v7-app job runs it.)"""
    pytest.importorskip("streamlit")
    from ucm_app import logio
    df = logio._read_table_bytes(_NAMED_CASES.encode(), "csv",
                                 text_cols=["case"])
    assert list(df["case"][:4]) == ["NA", "null", "001", "1"]
    assert df["case"].isna().tolist() == [False] * 4 + [True]



# ---------------------------------------------------------------------------
# Second review (PR #251 follow-up)
# ---------------------------------------------------------------------------

_COSTED = (b"case,step,end,worker,start\n"
           b"001,A,2026-03-02 12:00,River,2026-03-02 10:00\n"
           b"001,B,2026-03-02 14:00,River,2026-03-02 13:00\n"
           b"002,A,2026-03-03 12:00,Sky,2026-03-03 10:00\n"
           b"002,C,2026-03-03 14:00,Sky,2026-03-03 13:00\n")


def _costed_doc(**cfg):
    from pm4py_ucm.algo.cost_model import CostModel
    model = CostModel(rows=[["default", "", 10]], source="model").to_dict()
    model["hours"] = "24/7"
    return ProjectDoc(
        log=LogRef("upload", "cases.csv", "csv", "",
                   csv_columns=["case", "step", "end", "", "worker", False,
                                "start"]),
        config={"cost_model": model, "currency": "CAD", **cfg})


def _stub_ipython(monkeypatch):
    """The notebook's cells import IPython.display for inline previews;
    CI's test job does not install IPython. A stand-in whose previews do
    nothing lets the cells run there too (the real one is used if found)."""
    import importlib.util
    import types
    if importlib.util.find_spec("IPython") is not None:
        return
    display = types.ModuleType("IPython.display")
    for name in ("Image", "SVG", "IFrame", "HTML", "Markdown"):
        setattr(display, name, lambda *a, **k: None)
    display.display = lambda *a, **k: None
    ipython = types.ModuleType("IPython")
    ipython.display = display
    monkeypatch.setitem(sys.modules, "IPython", ipython)
    monkeypatch.setitem(sys.modules, "IPython.display", display)


@pytest.mark.parametrize("kind", ["script", "notebook"])
def test_a_replay_opt_out_runs_no_replay(tmp_path, monkeypatch, kind):
    """The opt-out with a branch-cost metric picked still replayed the log:
    the fallback swapped the two counts and kept the branch costs, which
    need the replay. Count the replays of the real pipeline."""
    import pm4py_ucm
    from sessions import generate_notebook
    monkeypatch.chdir(tmp_path)
    (tmp_path / "cases.csv").write_bytes(_COSTED)
    doc = _costed_doc(overlay_nodes=["frequency"],
                      overlay_edges=["traversal_frequency",
                                     "cost_branch_total"],
                      overlay_replay=False)
    calls = []
    real = pm4py_ucm.compute_traversal_stats
    monkeypatch.setattr(pm4py_ucm, "compute_traversal_stats",
                        lambda *a, **k: calls.append(1) or real(*a, **k))
    if kind == "notebook":
        _stub_ipython(monkeypatch)
    ns = {"__name__": "pipeline"}
    if kind == "script":
        exec(compile(generate_script(doc), "g.py", "exec"), ns)  # noqa: S102
        ns["run"]("cases.csv")
    else:
        for cell in json.loads(generate_notebook(doc))["cells"]:
            if cell["cell_type"] == "code":
                exec(compile("".join(cell["source"]), "cell",  # noqa: S102
                             "exec"), ns)
    assert (ns["OUT_DIR"] / "model.jucm").is_file()
    assert ns["EDGE_METRICS"] == ["frequency"]
    assert calls == []
    # Back on, the same project replays.
    doc.config["overlay_replay"] = True
    on = {"__name__": "pipeline"}
    exec(compile(generate_script(doc), "g.py", "exec"), on)  # noqa: S102
    assert on["wants_traversal"]()


def test_the_exported_reader_inflates_a_gzipped_table(tmp_path):
    """The app inflates a .csv.gz before sniffing it; the exported reader
    sniffed the compressed bytes and read a ';' file as one column."""
    import gzip
    data = _COSTED.replace(b",", b";").replace(b"River",
                                               "Rivière".encode())
    path = tmp_path / "cases.csv.gz"
    path.write_bytes(gzip.compress(data))
    ns = {"__name__": "pipeline"}
    exec(compile(generate_script(_costed_doc()), "g.py", "exec"),  # noqa: S102
         ns)
    df = ns["read_log"](path)
    assert sorted(df["case:concept:name"].unique()) == ["001", "002"]
    assert "Rivière" in set(df["org:resource"])


@pytest.mark.parametrize("ids", [["001", "002"], ["1999", "2026"]])
def test_case_ids_that_look_like_years_stay_case_ids(tmp_path, ids):
    """pm4py.format_dataframe parses every text column it can as dates:
    a log whose case ids are all 001, 002 … (or 1999, 2026) came back with
    dates in year 1 for ids, in the exported reader and in the app."""
    rows = ["case,step,end"] + [f"{c},A,2026-03-0{i + 1} 12:00"
                                for i, c in enumerate(ids)]
    path = tmp_path / "cases.csv"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    doc = ProjectDoc(log=LogRef("upload", "cases.csv", "csv", "",
                                csv_columns=["case", "step", "end", "", ""]),
                     config={})
    ns = {"__name__": "pipeline"}
    exec(compile(generate_script(doc), "g.py", "exec"), ns)  # noqa: S102
    assert sorted(ns["read_log"](path)["case:concept:name"]) == ids



# ---------------------------------------------------------------------------
# Third review (after PR #252)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("member", ["tiny.xes", "tiny.xes.gz"])
def test_the_exported_reader_opens_a_zipped_xes_as_the_app_does(tmp_path,
                                                                member):
    import gzip
    import zipfile
    import pandas as pd
    import pm4py
    xes = tmp_path / "tiny.xes"
    pm4py.write_xes(pd.DataFrame({
        "case:concept:name": ["1"], "concept:name": ["A"],
        "time:timestamp": pd.to_datetime(["2026-03-02 12:00"], utc=True)}),
        str(xes))
    raw = xes.read_bytes()
    path = tmp_path / "events.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("__MACOSX/._" + member, b"not xml")
        zf.writestr(member, gzip.compress(raw) if member.endswith(".gz")
                    else raw)
    ns = {"__name__": "pipeline"}
    exec(compile(generate_script(ProjectDoc(  # noqa: S102
        LogRef("upload", "events.zip", "zip", ""), {})), "g.py", "exec"), ns)
    assert list(ns["read_log"](path)["concept:name"]) == ["A"]


def test_performer_codes_007_and_7_keep_their_own_rates(tmp_path):
    """Read as numbers, both became 7 and shared one rate (20 instead of
    45). The case, activity, role and resource columns are read as text."""
    from pm4py_ucm.algo.cost_model import CostModel
    path = tmp_path / "events.csv"
    path.write_text("case,step,end,team,worker,start\n"
                    "a,010,2026-03-02 12:00,01,007,2026-03-02 11:00\n"
                    "b,10,2026-03-02 12:00,1,7,2026-03-02 11:00\n",
                    encoding="utf-8")
    doc = ProjectDoc(LogRef("upload", "events.csv", "csv", "",
                            ["case", "step", "end", "team", "worker", False,
                             "start"]), {})
    ns = {"__name__": "pipeline"}
    exec(compile(generate_script(doc), "g.py", "exec"), ns)  # noqa: S102
    df = ns["read_log"](path)
    assert sorted(df["org:resource"]) == ["007", "7"]
    assert sorted(df["org:role"]) == ["01", "1"]
    assert sorted(df["concept:name"]) == ["010", "10"]
    model = CostModel(rows=[["resource", "007", 35], ["resource", "7", 10]])
    assert sorted(model.event_costs(df)) == [10, 35]



@pytest.mark.parametrize("clock,expected", [("wall", (1, 3600)),
                                            ("working", (0, 0))])
def test_a_date_shift_keeps_the_working_time_verdict(tmp_path, clock,
                                                     expected):
    """One hour on a holiday: 0 working seconds, target met. With the
    privacy step shifting the dates, the holiday stayed on its original
    date and the shifted hour counted (3600, missed). The calendar now
    moves with the dates."""
    from pm4py_ucm.util.timing import BusinessCalendar
    from sessions.dashboards import wrap_registry
    path = tmp_path / "events.csv"
    path.write_text("ticket,step,end,start\n"
                    "T1,A,2026-03-02 12:00,2026-03-02 11:00\n",
                    encoding="utf-8")
    doc = ProjectDoc(
        LogRef("upload", "events.csv", "csv", "",
               ["ticket", "step", "end", "", "", False, "start"]),
        {"business_calendar": BusinessCalendar(
            holidays=[("2026-03-02",)]).to_dict(), "clock": clock},
        dashboards=wrap_registry({"active": "d", "dashboards": [
            {"id": "d", "name": "Board", "filters": [], "specs": [
                {"id": "t", "title": "Time", "viz": "kpi", "agg": "avg",
                 "metric": "duration",
                 "target": {"on": True, "dir": "<=",
                            "value": 0.5 / 24}}]}]}))
    seen = []
    for shift in (False, True):
        doc.config["filter_spec"] = [["pseudonymise",
                                      [["time_shift", shift]]]]
        ns = {"__name__": "pipeline"}
        exec(compile(generate_script(doc), "g.py", "exec"), ns)  # noqa: S102
        ns["OUT_DIR"] = tmp_path
        report = tmp_path / "targets.json"
        status = ns["run_check_targets"](str(path), json_path=str(report))
        row = json.loads(report.read_text(encoding="utf-8"))["targets"][0]
        seen.append((status, round(row["value"] * 86400)))
    assert seen == [expected, expected]



def test_the_exported_reader_keeps_no_copy_of_the_mapped_columns(tmp_path):
    """Like the app's loader: Ticket, Action and Done were copied into the
    canonical columns and kept, so a pseudonymised run still carried the
    original ticket numbers."""
    path = tmp_path / "events.csv"
    path.write_text("Ticket,Action,Done,Amount\n804201,A,2026-03-02,12.5\n"
                    "804202,B,2026-03-03,40\n", encoding="utf-8")
    doc = ProjectDoc(LogRef("upload", "events.csv", "csv", "",
                            ["Ticket", "Action", "Done", "", ""]), {})
    ns = {"__name__": "pipeline"}
    exec(compile(generate_script(doc), "g.py", "exec"), ns)  # noqa: S102
    df = ns["read_log"](path)
    assert not {"Ticket", "Action", "Done"} & set(df.columns)
    assert sorted(df["case:concept:name"]) == ["804201", "804202"]
    assert sorted(df["Amount"]) == [12.5, 40.0]


def test_the_script_checks_the_export_only_behind_the_privacy_step(tmp_path):
    """#264. ``write_export_check`` costs nothing on a log that is not being
    prepared for sharing: without the privacy step it returns None and
    writes no file; with it, the table is written."""
    import pandas as pd
    import pm4py_ucm
    from sessions import codegen
    src = codegen._HELPERS
    start = src.index("def write_export_check(log):")
    fn = src[start:src.index("\ndef ", start + 1)]
    log = pd.DataFrame({
        "case:concept:name": ["a", "a", "b", "b"],
        "concept:name": ["A", "B", "A", "B"],
        "time:timestamp": pd.date_range("2026-03-02", periods=4, freq="h")})
    for spec, written in (((), False),
                          ((("pseudonymise", (("cases", True),)),), True)):
        out = tmp_path / str(written)
        out.mkdir()
        ns = {"pm4py_ucm": pm4py_ucm, "FILTER_SPEC": spec, "OUT_DIR": out,
              "PRIVACY_MIN_GROUP": 5, "cost_columns": lambda: []}
        exec(fn, ns)
        report = ns["write_export_check"](log)
        assert (report is not None) is written
        assert (out / "export_check.csv").exists() is written
