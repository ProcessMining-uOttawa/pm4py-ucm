"""No original case ID or resource name leaves a pseudonymised session
(#186): every export made from it — the .jucm, BPMN, the family HTML report,
the hand-over network, the variants report, the dashboards' payload (what
the browser and an LLM brief see), the bundle and the Python script — is
searched for them."""
import io
import json
import sys
import tempfile
import zipfile
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "web"))

from ucm_app import filterwin as fw  # noqa: E402  (no streamlit)

_CLAIMS = ROOT / "web" / "samples" / "ClaimsPaymentLog.zip"
pytestmark = pytest.mark.skipif(not _CLAIMS.exists(),
                                reason="bundled sample not present")


def _claims():
    import pm4py
    with zipfile.ZipFile(_CLAIMS) as zf:
        name = next(n for n in zf.namelist() if n.endswith(".xes"))
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "log.xes"
            p.write_bytes(zf.read(name))
            df = pm4py.convert_to_dataframe(pm4py.read_xes(str(p)))
    # Distinctive case IDs (the sample numbers its claims 1, 2, …, which
    # any file contains): a leak is then a plain substring.
    df["case:concept:name"] = "CLAIM-" + df["case:concept:name"].astype(str)
    return df


@pytest.fixture(scope="module")
def session(tmp_path_factory):
    from tests.test_filter_window import _pipelines
    out = tmp_path_factory.mktemp("leaks")
    raw = _claims()
    committed = {"attr_expr": 'attr("Broker") == "Direct"',
                 "time_from": "2022-10-01 00:00:00",
                 "time_to": "2023-03-31 23:59:59",
                 "time_mode": "traces_intersecting"}
    from pm4py_ucm.util.privacy import pseudonymise
    priv = fw.coerce_privacy({"cases": True, "resources": True,
                              "time_shift": True, "case_jitter": 4,
                              "seed": 123,
                              "attributes": {"Broker": "pseudonymise"}})
    mapping = pseudonymise(raw, **fw.privacy_kwargs(priv))[1]
    filters = fw.carry_filters(committed, None, mapping)
    filters["pseudonymise"] = priv
    spec = fw.build_spec(None, None, None, filters)
    apply_app = _pipelines()[0]
    log = apply_app(raw, spec)
    # The model, family and hand-over exports run on a slice: a leak shows
    # on 300 cases as well as on 5,600, in a fraction of the time.
    first = sorted(log["case:concept:name"].unique(),
                   key=lambda c: int(c.split()[1]))[:300]
    small = log[log["case:concept:name"].isin(first)]
    return {"raw": raw, "log": log, "small": small, "spec": spec,
            "filters": filters, "mapping": mapping, "out": out}


def _assert_clean(text: str, raw, what: str):
    assert "CLAIM-" not in text, f"an original case ID in {what}"
    leaked = [r for r in set(raw["org:resource"].dropna().astype(str))
              if r in text]
    assert not leaked, f"original resource names in {what}: {leaked[:3]}"


def test_the_filters_were_restated_in_pseudonyms(session):
    f = session["filters"]
    assert '"Broker ' in f["attr_expr"] and "Direct" not in f["attr_expr"]
    assert f["time_from"].startswith(("1999", "2000"))
    log = session["log"]
    assert 0 < log["case:concept:name"].nunique() < session["raw"][
        "case:concept:name"].nunique()
    assert log["case:concept:name"].str.startswith("Case ").all()


def test_model_exports_hold_no_original(session):
    import pm4py_ucm
    log, out, raw = session["small"], session["out"], session["raw"]
    ucm = pm4py_ucm.discover_ucm_inductive(
        log, parameters={"resource_attribute": "org:resource"})
    jucm = pm4py_ucm.write_ucm(ucm, str(out / "m.jucm"))
    bpmn = pm4py_ucm.write_bpmn(ucm, str(out / "m.bpmn"))
    for path in (jucm, bpmn):
        text = Path(path).read_text(encoding="utf-8", errors="replace")
        assert "Resource " in text or path.endswith(".bpmn")
        _assert_clean(text, raw, Path(path).name)


