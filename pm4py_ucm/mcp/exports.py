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
    kept = model.figures
    for name in [*names, ""]:
        if name not in kept:
            kept[name] = element_figures(
                model.ucm, model.mined.log, groups[name] if name else None,
                tree=model.mined.tree, parameters=_parameters(result),
                currency=result.settings["currency"] or "")
    return {name: kept[name] for name in [*names, ""]}


def comparison_picture(result: Result) -> bytes:
    """The comparison as an SVG page, drawn from the stored runs."""
    from ..algo.scenario_evidence import case_assignment
    from ..algo.scenario_picture import comparison_svg
    model, asked = result.model, result.arguments
    return checked_svg(comparison_svg(
        model.ucm, model.traversals[asked["scenario_a"]],
        model.traversals[asked["scenario_b"]], model.durations,
        case_assignment(model.clustering),
        max_loop_iterations=result.settings["scenario_max_loop_iterations"],
        reference=result.id, figures=_figures(
            result, [asked["scenario_a"], asked["scenario_b"]]),
    ).encode("utf-8"))


#: How the metrics of the default overlay are called in a legend.
_WORDS = {
    "median_time": "median service time",
    "sojourn_median_time": "median sojourn time (since the step before)",
    "traversal_frequency": "times passed",
    "traversal_percentage": "share at a choice (above 100% where a loop "
                            "repeats)",
    "frequency": "events", "traversal_cases": "cases"}


def overlay_at_start(log: Any) -> Dict[str, Any]:
    """The overlay settings the web app gives a log that is opened. They are
    written in the project, so that one emptied since stays empty."""
    time = ("median_time" if "start_timestamp" in log.columns
            else "sojourn_median_time")
    return {"overlay_nodes": [time, "traversal_frequency"],
            "overlay_edges": ["traversal_frequency", "traversal_percentage"],
            "overlay_heatmap": True, "overlay_heatmap_scope": "global"}


def overlay(settings: Mapping[str, Any], costs: bool) -> Dict[str, Any]:
    """The metrics written on the model and its heat-map, from the settings:
    as in the app, no cost without costs, no replay when it is off."""
    from ..algo.performance import without_replay
    out: Dict[str, Any] = {
        "overlay_heatmap": bool(settings["overlay_heatmap"]),
        "overlay_heatmap_scope": settings["overlay_heatmap_scope"]}
    for key in ("overlay_nodes", "overlay_edges"):
        picked = [m for m in settings[key] or () if costs or "cost" not in m]
        out[key] = picked if settings["overlay_replay"] \
            else without_replay(picked)
    return out


def _overlay(result: Result) -> Dict[str, Any]:
    return overlay(result.settings, bool(result.model.analysed.cost_columns))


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
    model, shown = result.model, _overlay(result)
    if model.replay.get("annotated"):
        return model.ucm
    metrics = {"node_metrics": shown["overlay_nodes"],
               "edge_metrics": shown["overlay_edges"]}
    if model.split is not None:
        model.split.annotate(**metrics)
    else:
        replay = bool(result.settings["overlay_replay"])
        pm4py_ucm.annotate_performance(
            model.ucm, model.mined.log, **metrics,
            traversal=analysis.replayed(model) if replay else None,
            tree=model.mined.tree if replay else None,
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
        svg = model_to_svg(
            ucm, style, heatmap=hot, node_metric=first["node"],
            edge_metric=first["edge"], heatmap_global=whole,
            currency=result.settings["currency"] or "",
            heat_palette=palette)
        return checked_svg(with_legend(svg, legend(result)).encode("utf-8"))
    heat = {f"heatmap_{k}": (m, heat_flag(m, palette)) if m else None
            for k, m in first.items()}
    return _saved_with(
        ucm, f"model{suffix}", lambda u, path: pm4py_ucm.save_vis_ucm(
            u, path, style=style,
            parameters={**heat, "heatmap_global": whole}))


def with_legend(svg: str, text: str) -> str:
    """The picture with its legend under it: the file is read alone."""
    import re
    import textwrap
    from xml.sax.saxutils import escape

    from ..visualization.ucm.svg import svg_body, svg_dimensions
    if not text:
        return svg
    w, h = svg_dimensions(svg)
    # Inside another picture, its size is in the units of that one.
    head, rest = svg_body(svg).split(">", 1)
    head = re.sub(r'\b(width|height)="[^"]*"', "", head).replace(
        "<svg", f'<svg width="{w:.2f}" height="{h:.2f}"', 1)
    size = min(16.0, max(9.0, w / 90))
    lines = textwrap.wrap(text, max(30, int(w / (size * 0.52))))
    full = h + size * (1.4 * len(lines) + 1)
    rows = "".join(
        f'<text x="{size:.1f}" y="{h + size * 1.4 * (i + 1):.1f}" '
        f'font-family="Arial, sans-serif" font-size="{size:.1f}" '
        f'fill="#444444">{escape(line)}</text>'
        for i, line in enumerate(lines))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{w:.0f}pt" height="{full:.0f}pt" '
            f'viewBox="0 0 {w:.2f} {full:.2f}">'
            f'<rect width="{w:.2f}" height="{full:.2f}" fill="#ffffff"/>'
            f'{head}>{rest}{rows}</svg>')


