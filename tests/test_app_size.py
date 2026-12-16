"""Guards on the size and shape of the web app's code (#311, part of #305).

The app script shrinks as features move out to modules that import and
test on their own. These tests keep what has been gained: each holds a
number or a list that may go down and not up without a stated reason.
Raising one is allowed; it needs its reason in the pull request.

They read the source with ``ast`` and import nothing of the app.
"""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "web" / "ucm_app"
APP = PKG / "app.py"

#: The app script's ceiling, in lines: a little above its size when this
#: was last lowered (1,629 after the start page and the cost screen and
#: replay gate left, #315), so that comments, annotations and clearer
#: orchestration fit. Lower it after each extraction. The planning target
#: was 500 to 1,500 lines.
APP_LINES = 1_680
#: Uses of ``globals()`` in the app script: two, neither to compute a fact
#: (#317). None elsewhere in the package.
APP_GLOBALS = 2
#: A function longer than this is on the list below, with its reason.
LONG = 150
LONG_FUNCTIONS = {
    # The app script: each waits for the issue that moves or cuts it.
    ("costmodel_ui.py", "_cost_model_window"):
        "the cost model window: its table, its checks and its buttons",
    ("columns_ui.py", "_wide_mapper"):
        "the wide-table mapper: one step of the Open window",
    ("projects_ui.py", "_save_window"):
        "the Save window: three cards, the export check and the log export",
    ("columns_ui.py", "_column_mapper"):
        "the column mapper, shared by two windows",
    ("projects_restore.py", "_apply_project_config"):
        "project restore: every setting the registry does not carry",
    # Moved whole out of the script (#309): cutting them up is a change of
    # its own, with the tutorial's journeys as its check.
    ("tutorial_ui.py", "dialog"): "the Tutorial window, three tabs",
    ("tutorial_ui.py", "strip"): "the mission strip, its two states",
    # Moved whole with the Filters window (#312).
    ("filterwin_ui.py", "_fw_privacy_tab"):
        "the Privacy tab: its switches, its table and the smallest group",
    # Moved whole as the first view (#313): cut up after the plan's second
    # checkpoint has settled what a view is handed.
    ("organisation_ui.py", "_organisation_view"):
        "the Organisation view, its three tabs",
    # Moved whole as the first view that was script body (#313): its
    # statements are the script's, in the script's order.
    ("dashboards_ui.py", "_dashboards_view"):
        "the Dashboards view: one page built from one fact table",
    ("gate_ui.py", "screen_and_gate"):
        "the cost screen and the replay gate: script body moved whole "
        "(#315), its statements in the script's order",
    ("rail_ui.py", "_rail"):
        "the rail: one sidebar block, moved whole; it returns what the "
        "script reads of it",
    # Cut into one function per tab (#337), each moved whole.
    ("family_ui.py", "_family_view"):
        "the Family view: its title, the attribute row and the three tabs' "
        "calls",
    ("family_ui.py", "_cells_tab"):
        "the Cells tab: its settings, the mining, the grid and the cells",
    ("family_ui.py", "_compare_tab"):
        "the Compare tab: the ranking, two cells, their models, activities "
        "and choices",
    ("family_ui.py", "_report_tab"):
        "the Report tab: the report and every model file",
    ("family_ui.py", "_mine_family"):
        "a cached computation with its progress",
    ("model_ui.py", "_model_view"):
        "the Model view: counts, notes, toolbar, diagram and downloads",
    ("scenarios_ui.py", "_scenarios_view"):
        "the Scenarios view: its settings, three tabs and the Export menu",
    # Modules moved out of V6 as they were (#196).
    ("logdata.py", "_apply_log_filters"):
        "every filter stage in its order, which a test holds to the "
        "window's tabs and to the exported script",
    ("mining.py", "_mine"): "the cached mining, with its replay and progress",
}
#: Module-level values that a module itself changes, with the reason each
#: is not a user's or a run's state. A module is imported once and shared
#: by every session: nothing of a session may live in one.
MODULE_STATE = {
    ("assets.py", "_READ"): "files of the package, read once per change",
}

_MUTATES = {"append", "add", "update", "setdefault", "pop", "clear",
            "extend", "insert", "remove", "popitem", "discard"}


def _modules():
    return sorted(PKG.glob("*.py"))


def _tree(path):
    return ast.parse(path.read_text(encoding="utf-8"))


def test_the_app_script_stays_under_its_ceiling():
    lines = len(APP.read_text(encoding="utf-8").splitlines())
    assert lines <= APP_LINES, (
        f"app.py has {lines} lines, over its ceiling of {APP_LINES}: move "
        "the new code to a module, or raise the ceiling with the reason.")
    # A ceiling far above the script guards nothing: lower it.
    assert APP_LINES - lines <= 200, (
        f"app.py has {lines} lines: lower APP_LINES to about {lines + 60}.")


