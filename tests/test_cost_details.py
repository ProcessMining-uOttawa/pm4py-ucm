"""Edge cases of the cost module (docs/metrics.md §11) the main suite in
``test_cost.py`` does not reach: which columns are proposed as costs, the
no-cost Series, and ``cost_by`` on events that lack a cost or an
attribute.
"""
from __future__ import annotations

import math

import pandas as pd

from pm4py_ucm.algo import cost as costmod


# ---- detect_cost_columns ---------------------------------------------------------

def test_a_boolean_cost_column_is_skipped_and_the_next_one_still_proposed():
    """A yes/no "cost" flag is not a cost, and skipping it does not end the scan."""
    df = pd.DataFrame({"cost_flag": [True, False], "Cost": [1.0, 2.0]})
    assert costmod.detect_cost_columns(df) == ["Cost"]


def test_an_empty_text_cost_column_is_skipped_and_the_next_one_still_proposed():
    """A text column with no value at all is no cost; the scan goes on past it."""
    df = pd.DataFrame({"cost_note": pd.Series([None, None], dtype=object),
                       "Cost": [1.0, 2.0]})
    assert costmod.detect_cost_columns(df) == ["Cost"]


def test_a_text_cost_column_with_a_single_number_is_proposed():
    """One present value that parses is a numeric column read as text."""
    df = pd.DataFrame({"cost_text": pd.Series(["7", None], dtype=object)})
    assert costmod.detect_cost_columns(df) == ["cost_text"]


def test_a_text_column_is_a_cost_when_nine_values_in_ten_parse():
    """The threshold is "at least 90 %" of the present values: 9/10 is enough."""
    values = [str(i) for i in range(9)] + ["n/a"]
    df = pd.DataFrame({"cost_text": pd.Series(values, dtype=object)})
    assert costmod.detect_cost_columns(df) == ["cost_text"]


def test_a_text_column_is_not_a_cost_when_only_eight_values_in_ten_parse():
    """Below 90 % parsing (8/10) the column is text, not a cost."""
    values = [str(i) for i in range(8)] + ["n/a", "tbd"]
    df = pd.DataFrame({"cost_text": pd.Series(values, dtype=object)})
    assert costmod.detect_cost_columns(df) == []


# ---- event_costs -----------------------------------------------------------------

def test_event_costs_without_any_known_column_is_an_all_nan_float_series():
    """No cost column in the log: every event has no cost (NaN), never zero."""
    df = pd.DataFrame({"concept:name": ["A", "B", "C"]}, index=[10, 11, 12])
    c = costmod.event_costs(df, ["nope"])
    assert str(c.dtype) == "float64"
    assert list(c.index) == [10, 11, 12]
    assert all(math.isnan(x) for x in c)


# ---- cost_by ---------------------------------------------------------------------

def _by_log():
    return pd.DataFrame({
        "case:concept:name": ["c1", "c1", "c2", "c2", "c3"],
        "org:resource": ["Zoe", "Ann", None, "Ann", "Zoe"],
        "Cost": [4.0, 1.0, 100.0, None, 5.0],
    })


def test_cost_by_leaves_out_events_without_a_cost_or_without_the_attribute():
    """An uncosted event adds no case; an unattributed one adds no group and no total."""
    by = costmod.cost_by(_by_log(), ["Cost"], "org:resource")
    assert set(by) == {"Ann", "Zoe"}
    # Ann's c2 event has no cost: one costed event, one case.
    assert by["Ann"]["n"] == 1 and by["Ann"]["cases"] == 1
    # The unattributed 100.0 is not part of the total the shares divide.
    assert by["Zoe"]["total"] == 9.0
    assert by["Zoe"]["share"] == 0.9 and by["Ann"]["share"] == 0.1


def test_cost_by_lists_the_values_in_sorted_order():
    """The groups come out sorted by value, not in log order."""
    by = costmod.cost_by(_by_log(), ["Cost"], "org:resource")
    assert list(by) == ["Ann", "Zoe"]


def test_cost_by_shares_are_zero_when_the_whole_log_costs_nothing():
    """A total cost of 0 gives every value a share of 0, not 100 %."""
    df = pd.DataFrame({"case:concept:name": ["c1", "c2"],
                       "org:resource": ["Ann", "Bob"], "Cost": [0.0, 0.0]})
    by = costmod.cost_by(df, ["Cost"], "org:resource")
    assert by["Ann"]["share"] == 0.0 and by["Bob"]["share"] == 0.0


# ---- format_cost -----------------------------------------------------------------

def test_format_cost_has_no_currency_label_by_default():
    """Without a currency the amount stands alone."""
    assert costmod.format_cost(5.0) == "5.00"
