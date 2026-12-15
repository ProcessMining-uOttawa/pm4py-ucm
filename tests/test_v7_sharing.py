"""What a saved project carries, and what one project leaves to the next
(Streamlit's test harness; the release review of 15 December 2026).

Each test is two things that are right one by one and wrong together: a
log protected and a dashboard that names a performer; one project opened
after another on the same bytes; a file prepared under one column mapping
and offered under another. The bundle is read as the recipient gets it,
every member of it, and the session as the next project finds it.

Needs Streamlit and the app's requirements: CI runs this file in the
``v7-app`` job.
"""
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

st = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from test_v7_projects import (  # noqa: E402
    APP, COLS, LogRef, ProjectDoc, _harness, _open)
from tests.parity import run as parity  # noqa: E402

#: Twelve cases of two activities by River, six in the North and six in
#: the South.
DATA = ("case,step,end,worker,start,team\n" + "".join(
    f'C{i},{a},2026-03-02 {h}:30,River,2026-03-02 {h}:00,'
    f'{"North" if i < 6 else "South"}\n'
    for i in range(12) for h, a in enumerate("AB", 10))).encode()
PROTECT = [["pseudonymise", [["cases", True], ["resources", True]]]]


def _doc(**config):
    return ProjectDoc(LogRef("upload", "sample.csv", "csv", "", COLS), config)


def _bundle(at):
    """The bundle the Save window offers, as the recipient gets it: every
    member, by name."""
    parity._patch_downloads()
    parity.DOWNLOADS.clear()
    at.button(key="save_btn").click().run()
    assert not at.exception, [e.value for e in at.exception]
    archive = zipfile.ZipFile(io.BytesIO(parity.DOWNLOADS["save_bundle_dl"]))
    return {name: archive.read(name) for name in archive.namelist()}


def _nowhere(members, *markers):
    return [(name, marker) for name, data in members.items()
            for marker in markers if marker.encode() in data]


# ---- a protected bundle: every member, not only its log --------------------------

def test_a_protected_bundle_carries_no_dashboard():
    """A dashboard's filter names a performer of the original log. The
    bundle's log was protected and its ``project.json`` still said
    *River*, in a filter that matched nothing any more. Dashboards are
    left out of a protected bundle, said before the download, and stay
    with the sender."""
    from sessions.dashboards import wrap_registry
    at = _harness()
    project = _doc(filter_spec=PROTECT)
    project.dashboards = wrap_registry({"active": "d", "dashboards": [{
        "id": "d", "name": "Work",
        "filters": [{"field": "resource", "op": "is", "value": "River"}],
        "specs": [{"id": "w", "viz": "kpi", "metric": "duration",
                   "agg": "avg"}]}]})
    _open(at, project, DATA)
    at.session_state["dashboards_snapshot"] = project.dashboards
    members = _bundle(at)
    assert not _nowhere(members, "River")
    assert "dashboards" not in json.loads(members["project.json"])
    said = [c.value for c in at.caption if "Left out of this bundle" in c.value]
    assert len(said) == 1 and "your 1 dashboard " in said[0]
    # The sender's own are untouched.
    kept = at.session_state["dashboards_snapshot"]["registry"]["dashboards"]
    assert kept[0]["filters"][0]["value"] == "River"


def test_an_ordinary_bundle_keeps_its_dashboards():
    from sessions.dashboards import wrap_registry
    at = _harness()
    project = _doc()
    project.dashboards = wrap_registry({"active": "d", "dashboards": [{
        "id": "d", "name": "Work", "filters": [],
        "specs": [{"id": "w", "viz": "kpi", "metric": "duration",
                   "agg": "avg"}]}]})
    _open(at, project, DATA)
    at.session_state["dashboards_snapshot"] = project.dashboards
    saved = json.loads(_bundle(at)["project.json"])
    assert saved["dashboards"]["registry"]["dashboards"][0]["name"] == "Work"
    assert not [c for c in at.caption if "Left out of this bundle" in c.value]


