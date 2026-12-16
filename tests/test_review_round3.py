"""Regression examples from Codex's review of a2435fc (round 3): typed
identities through the privacy step, a protected column the log lacks,
blank performers, lifecycle starts with no completion, rates and shifts in
a protected project, and the permitted flag's accepted values."""
import pandas as pd
import pytest
from pm4py_ucm import check_authorisation, Permissions, suggest_permissions
from pm4py_ucm.util.privacy import pseudonymise, translate_permissions
from sessions import ProjectDoc, LogRef, generate_script

A, R, P, C, T = (
    "concept:name",
    "org:role",
    "org:resource",
    "case:concept:name",
    "time:timestamp",
)


def events():
    return pd.DataFrame(
        {
            A: ["Approve"] * 2,
            R: ["Clerk"] * 2,
            P: ["River", "Lake"],
            C: ["a", "b"],
            T: pd.date_range("2026-01-01", periods=2, tz="UTC"),
        }
    )


@pytest.mark.parametrize("column,kind", [(P, "resource"), (R, "role")])
@pytest.mark.parametrize(
    "values", [[42.0, "42.0"], ["42.0", 42.0], [42, "42"], ["001", "1"]]
)
def test_identity(column, kind, values):
    df = events()
    df[column] = pd.Series(values, dtype=object)
    p = Permissions(
        rows=[
            ("Approve", kind, "42", True),
            ("Approve", kind, "42.0", False),
            ("Approve", kind, "001", True),
        ]
    )
    private, mapping = pseudonymise(df, roles=True, resources=True)
    expected = check_authorisation(df, p).events.status.tolist()
    actual = check_authorisation(
        private, translate_permissions(p, mapping)
    ).events.status.tolist()
    assert actual == expected


@pytest.mark.parametrize("column,kind", [(P, "resource"), (R, "role")])
def test_missing_column(tmp_path, column, kind):
    df = events().drop(columns=column)
    path = tmp_path / "test.csv"
    df.to_csv(path, index=False)
    cols = [C, A, T, R if R in df else "", P if P in df else ""]
    config = {
        "permissions": Permissions(
            rows=[("Approve", kind, "FormerEmployee")]
        ).to_dict(),
        "filter_spec": [
            ["pseudonymise", [["cases", True], ["resources", True], ["roles", True]]]
        ],
    }
    doc = ProjectDoc(LogRef("upload", path.name, "csv", "", cols), config)
    ns = {"__name__": "check"}
    exec(generate_script(doc, out_dir=str(tmp_path)), ns)
    protected = ns["apply_log_filters"](ns["read_log"](str(path)), ns["FILTER_SPEC"])
    ns["run_authorisation"](protected)
    assert (
        "FormerEmployee" not in (tmp_path / "authorisation_by_activity.csv").read_text()
    )


def test_blank_performer():
    df = events()
    df[R] = ["Clerk", "  "]
    assert suggest_permissions(df).activities() == ["Approve"]


def test_all_starts():
    from pm4py_ucm import data_quality_report

    df = events()
    df["lifecycle:transition"] = "start"
    assert any(
        n.code == "unpaired_starts" and n.count == 2 for n in data_quality_report(df)
    )