#: All that the renderers write.
_SVG_TAGS = {"svg", "g", "a", "title", "desc", "text", "tspan", "path",
             "polygon", "polyline", "ellipse", "circle", "rect", "line",
             "defs", "marker", "clipPath", "linearGradient", "stop", "style",
             "use", "symbol", "pattern"}


#: The style rules they write: a link that was followed, and what is dimmed
#: around a highlighted route.
_SVG_STYLE = (r"\s*((text:target|svg\.[\w-]+ g\.\w+(:not\(\.[\w-]+\))?"
              r"(,svg\.[\w-]+ g\.\w+(:not\(\.[\w-]+\))?)*)"
              r"\{(fill:#?\w+|opacity:[\d.]+)\}\s*)*")
_SVG_NAMESPACED = {"{http://www.w3.org/1999/xlink}href",
                   "{http://www.w3.org/1999/xlink}title",
                   "{http://www.w3.org/XML/1998/namespace}space"}


def checked_svg(data: bytes) -> bytes:
    """``data``, if nothing in it can run or reach outside the picture. The
    names in it come from a log, and the file is opened in a browser. The
    renderers write them as text; this is the check that they did."""
    import re
    import xml.etree.ElementTree as ET

    def refuse(what: str) -> None:
        raise ValueError(f"The picture would hold {what}: it was not made.")

    class Page(ET.TreeBuilder):
        """What stands before the drawing can name a file elsewhere."""

        def pi(self, target: str, text: Any = None) -> Any:
            refuse("an instruction to the reader")

        def doctype(self, *_what: Any) -> None:
            refuse("a document type")

    def reaches_out(css: str) -> bool:
        # A backslash could spell either word.
        return "@import" in css.lower() or "\\" in css or any(
            not to.strip(" \"'").startswith("#")
            for to in re.findall(r"url\(([^)]*)", css, re.I))
    # What our own renderer wrote; expat loads nothing from outside.
    page = ET.fromstring(  # nosec B314
        data, ET.XMLParser(target=Page()))  # nosec B314
    ids = {el.get("id") for el in page.iter()}
    for el in page.iter():
        space, _, tag = str(el.tag).rpartition("}")
        if tag not in _SVG_TAGS or space != "{http://www.w3.org/2000/svg":
            refuse(f"an element {tag[:20]!r}")
        if tag == "style" and not re.fullmatch(_SVG_STYLE, el.text or ""):
            refuse("a style of its own")
        for name, value in el.attrib.items():
            if name.startswith("{") and name not in _SVG_NAMESPACED:
                refuse("an attribute that is not a picture's")
            name = name.rpartition("}")[2].lower()
            if name.startswith("on"):
                refuse("a program")
            if name in ("href", "src") and not (
                    value.startswith("#") and value[1:] in ids):
                refuse("a link to elsewhere")
            if name not in ("id", "class", "title") \
                    and not name.startswith("data-") and "(" in value \
                    and reaches_out(value):
                refuse("a style from elsewhere")
    return data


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