def test_a_protected_bundle_names_no_one_the_log_does_not_hold():
    """A rate sheet shared by a team, a shift for someone who has left:
    names that match no one in the log were not translated, and travelled
    as they were. They are left out of the bundle, and counted for the
    sender."""
    from pm4py_ucm.algo.cost_model import CostModel
    from pm4py_ucm.util.timing import BusinessCalendar
    at = _harness()
    model = CostModel(rows=[["resource", "River", 9],
                            ["resource", "AbsentName", 10]]).to_dict()
    calendar = BusinessCalendar(
        week={0: "09:00-17:00"},
        shifts={"Short": {"week": "Mon 10:00-11:00"}},
        assign=[("resource", "River", "Short"),
                ("resource", "UnusedPerson", "Short")]).to_dict()
    _open(at, _doc(cost_model=model, business_calendar=calendar,
                   filter_spec=PROTECT), DATA)
    members = _bundle(at)
    assert not _nowhere(members, "River", "AbsentName", "UnusedPerson")
    said = [c.value for c in at.caption if "Left out of this bundle" in c.value]
    assert len(said) == 1 and "2 stored references" in said[0]
    # River's own rate and shift are there, under the pseudonym.
    saved = json.loads(members["project.json"])["config"]
    assert [r[:3] for r in saved["cost_model"]["rows"]] == [
        ["resource", "Resource 1", 9]]
    assert [list(a) for a in saved["business_calendar"]["assign"]] == [
        ["resource", "Resource 1", "Short"]]


def test_a_role_that_is_kept_keeps_its_rate():
    """The other side: roles are not protected here, so a rate for a role
    travels under the role's own name, in the log or not."""
    from pm4py_ucm.algo.cost_model import CostModel
    at = _harness()
    model = CostModel(rows=[["role", "TeamOne", 5],
                            ["resource", "River", 9]]).to_dict()
    _open(at, _doc(cost_model=model, filter_spec=[["pseudonymise", [
        ["cases", True], ["resources", True], ["roles", False]]]]), DATA)
    members = _bundle(at)
    assert not _nowhere(members, "River")
    assert b"TeamOne" in members["project.json"]
    assert b"Resource 1" in members["project.json"]


def test_a_protected_bundle_s_permissions_name_pseudonyms():
    """The authorisation check's permissions (#349) name people as the
    rates do: River's travels under the pseudonym, a permission for
    someone the log does not hold is left out and counted, and a role
    the step keeps keeps its name."""
    at = _harness()
    perms = {"rows": [["A", "resource", "River"],
                      ["B", "resource", "AbsentPerm"],
                      ["B", "role", "TeamOne"]]}
    _open(at, _doc(permissions=perms, filter_spec=PROTECT), DATA)
    members = _bundle(at)
    assert not _nowhere(members, "River", "AbsentPerm")
    said = [c.value for c in at.caption if "Left out of this bundle" in c.value]
    assert len(said) == 1 and "1 stored reference " in said[0]
    told = [c.value for c in at.caption if "permission row" in c.value]
    assert len(told) == 1 and "activities stay checked" in told[0]
    saved = json.loads(members["project.json"])["config"]
    assert saved["permissions"]["rows"] == [
        ["A", "resource", "Resource 1", True], ["B", "role", "TeamOne", True]]
    # B keeps its coverage, and the recipient is told one row went.
    assert saved["permissions"]["checked"] == ["A", "B"]
    assert saved["permissions"]["left_out"] == 1
    # The sender's own are untouched.
    assert at.session_state["cfg_permissions"] == perms


# ---- one project after another ---------------------------------------------------

FAMILY = dict(active_view="Family", family_attrs=["team"], family_min_cases=1)


def test_a_project_without_a_restriction_mines_every_value():
    """The same bytes, first as a project that keeps the North only, then
    as one that names no value: the second mined the North only. The
    Family view's pickers were live widgets, and a live widget wins over
    what a restore seeds."""
    at = _harness()
    for chosen, cases in (([["team", ["North"]]], 6), (None, 12)):
        _open(at, _doc(**FAMILY, family_include_values=chosen), DATA)
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        assert at.session_state["family_result"]["stats"].covered_cases \
            == cases


def test_each_project_mines_the_values_it_names():
    at = _harness()
    for label in ("North", "South"):
        _open(at, _doc(**FAMILY, family_include_values=[["team", [label]]]),
              DATA)
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        cells = at.session_state["family_result"]["stats"].cells
        assert [c.label for c in cells] == [label]


