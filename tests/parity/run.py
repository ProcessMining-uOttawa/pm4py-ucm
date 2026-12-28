"""The ways a project is computed, for the parity corpus (#265).

* :func:`run_app` — the V7 app itself, in Streamlit's test harness: the
  project is opened as the Open window opens it, and what the run computed
  is read from the app's own globals (the filtered log every view mines
  from, the mined ``.jucm``, the dashboards' fact table) and from its Save
  window (the bundle and the settings file it offers to download).
* resume — :func:`run_app` again, on the bundle the first run saved.
* :func:`run_script` — the Python pipeline generated from the document the
  app would save, executed in a subprocess against this checkout.
* :func:`run_server` — the MCP server (#164), on the project the app would
  save, through its own tools.

Each returns an :class:`Outputs`; ``tests/test_parity.py`` compares them.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "web") not in sys.path:
    sys.path.insert(0, str(ROOT / "web"))

APP = ROOT / "web" / "ucm_app" / "app.py"

#: What the Save window's download buttons were given, by widget key
#: (``save_bundle_dl``, ``save_settings_dl``): filled by the patch below
#: while an app run draws the window.
DOWNLOADS: Dict[str, Any] = {}

#: The app run under the harness; what it computed goes to session state.
_HARNESS = f"""import runpy
import streamlit as st
# Nothing of the run before: a run that stops early, or a view that no
# longer computes a value, must not pass for one that did.
for _key in ('p_doc', 'p_jucm', 'p_log', 'p_facts'):
    st.session_state.pop(_key, None)
out = runpy.run_path({str(APP)!r})
if out.get('_proj_doc') is not None:
    st.session_state['p_doc'] = out['_proj_doc'].to_dict()
if out.get('mined'):
    st.session_state['p_jucm'] = out['mined']['jucm']
    st.session_state['p_log'] = out['_filtered_log_df'](
        out['log_bytes'], out['log_kind'], out['csv_columns'],
        out['filter_spec'], out['file_hash'])