AS_IS, PARTLY = "as in the log", "in some columns as in the log"
NONE = "none in the log"
_OUTCOMES = {"keep": AS_IS, "pseudonymise": "pseudonyms", "bin": "ranges",
             "drop": "left out", "numbers": "numbers only"}


def named(config: Mapping[str, Any], columns: Any) -> Dict[str, str]:
    """How case ids, performers and roles are written once the privacy step
    of ``config`` is applied, for a log with these ``columns``: in every
    column that some setting reads them from."""
    from ..util.names import attribute_names
    from ..util.privacy import column_action
    step, here = privacy_of(config["filter_spec"]), set(columns)

    def said(among: Any) -> str:
        got = {_OUTCOMES[column_action(c, step)] for c in among
               if c in here or column_action(c, step) == "drop"}
        return (NONE if not got else PARTLY if AS_IS in got and len(got) > 1
                else " or ".join(sorted(got)))
    model = config["cost_model"] or {}
    tables = (model, model.get("working_hours") or {},
              config["business_calendar"] or {})
    not_people = {None, "", "concept:name", "case:concept:name"}
    people = {"org:resource",
              *attribute_names(config["resource_attribute"] or ""),
              *(t.get("resource_column") for t in tables)}
    roles = {"org:role", *(t.get("role_column") for t in tables)}
    return {"case_ids": said({"case:concept:name"}),
            "performers": said(people - not_people - {"org:role"}),
            "roles": said(roles - not_people - {"org:resource"})}


def settings_may_name_people(config: Mapping[str, Any],
                             protected: bool) -> bool:
    """Whether the settings, as a file repeats them, can hold a name as it
    was typed, whatever the privacy step does to the log."""
    spec = dict(config["filter_spec"] or ())
    typed = (spec.get("attr_expr"), config.get("family_include_values"),
             config.get("compare_a"), config.get("compare_b"))
    if any(typed):
        return True
    return not protected and bool(
        people_in(config)
        or (config["dependencies"] or {}).get("confirmed_by")
        or any(r.get("decided_by") or r.get("reason") for r in (
            config["route_rules"] or {}).get("rules") or ()))


def named_in_files(result: Result, protected: bool) -> str:
    """What a user is told of the people named in the files of a result."""
    who = named(result.settings, result.model.mined.log.columns)
    return (f"Names of performers in the files: {who['performers']}; "
            f"of roles: {who['roles']}."
            + (" The manifest, and a program, also repeat the settings, in "
               "which names can stand as they were typed."
               if settings_may_name_people(result.settings, protected)
               else ""))


def bundle(project: Project, doc: ProjectDoc, *,
           protected: bool = False) -> bytes:
    """The project with its log: see :func:`bundle_and_left_out`."""
    return bundle_and_left_out(project, doc, protected=protected)[0]


def bundle_and_left_out(project: Project, doc: ProjectDoc, *,
                        protected: bool = False) -> Tuple[bytes, int]:
    """The project with its log, and how many rates, shifts and permissions
    were left out since the log has nobody of that name. With the privacy step on, the log is the one
    after that step (:func:`named` says what the step hides)."""
    from ..project.io import save_bundle
    privacy = privacy_of(doc.config["filter_spec"])
    if not privacy and not project.shown:
        return save_bundle(doc, project.doc.log.name, project.file), 0
    from ..project.privacy import left_out, pseudonymised_bundle
    from ..util.privacy import no_mapping, pseudonymise
    # The file has the names that are not to be shown: the log is written.
    opts = dict(privacy or {})
    opts["attributes"] = dict(opts.get("attributes") or ())
    log, mapping = (pseudonymise(project.log, **opts) if privacy
                    else (project.log, no_mapping()))
    return pseudonymised_bundle(doc, log, mapping, project.doc.log.name,
                                original_log=project.log, strict=protected
                                ), left_out(doc, mapping,
                                            strict=protected)["people"]