def test_each_project_splits_on_the_attribute_it_names():
    data = (DATA.replace(b",team\n", b",team,area\n")
            .replace(b",North\n", b",North,A1\n")
            .replace(b",South\n", b",South,A2\n"))
    at = _harness()
    for field in ("team", "area"):
        _open(at, _doc(active_view="Family", family_attrs=[field],
                       family_min_cases=1), data)
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        assert at.session_state["cfg_family_attrs"] == [field]
        assert at.session_state["saved_doc"]["config"]["family_attrs"] \
            == [field]


def _xes() -> bytes:
    traces = "".join(
        f'<trace><string key="concept:name" value="c{i}"/><event>'
        '<string key="concept:name" value="A"/>'
        '<date key="time:timestamp" value="2026-08-01T10:00:00.000+00:00"/>'
        '<string key="org:resource" value="Amy"/></event></trace>'
        for i in range(5))
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<log xmlns="http://www.xes-standard.org/">' + traces
            + "</log>").encode()


def test_another_log_saves_nothing_of_the_family_before():
    """A family restricted to the North, then an unrelated log taken from
    the Open window: its bundle still said *team* and *North*."""
    from ucm_app import filterwin as fw
    at = AppTest.from_string(f"""import runpy
import streamlit as st
out = runpy.run_path({str(APP)!r})
if out.get('_proj_doc'):
    st.session_state['saved_doc'] = out['_proj_doc'].to_dict()


def take():
    out['_accept_log_bytes']('second.xes', st.session_state['incoming'])


st.button('Take the log', key='test_take', on_click=take)
""", default_timeout=180)
    _open(at, _doc(**FAMILY, family_include_values=[["team", ["North"]]]),
          DATA)
    at.run()
    assert at.session_state["family_result"]["stats"].covered_cases == 6
    at.session_state["goto_view"] = "Model"
    at.session_state["incoming"] = _xes()
    at.button(key="test_take").click().run()
    assert at.session_state["log_name"] == "second.xes"
    at.session_state[fw.COMMITTED] = {
        "pseudonymise": fw.coerce_privacy(dict(fw.PRIVACY_DEFAULTS))}
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    members = _bundle(at)
    assert not _nowhere(members, "North", "team")


def test_the_same_content_under_another_name_is_saved_under_that_name():
    """Identical bytes opened as ``sensitive-source.csv`` and then as
    ``neutral.csv``: the second project was saved under the first name."""
    at = _harness()
    first = _open(at, _doc(), DATA, name="sensitive-source.csv")
    second = _open(at, _doc(), DATA, name="neutral.csv")
    assert first["log"]["name"] == "sensitive-source.csv"
    assert second["log"]["name"] == "neutral.csv"
    assert at.session_state["log_name"] == "neutral.csv"


def test_a_threshold_follows_its_project():
    """A control: this one always held."""
    at = _harness()
    for threshold in (1, 7):
        _open(at, _doc(**dict(FAMILY, family_min_cases=threshold)), DATA)
        at.run()
        assert at.session_state["saved_doc"]["config"]["family_min_cases"] \
            == threshold


# ---- a file prepared under one mapping, offered under another --------------------

