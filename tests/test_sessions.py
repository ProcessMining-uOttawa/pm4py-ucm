"""Tests for the project save/share/resume core (``web/sessions``).

The package is Streamlit-free, so these run headless. ``web/`` is not on the
default path (it holds app scripts), so we add it here to import ``sessions``.
"""
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))

from sessions import (  # noqa: E402
    FORMAT,
    SCHEMA_VERSION,
    LogRef,
    ProjectDoc,
    ProjectError,
    dumps,
    load,
    loads,
    save_bundle,
    save_settings,
)
from sessions.bundle import read_bundle, write_bundle  # noqa: E402
from sessions.dashboards import (  # noqa: E402
    BRIDGE_VERSION,
    unwrap_registry,
    wrap_registry,
)


_REGISTRY = {
    "active": "d1",
    "dashboards": [
        {"id": "d1", "name": "Ops", "specs": [{"id": "w1"}], "filters": []},
        {"id": "d2", "name": "SLA", "specs": [], "filters": []},
    ],
}


def _doc(**over):
    base = dict(
        log=LogRef(source="upload", name="claims.xes", kind="xes",
                   sha256="abc123", csv_columns=None),
        config={"noise_threshold": 0.2, "notation": "ucm",
                "filter_spec": [["exclude_activities", ["Fix Bug"]]]},
        dashboards={"version": 1, "specs": [{"id": "d1"}]},
        app_version="0.7.0", created_utc="2026-07-18T00:00:00Z",
    )
    base.update(over)
    return ProjectDoc(**base)


def test_settings_round_trip_is_stable():
    doc = _doc()
    again = loads(dumps(doc))
    assert again.to_dict() == doc.to_dict()
    # And a second round is a fixed point.
    assert loads(dumps(again)).to_dict() == doc.to_dict()


def test_unknown_keys_are_preserved():
    raw = json.loads(dumps(_doc()))
    raw["future_top_level"] = {"x": 1}
    raw["config"]["future_setting"] = 42
    doc = ProjectDoc.from_dict(raw)
    out = doc.to_dict()
    assert out["future_top_level"] == {"x": 1}       # top-level preserved
    assert out["config"]["future_setting"] == 42     # unknown config preserved


def test_rejects_non_project_and_bad_json():
    with pytest.raises(ProjectError):
        loads(json.dumps({"hello": "world"}))          # no format marker
    with pytest.raises(ProjectError):
        loads("{not json")                              # malformed


def test_format_and_version_are_stamped():
    d = json.loads(dumps(_doc()))
    assert d["format"] == FORMAT
    assert d["schema_version"] == SCHEMA_VERSION


def test_bundle_round_trip():
    doc = _doc(log=LogRef("upload", "claims.xes", "xes", "h", None))
    payload = save_bundle(doc, "claims.xes", b"<xes>data</xes>")
    assert payload[:2] == b"PK"                        # a zip
    got_doc, log = load(payload)
    assert log is not None
    name, data = log
    assert name == "claims.xes"
    assert data == b"<xes>data</xes>"
    assert got_doc.to_dict() == doc.to_dict()


def test_load_autodetects_settings_vs_bundle():
    doc = _doc()
    got, log = load(save_settings(doc))
    assert log is None                                  # settings-only
    assert got.to_dict() == doc.to_dict()


def test_bundle_rejects_non_zip_and_missing_project():
    with pytest.raises(ProjectError):
        read_bundle(b"not a zip")
    # A zip without project.json.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("log/x.xes", b"data")
    with pytest.raises(ProjectError):
        read_bundle(buf.getvalue())


def test_bundle_rejects_zip_slip():
    good = save_bundle(_doc(), "x.xes", b"d")
    # Tamper: add a traversal member under log/.
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(good)) as src, \
            zipfile.ZipFile(buf, "w") as dst:
        for info in src.infolist():
            if info.filename == "log/x.xes":
                dst.writestr("log/../../evil.xes", src.read(info))
            else:
                dst.writestr(info, src.read(info))
    with pytest.raises(ProjectError):
        read_bundle(buf.getvalue())


