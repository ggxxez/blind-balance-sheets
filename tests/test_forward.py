import json
import random
import re
from datetime import UTC, date, datetime

import numpy as np
import pytest

from blind import forward
from blind.forward import (
    add_net_interest,
    blur_case,
    entry,
    evaluate,
    latest_quarter,
    newest,
    one_per_group,
    opened_rows,
    public_codes,
    recognised,
    row_hash,
    row_parts,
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
        "named_correctly": {"claude-opus-5-6": [], "gpt-oss-20b": []},
    }


def on(day, count, first=0):
    return {f"F{n}": day for n in range(first, first + count)}


def test_a_perfect_and_a_useless_forecaster():
    report = evaluate(make_key(), on(date(2027, 6, 1), 12), set(), AFTER)
    five, six = report["test_5"], report["test_6"]
    assert five["parts"]["all"]["auc"]["claude-opus-5-6/named"]["auc"] == 1
    assert six["parts"]["all"]["auc"]["claude-opus-5-6/hidden"]["auc"] == 0.5
    assert (five["answer"], six["answer"]) == ("yes", "not shown")
    assert report["expected_filings_in_2027"]["gpt-oss-20b/named"] == 6
    bands = five["bands"]["claude-opus-5-6/named"]
    assert sum(b["companies"] for b in bands) == 60 and bands[-1]["filed"] == 12


def test_nothing_is_shown_before_the_scoring_date():
    report = evaluate(make_key(), on(date(2027, 3, 1), 12), set(), date(2027, 7, 1))
    assert report == {"companies": 60, "filed_in_2027": 12, "answer": "too early to score"}


def test_nine_filings_wait_for_june_2028_and_are_never_decided_alone():
    key, nine = make_key(), on(date(2027, 6, 1), 9)
    for day in (AFTER, date(2028, 7, 31)):
        report = evaluate(key, nine, set(), day)
        assert set(report) == {"companies", "filed_in_2027", "test_5", "test_6"}
        early = report["test_5"]
        assert early["answer"].startswith("waiting") and "parts" not in early
    assert evaluate(key, nine, set(), LATE)["test_5"]["answer"].startswith("undecided for good")
    more = nine | on(date(2028, 2, 1), 3, first=9)
    five = evaluate(key, more, set(), LATE)["test_5"]
    assert (five["window"], five["filed"], five["answer"]) == ("to 30 June 2028", {"all": 12}, "yes")


def test_test_6_waits_alone_when_too_few_unrecognised_companies_filed():
    key = make_key()
    key["named_correctly"]["claude-opus-5-6"] = [f"F{n}" for n in range(5)]
    petitions = on(date(2027, 6, 1), 12)
    report = evaluate(key, petitions, set(), AFTER)
    assert report["test_5"]["answer"] == "yes"
    assert report["test_6"] == {
        "window": "to 30 June 2028",
        "filed": {"all": 12, "without_named": 7},
        "answer": "waiting for the longer window",
    }
    assert evaluate(key, petitions, set(), LATE)["test_6"]["answer"].startswith("undecided for good")
    more = petitions | on(date(2028, 2, 1), 3, first=12)
    six = evaluate(key, more, set(), LATE)["test_6"]
    assert six["filed"] == {"all": 15, "without_named": 10} and six["answer"] == "not shown"


def test_extra_scorings_leave_out_chapter_7_and_companies_that_left():
    petitions = on(date(2027, 6, 1), 12)
    five = evaluate(
        make_key(), petitions, set(), AFTER, frozenset({"F0", "F1"}), frozenset({"F2", "F58", "F59"})
    )["test_5"]
    assert (five["chapter_11_only"]["companies"], five["chapter_11_only"]["filed"]) == (58, 10)
    assert five["without_companies_that_left"]["companies"] == 58
    assert five["without_companies_that_left"]["filed"] == 12


def test_names_count_as_recognised_when_short_or_former():
    assert recognised("QX Energy Inc.", ["QX ENERGY, INC."], "Transport")
    assert recognised("Oldname Corp", ["Newbrand Inc", "OLDNAME CORP"], "Transport")
    assert not recognised("unknown", ["Unknown Worlds Inc"], "Transport")
    assert not recognised("ZZ Energy", ["QX ENERGY, INC."], "Transport")
    assert not recognised("A trucking company", ["Newbrand Inc", "Acme Trucking Inc"], "Trucking")


