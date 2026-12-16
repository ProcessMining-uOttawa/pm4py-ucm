"""Opening projects in the real V7 app (Streamlit's test harness).

Opening a project feeds the app's ``pending_project`` queue (what the Open
window does after the file is chosen), runs the app, and reads the document
Save would write (``_proj_doc``). They hold what a unit test of one
function cannot: that opening project B replaces project A, that an
immediate re-save keeps what was opened, and that the rates window prices
what the project holds. From the external review that followed PR #251.

Needs Streamlit and the app's requirements: CI runs this file in the
``v7-app`` job.
"""
import sys
from pathlib import Path

import pytest

st = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web"))

from sessions import LogRef, ProjectDoc  # noqa: E402
from sessions.io import load, save_bundle  # noqa: E402

APP = ROOT / "web" / "ucm_app" / "app.py"
COLS = ["case", "step", "end", "", "worker", False, "start"]
CSV = (b"case,step,end,worker,start,case:region\n"
       b"001,A,2026-03-02 12:00,River,2026-03-02 10:00,North\n"
       b"002,A,2026-03-02 12:00,River,2026-03-02 10:00,South\n")


def _rich(name="cases.csv"):
    from pm4py_ucm.algo.cost_model import CostModel
    from pm4py_ucm.util.timing import BusinessCalendar
    cal = BusinessCalendar(
        week={0: "09:00-17:00"}, timezone="Europe/Paris",
        shifts={"Short": {"week": "Mon 11:00-12:00", "holidays": False}},
        assign=[("resource", "River", "Short")]).to_dict()
    model = CostModel(rows=[["default", "", 10],
                            ["resource", "River", 35]]).to_dict()
    model["hours"] = "calendar"
    return ProjectDoc(LogRef("upload", name, "csv", "", COLS), {
        "cost_model": model, "business_calendar": cal, "clock": "working",
        "currency": "CAD",
        "filter_spec": [["rename_map", [["A", "Reviewed"]]]],
        "family_attrs": ["case:region"],
        "family_include_values": [["case:region", ["North"]]]})


def _harness():
    source = f"""import runpy
import streamlit as st
out = runpy.run_path({str(APP)!r})
if out.get('_proj_doc') is not None:
    st.session_state['saved_doc'] = out['_proj_doc'].to_dict()
"""
    return AppTest.from_string(source, default_timeout=120)


def _open(at, doc, data, source="upload", name=None):
    """Open ``doc`` with its log as the Open window does, run, and return
    the document Save would write."""
    loaded, (lname, payload) = load(save_bundle(doc, name or doc.log.name,
                                                data))
    at.session_state["pending_project"] = dict(
        config=loaded.config, log_bytes=payload, log_name=lname,
        log_source=source, csv_columns=loaded.log.csv_columns)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at.session_state["saved_doc"]


@pytest.fixture(scope="module")
def a_then_b():
    at = _harness()
    a = _open(at, _rich("RefundProcess.csv"), CSV)
    b_doc = ProjectDoc(_rich("RefundProcess.csv").log, {
        "clock": "wall", "currency": "", "cost_model": None,
        "business_calendar": None, "filter_spec": []})
    b = _open(at, b_doc, CSV)
    return a, b


@pytest.mark.parametrize("field,expected", [
    ("cost_model", None), ("business_calendar", None), ("filter_spec", []),
    ("family_attrs", []), ("family_include_values", None),
    ("currency", ""), ("clock", "wall")])
def test_opening_b_replaces_what_a_set(a_then_b, field, expected):
    """B states no rates, calendar, renames or family: A's must not stay."""
    a, b = (d["config"] for d in a_then_b)
    assert a[field] != expected
    assert b[field] == expected


def test_an_immediate_resave_keeps_the_family_selection(a_then_b):
    """Saved before the Family view is opened, the value selection was
    written as null and an export lost the North restriction."""
    assert a_then_b[0]["config"]["family_include_values"] == [
        ["case:region", ["North"]]]


def test_an_upload_named_like_a_sample_stays_an_upload(a_then_b):
    """RefundProcess.csv is a bundled sample's name; these bytes are not
    the sample, so a settings-only resume must ask for the user's file."""
    assert a_then_b[0]["log"]["source"] == "upload"


