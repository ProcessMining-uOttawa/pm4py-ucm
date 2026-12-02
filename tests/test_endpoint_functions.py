"""ƒ ``starts_with`` / ``ends_with``: which activity a case starts or ends
with, ties and interval logs included."""
import pandas as pd
import pytest

from pm4py_ucm.algo.dashboards import (
    FormulaError, compile_formula, parse_formula, predicate_case_ids,
    predicate_problems)


def _log(rows, start=False):
    cols = ["case:concept:name", "concept:name", "time:timestamp"]
    if start:
        cols.append("start_timestamp")
    df = pd.DataFrame(rows, columns=cols)
    for c in cols[2:]:
        df[c] = pd.to_datetime(df[c], utc=True)
    return df


LOG = _log([
    ("c1", "A", "2024-01-01"), ("c1", "B", "2024-01-02"), ("c1", "C", "2024-01-03"),
    ("c2", "B", "2024-01-01"), ("c2", "A", "2024-01-02"),
    ("c3", "A", "2024-01-01"), ("c3", "D", "2024-01-05"), ("c3", "B", "2024-01-05"),
    ("c4", "D", "2024-01-01"),
])


def _ids(formula, log=LOG):
    return sorted(predicate_case_ids(log, formula))


@pytest.mark.parametrize("formula,expected", [
    ('starts_with("A")', ["c1", "c3"]),
    ('starts_with("A", "B")', ["c1", "c2", "c3"]),
    ('ends_with("C")', ["c1"]),
    # c3 ends with D and B at the same instant: both end it.
    ('ends_with("B")', ["c3"]),
    ('ends_with("D")', ["c3", "c4"]),
    ('starts_with("D") and ends_with("D")', ["c4"]),
    ('starts_with("A") and not ends_with("C")', ["c3"]),
    ('starts_with("nope")', []),
])
def test_starts_and_ends(formula, expected):
    assert _ids(formula) == expected


def test_interval_log_starts_at_the_earliest_start():
    # c1: B completes first, but A STARTED first (it ran longer).
    log = _log([
        ("c1", "A", "2024-01-05", "2024-01-01"),
        ("c1", "B", "2024-01-03", "2024-01-02"),
    ], start=True)
    assert _ids('starts_with("A")', log) == ["c1"]
    assert _ids('starts_with("B")', log) == []
    assert _ids('ends_with("A")', log) == ["c1"]


def test_grammar():
    assert compile_formula('starts_with("A", "B")')["resultType"] == "percent"
    assert compile_formula('ends_with("A")')["resultType"] == "percent"
    with pytest.raises(FormulaError, match="at least one"):
        parse_formula("starts_with()")
    probs = predicate_problems(parse_formula('ends_with("A", "Zed")'),
                               activities=["A"], attributes={})
    assert probs == ['No activity "Zed" in this log.']


def test_an_endpoint_no_case_has_is_a_problem():
    ast = parse_formula('starts_with("Close") or ends_with("Close", "Pay")')
    probs = predicate_problems(ast, activities=["Register", "Close", "Pay"],
                               attributes={}, starts=["Register"],
                               ends=["Close"])
    assert probs == ['No case starts with "Close". Cases start with '
                     '"Register".']
    # Without the endpoint lists (a dashboard), no such check.
    assert predicate_problems(ast, activities=["Register", "Close", "Pay"],
                              attributes={}) == []


def test_the_reference_and_the_editors_name_every_function():
    """The in-app ƒ reference, the browser engine and the dashboard
    editor's function list all know every function of the grammar."""
    import re
    from pathlib import Path
    from pm4py_ucm.algo.dashboards.formula import FUNCTIONS, REFERENCE
    syntax = " ".join(syn for _t, rows in REFERENCE for syn, _ in rows)
    assets = (Path(__file__).resolve().parent.parent / "pm4py_ucm" / "algo"
              / "dashboards" / "assets")
    engine = (assets / "dash-engine.js").read_text(encoding="utf-8")
    ui = (assets / "dash-ui.js").read_text(encoding="utf-8")
    js_funcs = re.search(r"FORMULA_FUNCTIONS = \{(.*?)\};", engine, re.S)
    for fn in FUNCTIONS:
        assert f"{fn}(" in syntax, f"{fn} missing from formula.REFERENCE"
        assert re.search(rf"\b{fn}:", js_funcs.group(1)), f"{fn} not in JS"
        assert f'["{fn}(' in ui or f'[\\"{fn}(' in ui or f"{fn}(" in ui, \
            f"{fn} missing from the dashboard editor's list"