def test_no_new_use_of_globals():
    def count(path):
        return sum(1 for n in ast.walk(_tree(path))
                   if isinstance(n, ast.Call)
                   and isinstance(n.func, ast.Name)
                   and n.func.id == "globals")
    assert count(APP) <= APP_GLOBALS
    elsewhere = {p.name: count(p) for p in _modules() if p != APP}
    assert not any(elsewhere.values()), elsewhere


def test_a_long_function_is_a_documented_exception():
    found = {}
    for path in _modules():
        for node in _tree(path).body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                size = node.end_lineno - node.lineno + 1
                if size > LONG:
                    found[(path.name, node.name)] = size
    new = {k: v for k, v in found.items() if k not in LONG_FUNCTIONS}
    assert not new, (
        f"over {LONG} lines and not on the list: {new}. Cut it up, or add "
        "it to LONG_FUNCTIONS with its reason (a function moved whole "
        "counts).")
    gone = sorted(k for k in LONG_FUNCTIONS if k not in found)
    assert not gone, f"no longer over {LONG} lines: take off the list {gone}"
    assert all(reason.strip() for reason in LONG_FUNCTIONS.values())


def _imports_the_script(tree) -> bool:
    """Whether a module's source imports the app script, in any of the
    forms an import takes: ``import ucm_app.app``, ``from ucm_app.app
    import x``, ``from ucm_app import app``, and the relative ``from .
    import app`` and ``from .app import x``."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(a.name == "ucm_app.app" or a.name.startswith("ucm_app.app.")
                   for a in node.names):
                return True
        elif isinstance(node, ast.ImportFrom):
            names = [a.name for a in node.names]
            if node.level:                       # relative, from the package
                if node.module == "app" or (node.module is None
                                            and "app" in names):
                    return True
            elif node.module == "ucm_app.app" or (node.module == "ucm_app"
                                                  and "app" in names):
                return True
    return False


def test_no_module_imports_the_app_script():
    """The script uses the modules, never the other way round: a module
    that imported it would run the whole app on import."""
    for path in _modules():
        assert not _imports_the_script(_tree(path)), path.name


def test_the_check_on_imports_sees_every_form():
    for line in ("import ucm_app.app", "import ucm_app.app as a",
                 "from ucm_app.app import x", "from ucm_app import ui, app",
                 "from . import app", "from .app import x",
                 "def f():\n    from . import app"):
        assert _imports_the_script(ast.parse(line)), line
    for line in ("import ucm_app.ui", "from ucm_app import ui",
                 "from . import ui", "from .ui import app_bar",
                 "from ucm_app.application import x"):
        assert not _imports_the_script(ast.parse(line)), line


def _mutable_defaults(tree):
    """The functions (methods and nested ones too) with a list, a dict or
    a set as a parameter's default: one object, made at import and shared
    by every call and so by every session."""
    made = (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp,
            ast.SetComp)
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                 ast.Lambda)):
            continue
        for default in node.args.defaults + [
                d for d in node.args.kw_defaults if d is not None]:
            if isinstance(default, made) or (
                    isinstance(default, ast.Call)
                    and isinstance(default.func, ast.Name)
                    and default.func.id in ("dict", "list", "set",
                                            "defaultdict", "OrderedDict",
                                            "deque")):
                found.append(getattr(node, "name", "<lambda>"))
    return found


def test_no_function_has_a_mutable_default():
    """The check on module state below does not see a default argument:
    this one does (the review of #327). The script is included."""
    found = {(p.name, name) for p in _modules()
             for name in _mutable_defaults(_tree(p))}
    assert not found, (
        f"a default made once and shared by every session: {sorted(found)}."
        " Use None and make the value in the body.")


def test_the_check_on_defaults_sees_what_it_should():
    bad = ast.parse(
        "def a(x=[]): pass\n"
        "def b(*, x={}): pass\n"
        "class C:\n    def c(self, x=set()): pass\n"
        "def d():\n    def e(x=dict()): pass\n"
        "def fine(x=(), y=None, z='', n=0, t=tuple()): pass\n")
    assert sorted(_mutable_defaults(bad)) == ["a", "b", "c", "e"]


def _changed_module_values(path):
    """Module-level names bound to a list, dict or set that the module
    itself changes somewhere (an item set, a method that mutates), and the
    names declared ``global``.

    A heuristic, not a proof. It reads top-level bindings and direct
    changes by name. It does not follow a value through another name
    (``t = TABLE; t[k] = v``), an attribute of a module-level object, or a
    value handed to a function that changes it; a new module-level
    singleton and a new ``st.cache_resource`` are for the review, and what
    two sessions share is checked for real by the two-context journey of
    the browser tests."""
    tree = _tree(path)
    tables = set()
    for node in tree.body:
        target = value = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            target, value = node.target, node.value
        if isinstance(target, ast.Name) and (
                isinstance(value, (ast.Dict, ast.List, ast.Set, ast.ListComp,
                                   ast.DictComp, ast.SetComp))
                or (isinstance(value, ast.Call)
                    and isinstance(value.func, ast.Name)
                    and value.func.id in ("dict", "list", "set",
                                          "defaultdict", "OrderedDict",
                                          "deque"))):
            tables.add(target.id)
    changed = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Global):
            changed.update(node.names)
        elif isinstance(node, (ast.Assign, ast.Delete, ast.AugAssign)):
            targets = (node.targets if not isinstance(node, ast.AugAssign)
                       else [node.target])
            for t in targets:
                if (isinstance(t, ast.Subscript)
                        and isinstance(t.value, ast.Name)
                        and t.value.id in tables):
                    changed.add(t.value.id)
        elif (isinstance(node, ast.Call)
              and isinstance(node.func, ast.Attribute)
              and node.func.attr in _MUTATES
              and isinstance(node.func.value, ast.Name)
              and node.func.value.id in tables):
            changed.add(node.func.value.id)
    return changed


