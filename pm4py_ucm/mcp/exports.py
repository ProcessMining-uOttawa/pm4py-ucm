"""The files of a result, and those of a project (without MCP)."""
from __future__ import annotations

import datetime
import json
import os
import tempfile
from pathlib import PurePath
from typing import Any, Dict, List, Mapping, Optional, Tuple

from ..project import compute
from ..project.privacy import privacy_of
from ..project.schema import ProjectDoc
from . import analysis
from .store import Project, Result, digest


def _saved_with(ucm: Any, name: str, write: Any) -> bytes:
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, name)
        write(ucm, path)
        with open(path, "rb") as fh:
            return fh.read()


# -- pictures ---------------------------------------------------------------

def _parameters(result: Result) -> Dict[str, Any]:
    """What the figures on the model are computed with."""
    ready = result.model.analysed
    params: Dict[str, Any] = {
        "calendar": ready.calendar,
        "resource_attribute": analysis.performer_attribute(
            result.settings, ready.log) or False}
    if ready.cost_columns:
        params["cost_columns"] = list(ready.cost_columns)
    return params


def _figures(result: Result, names: List[str]) -> Dict[str, Any]:
    """The hover text of the scenarios ``names`` and of the whole log. Kept
    with the model: the next picture has the log's already."""
    from ..algo.cost import scenario_cases
    from ..algo.scenario_figures import element_figures
    model = result.model
    groups: Dict[str, Any] = scenario_cases(model.ucm, model.clustering)
    for name in [*names, ""]:
        if name not in model.figures:
            model.figures[name] = element_figures(
                model.ucm, model.mined.log, groups[name] if name else None,
                tree=model.mined.tree, parameters=_parameters(result),
                currency=result.settings["currency"] or "")
    return {name: model.figures[name] for name in [*names, ""]}


def comparison_picture(result: Result) -> bytes:
    """The comparison as an SVG page, drawn from the stored runs."""
    from ..algo.scenario_evidence import case_assignment
    from ..algo.scenario_picture import comparison_svg
    model, asked = result.model, result.arguments
    return comparison_svg(
        model.ucm, model.traversals[asked["scenario_a"]],
        model.traversals[asked["scenario_b"]], model.durations,
        case_assignment(model.clustering),
        max_loop_iterations=result.settings["scenario_max_loop_iterations"],
        reference=result.id, figures=_figures(
            result, [asked["scenario_a"], asked["scenario_b"]]),
    ).encode("utf-8")


#: How the metrics of the default overlay are called in a legend.
_WORDS = {
    "median_time": "median service time",
    "sojourn_median_time": "median sojourn time (since the step before)",
    "traversal_frequency": "times passed",
    "traversal_percentage": "share at a choice (above 100% where a loop "
                            "repeats)",
    "frequency": "events", "traversal_cases": "cases"}


def overlay(settings: Mapping[str, Any], log: Any) -> Dict[str, Any]:
    """The metrics written on the model and its heat-map: those of the
    project, or else what the web app starts with for this log."""
    from ..algo.performance import without_replay
    picked = {k: list(settings[k] or ())
              for k in ("overlay_nodes", "overlay_edges")}
    if any(picked.values()):
        out: Dict[str, Any] = {
            **picked, "overlay_heatmap": bool(settings["overlay_heatmap"]),
            "overlay_heatmap_scope": settings["overlay_heatmap_scope"]}
    else:
        time = ("median_time" if "start_timestamp" in log.columns
                else "sojourn_median_time")
        out = {"overlay_nodes": [time, "traversal_frequency"],
               "overlay_edges": ["traversal_frequency",
                                 "traversal_percentage"],
               "overlay_heatmap": True, "overlay_heatmap_scope": "global"}
    # As in the app, a model split by an attribute is replayed part by part,
    # which is not done here.
    if not settings["overlay_replay"] or settings["split_attribute"]:
        for key in ("overlay_nodes", "overlay_edges"):
            out[key] = without_replay(out[key])
    return out


def _overlay(result: Result) -> Dict[str, Any]:
    return overlay(result.settings, result.model.analysed.log)


