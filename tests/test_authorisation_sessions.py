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


# ---- the review of #349 (Codex, 2026-12-15) ---------------------------------

def _river(n=37):
    """Codex's reproduction: River does every A as a Clerk."""
    t = pd.Timestamp("2026-01-05 09:00", tz="UTC")
    return pd.DataFrame([{"case:concept:name": f"c{i}", "concept:name": "A",
                          "org:role": "Clerk", "org:resource": "River",
                          "time:timestamp": t + pd.Timedelta(hours=i)}
                         for i in range(n)])


@pytest.mark.parametrize("roles,resources,kind,name", [
    (False, True, "resource", "Resource 1"),
    (True, False, "role", "Role 1"),
    (True, True, "resource", "Resource 1")])
def test_a_name_that_is_a_pseudonym_grants_no_one(roles, resources, kind,
                                                   name):
    """The 37-checked-0-violations false pass: River is pseudonymised to
    Resource 1 (or Clerk to Role 1); a permission literally naming that
    pseudonym, absent from the original log, must not grant her."""
    from pm4py_ucm import check_authorisation
    from pm4py_ucm.util.privacy import pseudonymise, translate_permissions
    log = _river()
    perms = {"rows": [["A", kind, name]]}
    assert check_authorisation(log, perms).counts["violations"] == 37
    protected, mapping = pseudonymise(log, cases=True, roles=roles,
                                      resources=resources)
    gone = []
    shipped = translate_permissions(perms, mapping, left_out=gone)
    assert shipped == {"rows": [], "checked": ["A"]}
    assert gone == [["A", kind, name, True]]
    after = check_authorisation(protected, shipped)
    assert (after.counts["checked"], after.counts["violations"]) == (37, 37)


def test_an_unprotected_column_passes_names_unchanged():
    from pm4py_ucm.util.privacy import pseudonymise, translate_permissions
    _, mapping = pseudonymise(_river(), cases=True, resources=True,
                              roles=False)
    out = translate_permissions({"rows": [["A", "role", "Ghost role"]]},
                                mapping)
    assert out["rows"] == [["A", "role", "Ghost role", True]]


def test_typed_identities_survive_the_privacy_step():
    """42.0 in a numeric column with a gap is the person "42"; "001" and
    "1" stay two people; 42 and "42" (one name) both get the grant."""
    from pm4py_ucm import check_authorisation
    from pm4py_ucm.util.privacy import (pseudonym_lookup, pseudonymise,
                                        translate_permissions)
    log = _river(3)
    log["org:resource"] = [42.0, None, 7.0]
    perms = {"rows": [["A", "resource", "42"]]}
    assert check_authorisation(log, perms).counts["permitted"] == 1
    protected, mapping = pseudonymise(log, resources=True)
    assert check_authorisation(
        protected, translate_permissions(perms, mapping)).counts[
        "permitted"] == 1
    # Without the mapping's note (a mapping read back from a file) the
    # text "42.0" is still the person "42".
    bare = mapping.copy()
    bare.attrs = {}
    assert check_authorisation(
        protected, translate_permissions(perms, bare)).counts[
        "permitted"] == 1
    text = _river(4)
    text["org:resource"] = pd.Series(["001", "1", 42, "42"], dtype=object)
    protected, mapping = pseudonymise(text, resources=True)
    one = translate_permissions({"rows": [["A", "resource", "1"]]}, mapping)
    r = check_authorisation(protected, one)
    assert list(r.events["status"]) == ["violation", "permitted",
                                        "violation", "violation"]
    both = translate_permissions({"rows": [["A", "resource", "42"]]},
                                 mapping)
    assert len(both["rows"]) == 2
    assert list(check_authorisation(protected, both).events["status"])[2:] \
        == ["permitted", "permitted"]
    assert set(pseudonym_lookup(mapping)["org:resource"]) == {"001", "1",
                                                              "42"}


