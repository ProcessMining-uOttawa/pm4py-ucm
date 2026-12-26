"""A performer or cost column whose name holds a space (``Assigned To``)
is one attribute everywhere the setting is read (Codex's review of
dafd43e; the data-quality report and the hand-over were fixed first)."""
import pandas as pd

import pm4py_ucm
from pm4py_ucm.algo.cost import resolve_cost_columns
from pm4py_ucm.util.names import attribute_names


def _log():
    rows = []
    for case in range(6):
        for j, (act, who) in enumerate([("A", "Ann Lee"), ("B", "Bo Ng")]):
            rows.append({"case:concept:name": f"c{case}",
                         "concept:name": act,
                         "time:timestamp": pd.Timestamp("2026-01-05 09:00")
                         + pd.Timedelta(hours=j),
                         "Assigned To": who, "Total Cost": 10.0})
    return pd.DataFrame(rows)


def test_a_column_named_with_a_space_is_one_attribute():
    log = _log()
    assert attribute_names("Assigned To", log.columns) == ["Assigned To"]
    assert attribute_names("Assigned To") == ["Assigned To"]
    assert attribute_names("org:resource org:role",
                           ["org:resource", "org:role"]) == [
        "org:resource", "org:role"]
    assert resolve_cost_columns(log, "Total Cost") == ["Total Cost"]


def test_the_map_has_a_component_per_performer_of_such_a_column():
    log = _log()
    ucm = pm4py_ucm.discover_ucm_inductive(log, parameters={
        "resource_attribute": attribute_names("Assigned To", log.columns)})
    names = {c.name for c in ucm.components}
    assert {"Ann Lee", "Bo Ng"} <= names, names


def test_the_app_and_the_script_read_the_setting_the_same_way():
    """Every reader of the performer setting uses the shared parser: none
    splits on spaces any more."""
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    for rel in ("web/ucm_app/mining.py", "web/ucm_app/scenarios_ui.py",
                "web/ucm_app/family_ui.py", "web/ucm_app/model_ui.py",
                "pm4py_ucm/project/codegen.py", "pm4py_ucm/algo/cost.py"):
        src = (root / rel).read_text(encoding="utf-8")
        assert '.replace(",", " ").split()' not in src, rel