def legend(result: Result) -> str:
    """What the figures and the colours of the model's picture are."""
    shown = _overlay(result)

    def words(metrics: List[str]) -> str:
        return ", then ".join(_WORDS.get(m, m.replace("_", " "))
                              for m in metrics)
    parts = [f"{what}: {words(shown[key])}" for what, key in (
        ("On steps", "overlay_nodes"), ("On arcs", "overlay_edges"))
        if shown[key]]
    if parts and shown["overlay_heatmap"]:
        parts.append("Darker steps and thicker arcs have more of the first")
    if any(m.startswith("traversal") for key in (
            "overlay_nodes", "overlay_edges") for m in shown[key]):
        parts.append("Times passed come from replaying the log on the model: "
                     "cases that do not fit are aligned to it, so they can "
                     "differ from the numbers of events in the log")
    return ". ".join(parts) + ("." if parts else "")


def _measured(result: Result) -> Any:
    """The model with the figures of the log on its elements, which the
    pictures show on pointing and the BPMN file carries. Done once."""
    import pm4py_ucm
    model = result.model
    if not model.replay.get("annotated"):
        split = bool(result.settings["split_attribute"]) \
            and result.kind == "model"
        shown = _overlay(result)
        pm4py_ucm.annotate_performance(
            model.ucm, model.mined.log,
            node_metrics=shown["overlay_nodes"],
            edge_metrics=shown["overlay_edges"],
            traversal=None if split else analysis.replayed(model),
            tree=None if split else model.mined.tree,
            parameters=_parameters(result))
        model.replay["annotated"] = True
    return model.ucm


def model_picture(result: Result, suffix: str) -> bytes:
    """The model as the web app draws it, with its overlay and heat-map."""
    import pm4py_ucm

    from ..visualization.ucm.svg import model_to_svg
    from ..visualization.ucm.variants.classic import heat_flag
    style, shown = result.settings["notation"], _overlay(result)
    palette = result.settings["overlay_heat_palette"]
    ucm = _measured(result)
    hot = shown["overlay_heatmap"]
    first = {k: shown[f"overlay_{k}s"][0]
             if hot and shown[f"overlay_{k}s"] else None
             for k in ("node", "edge")}
    whole = shown["overlay_heatmap_scope"] in ("global", "family")
    if suffix == ".svg":
        return model_to_svg(
            ucm, style, heatmap=hot, node_metric=first["node"],
            edge_metric=first["edge"], heatmap_global=whole,
            currency=result.settings["currency"] or "",
            heat_palette=palette).encode("utf-8")
    heat = {f"heatmap_{k}": (m, heat_flag(m, palette)) if m else None
            for k, m in first.items()}
    return _saved_with(
        ucm, f"model{suffix}", lambda u, path: pm4py_ucm.save_vis_ucm(
            u, path, style=style,
            parameters={**heat, "heatmap_global": whole}))


def bpmn(result: Result) -> bytes:
    """BPMN 2.0, sub-maps as sub-processes in place: what bpmn.io shows."""
    import pm4py_ucm
    return _saved_with(
        _measured(result), "model.bpmn",
        lambda ucm, path: pm4py_ucm.write_bpmn(ucm, path, stubs="inline"))


# -- projects ---------------------------------------------------------------

def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def config_of(result: Result) -> Dict[str, Any]:
    """The settings of a result, showing the pair it compared."""
    config = dict(result.settings)
    if result.kind == "comparison":
        config.update(simulation_mode="compare",
                      simulation_a=result.arguments["scenario_a"],
                      simulation_b=result.arguments["scenario_b"],
                      active_view="Scenarios")
    return config


def document(project: Project, config: Mapping[str, Any]) -> ProjectDoc:
    """The project as it is saved: everything it was opened with, and these
    settings."""
    import dataclasses

    from .. import __version__
    return dataclasses.replace(
        project.doc, app_version=__version__, created_utc=_now(),
        config=compute.resolved(config, project.log))


def bundle(project: Project, doc: ProjectDoc) -> Tuple[bytes, bool]:
    """``(bytes, pseudonymised)``: the project with its log. With the
    privacy step on, the log is the one after that step."""
    from ..project.io import save_bundle
    privacy = privacy_of(doc.config["filter_spec"])
    if not privacy:
        return save_bundle(doc, project.doc.log.name, project.file), False
    from ..project.privacy import pseudonymised_bundle
    from ..util.privacy import pseudonymise
    opts = dict(privacy)
    opts["attributes"] = dict(opts.get("attributes") or ())
    log, mapping = pseudonymise(project.log, **opts)
    return pseudonymised_bundle(doc, log, mapping, project.doc.log.name,
                                original_log=project.log), True