def test_the_sample_itself_is_saved_as_a_sample():
    """The control: the bundled sample's own bytes stay a sample."""
    sample = ROOT / "web" / "samples" / "RefundProcess.csv"
    if not sample.exists():
        pytest.skip("bundled sample not present")
    doc = ProjectDoc(LogRef("sample", sample.name, "csv", "",
                            ["Case ID", "Activity", "Timestamp", "",
                             "Resource"]), {})
    saved = _open(_harness(), doc, sample.read_bytes(), source="sample")
    assert saved["log"]["source"] == "sample"


def test_the_rates_window_prices_with_a_dated_default():
    """Defaults of 10/h and, from January 2026, 50/h: two hours in March
    cost 100. The window kept only the undated default (20)."""
    from pm4py_ucm.algo.cost_model import CostModel
    doc = _rich()
    doc.config["cost_model"] = CostModel.from_csv(
        "kind,name,rate_per_hour,valid_from\n"
        "default,,10,\ndefault,,50,2026-01-01\n").to_dict()
    one = (b"case,step,end,worker,start\n"
           b"001,A,2026-03-02 12:00,River,2026-03-02 10:00\n")
    at = AppTest.from_file(str(APP), default_timeout=120)
    loaded, (name, payload) = load(save_bundle(doc, doc.log.name, one))
    at.session_state["pending_project"] = dict(
        config=loaded.config, log_bytes=payload, log_name=name,
        log_source="upload", csv_columns=loaded.log.csv_columns)
    at.run()
    assert not at.exception
    at.session_state["_cm_requested"] = True
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    checks = [e.value for e in at.info
              if "model prices the whole log" in e.value]
    assert len(checks) == 1, [e.value for e in at.info]
    assert "100.00" in checks[0], checks[0]
    assert any("50/h from 2026-01-01" in c.value for c in at.caption)


@pytest.mark.parametrize("ids", [["001", "002"], ["1999", "2026"]])
def test_the_app_keeps_case_ids_that_look_like_years(ids):
    """pm4py.format_dataframe parses every text column it can as dates."""
    from ucm_app import logdata
    csv = ("case,step,end\n" + "".join(
        f"{c},A,2026-03-0{i + 1} 12:00\n" for i, c in enumerate(ids))).encode()
    df = logdata._load_log_df(csv, "csv", ("case", "step", "end", "", ""),
                              f"years-{ids[0]}")
    assert sorted(df["case:concept:name"].astype(str)) == ids



# ---------------------------------------------------------------------------
# Third review (after PR #252)
# ---------------------------------------------------------------------------

def test_every_value_save_reads_directly_is_seeded_on_restore():
    """Save reads a few values straight from session state (the family's);
    each must be set when a project is opened, or an immediate re-save
    writes the default over the project's value. This guard lists them."""
    import re
    src = APP.read_text(encoding="utf-8")
    gather = src[src.index("_proj_values = {"):]
    gather = gather[:gather.index("_proj_doc = _sessions.ProjectDoc(")]
    read = set(re.findall(r'session_state\.get\(\s*"(cfg_[a-z_]+)"',
                          gather))
    # The restore is its own module since #314.
    restore = (APP.parent / "projects_restore.py").read_text(
        encoding="utf-8")
    restore = restore[restore.index("def _apply_project_config("):]
    restore = restore[:restore.index("\ndef ", 10)]
    seeded = set(re.findall(r'ss\["(cfg_[a-z_]+)"\]\s*=', restore))
    assert read, "the guard found nothing to check"
    assert read <= seeded, read - seeded


def test_an_immediate_resave_keeps_the_umbrella_option():
    doc = _rich()
    doc.config["family_dedup"] = True
    saved = _open(_harness(), doc, CSV)
    assert saved["config"]["family_dedup"] is True


def test_each_open_restores_its_own_dashboards():
    """Two projects on the same log: each open action gets its own id,
    which the dashboards' restore token is built from
    (``restore:<log>:<id>``). V7 never set it, so both shared one token
    and the browser bridge skipped the second write as already applied:
    the first project's dashboards were saved into the second. (The
    bridge itself needs a browser; this checks the token's input.)"""
    at = _harness()
    ids = []
    for currency in ("CAD", "EUR"):
        doc = _rich()
        doc.config["currency"] = currency
        _open(at, doc, CSV)
        ids.append(at.session_state["project_loaded_id"])
        at.run()                       # a plain rerun keeps the same id
        assert at.session_state["project_loaded_id"] == ids[-1]
    assert all(ids) and ids[0] != ids[1]
    # The token is made where a project is applied (#314).
    src = (APP.parent / "projects_restore.py").read_text(encoding="utf-8")
    assert "restore:{fh}:{st.session_state.get('project_loaded_id'" in src