def test_future_schema_version_still_loads():
    raw = json.loads(dumps(_doc()))
    raw["schema_version"] = SCHEMA_VERSION + 5          # from a newer app
    raw["config"]["brand_new"] = "keep me"
    doc = ProjectDoc.from_dict(raw)                     # must not raise
    assert doc.to_dict()["config"]["brand_new"] == "keep me"


# -- dashboards bridge envelope (docs/sessions.md §11) ---------------------

def test_dashboards_wrap_unwrap_round_trip():
    payload = wrap_registry(_REGISTRY)
    assert payload == {"version": BRIDGE_VERSION, "registry": _REGISTRY}
    assert unwrap_registry(payload) == _REGISTRY


def test_dashboards_wrap_empty_is_none():
    # Nothing to save → omit dashboards entirely.
    assert wrap_registry(None) is None
    assert wrap_registry({}) is None
    assert wrap_registry({"active": "d1", "dashboards": []}) is None


def test_dashboards_unwrap_is_tolerant():
    # A bare registry (no envelope) still restores — forward/legacy compat.
    assert unwrap_registry(_REGISTRY) == _REGISTRY
    # Junk / unusable payloads restore nothing rather than raising.
    assert unwrap_registry(None) is None
    assert unwrap_registry({"version": 99}) is None
    assert unwrap_registry({"registry": {"dashboards": "nope"}}) is None


def test_heatmap_settings_survive_a_project_round_trip():
    # The heat-map on/off + scale are persisted like any other overlay setting.
    doc = _doc(config={"overlay_nodes": ["mean_time"],
                       "overlay_heatmap": True,
                       "overlay_heatmap_scope": "family"})
    back = loads(dumps(doc))
    assert back.config["overlay_heatmap"] is True
    assert back.config["overlay_heatmap_scope"] == "family"
    assert back.config["overlay_nodes"] == ["mean_time"]


def test_dashboards_survive_a_project_round_trip():
    doc = _doc(dashboards=wrap_registry(_REGISTRY))
    again = loads(dumps(doc))
    assert again.dashboards == {"version": BRIDGE_VERSION, "registry": _REGISTRY}
    assert unwrap_registry(again.dashboards) == _REGISTRY


def test_a_newer_schema_is_flagged_on_the_document_not_in_the_file():
    """Loading a file from a newer app used to plant ``_newer_schema`` in
    the document, where nothing read it and the next save wrote it out."""
    raw = json.loads(dumps(_doc()))
    assert ProjectDoc.from_dict(dict(raw)).from_newer_app is False

    raw["schema_version"] = SCHEMA_VERSION + 5
    doc = ProjectDoc.from_dict(dict(raw))
    assert doc.from_newer_app is True
    assert "_newer_schema" not in doc.to_dict()

    # A file an 0.9.0 app already wrote the stray key into loads clean.
    raw["_newer_schema"] = SCHEMA_VERSION + 5
    assert "_newer_schema" not in ProjectDoc.from_dict(dict(raw)).to_dict()


def test_v6_projects_are_refused_with_a_message():
    """Schema v1 is the V6 app's; V7 (schema v2) does not carry V6 projects
    across (#196) and says so instead of guessing."""
    from sessions.schema import UNSUPPORTED

    assert 1 in UNSUPPORTED
    raw = json.loads(dumps(_doc()))
    raw["schema_version"] = 1
    with pytest.raises(ProjectError, match="V6"):
        ProjectDoc.from_dict(raw)
    assert SCHEMA_VERSION == 2
    # No hosted address: the one that serves the 0.9 app today serves this
    # app after 0.10.0, and would send the reader back to where they are.
    assert "streamlit.app" not in UNSUPPORTED[1]
    assert "http" not in UNSUPPORTED[1]



