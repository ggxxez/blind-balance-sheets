import pytest

from blind.statements import altman, extract, stressed


def unit(end, val, filed, start=None, form="10-K"):
    return {"end": end, "val": val, "filed": filed, "form": form} | ({"start": start} if start else {})


def test_later_restatement_is_never_used():
    gaap = {
        "Assets": {
            "units": {"USD": [unit("2015-12-31", 100, "2016-03-01"), unit("2015-12-31", 70, "2017-03-01")]}
        }
    }
    assert extract(gaap, "2015-12-31", "2016-03-01")[2]["total_assets"] == 100
    assert extract(gaap, "2015-12-31", "2017-03-01")[2]["total_assets"] == 70


def test_quarterly_flows_are_ignored():
    rows = [
        unit("2015-12-31", 25, "2016-03-01", "2015-10-01"),
        unit("2015-12-31", 90, "2016-03-01", "2015-01-01"),
    ]
    gaap = {"NetIncomeLoss": {"units": {"USD": rows}}}
    assert extract(gaap, "2015-12-31", "2016-03-01")[2]["net_income"] == 90


def test_years_are_oldest_first():
    rows = [unit(f"{y}-12-31", y, "2016-03-01") for y in (2013, 2014, 2015)]
    years = extract({"Assets": {"units": {"USD": rows}}}, "2015-12-31", "2016-03-01")
    assert [y["total_assets"] for y in years] == [2013, 2014, 2015]


NOW = {
    "current_assets": 50.0,
    "current_liabilities": 30.0,
    "total_assets": 200.0,
    "retained_earnings": -40.0,
    "operating_income": 10.0,
    "equity": 80.0,
    "total_liabilities": 120.0,
    "net_income": 1.0,
    "interest_expense": 5.0,
}


def test_altman_by_hand():
    assert altman(NOW) == pytest.approx(6.56 * 0.1 + 3.26 * -0.2 + 6.72 * 0.05 + 1.05 * (80 / 120))


def test_altman_ignores_scale():
    assert altman({k: v * 1.7 for k, v in NOW.items()}) == pytest.approx(altman(NOW))


@pytest.mark.parametrize(
    "change", [{"net_income": -1.0}, {"current_liabilities": 60.0}, {"interest_expense": 11.0}]
)
def test_each_sign_of_stress_counts(change):
    assert not stressed(NOW)
    assert stressed(NOW | change)


def test_debt_due_adds_borrowings_without_double_counting():
    def tag(value):
        return {"units": {"USD": [unit("2015-12-31", value, "2016-03-01")]}}

    gaap = {"LongTermDebtCurrent": tag(10), "ShortTermBorrowings": tag(5)}
    assert extract(gaap, "2015-12-31", "2016-03-01")[2]["debt_due_within_a_year"] == 15
    gaap["DebtCurrent"] = tag(16)
    assert extract(gaap, "2015-12-31", "2016-03-01")[2]["debt_due_within_a_year"] == 16


def test_flow_filed_without_a_start_date_is_skipped():
    gaap = {"NetIncomeLoss": {"units": {"USD": [unit("2015-12-31", 5, "2016-03-01")]}}}
    assert extract(gaap, "2015-12-31", "2016-03-01")[2]["net_income"] is None