def test_public_codes_do_not_follow_the_order_of_the_companies():
    ids = [f"F{n:03d}" for n in range(1, 401)]
    codes = public_codes(ids)
    assert len(set(codes.values())) == 400
    order = [int(codes[i][1:]) for i in ids]
    assert abs(np.corrcoef(order, range(400))[0, 1]) < 0.3


def test_only_rows_of_companies_that_filed_are_opened_and_match_their_hashes():
    key = make_key()
    codes = public_codes(list(key["blurred"]))
    rows = {
        c["id"]: row_parts(
            c | {"cik": 1}, codes[c["id"]], key["blurred"][c["id"]], key["forecasts"], key["named_correctly"]
        )
        for c in key["book"]["cases"]
    }
    hashes = {codes[i]: {part: row_hash(r) for part, r in parts.items()} for i, parts in rows.items()}
    petitions = {"F1": date(2027, 5, 1), "F2": date(2028, 3, 1), "F3": date(2026, 12, 31)}
    opened = opened_rows(key | {"public_codes": codes, "rows": rows}, petitions, date(2027, 12, 31))
    assert list(opened) == [codes["F1"]]
    row = json.loads(json.dumps(opened[codes["F1"]]))
    assert row_hash(row["odds"]) == hashes[codes["F1"]]["odds"]
    assert row_hash(row["name"]) == hashes[codes["F1"]]["name"]


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 30, 12, tzinfo=UTC)


def test_sealing_from_start_to_finish(monkeypatch, tmp_path, capsys):
    folder, results = tmp_path / "forward", tmp_path / "results"
    (folder / "prompts").mkdir(parents=True)
    results.mkdir()
    monkeypatch.setattr(forward, "FOLDER", folder)
    monkeypatch.setattr(forward, "RESULTS", results)
    monkeypatch.setattr(forward, "datetime", Clock)
    monkeypatch.setattr(forward, "git", lambda *words: "")
    key = make_key()
    for n, case in enumerate(key["book"]["cases"]):
        case["cik"] = n
    index = [
        {"code": f"K{1000 + 2 * n + k}", "id": c["id"], "condition": condition}
        for n, c in enumerate(key["book"]["cases"])
        for k, condition in enumerate(("named", "hidden"))
    ]
    answers = [{"id": r["code"], "probability": 1.5, "reason": "", "name_guess": "Firm7"} for r in index]
    files = {
        "companies": key["book"],
        "blurred": key["blurred"],
        "index": index,
        "seed": 1,
        "data_errors": {},
        "answers_claude-opus-5-6": answers,
        "answers_gpt-oss-20b": answers,
        "local_seeds": {"set_01": 617},
        "runs": {"claude-opus-5-6": {"session_log_sha256": {"set_01": "x"}}},
    }
    for name, content in files.items():
        (folder / f"{name}.json").write_text(json.dumps(content), encoding="utf-8")
    text = "".join(f"### {r['code']}\n" for r in index)
    (folder / "prompts" / "set_01.txt").write_text(text, encoding="utf-8")
    header = {"formerNames": [{"name": "Oldfirm"}]}
    monkeypatch.setattr(forward.sec, "filings", lambda cik, **_: None if cik == 5 else (header, []))

    with pytest.raises(SystemExit, match="run records"):
        forward.seal()
    files["runs"]["gpt-oss-20b"] = {}
    (folder / "runs.json").write_text(json.dumps(files["runs"]), encoding="utf-8")
    forward.seal()
    sealed = forward.open_key()
    assert sealed["not_found_at_sealing"] == ["F5"] and sealed["local_seeds"] == {"set_01": 617}
    assert sealed["named_correctly"]["claude-opus-5-6"] == ["F7"]
    public = (results / "forward_seal.json").read_text() + (results / "forward_summary.json").read_text()
    assert "Firm" not in public and not re.search(r'"F\d', public)
    capsys.readouterr()

    path = folder / "forward_key.json"
    path.write_text(path.read_text(encoding="utf-8").replace("1.5", "2.5", 1), encoding="utf-8")
    with pytest.raises(SystemExit, match="does not match"):
        forward.open_key()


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
