"""Codex's review of #357 (2026-12-16): what a session keeps must follow the
log and the mapping it was made on.

- Opening a raw log after a protected project dropped neither the old
  filters (the dashboards page still promised pseudonyms beside a raw
  export) nor the family's merge option.
- The cost screen's consent and the replay decision survived a change of
  column mapping.
"""
import sys
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))

import hashlib
from streamlit.testing.v1 import AppTest
from test_v7_projects import CSV, COLS, APP, LogRef, ProjectDoc, _open
import streamlit as st


def inp(step, overlays=(), tiny=False):
    from ucm_app import gate_ui as g

    data = (
        "case,step,other,end\n"
        + "".join(f"1,A{i % 51},B{i},2026-01-01 10:{i:02d}:00\n" for i in range(58))
    ).encode()
    if tiny:
        data = b"case,step,other,end\n1,A,B,2026-01-01 10:00:00\n"
    return g.Inputs(
        data,
        "csv",
        "two.csv",
        ("case", step, "end", "", "", False, ""),
        (),
        hashlib.sha256(data).hexdigest()[:16],
        None,
        0.0,
        overlays,
        (),
        (),
        0,
    )


def test_mining_consent():
    at = AppTest.from_string(
        """import streamlit as st
from ucm_app.gate_ui import screen_and_gate
from test_v7_session_scope import inp
screen_and_gate(inp(st.session_state.get("step","step")))
st.success("past screen")
""",
        default_timeout=60,
    )
    at.run()
    assert not at.exception
    # The harness of Streamlit 1.57 reads back every widget it has seen,
    # this one too though the gate draws it only sometimes.
    at.session_state["auto_metrics_off"] = False
    at.button(key="gate_mine").click().run()
    assert at.success
    at.session_state["step"] = "other"
    at.session_state["auto_metrics_off"] = False
    at.run()
    assert not at.exception
    assert any(b.key == "gate_mine" for b in at.button), [x.value for x in at.success]


def test_replay_remapped(monkeypatch):
    from ucm_app import gate_ui as g

    state = {}
    monkeypatch.setattr(st, "session_state", state)
    seen = []

    def estimate(*args):
        seen.append(args[2][1])
        return {"complete": True}

    monkeypatch.setattr(g, "_replay_estimate", estimate)
    for step in ("step", "step", "other"):
        i = inp(step, ("traversal_frequency",), tiny=True)
        assert g.screen_and_gate(i).replay_ok
    assert seen == ["step", "other"]


@pytest.mark.parametrize("check", ["scope", "family"])
def test_switch(check):
    at = AppTest.from_string(
        f"""import streamlit as st,runpy
from ucm_app.projects_log import _accept_log_bytes
from ucm_app.state import _seed_csv_state
if st.session_state.pop('raw',False):
    _accept_log_bytes('b.csv',{CSV.replace(b"River", b"Pond")!r})
    _seed_csv_state({COLS!r},st.session_state['log_hash'])
    st.session_state['_opening']='b.csv'
    st.session_state['_open_post']=dict(cfg_cost_cols=[],cfg_currency='')
out=runpy.run_path({str(APP)!r})
if out.get('_proj_doc'):
    st.session_state.saved_doc=out['_proj_doc'].to_dict()
    st.session_state.used_key=out['_dash_key']
""",
        default_timeout=120,
    )
    a = _open(
        at,
        ProjectDoc(
            LogRef("upload", "a.csv", "csv", "", COLS),
            {
                "active_view": "Dashboards",
                "family_attrs": ["case:region"],
                "family_dedup": True,
                "filter_spec": [
                    ["pseudonymise", [["resources", True], ["cases", True]]]
                ],
            },
        ),
        CSV,
    )
    assert a["config"]["family_dedup"]
    at.session_state["raw"] = True
    at.run()
    at.run()
    assert not at.exception
    ss = at.session_state
    assert not dict(ss.saved_doc["config"].get("filter_spec", [])).get("pseudonymise")
    if check == "scope":
        assert ss.used_key == ss.log_hash
        assert not any("privacy step is on" in x.value for x in at.info)
        # Back to the protected project: its own filters and key again.
        b = _open(at, ProjectDoc(
            LogRef("upload", "a.csv", "csv", "", COLS),
            {"active_view": "Dashboards", "filter_spec": [
                ["pseudonymise", [["resources", True], ["cases", True]]]]}),
            CSV)
        assert dict(b["config"]["filter_spec"]).get("pseudonymise")
        assert at.session_state.used_key.startswith(
            at.session_state.log_hash + "-p")
    else:
        assert not ss.saved_doc["config"]["family_dedup"]
        assert "_pending_family_dedup" not in ss


def test_the_gate_s_identities_follow_how_the_log_is_read():
    """The screen's consent and the replay choice change with the mapping
    and the worksheet; the consent does not change with the noise."""
    from ucm_app import gate_ui as g
    a = inp("step")
    other_col = a._replace(csv_columns=("case", "other", "end", "", "", False, ""))
    other_sheet = a._replace(
        csv_columns=("case", "step", "end", "", "", False, "", "Sheet2"))
    noisier = a._replace(noise_threshold=0.4)
    for changed in (other_col, other_sheet):
        assert g.screen_fingerprint(changed) != g.screen_fingerprint(a)
        assert g.replay_fingerprint(changed) != g.replay_fingerprint(a)
    assert g.screen_fingerprint(noisier) == g.screen_fingerprint(a)
    assert g.replay_fingerprint(noisier) != g.replay_fingerprint(a)
    assert g.screen_fingerprint(a._replace(log_kind="xlsx")) != \
        g.screen_fingerprint(a)