def test_the_rates_window_shows_and_keeps_the_shipped_prices(tmp_path):
    """A shared bundle whose dates were shifted ships its prices (35). The
    window showed the shifted log re-priced (10), and Apply without an
    edit dropped the shipped prices."""
    import pandas as pd
    from pm4py_ucm.algo.cost_model import CostModel
    from pm4py_ucm.util.privacy import pseudonymise
    from sessions.privacy import pseudonymised_bundle
    from ucm_app import costwin
    df = pd.DataFrame({
        "case:concept:name": ["001"], "concept:name": ["A"],
        "org:resource": ["River"], "org:role": ["Team"],
        "start_timestamp": pd.to_datetime(["2026-03-02 11:00"]),
        "time:timestamp": pd.to_datetime(["2026-03-02 12:00"])})
    doc = ProjectDoc(LogRef("upload", "events.csv", "csv", "", COLS), {
        "currency": "CAD", "cost_model": CostModel(rows=[
            ["default", "", 10],
            ["resource", "River", 35, None, None, "2026-01-01"]]).to_dict()})
    anon, mapping = pseudonymise(df, time_shift=True)
    reopened, (name, data) = load(pseudonymised_bundle(
        doc, anon, mapping, "events.csv", original_log=df))
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["pending_project"] = dict(
        config=reopened.config, log_bytes=data, log_name=name,
        log_source="upload", csv_columns=reopened.log.csv_columns)
    at.run()
    at.session_state["_cm_requested"] = True
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    checks = [e.value for e in at.info
              if "model prices the whole log" in e.value]
    assert len(checks) == 1 and "35.00" in checks[0], checks
    at.button(key="cm_apply").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state[costwin.KEY].get("priced_in_log") is True


def test_the_app_keeps_performer_codes_apart():
    from ucm_app import logdata
    csv = (b"case,step,end,worker\n"
           b"a,A,2026-03-02 12:00,007\nb,A,2026-03-02 12:00,7\n")
    df = logdata._load_log_df(csv, "csv", ("case", "step", "end", "",
                                           "worker"), "codes-007")
    assert sorted(df["org:resource"].astype(str)) == ["007", "7"]


def test_the_compare_tab_names_a_side_with_few_cases():
    """#263. Two teams, one with two cases: under the figures the Compare
    tab says which side is small, with its number of cases, and says
    nothing about the other."""
    import pandas as pd
    t0 = pd.Timestamp("2026-03-02 09:00")
    rows = []
    for i, (team, hours) in enumerate([("X", 9), ("X", 11)] + [("Y", 2)] * 10):
        for act, at_h in (("Receive", 0), ("Decide", hours)):
            stamp = t0 + pd.Timedelta(days=i, hours=at_h)
            rows.append({"case": f"c{i}", "step": act, "team": team,
                         "end": stamp.strftime("%Y-%m-%d %H:%M")})
    data = pd.DataFrame(rows).to_csv(index=False).encode("utf-8")
    doc = ProjectDoc(
        LogRef("upload", "teams.csv", "csv", "",
               ["case", "step", "end", "", ""]),
        {"family_attrs": ["team"], "family_min_cases": 1,
         "active_view": "Family"})
    at = AppTest.from_file(str(APP), default_timeout=300)
    loaded, (name, payload) = load(save_bundle(doc, "teams.csv", data))
    at.session_state["pending_project"] = dict(
        config=loaded.config, log_bytes=payload, log_name=name,
        log_source="upload", csv_columns=loaded.log.csv_columns)
    at.run()
    at.run()                        # the resumed family is mined once
    assert not at.exception, [e.value for e in at.exception]
    at.session_state["family_tab"] = ":material/balance: Compare"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    notes = [c.value for c in at.caption if "a mean over fewer than" in c.value]
    assert len(notes) == 1, [c.value for c in at.caption][-12:]
    assert "**A** (X) has 2 cases" in notes[0]
    assert "(Y)" not in notes[0]