st.session_state['p_facts'] = out.get('_ft')
"""


@dataclass
class Outputs:
    """What one way of computing a project produced."""

    #: The project document's ``config`` (app: what Save would write).
    config: Dict[str, Any]
    #: The filtered log every view and export is computed from.
    log: Any
    #: The mined model's ``.jucm``, creation stamps neutralised.
    jucm: str
    #: The dashboards' fact table payload, when the fixture has dashboards.
    facts: Optional[Dict[str, Any]] = None
    #: The dashboards' targets, checked on that fact table.
    targets: Optional[List[Dict[str, Any]]] = None
    #: App only: the bundle and the settings file Save offers.
    bundle: Optional[bytes] = None
    settings: Optional[bytes] = None
    #: Script only: its source.
    source: str = ""
    extra: Dict[str, Any] = field(default_factory=dict)


def strip_stamps(jucm) -> str:
    """A ``.jucm`` without the exporter's wall-clock stamps, the only
    fields of a fresh export that differ between two runs."""
    text = jucm.decode("utf-8") if isinstance(jucm, bytes) else jucm
    return re.sub(r'(created|modified)="[^"]*"', r'\1="X"', text)


def _patch_downloads() -> None:
    from streamlit.delta_generator import DeltaGenerator
    if getattr(DeltaGenerator.download_button, "_parity", False):
        return
    real = DeltaGenerator.download_button

    def download_button(self, label, data=None, *args, **kwargs):
        key = kwargs.get("key")
        if key and isinstance(data, (bytes, str)):
            DOWNLOADS[key] = data
        return real(self, label, data, *args, **kwargs)
    download_button._parity = True
    DeltaGenerator.download_button = download_button
    # ``st.download_button`` was bound to the main container when
    # Streamlit was imported: the class patch does not reach it.
    import streamlit as st
    bound = st.download_button

    def st_download_button(label, data=None, *args, **kwargs):
        key = kwargs.get("key")
        if key and isinstance(data, (bytes, str)):
            DOWNLOADS[key] = data
        return bound(label, data, *args, **kwargs)
    st.download_button = st_download_button


def _targets(dashboards, table):
    from pm4py_ucm.algo.dashboards import check_targets
    rows, _worst = check_targets(dashboards, table)
    return json.loads(json.dumps(rows, default=str))


def run_app(doc, log_name: str, log_bytes: bytes, *, dashboards=None,
            save: bool = True, click: str = "",
            state: Optional[Dict[str, Any]] = None) -> Outputs:
    """Open ``doc`` on ``log_bytes`` in the app and return what it
    computed. ``dashboards`` (a list of dashboard definitions) are checked
    on the app's own fact table; the app must then open on its Dashboards
    view (``active_view``). ``click`` is the key of a button to press once
    the project is open, with ``state`` put in the session first."""
    from streamlit.testing.v1 import AppTest
    from sessions.io import load, save_bundle
    _patch_downloads()
    DOWNLOADS.clear()
    at = AppTest.from_string(_HARNESS, default_timeout=300)
    loaded, (name, payload) = load(save_bundle(doc, log_name, log_bytes))
    at.session_state["pending_project"] = dict(
        config=loaded.config, log_bytes=payload, log_name=name,
        log_source="upload", csv_columns=loaded.log.csv_columns)
    at.run()
    assert not at.exception, [str(e.value) for e in at.exception]
    if click:
        for key, value in (state or {}).items():
            at.session_state[key] = value
        at.button(key=click).click().run()
        assert not at.exception, [str(e.value) for e in at.exception]
    ss = at.session_state
    assert "p_jucm" in ss, "the app did not mine a model for this project"
    out = Outputs(config=ss["p_doc"]["config"], log=ss["p_log"],
                  jucm=strip_stamps(ss["p_jucm"]))
    out.extra["log_ref"] = ss["p_doc"]["log"]
    out.extra["metrics"] = {m.label: m.value for m in at.metric}
    for key in ("sim_a", "sim_b"):
        out.extra[key] = ss[key] if key in ss else None
    if dashboards:
        table = ss["p_facts"]
        assert table is not None, (
            "the app built no fact table: does the project open on the "
            "Dashboards view?")
        out.facts = json.loads(json.dumps(table.to_payload(), default=str))
        out.targets = _targets(dashboards, table)
    if save:
        ss["_save_requested"] = True
        at.run()
        assert not at.exception, [str(e.value) for e in at.exception]
        out.bundle = DOWNLOADS.get("save_bundle_dl")
        out.settings = DOWNLOADS.get("save_settings_dl")
        assert out.bundle and out.settings, sorted(DOWNLOADS)
    return out


def resume(bundle: bytes, *, dashboards=None) -> Outputs:
    """Open a saved bundle in a fresh app, as a colleague would."""
    from sessions.io import load
    doc, (name, payload) = load(bundle)
    out = run_app(doc, name, payload, dashboards=dashboards, save=False)
    out.extra["bundle_log_name"] = name
    out.extra["bundle_log"] = payload
    return out


def strip_overlay(jucm: str) -> str:
    """A ``.jucm`` without the figures shown on the model, which the server
    leaves out of the file, nor the places of its elements: the app makes
    room for these figures."""
    from xml.etree import ElementTree
    places = {"x", "y", "fx", "fy", "width", "height", "deltaX", "deltaY"}
    return "\n".join(
        f"{e.tag} {sorted((k, v) for k, v in e.attrib.items() if k not in places)}"
        for e in ElementTree.fromstring(jucm.encode("utf-8")).iter()
        if not (e.tag == "metadata"
                and e.get("name", "").lstrip("_").startswith("perf")))


def run_server(config: Dict[str, Any], log_ref: Dict[str, Any],
               log_bytes: bytes, workdir: Path) -> Outputs:
    """Open the project the app would save in the MCP server and discover
    its model."""
    import anyio
    from mcp import Client
    from pm4py_ucm.mcp.policy import Policy
    from pm4py_ucm.mcp.server import build_server
    from pm4py_ucm.mcp.store import Store
    from sessions import LogRef, ProjectDoc
    from sessions.io import save_settings
    ref = LogRef(**{k: log_ref.get(k) for k in (
        "source", "name", "kind", "sha256", "csv_columns")})
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / ref.name).write_bytes(log_bytes)
    (workdir / "p.ucmproj.json").write_bytes(
        save_settings(ProjectDoc(ref, dict(config))))
    store = Store()

    async def steps():
        app = build_server(Policy.create(workdir, allow="export-log"), store, wait_s=120)
        async with Client(app) as client:
            async def call(tool, **arguments):
                got = await client.call_tool(tool, arguments)
                assert not got.is_error, got.content
                return got.structured_content
            opened = await call("open_project", path="p.ucmproj.json",
                                log_path=ref.name)
            made = await call("discover_model", project=opened["project"])
            return opened, made
    opened, made = anyio.run(steps)
    result = store.result(made["result"])
    return Outputs(
        config=dict(result.settings), log=result.model.analysed.log,
        jucm=strip_stamps(result.model.jucm), extra={"opened": opened})


_DRIVER = """import json, runpy, sys
from pathlib import Path
here = Path(sys.argv[1])
ns = runpy.run_path(str(here / "pipeline.py"), run_name="pipeline")
ns["OUT_DIR"].mkdir(parents=True, exist_ok=True)
log = ns["read_log"](str(here / ns["DEFAULT_LOG"]))
log = ns["apply_log_filters"](log, ns["FILTER_SPEC"])
log.to_pickle(here / "log.pkl")
ucm = ns["run_model"](log)
if "run_dashboards" in ns and ns.get("DASHBOARDS"):
    from pm4py_ucm.algo.dashboards import check_targets
    table = ns["run_dashboards"](log, ucm)
    rows, _worst = check_targets(ns["DASHBOARDS"], table)
    (here / "facts.json").write_text(
        json.dumps(table.to_payload(), default=str), encoding="utf-8")
    (here / "targets.json").write_text(
        json.dumps(rows, default=str), encoding="utf-8")