def without_people(doc: ProjectDoc) -> Tuple[ProjectDoc, int]:
    """``doc`` for a file of a protected server: without the dashboards and
    the rows that name people, and how many rows that is."""
    import dataclasses

    from ..project.privacy import without_people as limited
    config, gone = limited(doc.config)
    return dataclasses.replace(
        doc, config=config, dashboards=None, extra={},
        # The columns by their own names.
        log=dataclasses.replace(doc.log, csv_columns=None)), gone


def people_in(config: Mapping[str, Any]) -> int:
    """How many rates, shifts and permissions of ``config`` name people or
    roles."""
    from ..project.privacy import without_people as limited
    return limited(config)[1]


def stem(name: str) -> str:
    """``claims.xes.gz`` as the base of a file name."""
    import re
    base = PurePath(name).name
    for ext in (".gz", ".zip", ".xes", ".csv", ".tsv", ".txt", ".xlsx",
                ".xlsm", ".xls", ".parquet", ".pq"):
        if base.lower().endswith(ext):
            base = base[:-len(ext)]
    return re.sub(r"[^\w.-]+", "_", base).strip("._-")[:60] or "project"


def program(result: Result, notebook: bool, *,
            protected: bool = False) -> bytes:
    """The Python that computes this result again from the log."""
    from ..project import codegen
    from ..project.codegen import ApprovedNames
    from ..project.privacy import without_people as limited
    config = config_of(result)
    if protected:                   # no row is lost: see people_in
        config = limited(config)[0]
    doc = ProjectDoc(log=result.log, config=config)
    make = codegen.generate_notebook if notebook else codegen.generate_script
    return make(
        doc, include_scenarios=result.kind != "model", include_family=False,
        include_dashboards=False, comparison=result.kind == "comparison",
        describe_case_ids=False,
        approved_names=None if result.shown is None else ApprovedNames(
            result.names_given, protected, result.column_numbers)
    ).encode("utf-8")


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


def manifest(result: Result, files: Mapping[str, bytes], *,
             protected: bool = False) -> bytes:
    """What a reader of the files needs to trace a figure back. On a
    ``protected`` server, without the settings that name people."""
    from dataclasses import asdict

    from ..algo.scenario_evidence import case_assignment
    model, settings, gone = result.model, dict(result.settings), 0
    who = named(settings, model.mined.log.columns)
    if protected:
        from ..project.privacy import without_people as limited
        settings, gone = limited(settings)
    doc: Dict[str, Any] = {
        "format": "pm4py-ucm-mcp-manifest", "manifest_version": 1,
        "result": result.id, "kind": result.kind,
        "project": result.project_id, "revision": result.revision,
        "log": {"name": result.log.name, "sha256": result.log_sha256},
        "settings": settings,
        "performers": who["performers"], "roles": who["roles"],
        "settings_may_name_people": settings_may_name_people(
            result.settings, protected),
        "arguments": dict(result.arguments),
        "versions": dict(result.versions), "miner": dict(model.miner),
        "clock": analysis.clock_of(result.settings),
    }
    if result.shown is not None:
        doc["names"] = {
            "what": "Activities and columns have the names that the user "
                    "approved, or else a number.",
            "activities_with_a_number": result.shown.activities_replaced,
            "columns_with_a_number": result.shown.columns_replaced,
            "activities_merged": result.shown.merged}
    if gone:
        doc["settings_left_out_since_they_name_people"] = gone
    if result.kind != "comparison" and {"model.svg", "model.png"} & set(files):
        doc["overlay"] = {**_overlay(result), "legend": legend(result)}
    if model.split:
        doc["split"] = [{
            "attribute": a.source_name, "cases": a.total_cases,
            "value": "the first one recorded in the case",
            "cases_with_a_later_value": a.late_cases,
            "cases_with_different_values": a.mixed_cases}
            for a in model.split.family.attributes]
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