# ---- from the review of 65b4089 (2026-12-10) ---------------------------------

def test_a_case_id_under_another_columns_name_does_not_leave():
    """The case id sits in a column whose header reads ``org:resource``,
    and no resource is mapped. The loader kept that column as "canonical"
    and the export sent the original ids beside their pseudonyms."""
    import io

    import pandas as pd
    from ucm_app.filterwin import coerce_privacy
    from ucm_app.logdata import _export_check, _filtered_log_export
    raw = (b"org:resource,Step,Done,Score\n"
           b"1001,A,2026-03-02 12:00,7\n"
           b"2002,B,2026-03-02 13:00,8\n")
    cols = ("org:resource", "Step", "Done", "", "")
    spec = (("pseudonymise",
             coerce_privacy({"cases": True, "resources": False})),)
    _xes, csv_bytes, cases, _events = _filtered_log_export(
        raw, "csv", cols, spec, "qa-01")
    shared = pd.read_csv(io.BytesIO(csv_bytes))
    assert cases == 2
    assert list(shared["case:concept:name"]) == ["Case 1", "Case 2"]
    assert "org:resource" not in shared.columns, shared.to_dict("list")
    assert b"1001" not in csv_bytes and b"2002" not in csv_bytes
    assert list(shared["Score"]) == [7, 8]          # an unrelated measure
    report = _export_check(raw, "csv", cols, spec, "qa-01")
    assert set(report.columns["column"]) == set(shared.columns)


def test_a_column_mapped_to_a_role_it_is_named_for_stays():
    """The control: ``org:resource`` mapped as the resource is the
    resource, and stays."""
    from ucm_app.logdata import _filtered_log_df
    raw = (b"Ticket,Step,Done,org:resource\n"
           b"1001,A,2026-03-02 12:00,River\n"
           b"2002,B,2026-03-02 13:00,Sam\n")
    df = _filtered_log_df(raw, "csv",
                          ("Ticket", "Step", "Done", "", "org:resource"),
                          (), "qa-01b")
    assert list(df["org:resource"]) == ["River", "Sam"]
    assert "Ticket" not in df.columns


def test_the_bundles_check_lists_what_the_bundle_holds():
    """Prices frozen behind a date shift add a column to the bundle's log.
    The check listed the log before that column was added: it must list
    the columns of the file offered for download, no more and no fewer."""
    import io

    import pandas as pd
    from pm4py_ucm.algo.cost_model import CostModel
    from tests.parity import run as parity
    parity._patch_downloads()
    parity.DOWNLOADS.clear()
    raw = (b"case,step,end,worker,start\n"
           b"1001,A,2026-03-02 12:00,River,2026-03-02 10:00\n"
           b"2002,B,2026-03-02 13:00,Sam,2026-03-02 11:00\n")
    settings = {"cases": True, "resources": True, "time_shift": True}
    doc = ProjectDoc(
        LogRef("upload", "audit.csv", "csv", "",
               ["case", "step", "end", "", "worker", False, "start"]),
        {"cost_model": CostModel(rows=[["default", "", 10]]).to_dict(),
         "filter_spec": [["pseudonymise", list(settings.items())]]})
    at = _harness()
    _open(at, doc, raw)
    at.session_state["_export_check_on"] = True
    at.button(key="save_btn").click().run()
    assert not at.exception, [e.value for e in at.exception]
    _doc, (_name, payload) = load(parity.DOWNLOADS["save_bundle_dl"])
    actual = pd.read_csv(io.BytesIO(payload))
    assert "cost:model" in actual.columns
    tables = [f.value for f in at.dataframe
              if "Treatment" in f.value.columns]
    bundle_table = tables[0]
    assert set(bundle_table["Column"]) == set(actual.columns)
    cost_row = bundle_table.set_index("Column").loc["cost:model"]
    assert cost_row["Treatment"] == "kept (cost)"


# ---- the fact table the script keeps (#313, the Dashboards view) ----------------