"""


def run_script(config: Dict[str, Any], log_ref: Dict[str, Any],
               log_bytes: bytes, workdir: Path, *,
               dashboards=None) -> Outputs:
    """Generate the pipeline of the project the app would save, and run
    its own functions on the original log: the filtered log, the model
    and, with ``dashboards``, the fact table and the targets."""
    import pandas as pd
    from sessions import LogRef, ProjectDoc, generate_script
    from sessions.dashboards import wrap_registry
    ref = LogRef(**{k: log_ref.get(k) for k in (
        "source", "name", "kind", "sha256", "csv_columns")})
    doc = ProjectDoc(ref, dict(config))
    if dashboards:
        doc.dashboards = wrap_registry({
            "active": dashboards[0]["id"], "dashboards": dashboards})
    workdir.mkdir(parents=True, exist_ok=True)
    source = generate_script(doc, out_dir=str(workdir / "out"),
                             include_scenarios=False, include_family=False,
                             include_dashboards=bool(dashboards))
    (workdir / "pipeline.py").write_text(source, encoding="utf-8")
    (workdir / "driver.py").write_text(_DRIVER, encoding="utf-8")
    (workdir / ref.name).write_bytes(log_bytes)
    proc = subprocess.run(
        [sys.executable, str(workdir / "driver.py"), str(workdir)],
        capture_output=True, text=True, encoding="utf-8", cwd=str(workdir),
        env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8"))
    assert proc.returncode == 0, f"the generated pipeline failed:\n{proc.stderr}"
    out = Outputs(
        config=dict(config), log=pd.read_pickle(workdir / "log.pkl"),
        jucm=strip_stamps((workdir / "out" / "model.jucm").read_bytes()),
        source=source)
    if dashboards:
        out.facts = json.loads((workdir / "facts.json").read_text("utf-8"))
        out.targets = json.loads((workdir / "targets.json").read_text("utf-8"))
    return out