def test_a_prepared_log_is_for_the_mapping_it_was_prepared_under():
    """*Prepare XES and CSV* keeps what it built for the window's next
    draw. It was kept by the log's bytes and its filter: the same bytes
    read with another case column were offered the first reading's files,
    in which that column was an ordinary attribute, written as it was.
    Read here through the key the window keeps the files under."""
    import ast
    source = (APP.parent / "projects_ui.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    export = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                  and n.name == "_save_log_export")
    text = ast.unparse(export)
    # One identity for what is kept and for what the serialiser is given.
    assert "_arg_fingerprint(ss['log_hash'], ss['log_kind'], " \
           "_save_ctx.get('csv_columns'), spec, dropped)" in text
    serialise = next(n for n in ast.walk(export) if isinstance(n, ast.Call)
                     and isinstance(n.func, ast.Name)
                     and n.func.id == "_filtered_log_export")
    given = [ast.unparse(a) for a in serialise.args]
    for part in ("ss['log_kind']", "_save_ctx.get('csv_columns')", "spec",
                 "ss['log_hash']", "dropped"):
        assert part in given, part


def test_another_mapping_is_not_offered_the_files_of_the_first():
    """The same in the app: two projects on the same bytes, one reading
    ``key`` as the case and one reading ``Ticket``, both protecting the
    cases. After the first prepared its files, the second is asked to
    prepare its own."""
    rows = ["key,Ticket,step,end,worker,start"]
    for i in range(6):
        for h, step in enumerate("AB", 10):
            rows.append(f"K{i},PRIVATE{i},{step},2026-03-02 {h}:30,River,"
                        f"2026-03-02 {h}:00")
    data = ("\n".join(rows) + "\n").encode()

    def project(case):
        return ProjectDoc(LogRef("upload", "tickets.csv", "csv", "", [
            case, "step", "end", "", "worker", False, "start"]),
            {"filter_spec": PROTECT})

    def kept(at):
        return sorted(k for k in ("logexp_prepare", "logexp_xes",
                                  "logexp_csv")
                      if any(b.key == k for b in at.button)
                      or any(getattr(d, "key", None) == k
                             for d in at.get("download_button")))

    def prepared(at):
        return [k for k in at.session_state.filtered_state
                if k.startswith("logexp::")] if hasattr(
            at.session_state, "filtered_state") else None

    at = _harness()
    _open(at, project("key"), data)
    at.button(key="save_btn").click().run()
    assert kept(at) == ["logexp_prepare"]
    # The click prepares the files, then asks for a rerun of the window
    # alone, which the harness cannot do: the files are kept before that.
    at.button(key="logexp_prepare").click().run()
    # A second project on the same bytes, in a session that holds the
    # first one's files (a new harness session: this one keeps a copy of
    # the window it could not rerun).
    held = {k: at.session_state[k] for k in (prepared(at) or [])}
    again = _harness()
    for key, value in held.items():
        again.session_state[key] = value
    _open(again, project("Ticket"), data)
    again.button(key="save_btn").click().run()
    assert not again.exception, [e.value for e in again.exception]
    assert kept(again) == ["logexp_prepare"]
    if prepared(at) is not None:
        assert len(held) == 1


# ---- after a protected log (the recheck of 15 December 2026) ---------------------

TAKE = f"""import runpy
import streamlit as st
out = runpy.run_path({str(APP)!r})
if out.get('_proj_doc'):
    st.session_state['saved_doc'] = out['_proj_doc'].to_dict()


def take():
    out['_accept_log_bytes'](*st.session_state.pop('incoming'))


st.button('Take the log', key='test_take', on_click=take)
"""


def _with_rates(**config):
    from pm4py_ucm.algo.cost_model import CostModel
    from pm4py_ucm.util.timing import BusinessCalendar
    model = CostModel(rows=[["resource", "River", 9],
                            ["resource", "AbsentName", 10]]).to_dict()
    calendar = BusinessCalendar(
        week={0: "09:00-17:00"},
        shifts={"Short": {"week": "Mon 10:00-11:00"}},
        assign=[("resource", "River", "Short"),
                ("resource", "UnusedPerson", "Short")]).to_dict()
    return _doc(cost_model=model, business_calendar=calendar, **config)


def _taken(at, name, data):
    at.session_state["incoming"] = (name, data)
    at.button(key="test_take").click().run()
    assert not at.exception, [e.value for e in at.exception]
    return at.session_state["saved_doc"]["config"]


def test_a_log_opened_after_a_protected_one_starts_without_its_rates():
    """The Save window advises working on the exported filtered log.
    Opened in the same session, that log's next project still carried
    the first one's rates and shifts, with every original name: the cost
    model and the calendar are the session's. After a protected log they
    are not carried over, and the page says so."""
    at = AppTest.from_string(TAKE, default_timeout=180)
    _open(at, _with_rates(filter_spec=PROTECT), DATA)
    config = _taken(at, "clean.xes", _xes())
    assert not config.get("cost_model") and not config.get(
        "business_calendar")
    said = [i.value for i in at.info if "not carried over" in i.value]
    assert len(said) == 1
    assert "the cost model and the business calendar" in said[0]
    members = _bundle(at)
    assert not _nowhere(members, "River", "AbsentName", "UnusedPerson")
    # Said once.
    at.run()
    assert not [i for i in at.info if "not carried over" in i.value]


def test_without_the_privacy_step_the_rates_follow_to_the_next_log():
    """The control: settings are kept from one log to the next, as they
    always were, when nothing was protected."""
    at = AppTest.from_string(TAKE, default_timeout=180)
    _open(at, _with_rates(), DATA)
    config = _taken(at, "other.xes", _xes())
    assert config.get("cost_model") and config.get("business_calendar")
    assert not [i for i in at.info if "not carried over" in i.value]


def test_a_project_opened_after_a_protected_log_keeps_its_own_rates():
    from pm4py_ucm.algo.cost_model import CostModel
    at = _harness()
    _open(at, _with_rates(filter_spec=PROTECT), DATA)
    own = CostModel(rows=[["resource", "Amy", 20]]).to_dict()
    saved = _open(at, ProjectDoc(LogRef("upload", "b.xes", "xes", "", None),
                                 {"cost_model": own}), _xes())
    assert [r[:3] for r in saved["config"]["cost_model"]["rows"]] == [
        ["resource", "Amy", 20]]
    assert not saved["config"].get("business_calendar")


def _page_key(at):
    import re
    pages = [f.proto.srcdoc for f in at.get("iframe")
             if 'id="pm-data"' in f.proto.srcdoc]
    assert len(pages) == 1
    return json.loads(re.search(r'id="pm-data">(.*?)</script>', pages[0],
                                re.S).group(1))["storageKey"]


def _a_board(value="Resource 1", key=None):
    from sessions.dashboards import wrap_registry
    boards = wrap_registry({"active": "d", "dashboards": [{
        "id": "d", "name": "Work",
        "filters": [{"field": "resource", "op": "is", "value": value}],
        "specs": [{"id": "w", "viz": "kpi", "metric": "duration",
                   "agg": "avg"}]}]})
    if key:
        boards["key"] = key
    return boards


def test_protected_data_has_a_set_of_dashboards_of_its_own():
    """Dashboards hold values typed against the data they were made on.
    With the privacy step on, the page keeps its dashboards under another
    key than the file's: the original set is not shown on pseudonyms,
    where a filter for *Resource 1* (a real name) selected the six cases
    of the person given that pseudonym. The view says which set this is;
    without the step the key is the file's hash, as it always was."""
    import hashlib
    fh = hashlib.sha256(DATA).hexdigest()[:16]
    at = _harness()
    _open(at, _doc(active_view="Dashboards"), DATA)
    assert _page_key(at) == fh
    assert not [i for i in at.info if "separate set" in i.value]
    _open(at, _doc(active_view="Dashboards", filter_spec=PROTECT), DATA)
    protected = _page_key(at)
    assert protected.startswith(fh + "-p")
    assert [i for i in at.info if "separate set" in i.value]
    _open(at, _doc(active_view="Dashboards"), DATA)
    assert _page_key(at) == fh


def _open_with_boards(at, project, data):
    """As ``_open``, with the project's dashboards, which the Open window
    hands over too."""
    from sessions.io import load, save_bundle
    loaded, (name, payload) = load(save_bundle(project, project.log.name,
                                               data))
    at.session_state["pending_project"] = dict(
        config=loaded.config, log_bytes=payload, log_name=name,
        log_source="upload", csv_columns=loaded.log.csv_columns,
        dashboards=loaded.dashboards)
    at.run()
    assert not at.exception, [e.value for e in at.exception]


def test_dashboards_made_on_other_data_are_not_restored_under_the_step():
    """A project with the privacy step on whose dashboards do not say
    they were made under it: they are left out, and the project's notes
    say so. The same dashboards marked as made on this protected data
    are restored."""
    at = _harness()
    project = _doc(active_view="Dashboards", filter_spec=PROTECT)
    project.dashboards = _a_board()
    _open_with_boards(at, project, DATA)
    assert "pending_dashboards" not in at.session_state
    assert any("dashboards were not restored" in n
               for n in at.session_state["project_notes"])
    key = _page_key(at)
    project.dashboards = _a_board(key=key)
    _open_with_boards(at, project, DATA)
    pending = at.session_state["pending_dashboards"]
    assert pending["storage_key"] == key
    assert not any("dashboards were not restored" in n
                   for n in at.session_state["project_notes"])


def test_without_the_step_a_project_s_dashboards_are_restored_as_before():
    import hashlib
    at = _harness()
    project = _doc(active_view="Dashboards")
    project.dashboards = _a_board()
    _open_with_boards(at, project, DATA)
    assert at.session_state["pending_dashboards"]["storage_key"] \
        == hashlib.sha256(DATA).hexdigest()[:16]