def test_family_report_and_handover_hold_no_original(session):
    import pm4py_ucm
    log, out, raw = session["small"], session["out"], session["raw"]
    fam = pm4py_ucm.discover_ucm_by_attribute(
        log, "Channel", return_family=True, min_cases=20)
    family = fam[1] if isinstance(fam, tuple) else fam
    rep = pm4py_ucm.write_family_report(family, str(out / "family.html"),
                                        images=False)
    _assert_clean(Path(rep).read_text(encoding="utf-8"), raw, "the report")
    net = pm4py_ucm.discover_handover(log, "org:resource", mode="trace")
    # The DOT source and hover text the SVG is drawn from (rendering it
    # adds nothing to the check and is slow with Graphviz on Windows).
    from pm4py_ucm.visualization.handover import handover_graph
    g = handover_graph(net, node_urls=True)
    text = g.source + json.dumps(getattr(g, "_pm_tips", {}), default=str)
    assert "Resource " in text
    _assert_clean(text, raw, "the hand-over network")


def test_dashboard_payload_holds_no_original(session):
    from pm4py_ucm.algo.dashboards.contract import build_fact_table
    table = build_fact_table(session["log"], log_name="claims")
    text = json.dumps(table.to_payload(), default=str)
    _assert_clean(text, session["raw"], "the dashboards payload")


def test_bundle_and_script_hold_no_original(session, tmp_path):
    from sessions import LogRef, ProjectDoc, generate_script
    from sessions.io import load
    from sessions.privacy import pseudonymised_bundle
    from tests.test_filter_window import _pipelines
    raw, spec = session["raw"], session["spec"]
    # A cost model and a calendar naming real performers, in every place a
    # project keeps them (the rates, the calendar, and the model's own copy
    # of the calendar, which leaked before the PR #251 follow-up).
    from pm4py_ucm.algo.cost_model import CostModel
    from pm4py_ucm.util.timing import BusinessCalendar
    who = str(raw["org:resource"].dropna().iloc[0])
    cal = BusinessCalendar(
        shifts={"Short": {"week": "Mon 11:00-12:00", "holidays": False}},
        assign=[("resource", who, "Short")]).to_dict()
    model = CostModel(rows=[["default", "", 10], ["resource", who, 35]],
                      working_hours=BusinessCalendar.from_dict(cal)).to_dict()
    model["hours"] = "calendar"
    doc = ProjectDoc(log=LogRef(source="upload", name="claims.xes",
                                kind="xes", sha256="abc"),
                     config={"filter_spec": [list(p) for p in spec],
                             "family_include_values": [["Broker", "Direct"]],
                             "cost_model": model, "business_calendar": cal})
    plog = _pipelines()[0](raw, (("pseudonymise",
                                  dict(spec)["pseudonymise"]),))
    data = pseudonymised_bundle(doc, plog, session["mapping"], "claims.xes",
                                original_log=raw)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for member in zf.namelist():
            _assert_clean(zf.read(member).decode("utf-8", "replace"), raw,
                          f"bundle member {member}")
    reopened, (name, log_bytes) = load(data)
    assert name == "claims-pseudonymised.csv"
    assert reopened.log.kind == "csv"
    saved = dict((k, v) for k, v in reopened.config["filter_spec"])
    assert "pseudonymise" not in saved                 # applied already
    assert saved["attr_expr"] == session["filters"]["attr_expr"]
    assert reopened.config["family_include_values"][0][1].startswith(
        "Broker ")
    assert reopened.config["cost_model"]["priced_in_log"]     # dates moved
    assert reopened.config["cost_model"]["working_hours"]["assign"][0][1] \
        .startswith("Resource ")
    # Reopened, the bundle's log and its filters give the session's log.
    back = pd.read_csv(io.BytesIO(log_bytes))
    back["time:timestamp"] = pd.to_datetime(back["time:timestamp"],
                                            format="ISO8601")
    back["start_timestamp"] = pd.to_datetime(back["start_timestamp"],
                                             format="ISO8601")
    again = _pipelines()[0](back, fw.build_spec(
        None, None, None, fw.coerce(saved)))
    assert sorted(again["case:concept:name"].unique()) == sorted(
        session["log"]["case:concept:name"].unique())

    # The script prices the ORIGINAL log, so a cost model or calendar naming
    # people is written into it with their real names (docs/privacy.md, In
    # the app). Everything else in it is checked: the project without them.
    plain = ProjectDoc(log=doc.log, config={
        k: v for k, v in doc.config.items()
        if k not in ("cost_model", "business_calendar")})
    script = generate_script(plain, out_dir=str(tmp_path / "o"))
    _assert_clean(script, raw, "the Python script")
    assert "Direct" not in script.split("FILTER_SPEC", 1)[1][:4000]