def test_no_session_state_in_a_module_variable():
    found = {(p.name, name) for p in _modules() if p != APP
             for name in _changed_module_values(p)}
    new = sorted(found - set(MODULE_STATE))
    assert not new, (
        f"a module changes its own module-level value: {new}. A module is "
        "shared by every session: keep a session's state in "
        "st.session_state, or add the name to MODULE_STATE with the reason "
        "it is nobody's state.")
    assert set(MODULE_STATE) <= found, "take what is gone off MODULE_STATE"


def test_the_check_on_module_state_sees_what_it_should(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text(
        "SEEN = {}\nORDER = []\nFIXED = {'a': 1}\nN = 0\n"
        "def note(k):\n    SEEN[k] = True\n    ORDER.append(k)\n"
        "def bump():\n    global N\n    N += 1\n", encoding="utf-8")
    assert _changed_module_values(bad) == {"SEEN", "ORDER", "N"}


def test_no_test_reads_a_rebuilt_source():
    """The app's source was once rebuilt as one text from marker lines so
    that tests could cut slices of it (``tests/app_source.py``, retired by
    #315). A test imports the module that holds the code, or reads that
    module's own file (``tests/ucm_sources.py``)."""
    assert not (ROOT / "tests" / "app_source.py").exists()
    marker = re.compile(r"^# \(.* — moved to ucm_app/\w+\.py\)$", re.M)
    assert not marker.search(APP.read_text(encoding="utf-8")), (
        "a marker line is back in app.py: nothing reads them any more")
    mention = "app" + "_source"
    using = sorted(p.name for p in (ROOT / "tests").glob("test_*.py")
                   if mention in p.read_text(encoding="utf-8")
                   and p.name != Path(__file__).name)
    assert not using, using
    # Nor is a definition read from the package run as text (Codex's
    # review of #357): behaviour is tested on the imported function.
    run_text = re.compile(r"exec\((compile\()?[^\n]*\bdefinitions?\(")
    running = sorted(p.name for p in (ROOT / "tests").glob("test_*.py")
                     if run_text.search(p.read_text(encoding="utf-8")))
    assert not running, running


def test_the_static_text_is_in_files_read_when_they_change(tmp_path,
                                                           monkeypatch):
    """The viewer's page and the style sheet (#311): files of the package,
    read once and again only after a change, with one kind of line end."""
    import os
    import sys
    sys.path.insert(0, str(ROOT / "web"))
    from ucm_app import assets
    for name in ("svg_viewer.html", "app.css"):
        assert (assets.DIR / name).is_file()
        assert "\r" not in assets.text(name)
    viewer = assets.text("svg_viewer.html")
    for mark in ("__HEIGHT__", "__LABEL_JSON__", "__SVG_B64__"):
        assert mark in viewer
    assert viewer.lstrip().startswith("<style>")
    assert viewer.rstrip().endswith("</script>")
    assert ".stApp { background: var(--pm-paper); }" in assets.text("app.css")
    assert "<style" not in assets.text("app.css")
    # A change shows at the next read, with no reload of the module.
    monkeypatch.setattr(assets, "DIR", tmp_path)
    monkeypatch.setattr(assets, "_READ", {})
    page = tmp_path / "page.css"
    page.write_bytes(b"a { color: red }\r\n")
    assert assets.text("page.css") == "a { color: red }\n"
    page.write_bytes(b"a { color: blue }\n")
    stamp = page.stat().st_mtime + 5
    os.utime(page, (stamp, stamp))
    assert assets.text("page.css") == "a { color: blue }\n"
    # The app reads both by name where it used to hold the text.
    src = APP.read_text(encoding="utf-8")
    ui = (PKG / "ui.py").read_text(encoding="utf-8")
    assert '_SVG_VIEWER_ASSET = "svg_viewer.html"' in ui
    assert "_assets.text(_SVG_VIEWER_ASSET)" in ui
    assert '_assets.text("app.css")' in src


def test_the_shared_record_stays_the_open_log_and_its_filter():
    """``inputs.OpenLog`` is what every view is handed (#313): the log and
    the filter in force, six fields. A setting, a model or anything one
    view alone needs goes in that view's own record. Adding a field here
    is how a small shared record becomes the catch-all the plan forbids:
    it needs its reason in the pull request, like the other guards."""
    def fields(module, record):
        """A record's field names, read from the source: a module with
        Streamlit in it is not imported here."""
        node = next(n for n in _tree(PKG / module).body
                    if isinstance(n, ast.ClassDef) and n.name == record)
        return tuple(n.target.id for n in node.body
                     if isinstance(n, ast.AnnAssign))

    shared = fields("inputs.py", "OpenLog")
    assert shared == ("log_bytes", "log_kind", "csv_columns", "log_hash",
                      "log_name", "filter_spec")
    # The module is pure: values handed over, no Streamlit.
    source = (PKG / "inputs.py").read_text(encoding="utf-8")
    assert "streamlit" not in source.split('"""', 2)[2]
    # Both consumers hold it rather than repeat its fields.
    for module, record in (("guide.py", "Run"),
                           ("organisation_ui.py", "Inputs"),
                           ("dashboards_ui.py", "Inputs"),
                           ("scenarios_ui.py", "Inputs"),
                           ("model_ui.py", "Inputs"),
                           ("family_ui.py", "Inputs"),
                           ("family_ui.py", "CellsTab"),
                           ("family_ui.py", "CompareTab"),
                           ("family_ui.py", "ReportTab")):
        own = fields(module, record)
        assert own[0] == "log", (module, own)
        assert not set(own) & set(shared), (module, own)
        # ... and as that record, not as anything named ``log``.
        node = next(n for n in _tree(PKG / module).body
                    if isinstance(n, ast.ClassDef) and n.name == record)
        assert ast.unparse(node.body[1].annotation) == "OpenLog", module


def test_pillow_s_pixel_limit_is_raised_in_one_place():
    """Large composites (family grids, decomposed stacks) need Pillow's
    limit raised. One module does it, ``mining.py``, and every module
    that opens such an image imports it (#338): two assignments could
    come to disagree."""
    setters, users = [], []
    for path in _modules():
        text = path.read_text(encoding="utf-8")
        if "MAX_IMAGE_PIXELS =" in text:
            setters.append(path.name)
        if "from PIL import Image" in text:
            users.append(path.name)
    assert setters == ["mining.py"], setters
    for name in users:
        if name != "mining.py":
            text = (PKG / name).read_text(encoding="utf-8")
            assert "from ucm_app.mining import" in text, name


def test_the_dashboards_page_is_keyed_on_every_input_of_its_table():
    """The page's cache does not hash the table (it is large): its key
    names the table's inputs, ``dashboards_ui.TableKey``. Each parameter
    of ``_fact_table`` has its field there, so a new one cannot be left
    out of the page's key as the name, the currency and the mapping once
    were (#333). The view builds one such record and hands it over."""
    tree = _tree(PKG / "dashboards_ui.py")
    key = next(n for n in tree.body if isinstance(n, ast.ClassDef)
               and n.name == "TableKey")
    fields = {n.target.id for n in key.body if isinstance(n, ast.AnnAssign)}
    table = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                 and n.name == "_fact_table")
    params = {a.arg for a in table.args.args + table.args.kwonlyargs}
    place = {"log_bytes": "log_hash", "_file_hash": "log_hash",
             "_handover": "handover_fp"}
    assert {place.get(p, p) for p in params} == fields, (
        sorted({place.get(p, p) for p in params} ^ fields))
    view = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                and n.name == "_dashboards_view")
    built = [n for n in ast.walk(view) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Name) and n.func.id == "TableKey"]
    assert len(built) == 1
    assert {k.arg for k in built[0].keywords} == fields
    page = next(n for n in ast.walk(view) if isinstance(n, ast.Call)
                and isinstance(n.func, ast.Name)
                and n.func.id == "_dashboard_html_cached")
    assert any(isinstance(a, ast.Name) and a.id == "_table_key"
               for a in page.args)