def test_protected_prices():
    from pm4py_ucm.algo.cost_model import CostModel
    from pm4py_ucm.util.timing import BusinessCalendar
    from sessions.privacy import pseudonymised_bundle
    from sessions.bundle import read_bundle
    from sessions.io import loads
    from io import BytesIO

    df = events()
    df[P] = [42.0, None]
    df["start_timestamp"] = df[T] - pd.Timedelta(hours=1)
    rates = CostModel(rows=[["resource", "42", 9]])
    cal = BusinessCalendar(
        week={0: "09:00-17:00"},
        shifts={"Short": {"week": "Mon 10:00-11:00"}},
        assign=[("resource", "42", "Short")],
    )
    cfg = {
        "cost_model": rates.to_dict(),
        "business_calendar": cal.to_dict(),
        "permissions": Permissions(rows=[("Approve", "resource", "42")]).to_dict(),
        "filter_spec": [["pseudonymise", [["cases", True], ["resources", True]]]],
    }
    doc = ProjectDoc(LogRef("upload", "demo.csv", "csv", "", [C, A, T, R, P]), cfg)
    private, m = pseudonymise(df)
    proj, _, data = read_bundle(pseudonymised_bundle(doc, private, m, "demo.csv"))
    config = loads(proj).config
    saved = pd.read_csv(BytesIO(data), parse_dates=[T, "start_timestamp"])
    assert check_authorisation(saved, config["permissions"]).counts["permitted"] == 1
    assert list(CostModel.from_dict(config["cost_model"]).event_costs(saved)) == list(
        rates.event_costs(df)
    )
    assert config["business_calendar"]["assign"][0][1] == "Resource 1"


@pytest.mark.parametrize("value", ["nan", "inf", "2", "-1", "0.5"])
def test_invalid_permission_flag(value):
    with pytest.raises(ValueError):
        Permissions.from_csv(
            f"activity,kind,name,permitted\nApprove,role,Clerk,{value}\n"
        )


def test_blank_role_private():
    df = events()
    df[R] = ["Clerk", "   "]
    p = Permissions(rows=[("Approve", "role", "Clerk")])
    protected, m = pseudonymise(df, roles=True)
    for data, perms in [(df, p), (protected, translate_permissions(p, m))]:
        assert check_authorisation(data, perms).events.status.tolist() == [
            "permitted",
            "undetermined",
        ]


def test_blank_performers_use_no_pseudonym_number():
    df = events()
    df[P] = ["  ", "Lake"]
    private, mapping = pseudonymise(df, resources=True)
    assert private[P].tolist()[1] == "Resource 1"
    assert private[P].isna().tolist() == [True, False]
    assert "Resource 2" not in set(mapping["pseudonym"])


def test_protected_role_prices_and_shift():
    """The role side of test_protected_prices, with the whole-log date
    shift on: the recipient's prices are the sender's."""
    from pm4py_ucm.algo.cost_model import CostModel
    from pm4py_ucm.util.timing import BusinessCalendar
    from sessions.privacy import pseudonymised_bundle
    from sessions.bundle import read_bundle
    from sessions.io import loads
    from io import BytesIO

    df = events()
    df[R] = pd.Series([42.0, None], dtype=object)
    df["start_timestamp"] = df[T] - pd.Timedelta(hours=1)
    rates = CostModel(rows=[["role", "42", 9]])
    cal = BusinessCalendar(
        week={0: "09:00-17:00"},
        shifts={"Short": {"week": "Mon 10:00-11:00"}},
        assign=[("role", "42", "Short")],
    )
    cfg = {
        "cost_model": rates.to_dict(),
        "business_calendar": cal.to_dict(),
        "permissions": Permissions(rows=[("Approve", "role", "42")]).to_dict(),
        "filter_spec": [["pseudonymise", [["cases", True], ["roles", True],
                                          ["time_shift", True]]]],
    }
    doc = ProjectDoc(LogRef("upload", "demo.csv", "csv", "", [C, A, T, R, P]), cfg)
    private, m = pseudonymise(df, roles=True, time_shift=True)
    proj, _, data = read_bundle(pseudonymised_bundle(doc, private, m, "demo.csv", original_log=df))
    config = loads(proj).config
    saved = pd.read_csv(BytesIO(data), parse_dates=[T, "start_timestamp"])
    assert check_authorisation(saved, config["permissions"]).counts["permitted"] == 1
    assert config["cost_model"]["rows"][0][1] == "Role 1"
    assert config["business_calendar"]["assign"][0][1] == "Role 1"
    assert list(CostModel.from_dict(config["cost_model"]).event_costs(saved)) == list(
        rates.event_costs(df)
    )