def stem(name: str) -> str:
    """``claims.xes.gz`` as the base of a file name."""
    import re
    base = PurePath(name).name
    for ext in (".gz", ".zip", ".xes", ".csv", ".tsv", ".txt", ".xlsx",
                ".xlsm", ".xls", ".parquet", ".pq"):
        if base.lower().endswith(ext):
            base = base[:-len(ext)]
    return re.sub(r"[^\w.-]+", "_", base).strip("._-")[:60] or "project"


def program(result: Result, notebook: bool) -> bytes:
    """The Python that computes this result again from the log."""
    from ..project import codegen
    # With the overlay of the picture, so that the program draws the same.
    doc = ProjectDoc(log=result.log,
                     config={**config_of(result), **_overlay(result)})
    make = codegen.generate_notebook if notebook else codegen.generate_script
    return make(
        doc, include_scenarios=result.kind != "model", include_family=False,
        include_dashboards=False, comparison=result.kind == "comparison",
        describe_case_ids=False).encode("utf-8")


# -- the manifest -----------------------------------------------------------

def _differences(result: Result) -> Optional[List[Dict[str, Any]]]:
    """Every step that differs, with its map; the answer lists the first."""
    if result.comparison is None:
        return None
    from ..algo.scenario_evidence import differences_by_map
    model, asked = result.model, result.arguments
    out = []
    for m in differences_by_map(
            model.ucm, result.comparison,
            model.traversals[asked["scenario_a"]],
            model.traversals[asked["scenario_b"]]):
        found: List[Tuple[str, Any, Dict[str, Any]]] = [
            (kind, s, {"also_elsewhere_in_other": s.elsewhere_in_other})
            for kind, steps in (("only_in_a", m.a_only),
                                ("only_in_b", m.b_only)) for s in steps]
        found += [("repeated_differently", s, {
            "visits_in_a": s.visits_a, "visits_in_b": s.visits_b})
            for s in m.repeated]
        out.append({
            "map": m.index + 1, "name": m.name,
            "paths_differ_without_a_step": m.routing_only,
            "differences_in_maps_under_it": m.inside,
            "steps": [{"activity": s.activity, "element_id": s.element_id,
                       "difference": kind, **more}
                      for kind, s, more in found]})
    return out


#: What running the exported Python gives, and what it does not.
REPRODUCES = {
    "model": "The script reads the log, filters it and mines the model again "
             "with these settings.",
    "scenarios": "The script reads the log, filters it, mines the model and "
                 "finds the scenarios again with these settings.",
    "comparison": "The script does the whole analysis again and writes the "
                  "cases, durations and steps of this pair to "
                  "comparison.json. It stops with an error if one of the two "
                  "scenarios is not found.",
}
NOT_REPRODUCED = ("The answers of the other tools (hot spots, reasons for "
                  "waiting, groups of cases) and the comparison picture are "
                  "not made by the script.")


def manifest(result: Result, files: Mapping[str, bytes]) -> bytes:
    """What a reader of the files needs to trace a figure back."""
    from dataclasses import asdict

    from ..algo.scenario_evidence import case_assignment
    model = result.model
    doc: Dict[str, Any] = {
        "format": "pm4py-ucm-mcp-manifest", "manifest_version": 1,
        "result": result.id, "kind": result.kind,
        "project": result.project_id, "revision": result.revision,
        "log": {"name": result.log.name, "sha256": result.log_sha256},
        "settings": dict(result.settings),
        "arguments": dict(result.arguments),
        "versions": dict(result.versions), "miner": dict(model.miner),
        "clock": analysis.clock_of(result.settings),
    }
    if model.clustering is not None:
        doc["cases"] = asdict(case_assignment(model.clustering))
        doc["scenarios"] = [
            {"name": name, "cases": d.cases, "measured_cases": d.measured,
             "median_seconds": analysis.seconds(d.median_s)}
            for name, d in model.durations.items()]
    if result.kind == "comparison":
        doc["comparison"] = result.summary
        doc["differences_by_map"] = _differences(result)
    if any(name.startswith("pipeline.") for name in files):
        doc["python"] = {"does": REPRODUCES[result.kind],
                         "does_not": NOT_REPRODUCED}
    doc["files"] = {name: {"sha256": digest(data)}
                    for name, data in files.items()}
    doc["case_ids_in_model"] = False
    return json.dumps(doc, indent=2, ensure_ascii=False).encode("utf-8")
