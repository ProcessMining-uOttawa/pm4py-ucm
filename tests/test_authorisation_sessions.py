"""The authorisation check (#349) in a project: the registry parameter,
the protected bundle's translation, and the exported script."""
import io
import sys
import zipfile
from pathlib import Path

import pandas as pd
import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "web"))

from sessions import LogRef, ProjectDoc, generate_notebook, generate_script  # noqa: E402
from sessions.registry import (REGISTRY, collect, defaults, gather_bound,  # noqa: E402
                               restore_bound)

PERMS = {"rows": [["Register", "role", "Clerk"],
                  ["Approve", "role", "Manager"],
                  ["Approve", "resource", "dee"],
                  ["Approve", "resource", "ghost"]]}


def _doc(config=None):
    return ProjectDoc(log=LogRef(source="sample", name="Sample.zip",
                                 kind="zip", sha256=""),
                      config=config or {})


def _log():
    t = pd.Timestamp("2026-01-05 09:00", tz="UTC")
    rows = [("c1", "Register", "Clerk", "ann"),
            ("c1", "Approve", "Manager", "bob"),
            ("c2", "Register", "Clerk", "ann"),
            ("c2", "Approve", "Clerk", "ann"),
            ("c3", "Register", "Clerk", "cid"),
            ("c3", "Approve", "Clerk", "dee")]
    return pd.DataFrame([{"case:concept:name": c, "concept:name": a,
                          "org:role": r, "org:resource": p,
                          "time:timestamp": t + pd.Timedelta(hours=i)}
                         for i, (c, a, r, p) in enumerate(rows)])


def test_the_permissions_are_a_key_bound_parameter():
    p = next(p for p in REGISTRY if p.id == "permissions")
    assert (p.widget, p.bind, p.default) == ("cfg_permissions", "key", None)
    state = {"cfg_permissions": PERMS}
    got = gather_bound(state)
    assert got["permissions"] == PERMS
    cfg = collect({**defaults(), **got})
    assert cfg["permissions"] == PERMS
    # A project without permissions clears the previous project's.
    restore_bound({}, state, {})
    assert "cfg_permissions" not in state
    restore_bound({"permissions": PERMS}, state, {})
    assert state["cfg_permissions"] == PERMS


def test_a_protected_bundle_names_pseudonyms_and_drops_strangers():
    from pm4py_ucm.util.privacy import pseudonymise
    from sessions import privacy

    log = _log()
    priv = [["cases", True], ["resources", True], ["roles", False]]
    protected, mapping = pseudonymise(log, cases=True, resources=True,
                                      roles=False)
    doc = _doc({"permissions": PERMS,
                "filter_spec": [["pseudonymise", priv]]})
    # "ghost" is not in the log: dropped, and counted for the sender.
    assert privacy.left_out(doc, mapping)["people"] == 1
    data = privacy.pseudonymised_bundle(doc, protected, mapping,
                                        "claims.csv")
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        project = next(n for n in zf.namelist() if n.endswith(".json")
                       or n.endswith(".pm4pyucm"))
        text = zf.read(project).decode("utf-8")
    assert "ghost" not in text and '"dee"' not in text
    dee = mapping[(mapping["column"] == "org:resource")
                  & (mapping["original"] == "dee")]["pseudonym"].iloc[0]
    assert f'"{dee}"' in text
    # Roles are kept as they are when the step keeps them.
    assert '"Manager"' in text and '"Clerk"' in text
    # And the shipped permissions judge the shipped log as the original
    # permissions judged the original log.
    from pm4py_ucm import check_authorisation
    from pm4py_ucm.util.privacy import translate_permissions
    before = check_authorisation(log, PERMS).counts
    after = check_authorisation(
        protected, translate_permissions(PERMS, mapping)).counts
    assert before == after and before["violations"] == 1


def test_roles_are_translated_when_the_step_hides_them():
    from pm4py_ucm.util.privacy import pseudonymise, translate_permissions
    log = _log()
    protected, mapping = pseudonymise(log, cases=True, resources=True,
                                      roles=True)
    out = translate_permissions(PERMS, mapping)
    assert "Clerk" not in {r[2] for r in out["rows"]}
    from pm4py_ucm import check_authorisation
    assert check_authorisation(protected, out).counts["violations"] == 1


def test_the_script_carries_permissions_and_runs_the_check(tmp_path):
    pytest.importorskip("pm4py")
    src = generate_script(_doc({"permissions": PERMS}),
                          out_dir=str(tmp_path / "out"))
    assert "PERMISSIONS = {" in src
    assert "def run_authorisation(log):" in src
    assert "    run_authorisation(log)" in src
    ns = {"__name__": "codegen_test"}
    exec(compile(src, "gen.py", "exec"), ns)
    ns["OUT_DIR"].mkdir(parents=True, exist_ok=True)
    result = ns["run_authorisation"](_log())
    assert result.counts["violations"] == 1
    v = pd.read_csv(ns["OUT_DIR"] / "authorisation_violations.csv")
    assert list(v["case"]) == ["c2"]
    assert (ns["OUT_DIR"] / "authorisation_by_activity.csv").exists()
    # Without permissions the step is skipped.
    ns2 = {"__name__": "codegen_test"}
    exec(compile(generate_script(_doc({}), out_dir=str(tmp_path / "o2")),
                 "gen.py", "exec"), ns2)
    assert ns2["PERMISSIONS"] is None
    assert ns2["run_authorisation"](_log()) is None
    nb = generate_notebook(_doc({"permissions": PERMS}))
    assert "Authorisation check" in nb and "run_authorisation(log)" in nb


def test_the_script_translates_behind_the_privacy_step(tmp_path):
    pytest.importorskip("pm4py")
    log = _log()
    path = tmp_path / "log.csv"
    log.to_csv(path, index=False)
    priv = [["cases", True], ["resources", True], ["roles", False]]
    doc = ProjectDoc(log=LogRef(source="upload", name="log.csv", kind="csv",
                                sha256="", csv_columns=[
                                    "case:concept:name", "concept:name",
                                    "time:timestamp", "org:role",
                                    "org:resource"]),
                     config={"permissions": PERMS,
                             "filter_spec": [["pseudonymise", priv]]})
    ns = {"__name__": "codegen_test"}
    exec(compile(generate_script(doc, out_dir=str(tmp_path / "out")),
                 "gen.py", "exec"), ns)
    ns["OUT_DIR"].mkdir(parents=True, exist_ok=True)
    filtered = ns["apply_log_filters"](ns["read_log"](str(path)),
                                       ns["FILTER_SPEC"])
    assert "dee" not in set(filtered["org:resource"])
    result = ns["run_authorisation"](filtered)
    # dee's approval stays permitted through her pseudonym.
    assert result.counts["violations"] == 1
