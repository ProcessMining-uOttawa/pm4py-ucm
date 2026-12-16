"""The 🧭 Next steps journey as a Use Case Map, generated from the guide's
own tables (``web/ucm_app/guide.py``: STAGES and RULES), so the model and
the app cannot drift apart (#194).

Each stage is a plug-in map behind a stub: a loop over an OR-fork with one
branch per card (any number of cards, in any order), each branch labelled
with the rule's condition. The analysis stages (Prepare › Mine › Explain ›
Compare) sit in one loop — a finding sends you back to the filters.

    python tools/guide_journey_ucm.py [OUT_DIR]

writes ``next_steps_journey.jucm`` (for jUCMNav) and one SVG per map.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "web"))

#: The stages that repeat together (the analysis loop).
LOOP = ("prepare", "mine", "explain", "compare")


def _q(text: str) -> str:
    """A process-tree leaf: pm4py's parser takes no quotes inside one."""
    return "'" + re.sub(r"['()]", "", text) + "'"


def tree_text(stages, rules) -> str:
    """The journey as pm4py process-tree text: per stage, a loop over a
    choice of its cards; the analysis stages in one loop."""
    def stage(sid):
        cards = [r for r in rules if r.stage == sid]
        if not cards:
            return "tau"
        return "*( tau, X( " + ", ".join(_q(r.title) for r in cards) + " ) )"
    before = [s for s, _ in stages if s not in LOOP
              and [x for x, _ in stages].index(s) < [x for x, _ in stages].index(LOOP[0])]
    after = [s for s, _ in stages if s not in LOOP and s not in before]
    parts = [stage(s) for s in before]
    parts.append("*( ->( " + ", ".join(stage(s) for s in LOOP) + " ), tau )")
    parts += [stage(s) for s in after]
    return "->( " + ", ".join(parts) + " )"


def build(out_dir: str) -> list:
    from pm4py.objects.process_tree.utils.generic import parse
    import pm4py_ucm as p
    from pm4py_ucm.objects.ucm.obj import UCM
    from ucm_app import guide

    tree = parse(tree_text(guide.STAGES, guide.RULES))
    ucm = p.convert_to_ucm(tree, decomposition={
        "on_root_sequence": True, "on_loop": True, "on_alternative": False,
        "on_parallel": False, "min_leaves_to_decompose": 1,
        "balance_ratio": 0.0})
    by_title = {re.sub(r"['()]", "", r.title): r for r in guide.RULES}
    stage_of_title = {t: r.stage for t, r in by_title.items()}
    label = dict(guide.STAGES)

    def resp_name(node):
        d = getattr(node, "_resp_def", None)
        return d.name if d is not None else None

    # Name each plug-in map (and its stub) after the stage its cards are in.
    names = {}
    for m in ucm.maps[1:]:
        stages = {stage_of_title.get(resp_name(n)) for n in m.nodes
                  if isinstance(n, UCM.RespRef)} - {None}
        if len(stages) == 1:
            names[m.name] = label[stages.pop()]
        elif stages or any(isinstance(n, UCM.Stub) for n in m.nodes):
            names[m.name] = "Analyse"     # the loop of the analysis stages
    names[ucm.maps[0].name] = "Next steps journey"
    for m in ucm.maps:
        new = names.get(m.name, m.name)
        for n in m.nodes:
            if isinstance(n, UCM.Stub) and n.name in names:
                n.set_name(names[n.name])
        m.set_name(new)

    # The rule's condition on the branch into its card; the converter's
    # synthetic [branchN] labels go.
    for m in ucm.maps:
        nxt = {}
        for c in m.connections:
            nxt.setdefault(id(c.source), c)
        for c in m.connections:
            if c.condition is not None and re.fullmatch(
                    r"branch\d+", c.condition.label or ""):
                c.set_condition(None)
        for c in m.connections:
            if not isinstance(c.source, UCM.OrFork):
                continue
            node, k = c.target, 0
            while k < 20 and not isinstance(node, (UCM.RespRef, UCM.OrFork,
                                                   UCM.OrJoin, UCM.EndPoint)):
                step = nxt.get(id(node))
                node, k = (step.target if step else None), k + 1
                if node is None:
                    break
            rule = by_title.get(resp_name(node)) if node is not None else None
            if rule is not None and rule.condition:
                c.set_condition(UCM.Condition(
                    label=rule.condition, expression="true",
                    description=f"{rule.title}: {rule.why}"))

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files = [p.write_ucm(ucm, str(out / "next_steps_journey.jucm"))]
    for m in ucm.maps:
        stem = re.sub(r"\W+", "_", m.name.lower()).strip("_")
        files.append(p.save_vis_ucm(ucm, str(out / f"journey_{stem}.svg"),
                                    parameters={"show_conditions": True},
                                    map=m.name))
    return files


#: Window ids as the docs name them.
WINDOW_NAMES = {"open": "Open…", "cols": "Log columns & costs…",
                "cm": "Cost model…",
                "filter": "Filter the log…", "rename": "Rename activities…",
                "overlay": "Performance overlay…",
                "split": "Split by attribute…",
                "decomp": "Custom decomposition", "save": "Save…",
                "quality": "Data quality"}


def docs_table() -> str:
    """The rules as the Markdown table of docs/next_steps.md."""
    from ucm_app import filterwin, guide
    tabs = {t[0]: t[2] for t in filterwin.TABS}
    stage = dict(guide.STAGES)
    rows = ["| Stage | Card | Suggested when | Opens | Also shown in |",
            "|---|---|---|---|---|"]
    for r in guide.RULES:
        a = r.action
        opens = a.view or WINDOW_NAMES[a.window]
        if a.tab:
            opens += f" › {tabs[a.tab]}"
        also = ", ".join(WINDOW_NAMES.get(c, c) for c in guide.contexts(r)
                         if c not in (a.view, a.window))
        rows.append(f"| {stage[r.stage]} | {r.title} | {r.condition} | "
                    f"{opens} | {also} |")
    return "\n".join(rows) + "\n"


if __name__ == "__main__":
    if sys.argv[1:2] == ["--docs"]:
        print(docs_table(), end="")
        sys.exit(0)
    for f in build(sys.argv[1] if len(sys.argv) > 1 else
                   os.path.join(str(ROOT), "design", "194-next-steps")):
        print(f)