# ---------------------------------------------------------------------------
# A shared bundle with shifted dates costs what the original did (PR #251
# follow-up). Pricing precedes privacy (metrics §11.4); once the dates are
# shifted, pricing again reads other dated rates, holidays and clock
# changes, so the bundle ships the prices.
# ---------------------------------------------------------------------------

def _priced_project():
    from pm4py_ucm.algo.cost_model import CostModel
    from pm4py_ucm.util.timing import BusinessCalendar
    cal = BusinessCalendar(
        week={0: "09:00-17:00"}, timezone="Europe/Paris",
        shifts={"Short": {"week": "Mon 11:00-12:00", "holidays": False}},
        assign=[("resource", "River", "Short")]).to_dict()
    model = CostModel(rows=[["default", "", 10],
                            ["resource", "River", 35, None, None,
                             "2026-01-01"]]).to_dict()
    model["hours"] = "calendar"
    return ProjectDoc(
        LogRef("upload", "cases.csv", "csv", "",
               ["case", "step", "end", "", "worker", False, "start"]),
        {"cost_model": model, "business_calendar": cal, "clock": "working",
         "filter_spec": [["rename_map", [["A", "Reviewed"]]]]})


def _one_event():
    import pandas as pd
    return pd.DataFrame({
        "case:concept:name": ["001"], "concept:name": ["A"],
        "org:resource": ["River"],
        "start_timestamp": pd.to_datetime(["2026-03-02 10:00"], utc=True),
        "time:timestamp": pd.to_datetime(["2026-03-02 12:00"], utc=True)})


@pytest.mark.parametrize("jitter", [0, 3])
def test_a_shared_bundle_with_shifted_dates_keeps_its_prices(tmp_path,
                                                             jitter):
    """10:00-12:00 UTC is 11:00-13:00 in Paris; River's shift covers one
    hour at 35 from 2026. Shifted by whole weeks (into another year) the
    same event read 10 when the bundle was reopened and run."""
    from pm4py_ucm.util.privacy import pseudonymise
    from sessions import generate_script
    from sessions.privacy import pseudonymised_bundle
    doc, df = _priced_project(), _one_event()
    anon, mapping = pseudonymise(df, time_shift=True, case_jitter=jitter,
                                 seed=1)
    assert anon["time:timestamp"].iloc[0].year != 2026 or jitter
    reopened, (name, payload) = load(pseudonymised_bundle(
        doc, anon, mapping, "cases.csv", original_log=df))
    path = tmp_path / name
    path.write_bytes(payload)
    ns = {"__name__": "pipeline"}
    exec(compile(generate_script(reopened), "g.py", "exec"), ns)  # noqa: S102
    out = ns["apply_log_filters"](ns["read_log"](path), ns["FILTER_SPEC"])
    assert out["cost:model"].tolist() == [35]
    assert out["concept:name"].tolist() == ["Reviewed"]
    assert "River" not in payload.decode("utf-8")
    assert "River" not in json.dumps(reopened.config)


def test_a_shifted_bundle_without_the_original_log_refuses():
    from pm4py_ucm.util.privacy import pseudonymise
    from sessions.privacy import pseudonymised_bundle
    anon, mapping = pseudonymise(_one_event(), time_shift=True)
    with pytest.raises(ValueError, match="original_log"):
        pseudonymised_bundle(_priced_project(), anon, mapping, "cases.csv")


def test_an_unshifted_bundle_prices_again():
    """Without a date shift nothing moves: the model prices the shared log
    itself (in pseudonyms), so editing its rates still works."""
    from pm4py_ucm.util.privacy import pseudonymise
    from sessions.privacy import pseudonymised_bundle
    anon, mapping = pseudonymise(_one_event())
    reopened, _ = load(pseudonymised_bundle(_priced_project(), anon,
                                            mapping, "cases.csv"))
    model = reopened.config["cost_model"]
    assert "priced_in_log" not in model
    assert model["rows"][1][1] == "Resource 1"



