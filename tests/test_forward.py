import random
from datetime import date

import numpy as np
import pytest

from blind.forward import (
    add_net_interest,
    blur_case,
    entry,
    evaluate,
    latest_quarter,
    newest,
    one_per_group,
    signs,
    split_bootstrap,
    still_reporting,
)
from blind.statements import FLOWS, STOCKS

NOW = {
    "net_income": 1.0,
    "current_liabilities": 1.0,
    "current_assets": 2.0,
    "operating_income": 5.0,
    "interest_expense": None,
    "total_liabilities": 50.0,
    "total_assets": 100.0,
}
AFTER = date(2028, 2, 1)
LATE = date(2028, 8, 1)


def test_signs_are_counted_one_by_one():
    assert signs(NOW) == 0
    assert signs(NOW | {"net_income": -1.0}) == 1
    assert (
        signs(
            NOW
            | {"net_income": -1.0, "total_liabilities": 91.0, "interest_expense": 6.0, "current_assets": 0.5}
        )
        == 4
    )


def fact(end, val, form="10-Q", filed="2026-05-01", start=None):
    return {"end": end, "val": val, "form": form, "filed": filed} | ({"start": start} if start else {})


def tagged(**rows):
    return {tag: {"units": {"USD": values}} for tag, values in rows.items()}


def test_latest_quarter_skips_annual_and_older_reports():
    gaap = tagged(
        Assets=[
            fact("2025-09-30", 1, filed="2025-11-01"),
            fact("2025-12-31", 2, "10-K", "2026-03-01"),
            fact("2025-12-31", 2),
            fact("2026-03-31", 3),
        ]
    )
    quarter = latest_quarter(gaap, "2025-12-31")
    assert (quarter["end"], quarter["total_assets"], quarter["revenue"]) == ("2026-03-31", 3.0, None)
    assert latest_quarter(gaap, "2026-03-31") is None


def test_quarterly_debt_is_hidden_when_the_company_changed_tags():
    base = {"Assets": [fact("2025-12-31", 9, "10-K"), fact("2026-03-31", 9)]}
    same = tagged(**base, LongTermDebt=[fact("2025-12-31", 5, "10-K"), fact("2026-03-31", 4)])
    changed = tagged(
        **base, LongTermDebt=[fact("2025-12-31", 5, "10-K")], SeniorLongTermNotes=[fact("2026-03-31", 2)]
    )
    assert latest_quarter(same, "2025-12-31")["long_term_debt"] == 4
    assert latest_quarter(changed, "2025-12-31")["long_term_debt"] is None


def test_net_interest_counts_only_when_it_is_an_expense():
    def years(value):
        rows = [fact("2025-12-31", value, "10-K", "2026-03-01", "2025-01-01")]
        out = [{"interest_expense": None} for _ in range(3)]
        add_net_interest(tagged(InterestIncomeExpenseNet=rows), out, "2025-12-31", "2026-03-01")
        return out[2]["interest_expense"]

    assert years(-40) == 40 and years(40) is None


def test_companies_that_left_are_not_eligible():
    report = {"form": "10-K", "filed": "2026-03-01"}
    quarter = {"form": "10-Q", "filed": "2026-11-01"}
    assert still_reporting([report, quarter], report)
    assert not still_reporting([report], report)
    assert not still_reporting([report, quarter, {"form": "15-12G", "filed": "2026-12-01"}], report)


def test_relatives_are_removed_and_the_largest_is_kept():
    def company(cik, assets, revenue, phone, accession):
        year = {"total_assets": assets, "revenue": revenue}
        return {
            "cik": cik,
            "name": str(cik),
            "years": [None, None, year],
            "phone": phone,
            "accession": accession,
        }

    cases = [
        company(1, 50, 10, "5551234567", "a"),
        company(2, 90, 11, "5551234567", "b"),
        company(3, 80, 12, "", "c"),
        company(4, 70, 12, "", "d"),
        company(5, 60, 13, "", "e"),
    ]
    kept, relatives = one_per_group(cases)
    assert [c["cik"] for c in kept] == [2, 3, 5]
    assert {(r["cik"], r["kept_instead"]) for r in relatives} == {(1, 2), (4, 3)}