def _facts_harness():
    """The app, with what it holds as ``_ft`` at the end of each run: the
    table's size, or nothing. The value of the run before is forgotten
    first, so that a run that computes none cannot pass for one that
    did."""
    source = f"""import runpy
import streamlit as st
st.session_state.pop('facts', None)
out = runpy.run_path({str(APP)!r})
if out.get('_ft') is not None:
    st.session_state['facts'] = (out['_ft'].n_cases, out['_ft'].log_name)
"""
    return AppTest.from_string(source, default_timeout=300)


def _cases(n, worker="River"):
    rows = ["case,step,end,worker,start"]
    for i in range(1, n + 1):
        for j, step in enumerate("AB"):
            rows.append(f"c{i:02d},{step},2026-03-02 1{j}:30,{worker},"
                        f"2026-03-02 1{j}:00")
    return ("\n".join(rows) + "\n").encode()


def _on_dashboards(at, name, data):
    doc = ProjectDoc(LogRef("upload", name, "csv", "", COLS),
                     {"active_view": "Dashboards"})
    loaded, (lname, payload) = load(save_bundle(doc, name, data))
    at.session_state["pending_project"] = dict(
        config=loaded.config, log_bytes=payload, log_name=lname,
        log_source="upload", csv_columns=loaded.log.csv_columns)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def test_the_fact_table_is_this_project_s_and_only_on_the_dashboards():
    """The Dashboards view returns its table and the script keeps it as
    ``_ft`` (the parity corpus reads it there). Two projects in one
    session: each run holds its own log's table; another view holds
    none, and computes none."""
    at = _facts_harness()
    _on_dashboards(at, "six.csv", _cases(6))
    assert at.session_state["view"] == "Dashboards"
    assert at.session_state["facts"] == (6, "six")
    _on_dashboards(at, "nine.csv", _cases(9, worker="Lake"))
    assert at.session_state["facts"] == (9, "nine")
    at.session_state["goto_view"] = "Model"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["view"] == "Model"
    assert "facts" not in at.session_state


def _pin_in_the_page(at):
    import json
    import re
    pages = [f.proto.srcdoc for f in at.get("iframe")
             if 'id="pm-data"' in f.proto.srcdoc]
    assert len(pages) == 1
    return json.loads(re.search(r'id="pm-data">(.*?)</script>', pages[0],
                                re.S).group(1))["pendingPin"]


@pytest.mark.parametrize("cases", [8, 12])
def test_a_pin_waiting_for_one_project_is_not_made_in_the_next(cases):
    """A widget pinned from the Model view waits in the session for the
    Dashboards page. It went on waiting through the opening of another
    project, whose page then made the widget (the review of #333), on
    another log (12 cases) and on the same one (8)."""
    at = _facts_harness()
    _on_dashboards(at, "a.csv", _cases(8))
    pin = {"id": "old", "dashboard": "Overview",
           "spec": {"id": "pin-old", "metric": "duration", "viz": "model",
                    "title": "Old model"}}
    at.session_state["pending_pin"] = pin
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    # An ordinary rerun still delivers it.
    assert _pin_in_the_page(at) == pin
    _on_dashboards(at, "b.csv", _cases(cases))
    assert _pin_in_the_page(at) is None
    assert "pending_pin" not in at.session_state


# ---- the Scenarios view (#313) --------------------------------------------------

def _on_view(at, view, name, data, **config):
    doc = ProjectDoc(LogRef("upload", name, "csv", "", COLS),
                     dict(config, active_view=view))
    loaded, (lname, payload) = load(save_bundle(doc, name, data))
    at.session_state["pending_project"] = dict(
        config=loaded.config, log_bytes=payload, log_name=lname,
        log_source="upload", csv_columns=loaded.log.csv_columns)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["view"] == view
    return at


def _two_variants(n, second="C"):
    rows = ["case,step,end,worker,start"]
    for i in range(1, n + 1):
        for j, step in enumerate(("A", "B") if i % 3 else ("A", second)):
            rows.append(f"c{i:02d},{step},2026-03-02 1{j}:30,River,"
                        f"2026-03-02 1{j}:00")
    return ("\n".join(rows) + "\n").encode()


