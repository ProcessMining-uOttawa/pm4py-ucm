"""The files of a result, and those of a project (without MCP)."""
from __future__ import annotations

import datetime
import json
import os
import tempfile
from pathlib import PurePath
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Mapping, Optional, Tuple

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


def _who(result: Result, people: Any, log: Any) -> Any:
    """``log`` with its performers named as ``people`` allows."""
    if people is None:
        return log
    from ..util.names import attribute_names
    for col in attribute_names(result.settings["resource_attribute"] or ""):
        if col in log.columns and people.hidden(col):
            held = log[col].dropna().unique()
            log = log.assign(**{col: log[col].map(
                {v: people.name(col, v) for v in held})})
    return log


def _part_names(result: Result, people: Any) -> Dict[str, str]:
    """What each part of a model split by its performers is called."""
    model, by = result.model, result.settings["split_attribute"]
    if model.split is None or not people.hidden(by):
        return {}
    new: Dict[str, str] = {}
    groups = 0
    for cell in model.split.family.cells:
        value = cell.values[0]
        if value.kind == "value":
            new[cell.label] = people.name(by, value.label)
        elif value.kind == "range":        # performers known by a number
            groups += 1
            new[cell.label] = f"Performers, group {groups}"
    return new


@contextmanager
def _renamed(result: Result, people: Any) -> Iterator[None]:
    """The performers drawn on the maps, named as ``people`` allows, for the
    time of a picture. One computation runs at a time."""
    from ..util.names import attribute_names, name_key
    if people is None:
        yield
        return
    log, ucm = result.model.mined.log, result.model.ucm
    new: Dict[Any, str] = {}
    for col in attribute_names(result.settings["resource_attribute"] or ""):
        if col in log.columns and people.hidden(col):
            for v in log[col].dropna().unique():
                new[str(v)] = new[name_key(v)] = people.name(col, v)
    parts = _part_names(result, people)
    undo: List[Any] = []

    def put(thing: Any, field: str, value: str) -> None:
        undo.append((thing, field, getattr(thing, field)))
        setattr(thing, field, value)
    try:
        # A component drawn on a map has the name of its definition.
        for x in {id(ref.cont_def): ref.cont_def for m in ucm.maps
                  for ref in m.cont_refs if ref.cont_def is not None}.values():
            if x.name in new:
                put(x, "_name", new[x.name])
        if parts:
            # The part's map, the stub that leads to it and its guard. An
            # activity of that name is on other elements, and stays.
            root = next(p.maps[0] for p in result.model.split.parts
                        if p.choice is not None)
            for part in result.model.split.parts:
                if part.choice is None:
                    label = part.cells[0].label
                    if label in parts:
                        put(part.maps[0], "_name", parts[label])
            for n in root.nodes:
                if n.name in parts:
                    put(n, "_name", parts[n.name])
            for c in root.connections:
                if c.condition is not None and c.condition.label in parts:
                    put(c.condition, "expression", "")
                    put(c.condition, "label", parts[c.condition.label])
        yield
    finally:
        for thing, field, value in reversed(undo):
            setattr(thing, field, value)


def _figures(result: Result, names: List[str], people: Any
             ) -> Dict[str, Any]:
    """The hover text of the scenarios ``names`` and of the whole log. Kept
    with the model: the next picture has the log's already."""
    from ..algo.cost import scenario_cases
    from ..algo.scenario_figures import element_figures
    model = result.model
    groups: Dict[str, Any] = scenario_cases(model.ucm, model.clustering)
    kept = model.figures.setdefault("named" if people is None else "masked",
                                    {})
    log = _who(result, people, model.mined.log)
    for name in [*names, ""]:
        if name not in kept:
            kept[name] = element_figures(
                model.ucm, log, groups[name] if name else None,
                tree=model.mined.tree, parameters=_parameters(result),
                currency=result.settings["currency"] or "")
    return {name: kept[name] for name in [*names, ""]}


def comparison_picture(result: Result, people: Any = None) -> bytes:
    """The comparison as an SVG page, drawn from the stored runs. With
    ``people`` (``analysis.Performers``), it names them as that allows."""
    from ..algo.scenario_evidence import case_assignment
    from ..algo.scenario_picture import comparison_svg
    model, asked = result.model, result.arguments
    with _renamed(result, people):
        return checked_svg(comparison_svg(
            model.ucm, model.traversals[asked["scenario_a"]],
            model.traversals[asked["scenario_b"]], model.durations,
            case_assignment(model.clustering),
            max_loop_iterations=result.settings["scenario_max_loop_iterations"],
            reference=result.id, figures=_figures(
                result, [asked["scenario_a"], asked["scenario_b"]], people),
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


def _measured(result: Result, people: Any = None) -> Any:
    """The model with the figures of the log on its elements, which the
    pictures show on pointing and the BPMN file carries. Done once, and
    again when the performers are to be named otherwise."""
    import pm4py_ucm
    model, shown = result.model, _overlay(result)
    named = "named" if people is None else "masked"
    if model.replay.get("annotated") == named:
        return model.ucm
    metrics = {"node_metrics": shown["overlay_nodes"],
               "edge_metrics": shown["overlay_edges"]}

    def view(log: Any) -> Any:
        return _who(result, people, log)
    model.replay["annotated"] = None
    if model.split is not None:
        model.split.annotate(**metrics, view=view)
    else:
        replay = bool(result.settings["overlay_replay"])
        pm4py_ucm.annotate_performance(
            model.ucm, view(model.mined.log), **metrics,
            traversal=analysis.replayed(model) if replay else None,
            tree=model.mined.tree if replay else None,
            parameters=_parameters(result))
    model.replay["annotated"] = named
    return model.ucm


def model_picture(result: Result, suffix: str, people: Any = None) -> bytes:
    """The model as the web app draws it, with its overlay and heat-map.
    With ``people`` (``analysis.Performers``), it names them as that
    allows."""
    import pm4py_ucm

    from ..visualization.ucm.svg import model_to_svg
    from ..visualization.ucm.variants.classic import heat_flag
    style, shown = result.settings["notation"], _overlay(result)
    palette = result.settings["overlay_heat_palette"]
    with _renamed(result, people):
        ucm = _measured(result, people)
    hot = shown["overlay_heatmap"]
    first = {k: shown[f"overlay_{k}s"][0]
             if hot and shown[f"overlay_{k}s"] else None
             for k in ("node", "edge")}
    whole = shown["overlay_heatmap_scope"] in ("global", "family")
    if suffix == ".svg":
        with _renamed(result, people):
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
    doc = ProjectDoc(log=result.log, config=config_of(result))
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
