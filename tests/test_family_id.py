"""One identity for a mined family (#337).

``ucm_app/family_id.py`` says once what a family is mined from. These
tests hold the three things the two hand-written lists it replaces did
not: every mining input changes the identity, a setting that only changes
how a family is drawn does not, and the record covers every parameter of
the function that mines.

No Streamlit: the module is pure, and the mining function is read with
``ast``.
"""
import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web"))

from ucm_app import family_id as fid  # noqa: E402

BASE = fid.Base(
    log_hash="h1", log_kind="csv", csv_columns=("case", "step", "end"),
    filter_spec=(("variant_ranks", (1, 3)),), noise_threshold=0.2,
    decomposition_spec="off", prune_spec=(), resource_attribute="org:role",
    min_support=0.5, overlay_nodes=("frequency",), overlay_edges=(),
    replay=True, cost_columns=("cost",), calendar_json="")
PARTITION = fid.Partition(attributes=("team",), min_cases=5, max_values=12,
                          bins=4, include_values=None)
#: Another value for each field, of the field's own kind.
OTHER = dict(
    log_hash="h2", log_kind="xes", csv_columns=("id", "step", "end"),
    filter_spec=(), noise_threshold=0.3,
    decomposition_spec=(("max_leaves_per_map", 6),),
    prune_spec=(0.05, 2, True), resource_attribute="org:resource",
    min_support=0.8, overlay_nodes=("median_time",),
    overlay_edges=("frequency",), replay=False, cost_columns=(),
    calendar_json='{"week": {}}',
    attributes=("team", "region"), min_cases=1, max_values=20, bins=3,
    include_values=(("team", ("X",)),))


@pytest.mark.parametrize("field", fid.Base._fields)
def test_every_mining_input_changes_both_identities(field):
    changed = BASE._replace(**{field: OTHER[field]})
    assert fid.base_fingerprint(changed) != fid.base_fingerprint(BASE)
    assert fid.fingerprint(changed, PARTITION) != fid.fingerprint(
        BASE, PARTITION)


@pytest.mark.parametrize("field", fid.Partition._fields)
def test_the_partition_changes_the_family_and_not_its_base(field):
    changed = PARTITION._replace(**{field: OTHER[field]})
    assert fid.fingerprint(BASE, changed) != fid.fingerprint(BASE, PARTITION)
    assert fid.base_fingerprint(BASE) == fid.base_fingerprint(BASE._replace())


def test_the_same_inputs_are_the_same_family():
    again = fid.Base(*tuple(BASE))
    assert fid.fingerprint(again, fid.Partition(*tuple(PARTITION))) \
        == fid.fingerprint(BASE, PARTITION)
    # Two values that only look alike are not the same input.
    assert fid.base_fingerprint(BASE._replace(noise_threshold="0.2")) \
        != fid.base_fingerprint(BASE)


def test_the_two_records_cannot_be_taken_for_one_another():
    with pytest.raises(TypeError):
        fid.base_fingerprint(tuple(BASE))
    with pytest.raises(TypeError):
        fid.fingerprint(BASE, tuple(PARTITION))


def test_how_a_family_is_drawn_is_no_part_of_what_it_is():
    """The notation, the heat-map, its palette and the currency change a
    drawing or a figure's unit. The kept drawings and the report add them
    to their own cache keys; in the family's identity they would ask for
    a re-mining at each change, and the renderings would never be
    reused."""
    visual = {"style", "notation", "currency", "heatmap", "heat_scope",
              "heat_palette", "overlay_heatmap", "theme"}
    assert not visual & set(fid.Base._fields + fid.Partition._fields)


#: Where each parameter of the mining function is in the two records.
#: The log's bytes are named by its hash; two are how the mining reports
#: its progress and are no input of its result.
PLACE = {
    "log_bytes": "log_hash", "_file_hash": "log_hash",
    "log_kind": "log_kind", "csv_columns": "csv_columns",
    "filter_spec": "filter_spec", "noise_threshold": "noise_threshold",
    "decomposition_spec": "decomposition_spec", "prune_spec": "prune_spec",
    "resource_attribute": "resource_attribute", "min_support": "min_support",
    "overlay_nodes": "overlay_nodes", "overlay_edges": "overlay_edges",
    "compute_traversal": "replay", "cost_columns": "cost_columns",
    "calendar_json": "calendar_json",
    "attrs": "attributes", "min_cases": "min_cases",
    "max_values": "max_values", "bins": "bins",
    "include_values": "include_values",
    "_status": None, "_progress": None,
}


def test_the_identity_covers_every_parameter_of_the_mining():
    """A parameter added to ``_mine_family`` is an input of a family: it
    fails here until it has a field in one of the two records (or is
    declared to be none). This is what the two lists could not hold."""
    tree = ast.parse((ROOT / "web" / "ucm_app" / "family_ui.py").read_text(
        encoding="utf-8"))
    mine = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                and n.name == "_mine_family")
    params = [a.arg for a in mine.args.args + mine.args.kwonlyargs]
    assert set(params) == set(PLACE), sorted(set(params) ^ set(PLACE))
    fields = set(fid.Base._fields + fid.Partition._fields)
    placed = {v for v in PLACE.values() if v}
    assert placed == fields, sorted(placed ^ fields)
