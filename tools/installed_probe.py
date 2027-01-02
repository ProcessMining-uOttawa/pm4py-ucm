"""Check the package as it is installed, with and without its extras (#383).

The suite runs on the checkout, with every extra. What a user installs is a
wheel, often without them: a file left out of it, or an import of pandas, of
PM4Py or of the MCP SDK at the wrong place, shows only there. Run this with
the Python of an environment in which the wheel is installed, from a folder
that is not the checkout::

    python installed_probe.py none     # pip install pm4py_ucm
    python installed_probe.py pm4py    # pip install "pm4py_ucm[pm4py]"
    python installed_probe.py mcp      # pip install "pm4py_ucm[mcp]"

``tests.yml`` does (job ``installed``). It prints ``ok`` and what it checked,
or fails with what is wrong. It needs nothing but the package.

``--pretend`` makes the packages that an extra leaves out impossible to
import, where they are installed: the suite runs the three checks that way on
the checkout (``tests/test_installed_probe.py``), so that the probe itself is
tested on every push. It does not replace the real environments: a file
missing from the wheel shows only there.
"""
from __future__ import annotations

import importlib
import importlib.util
import sys
from typing import Callable, Dict, List

#: What each extra must leave out: not installed, so not importable.
ABSENT = {"none": ("pandas", "pm4py", "mcp", "streamlit"),
          "pm4py": ("mcp", "streamlit"),
          "mcp": ("streamlit",)}


def _loaded(*packages: str) -> List[str]:
    return sorted(m for m in sys.modules if m.split(".")[0] in packages)


def check_none() -> List[str]:
    """The core: the package imports, every public name is there, and a
    model is built and written without pandas or PM4Py."""
    import pm4py_ucm
    said = [f"pm4py_ucm {pm4py_ucm.__version__}"]
    missing = [n for n in pm4py_ucm.__all__ if not hasattr(pm4py_ucm, n)]
    assert not missing, f"public names that are not there: {missing}"
    unknown = sorted(pm4py_ucm.EXPERIMENTAL - set(pm4py_ucm.__all__))
    assert not unknown, f"experimental names that are not public: {unknown}"
    said.append(f"{len(pm4py_ucm.__all__)} public names")
    from importlib import resources
    assert resources.files("pm4py_ucm").joinpath("py.typed").is_file(), \
        "py.typed is not in the installed package"
    UCM = pm4py_ucm.UCM
    model = UCM(name="probe")
    root = model.add_map(name="Main")
    start = root.add_node(UCM.StartPoint(name="start"))
    task = root.add_node(UCM.RespRef(
        resp_def=model.get_or_add_responsibility("Check")))
    end = root.add_node(UCM.EndPoint(name="end"))
    root.add_connection(start, task)
    root.add_connection(task, end)
    rule = pm4py_ucm.RouteRule("r", "required", ("Check",))
    got = pm4py_ucm.check_redesign(model, [rule]).results[0]
    assert got.verdict == "passes", got
    said.append("a model is built and checked")
    return said


def check_pm4py() -> List[str]:
    """With PM4Py (and so pandas): the analyses give known answers on a log
    written here, and a model is mined."""
    said = check_none()
    import pandas as pd

    import pm4py_ucm
    t0 = pd.Timestamp("2026-01-05", tz="UTC")
    rows = []
    for k in range(40):
        day = t0 + pd.Timedelta(days=k)
        # File for an hour, a wait of two, then Pay for an hour.
        for act, begin, end in (("File", 0, 1), ("Pay", 3, 4)):
            rows.append({"case:concept:name": f"c{k:02}", "concept:name": act,
                         "start_timestamp": day + pd.Timedelta(hours=begin),
                         "time:timestamp": day + pd.Timedelta(hours=end),
                         "case:kind": "car" if k % 2 else "home"})
    log = pd.DataFrame(rows)
    hot = pm4py_ucm.find_hotspots(log)
    assert hot.rankings["waiting_time"].total == 40 * 2 * 3600, hot
    assert hot.rankings["service_time"].total == 40 * 2 * 3600, hot
    work = pm4py_ucm.analyse_workload(log, by=None, every="day")
    assert sum(x.events for x in work.loads) == 80, work
    values = pm4py_ucm.case_values(log, "kind", grouped=False)
    assert {v: len(ids) for v, ids in pm4py_ucm.cases_by_value(
        values).items()} == {"home": 20, "car": 20}
    said.append("hot spots, workload and groups by value: known answers")
    model = pm4py_ucm.discover_ucm_inductive(log)
    assert pm4py_ucm.validate_ucm(model) == []
    rule = pm4py_ucm.RouteRule("r", "required", ("File", "Pay"))
    assert pm4py_ucm.check_redesign(model, [rule]).results[0].verdict == \
        "passes"
    said.append("a model is mined and checked")
    return said