def test_newest_needs_a_complete_quarter():
    quarter = {k: 7.0 for k in ("current_assets", "current_liabilities", "retained_earnings", "equity")}
    quarter |= {"total_assets": 7.0, "total_liabilities": None}
    assert newest(NOW, quarter) == NOW and newest(NOW, None) == NOW
    assert newest(NOW, quarter | {"total_liabilities": 7.0})["current_assets"] == 7


def make_key(size=60, good=12):
    keys = [*FLOWS, *(k for k in STOCKS if k != "short_term_borrowings"), "total_liabilities"]
    rng = random.Random(4)
    cases = []
    for n in range(size):
        year = {k: rng.uniform(1, 100) for k in keys}
        cases.append(
            {"id": f"F{n}", "name": f"Firm{n}", "industry": "Transport", "years": [year] * 3, "quarter": None}
        )
    right = {
        c["id"]: {"probability": 90 if i < good else 5, "name_guess": "unknown"} for i, c in enumerate(cases)
    }
    flat = {c["id"]: {"probability": 10, "name_guess": "unknown"} for c in cases}
    return {
        "book": {"cases": cases},
        "blurred": {c["id"]: blur_case(c, rng) for c in cases},
        "forecasts": {
            "claude-opus-5-6": {"named": right, "hidden": flat},
            "gpt-oss-20b": {"named": flat, "hidden": flat},
        },
    }


def on(day, count, first=0):
    return {f"F{n}": day for n in range(first, first + count)}


def test_a_perfect_and_a_useless_forecaster():
    report = evaluate(make_key(), on(date(2027, 6, 1), 12), set(), AFTER)
    assert (
        report["auc"]["claude-opus-5-6/named"]["auc"] == 1
        and report["auc"]["claude-opus-5-6/hidden"]["auc"] == 0.5
    )
    assert report["test_5"]["answer"] == "yes" and report["test_6"]["answer"] == "not shown"
    assert report["expected_filings_in_2027"]["gpt-oss-20b/named"] == 6


def test_nothing_is_shown_before_the_scoring_date():
    report = evaluate(make_key(), on(date(2027, 3, 1), 12), set(), date(2027, 7, 1))
    assert report == {"companies": 60, "filed_in_2027": 12, "answer": "too early to score"}


def test_nine_filings_wait_for_june_2028_and_are_never_decided_alone():
    key, nine = make_key(), on(date(2027, 6, 1), 9)
    assert evaluate(key, nine, set(), AFTER)["answer"] == "too early to score"
    assert evaluate(key, nine, set(), LATE)["answer"].startswith("undecided for good")
    more = nine | on(date(2028, 2, 1), 3, first=9)
    report = evaluate(key, more, set(), LATE)
    assert (report["window"], report["filed_in_window"], report["test_5"]["answer"]) == (
        "to 30 June 2028",
        12,
        "yes",
    )


def test_petitions_before_the_window_leave_the_scoring():
    petitions = on(date(2027, 6, 1), 12) | {"F59": date(2026, 12, 31)}
    assert evaluate(make_key(), petitions, {"F58"}, AFTER)["companies"] == 58


def test_bootstrap_keeps_the_number_of_filings():
    filed = np.array([True] * 3 + [False] * 50)
    draws = split_bootstrap({"x": np.arange(53.0)}, filed)
    assert np.isfinite(draws["x"]).all() and draws["x"].max() == 0


def test_hidden_entries_show_neither_name_nor_date():
    key = make_key()
    case = key["book"]["cases"][3] | {"period": "2025-12-31", "filed": "2026-03-01"}
    hidden = entry("hidden", "K1234", case, key["blurred"]["F3"])
    named = entry("named", "K1234", case, key["blurred"]["F3"])
    assert "Firm3" not in hidden and "202" not in hidden.split("\n", 1)[0]
    assert "Firm3" in named and "2025-12-31" in named


@pytest.mark.parametrize("name", ["F0", "F59"])
def test_each_company_keeps_its_own_blur(name):
    key = make_key()
    assert key["blurred"][name]["years"][2]["total_assets"] > 0