# ---------------------------------------------------------------------------
# Third review (after PR #252): what a shared bundle can still give away.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["csv", "xlsx", "parquet"])
@pytest.mark.parametrize("ids", [[804201, 804202], ["T-804201", "T-804202"]],
                         ids=["numeric", "text"])
def test_a_mapped_table_bundle_holds_no_original_case_id(kind, ids):
    """Map a column called Ticket to the case id: every member of the
    shared bundle is free of the original ids, in every table format
    (Excel and Parquet keep numbers as numbers), and an unrelated measure
    survives. The loader used to keep Ticket beside case:concept:name."""
    import zipfile
    import pandas as pd
    if kind == "xlsx":
        pytest.importorskip("openpyxl")
    if kind == "parquet":
        pytest.importorskip("pyarrow")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
    pytest.importorskip("streamlit")
    from ucm_app.logdata import _load_log_df
    from pm4py_ucm.util.privacy import pseudonymise
    from sessions.privacy import pseudonymised_bundle
    frame = pd.DataFrame({"Ticket": ids, "Action": ["A", "B"],
                          "Done": ["2026-03-02", "2026-03-03"],
                          "Amount": [12.5, 40.0]})
    stream = io.BytesIO()
    if kind == "xlsx":
        frame.to_excel(stream, index=False)
    elif kind == "parquet":
        frame.to_parquet(stream, index=False)
    else:
        stream.write(frame.to_csv(index=False).encode())
    cols = ("Ticket", "Action", "Done", "", "")
    df = _load_log_df(stream.getvalue(), kind, cols, f"{kind}-{ids[0]}")
    assert "Ticket" not in df.columns and "Action" not in df.columns
    anon, mapping = pseudonymise(df)
    doc = ProjectDoc(LogRef("upload", "intake." + kind, kind, "",
                            list(cols)), {})
    data = pseudonymised_bundle(doc, anon, mapping, doc.log.name,
                                original_log=df)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for member in zf.namelist():
            body = zf.read(member)
            assert str(ids[0]).encode() not in body, member
            assert str(ids[1]).encode() not in body, member
    _, (_, log) = load(data)
    shared = pd.read_csv(io.BytesIO(log))
    assert sorted(shared["case:concept:name"]) == ["Case 1", "Case 2"]
    assert sorted(shared["Amount"]) == [12.5, 40.0]


@pytest.mark.parametrize("selected", [["North Team"],
                                      ["North Team", "South Team"],
                                      "North Team"])
def test_a_family_selection_is_shared_in_pseudonyms(selected):
    """The app saves a list of labels per family axis; the translation
    looked the whole list up as one string and shipped the originals."""
    import pandas as pd
    from pm4py_ucm.util.privacy import pseudonymise
    from sessions.privacy import pseudonymised_bundle
    df = pd.DataFrame({
        "case:concept:name": ["1", "2"], "concept:name": ["A", "A"],
        "case:AgentTeam": ["North Team", "South Team"],
        "time:timestamp": pd.to_datetime(["2026-03-02", "2026-03-03"])})
    anon, mapping = pseudonymise(
        df, attributes={"case:AgentTeam": "pseudonymise"})
    doc = ProjectDoc(LogRef("upload", "e.csv", "csv", ""),
                     {"family_include_values": [["case:AgentTeam",
                                                 selected]]})
    saved, _ = load(pseudonymised_bundle(doc, anon, mapping, "e.csv"))
    got = saved.config["family_include_values"][0][1]
    names = dict(zip(df["case:AgentTeam"], anon["case:AgentTeam"]))
    want = ([names[v] for v in selected] if isinstance(selected, list)
            else names[selected])
    assert got == want
    assert "North" not in json.dumps(saved.config)