def test_the_protected_zip_judges_the_same_people_the_same_way():
    """Codex: keep a test on the ZIP itself. The bundle's own log, read
    back from its CSV, checked with the bundle's own permissions, gives
    every event the status the original gave it; a permission for someone
    absent is left out, its activity stays checked, and the recipient is
    told how many rows went."""
    import json as _json
    from pm4py_ucm import check_authorisation
    from pm4py_ucm.util.privacy import pseudonymise
    from sessions import privacy
    from sessions.bundle import read_bundle
    from sessions.io import loads

    log = _log()
    perms = {"rows": [["Register", "role", "Clerk"],
                      ["Approve", "resource", "bob"],
                      ["Approve", "resource", "FormerEmployee"],
                      ["Archive", "resource", "FormerEmployee"]]}
    doc = _doc({"permissions": perms, "filter_spec": [["pseudonymise", [
        ["cases", True], ["resources", True], ["roles", False]]]]})
    protected, mapping = pseudonymise(log, cases=True, resources=True,
                                      roles=False)
    out = privacy.left_out(doc, mapping)
    assert out["permissions"] == 2 and out["uncovered"] == ["Archive"]
    project, _, data = read_bundle(privacy.pseudonymised_bundle(
        doc, protected, mapping, "claims.csv"))
    assert "FormerEmployee" not in project and '"bob"' not in project
    shipped = loads(project).config["permissions"]
    assert shipped["checked"] == ["Register", "Approve", "Archive"]
    assert shipped["left_out"] == 2
    received = pd.read_csv(io.BytesIO(data))
    before = check_authorisation(log, perms)
    after = check_authorisation(received, shipped)
    assert list(after.events["status"]) == list(before.events["status"])
    assert after.counts["violations"] == 2
    assert after.unknown_activities == ["Archive"]
    # Through another edit, save and export: the same rule.
    again = _json.loads(_json.dumps(shipped))
    assert check_authorisation(received, again).counts == after.counts


def test_the_script_never_writes_an_absent_protected_name(tmp_path):
    pytest.importorskip("pm4py")
    log = _log()
    path = tmp_path / "log.csv"
    log.to_csv(path, index=False)
    perms = {"rows": [["Approve", "resource", "PrivateFormerEmployee"],
                      ["Approve", "role", "Manager"]]}
    priv = [["cases", True], ["resources", True], ["roles", False]]
    doc = ProjectDoc(log=LogRef(source="upload", name="log.csv", kind="csv",
                                sha256="", csv_columns=[
                                    "case:concept:name", "concept:name",
                                    "time:timestamp", "org:role",
                                    "org:resource"]),
                     config={"permissions": perms,
                             "filter_spec": [["pseudonymise", priv]]})
    ns = {"__name__": "codegen_test"}
    exec(compile(generate_script(doc, out_dir=str(tmp_path / "out")),
                 "gen.py", "exec"), ns)
    ns["OUT_DIR"].mkdir(parents=True, exist_ok=True)
    result = ns["run_authorisation"](ns["apply_log_filters"](
        ns["read_log"](str(path)), ns["FILTER_SPEC"]))
    assert result.counts["violations"] == 2
    for f in ("authorisation_by_activity.csv",
              "authorisation_violations.csv"):
        assert "PrivateFormerEmployee" not in (ns["OUT_DIR"] / f).read_text()


def test_the_script_checks_an_activity_with_no_row(tmp_path):
    pytest.importorskip("pm4py")
    src = generate_script(_doc({"permissions": {"rows": [],
                                                "checked": ["Approve"]}}),
                          out_dir=str(tmp_path / "out"))
    ns = {"__name__": "codegen_test"}
    exec(compile(src, "gen.py", "exec"), ns)
    ns["OUT_DIR"].mkdir(parents=True, exist_ok=True)
    assert ns["run_authorisation"](_log()).counts["violations"] == 3