def test_the_exported_script_pseudonymises_as_the_app_does(session):
    from tests.test_filter_window import _pipelines
    app, export = _pipelines()
    raw, spec = session["raw"], session["spec"]
    a, b = app(raw, spec), export(raw, spec)
    assert list(a["case:concept:name"]) == list(b["case:concept:name"])
    assert list(a["org:resource"]) == list(b["org:resource"])
    assert (a["time:timestamp"].to_numpy()
            == b["time:timestamp"].to_numpy()).all()


def test_a_shared_bundle_does_not_link_old_and_new_names():
    """The renamed activities (#382): the log has the new names, and the list
    that gives the old ones beside them stays here."""
    import io
    import zipfile

    import pandas as pd

    from pm4py_ucm.project.filters import apply_log_filters, as_hashable
    from pm4py_ucm.project.io import loads
    from pm4py_ucm.project.privacy import pseudonymised_bundle
    from pm4py_ucm.project.schema import LogRef, ProjectDoc
    from pm4py_ucm.util.privacy import pseudonymise
    rows = [{"case:concept:name": f"c{c}", "concept:name": a,
             "time:timestamp": pd.Timestamp("2024-01-01", tz="UTC")
             + pd.Timedelta(days=c, hours=i), "org:resource": "Zoe"}
            for c in range(6) for i, a in enumerate(
                ("In", "Seen by Dr SECRET", "Out" if c % 3 else "Phone"))]
    log = pd.DataFrame(rows)
    step = [["cases", True], ["resources", True]]
    # A chain: each name is replaced once.
    renames = [["In", "Out"], ["Out", "End"],
               ["Seen by Dr SECRET", "Review"]]
    spec = [["exclude_activities", ["Out"]], ["pseudonymise", step],
            ["rename_map", renames],
            ["variant_cap", [1, 1, [["pseudonymise", step],
                                    ["rename_map", renames]]]]]
    doc = ProjectDoc(config={
        "filter_spec": spec, "cost_model": {
            "source": "model", "rows": [["activity", "Review", None, 7,
                                         None, None]]}},
        log=LogRef("upload", "l.csv", "csv", ""))
    shared, mapping = pseudonymise(log, cases=True, resources=True)
    data = pseudonymised_bundle(doc, shared, mapping, "l.csv",
                                original_log=log)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        files = {n: z.read(n) for n in z.namelist()}
    assert not any(b"SECRET" in d or b"rename_map" in d
                   for d in files.values())
    new = loads(next(d for n, d in files.items() if n.endswith(".json")))
    table = next(d for n, d in files.items() if n.endswith(".csv"))
    read = pd.read_csv(io.BytesIO(table), parse_dates=["time:timestamp"])
    assert set(read["concept:name"]) == {"Out", "Review", "End", "Phone"}
    before = apply_log_filters(log, as_hashable(spec))
    after = apply_log_filters(read, as_hashable(new.config["filter_spec"]))
    assert list(before["concept:name"]) == list(after["concept:name"])
    assert len(after) and "Out" not in set(after["concept:name"])


def test_a_typed_transition_is_not_kept():
    """Only the transitions of the XES standard are: any other is a text that
    someone typed (#382)."""
    import pandas as pd

    from pm4py_ucm.util.privacy import export_check, pseudonymise
    said = ["complete", "START", "Checked by Dr SECRET", None, "",
            "Checked by Dr SECRET", "SECRET 2"]
    log = pd.DataFrame({
        "case:concept:name": [str(i) for i in range(7)], "concept:name": "A",
        "time:timestamp": pd.date_range("2024-01-01", periods=7, tz="UTC"),
        "lifecycle:transition": said})
    for index in (range(7), [0] * 7):      # also when rows share a label
        out, mapping = pseudonymise(log.set_axis(index), resources=False)
        assert list(out["lifecycle:transition"].fillna("-")) == [
            "complete", "START", "lifecycle:transition 1", "-", "",
            "lifecycle:transition 1", "lifecycle:transition 2"]
    assert set(mapping[mapping.column == "lifecycle:transition"].original
               ) == {"Checked by Dr SECRET", "SECRET 2"}
    table = export_check(out, {"cases": True}).columns
    assert "standard ones kept" in set(table["treatment"])