def check_mcp() -> List[str]:
    """With the MCP SDK: the server is built in a working folder of its
    own, lists its tools, and answers on a log written there. Importing its
    module is not enough: the tools are registered, and their modules
    imported, when the server is built."""
    said = check_pm4py()
    from importlib import metadata
    scripts = [e.name for e in metadata.entry_points(group="console_scripts")]
    # A checkout that is not installed has no command.
    assert PRETEND or "pm4py-ucm-mcp" in scripts, \
        "the pm4py-ucm-mcp command is missing"
    cli = importlib.import_module("pm4py_ucm.mcp.cli")
    assert callable(cli.main)
    tools, cases = _served()
    wanted = {"open_log", "describe_log", "find_hotspots", "estimate_change",
              "compare_cohorts", "check_redesign"}
    assert wanted <= tools, f"tools that the server lacks: {wanted - tools}"
    assert cases == 40, f"find_hotspots counted {cases} cases, not 40"
    said.append(f"the MCP server is built, lists {len(tools)} tools and "
                f"answers; its command is installed")
    return said


def _served() -> tuple:
    """The names of the tools of a server built here, and how many cases
    its ``find_hotspots`` counts on a log of forty."""
    import tempfile
    from pathlib import Path

    import anyio
    import pandas as pd
    from mcp import Client

    from pm4py_ucm.mcp.policy import Policy
    from pm4py_ucm.mcp.server import build_server
    t0 = pd.Timestamp("2026-01-05")
    rows = [{"case": f"c{k:02}", "activity": act,
             "start": t0 + pd.Timedelta(days=k, hours=begin),
             "end": t0 + pd.Timedelta(days=k, hours=begin + 1)}
            for k in range(40) for act, begin in (("File", 0), ("Pay", 3))]

    async def main(folder: str) -> tuple:
        pd.DataFrame(rows).to_csv(Path(folder) / "log.csv", index=False)
        async with Client(build_server(Policy.create(Path(folder)))) as c:
            names = {t.name for t in (await c.list_tools()).tools}
            opened = await c.call_tool("open_log", {"path": "log.csv"})
            assert not opened.is_error, opened.content
            hot = await c.call_tool("find_hotspots", {
                "source": opened.structured_content["project"]})
            assert not hot.is_error, hot.content
            return names, hot.structured_content["cases"]

    with tempfile.TemporaryDirectory() as folder:
        return anyio.run(main, folder)


CHECKS: Dict[str, Callable[[], List[str]]] = {
    "none": check_none, "pm4py": check_pm4py, "mcp": check_mcp}


PRETEND = False


class _Absent:
    """Refuses to import some packages, as if they were not installed."""

    def __init__(self, packages: tuple) -> None:
        self.packages = packages

    def find_spec(self, name: str, path: object = None,
                  target: object = None) -> None:
        if name.split(".")[0] in self.packages:
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
        return None


def main(argv: List[str]) -> int:
    pretend = "--pretend" in argv
    argv = [a for a in argv if a != "--pretend"]
    if len(argv) != 1 or argv[0] not in CHECKS:
        print(f"usage: installed_probe.py [--pretend] {'|'.join(CHECKS)}")
        return 2
    extra = argv[0]
    if pretend:
        global PRETEND
        PRETEND = True
        sys.meta_path.insert(0, _Absent(ABSENT[extra]))
    else:
        here = [p for p in ABSENT[extra]
                if importlib.util.find_spec(p) is not None]
        assert not here, (f"{here} can be imported: this is not an "
                          f"environment with the extra {extra!r} only")
    said = CHECKS[extra]()
    loaded = _loaded(*ABSENT[extra])
    assert not loaded, f"imported though not installed: {loaded}"
    if extra != "mcp":
        assert not _loaded("mcp"), "the MCP SDK was imported"
    print("ok: " + "; ".join(said))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
