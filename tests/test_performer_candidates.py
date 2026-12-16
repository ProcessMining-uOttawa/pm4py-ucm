"""The performer recommendation of the Log columns window (V7, #191)."""
from __future__ import annotations

import types
from typing import Dict, List

import pandas as pd

from tests.app_source import APP

_SRC = APP.read_text(encoding="utf-8")


def _ranker(df):
    start = _SRC.index("#: Columns of the event table that are never performers.")
    end = _SRC.index("    return rows\n", start) + len("    return rows\n")
    st = types.SimpleNamespace(cache_data=lambda **_k: (lambda f: f))
    ns = {"st": st, "pd": pd, "Dict": Dict, "List": List,
          "_load_log_df": lambda *_a: df}
    ns.setdefault("_CACHE_TTL", None)   # the caches' shared expiry
    exec(compile(_SRC[start:end], "<performer slice>", "exec"), ns)
    return ns["_performer_candidates"](b"", "csv", None, "fh")


def _log():
    rows = []
    for c in range(20):
        for k, (act, role) in enumerate([("Register", "clerk"),
                                         ("Assess", "expert"),
                                         ("Pay", "finance")]):
            rows.append({
                "case:concept:name": f"c{c}", "concept:name": act,
                "time:timestamp": pd.Timestamp("2024-01-01") + pd.Timedelta(hours=c * 3 + k),
                "org:role": role,
                "org:resource": f"p{(c + k) % 7}",
                "Broker": f"b{c % 4}",            # constant within a case
                "Cost": float(c + k),             # a number: never a performer
                "ActivityCopy": act,              # the activity, renamed
                "case:region": "north",           # a case attribute
            })
    return pd.DataFrame(rows)


def test_the_clean_attribute_is_recommended_first():
    rows = _ranker(_log())
    names = [r["attribute"] for r in rows]
    assert names[0] == "org:role" and rows[0]["recommended"]
    assert rows[0]["clean"] == 1.0 and rows[0]["per_activity"] == 1.0
    res = next(r for r in rows if r["attribute"] == "org:resource")
    assert not res["recommended"] and res["per_activity"] > 1


def test_case_level_attributes_are_kept_but_marked():
    rows = _ranker(_log())
    broker = next(r for r in rows if r["attribute"] == "Broker")
    assert broker["case_level"] and not broker["recommended"]
    assert rows[-1]["attribute"] == "Broker"      # after every performer


def test_numbers_case_attributes_and_the_activity_are_left_out():
    names = {r["attribute"] for r in _ranker(_log())}
    assert not names & {"Cost", "case:region", "ActivityCopy",
                        "concept:name", "time:timestamp"}