def test_the_scenarios_view_synthesizes_on_the_log_it_is_handed():
    """The view left the script with its synthesis (#313). A result is
    kept with what it was computed from: another log in the same session
    shows none of the first one's scenarios."""
    at = _harness()
    _on_view(at, "Scenarios", "first.csv", _two_variants(9))
    assert "synth_result" not in at.session_state
    at.button(key="run_synth").click().run()
    assert not at.exception, [e.value for e in at.exception]
    first = at.session_state["synth_result"]
    assert first["n_sequence_variants"] == 2
    assert any(t.label.endswith("Simulation") for t in at.tabs)
    kept = at.session_state["synth_fp"]
    _on_view(at, "Scenarios", "second.csv", _two_variants(9, second="X"))
    # Nothing of the first log is shown, and its result is not this one's.
    assert not at.tabs
    assert "synth_result" not in at.session_state
    at.button(key="run_synth").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["synth_fp"] != kept


# ---- the Model view (#313) ------------------------------------------------------

def test_the_model_view_counts_what_the_filter_kept_of_the_log():
    """The view left the script; the mining did not. What the script
    hands over reaches the page: the counts read "kept / all" under a
    filter (the totals are the script's), the mapping is named, and a
    pin made here waits for the Dashboards page."""
    at = _harness()
    _on_view(at, "Model", "nine.csv", _two_variants(9),
             filter_spec=[["variant_ranks", [1, 1]]])
    counts = [m.value for m in at.markdown if "variants" in m.value
              and "activities" in m.value]
    assert len(counts) == 1
    assert "**2 / 3** activities" in counts[0]
    assert "**6 / 9** cases" in counts[0]
    assert "**12 / 18** events" in counts[0]
    assert any("Read from — case: `case`" in c.value for c in at.caption)
    keys = {b.key for b in at.button}
    assert {"model_bpmn_prepare", "model_png_prepare", "pin_go"} <= keys
    at.button(key="pin_go").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["pending_pin"]["spec"]["viz"] == "model"


@pytest.mark.parametrize("choice", ["off", "auto"])
def test_the_synthesis_is_handed_the_decomposition_in_force(monkeypatch,
                                                           choice):
    """Scenarios are attached to a model built as the Model view's is:
    cut into maps the same way, or not at all (#338; the check that reads
    the source is on the deployed V6 file). The synthesis is watched, not
    its source read."""
    from ucm_app import scenarios_ui
    real, seen = scenarios_ui._synthesize, []

    def watched(*args, **kwargs):
        seen.append(args[8])                 # decomposition_spec
        return real(*args, **kwargs)

    monkeypatch.setattr(scenarios_ui, "_synthesize", watched)
    at = _harness()
    _on_view(at, "Scenarios", "nine.csv", _two_variants(9),
             decomposition=("off" if choice == "off"
                            else [["max_leaves_per_map", "auto"]]))
    in_force = at.session_state["applied_decomp"]
    assert (in_force == "off") is (choice == "off")
    at.button(key="run_synth").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert seen == [in_force]
    assert at.session_state["synth_result"]["n_maps"] >= 1



def test_a_project_s_cost_overlay_survives_opening():
    """Found making the 0.10.0 screenshots: the rail dropped the cost
    metrics whenever it saw no cost columns, including in the run where
    the log is not read yet, so a project saved with a cost overlay came
    back without it."""
    data = (b"case,step,end,worker,start,cost\n"
            b"001,A,2026-03-02 12:00,River,2026-03-02 10:00,5\n"
            b"001,B,2026-03-02 14:00,Lake,2026-03-02 13:00,7\n"
            b"002,A,2026-03-03 12:00,River,2026-03-03 10:00,4\n"
            b"002,B,2026-03-03 15:00,Lake,2026-03-03 13:00,9\n")
    doc = ProjectDoc(LogRef("upload", "priced.csv", "csv", "", COLS), {
        "cost_columns": ["cost"], "overlay_nodes": ["cost_median"],
        "overlay_edges": ["traversal_frequency"]})
    at = _harness()
    loaded, (lname, payload) = load(save_bundle(doc, "priced.csv", data))
    at.session_state["pending_project"] = dict(
        config=loaded.config, log_bytes=payload, log_name=lname,
        log_source="upload", csv_columns=loaded.log.csv_columns)
    # The Open window's choice: the next run draws the page with the log
    # held aside (app.py, "Opening a log, in two steps"), then it is read.
    at.session_state["_opening"] = lname
    at.run()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["saved_doc"]["config"]["overlay_nodes"] == [
        "cost_median"]
