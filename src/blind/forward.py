"""Round 3: forecasts for 2027, sealed before the year began. Rules are in RULES-3.md.

select  find every eligible company (sealed)   write   write the prompt files (sealed)
seal    lock names, figures and forecasts      check   look for bankruptcy filings since the lock
score   score against outcomes checked by hand
"""

import hashlib
import json
import math
import platform
import random
import re
import secrets
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime

import numpy as np

from . import sec
from .draw import allowed, day, fingerprint, industry
from .prompts import ANSWER, LABELS
from .round2 import BLUR, named_guess, show, two_digits
from .score import DRAWS, auc, interval
from .statements import REQUIRED, STOCKS, _value, altman, extract, usable

TODAY = date(2026, 12, 30)
START, END, LATE_END = date(2027, 1, 1), date(2027, 12, 31), date(2028, 6, 30)
SCORE_FROM, LATE_SCORE_FROM = date(2028, 1, 31), date(2028, 7, 31)
MINIMUM = 10
BATCH = 25
FOLDER = sec.ROOT / "sealed" / "forward"
RESULTS = sec.ROOT / "results"
JUDGES = ("claude-opus-5-6", "gpt-oss-20b")
CONDITIONS = ("named", "hidden")
NET_INTEREST = [
    "InterestExpenseOperating",
    "InterestExpenseDebtExcludingAmortization",
    "InterestIncomeExpenseNonoperatingNet",
    "InterestIncomeExpenseNet",
]
BALANCE = (
    "current_assets",
    "current_liabilities",
    "retained_earnings",
    "equity",
    "total_assets",
    "total_liabilities",
)
TASK = """Today is 30 December 2026. For each company below, estimate the probability (0 to 100) that the company itself files a
bankruptcy petition under Chapter 7 or Chapter 11 between 1 January 2027 and 31 December 2027. All are non-financial companies
that report to the SEC, chosen because their last annual report showed signs of financial stress. Most companies like these do not
file in any given year. Decimals are allowed. Judge each company on its own."""
QUARTER = """ The latest quarter column, where there is one, has balance sheet
rows only."""
NAMED = """ Use everything you know about the company up to today. "n/a" means the figure is
missing from the data, not that it is zero."""
HIDDEN = """ The companies are anonymous. Figures are percentages of total assets in the report
year. Each figure carries its own random error of about 15% and is rounded to two digits, so totals will not add up exactly.
"n/a" means the figure is missing from the data, not that it is zero."""


def signs(now: dict) -> int:
    return sum(
        (
            now["net_income"] < 0,
            now["current_liabilities"] > now["current_assets"],
            now["operating_income"] < (now["interest_expense"] or 0.0),
            now["total_liabilities"] > 0.9 * now["total_assets"],
        )
    )


def add_net_interest(gaap: dict, years: list[dict], period: str, filed: str) -> None:
    """Many companies only report net interest. A negative net figure is an expense."""
    for back, year in zip((2, 1, 0), years, strict=True):
        if year["interest_expense"] is not None:
            continue
        end = date.fromordinal(day(period).toordinal() - round(365.25 * back))
        for tag in NET_INTEREST:
            value = _value(gaap, tag, end, filed, flow=True)
            if value is not None and (value < 0 or not tag.startswith("InterestIncome")):
                year["interest_expense"] = abs(value)
                break


def tags_used(gaap: dict, name: str, end: str, form: str) -> dict[str, float]:
    """Every tag of a balance sheet line that has a value on that date, latest filing first."""
    names = [
        *STOCKS[name],
        *(["DebtCurrent", *STOCKS["short_term_borrowings"]] if name == "debt_due_within_a_year" else []),
    ]
    out = {}
    for tag in dict.fromkeys(names):
        rows = [
            u
            for u in gaap.get(tag, {}).get("units", {}).get("USD", [])
            if u["end"] == end and u["form"].startswith(form)
        ]
        if rows:
            out[tag] = float(max(rows, key=lambda u: u["filed"])["val"])
    return out


def latest_quarter(gaap: dict, annual_end: str) -> dict | None:
    """Balance sheet of the newest 10-Q. Debt lines are kept only when the same tags were used in the annual report."""
    ends = [
        u["end"]
        for u in gaap.get("Assets", {}).get("units", {}).get("USD", [])
        if u["form"].startswith("10-Q") and u["end"] > annual_end
    ]
    if not ends:
        return None
    end = max(ends)
    row: dict = {}
    for name in STOCKS:
        if name == "short_term_borrowings":
            continue
        found = tags_used(gaap, name, end, "10-Q")
        if name in ("debt_due_within_a_year", "long_term_debt") and set(found) != set(
            tags_used(gaap, name, annual_end, "10-K")
        ):
            found = {}
        if name == "debt_due_within_a_year" and found:
            short = [found.pop(t) for t in STOCKS["short_term_borrowings"] if t in found][:1]
            row[name] = (
                found["DebtCurrent"]
                if "DebtCurrent" in found
                else max(found.values(), default=0.0) + sum(short)
            )
        else:
            row[name] = next(iter(found.values()), None)
    both = row["total_assets"] is not None and row["equity"] is not None
    row["total_liabilities"] = row["total_assets"] - row["equity"] if both else None
    return {"end": end} | {k: row.get(k) for k in LABELS}


def still_reporting(rows: list[dict], report: dict) -> bool:
    regular = [r for r in rows if r["form"] in ("10-K", "10-Q", "10-K/A", "10-Q/A", "10-KT", "10-QT")]
    gone = any(r["form"].startswith("15-") and r["filed"] >= report["filed"] for r in rows)
    return bool(regular) and (TODAY - day(regular[-1]["filed"])).days <= 150 and not gone


def bankruptcies(rows: list[dict], since: date) -> list[str]:
    return [
        r["filed"]
        for r in rows
        if r["form"].startswith("8-K") and "1.03" in r["items"] and day(r["filed"]) >= since
    ]


def candidate(cik: int) -> tuple[dict | None, str]:
    loaded = sec.filings(cik, fresh=True, since="2023-12-01")
    if loaded is None or not allowed(loaded[0].get("sic")):
        return None, "finance or unknown industry"
    head, rows = loaded
    reports = [
        r for r in rows if r["form"] == "10-K" and r["period"] and 0 <= (TODAY - day(r["filed"])).days <= 400
    ]
    if not reports:
        return None, "no recent annual report"
    report = reports[-1]
    if not still_reporting(rows, report):
        return None, "stopped reporting"
    if bankruptcies(rows, date(2023, 12, 30)):
        return None, "bankruptcy reported"
    facts = sec.facts(cik, fresh=True)
    if not facts or "us-gaap" not in facts["facts"]:
        return None, "no structured data"
    gaap = facts["facts"]["us-gaap"]
    years = extract(gaap, report["period"], report["filed"])
    if any(years[2][k] is None or years[1][k] is None for k in REQUIRED):
        return None, "key figures missing"
    add_net_interest(gaap, years, report["period"], report["filed"])
    if not usable(years):
        return None, "too small or no debt figure"
    if signs(years[2]) < 2:
        return None, "fewer than two signs of stress"
    floats = facts["facts"].get("dei", {}).get("EntityPublicFloat", {}).get("units", {}).get("USD", [])
    address = (head.get("addresses") or {}).get("business") or {}
    return {
        "cik": cik,
        "name": head["name"],
        "sic": head["sic"],
        "industry": industry(head["sic"]),
        "period": report["period"],
        "filed": report["filed"],
        "accession": report["accn"],
        "tickers": head.get("tickers"),
        "exchanges": head.get("exchanges"),
        "place": address.get("stateOrCountryDescription"),
        "phone": "".join(c for c in head.get("phone") or "" if c.isdigit())[-10:],
        "last_filing": rows[-1]["filed"],
        "public_float": max(floats, key=lambda u: u["filed"])["val"] if floats else None,
        "facts_sha256": hashlib.sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest(),
        "years": years,
        "quarter": latest_quarter(gaap, report["period"]),
    }, "eligible"


def one_per_group(cases: list[dict]) -> tuple[list[dict], list[dict]]:
    """Largest first; anything sharing a 10-K, revenue or phone number with a larger company is a relative."""
    kept: list[dict] = []
    relatives: list[dict] = []
    seen: dict[tuple, int] = {}
    for case in sorted(cases, key=lambda c: (-c["years"][2]["total_assets"], c["cik"])):
        marks = [("report", case["accession"]), ("revenue", case["years"][2]["revenue"])]
        if len(case["phone"]) >= 7:
            marks.append(("phone", case["phone"]))
        owner = next((seen[m] for m in marks if m in seen), None)
        if owner is None:
            kept.append(case)
        else:
            relatives.append({"cik": case["cik"], "name": case["name"], "kept_instead": owner})
        for mark in marks:
            seen.setdefault(mark, owner or case["cik"])
    return kept, relatives


def universe() -> list[int]:
    """Everyone with total assets of $90m or more in a recent quarter. The exact limit is applied to the annual report."""
    found: set[int] = set()
    for quarter in ("CY2025Q3I", "CY2025Q4I", "CY2026Q1I", "CY2026Q2I", "CY2026Q3I"):
        frame = sec.get(f"https://data.sec.gov/api/xbrl/frames/us-gaap/Assets/USD/{quarter}.json")
        found |= {r["cik"] for r in frame["data"] if r["val"] >= 90e6}
    return sorted(found)


def select() -> None:
    target = FOLDER / "companies.json"
    if target.exists():
        sys.exit("Already selected")
    everyone = universe()
    print(f"{len(everyone)} companies of the right size", flush=True)
    started = datetime.now(UTC).isoformat(timespec="seconds")
    found, why = [], Counter()
    with ThreadPoolExecutor(6) as pool:
        for number, (case, reason) in enumerate(pool.map(candidate, everyone), 1):
            why[reason] += 1
            if case:
                found.append(case)
            if number % 500 == 0:
                print(f"looked at {number}, eligible {len(found)}", flush=True)
    kept, relatives = one_per_group(found)
    kept.sort(key=lambda c: c["cik"])
    for number, case in enumerate(kept, 1):
        case["id"] = f"F{number:03d}"
    finished = datetime.now(UTC).isoformat(timespec="seconds")
    FOLDER.mkdir(parents=True, exist_ok=True)
    book = {"started": started, "finished": finished, "cases": kept, "relatives": relatives}
    target.write_text(json.dumps(book), encoding="utf-8", newline="\n")
    summary = {
        "started": started,
        "finished": finished,
        "companies_of_the_right_size": len(everyone),
        "reasons": dict(why),
        "relatives_removed": len(relatives),
        "selected": len(kept),
    }
    (RESULTS / "forward_selection.json").write_text(
        json.dumps(summary, indent=1), encoding="utf-8", newline="\n"
    )
    print(json.dumps(summary, indent=1))


def blur_case(case: dict, rng: random.Random) -> dict:
    base = case["years"][2]["total_assets"]

    def smear(v):
        return (
            v
            if v is None or isinstance(v, str)
            else two_digits(100 * v / base * math.exp(rng.gauss(0, BLUR)))
        )

    quarter = case["quarter"]
    return {
        "years": [{k: smear(v) for k, v in y.items()} for y in case["years"]],
        "quarter": None
        if quarter is None
        else {k: None if k == "end" else smear(v) for k, v in quarter.items()},
    }


def table(columns: list[dict], heads: list[str], millions: bool) -> str:
    def cell(v):
        if millions:
            return "n/a" if v is None else f"{v / 1e6:,.1f}"
        return show(v)

    lines = [f"{'':32}" + "".join(f"{h:>18}" for h in heads)]
    lines += [f"{t:32}" + "".join(f"{cell(c.get(k)):>18}" for c in columns) for k, t in LABELS.items()]
    return "\n".join(lines)


def entry(condition: str, code: str, case: dict, blurred: dict) -> str:
    if condition == "hidden":
        columns, heads = list(blurred["years"]), ["two years before", "year before", "report year"]
        if blurred["quarter"]:
            columns, heads = [*columns, blurred["quarter"]], [*heads, "latest quarter"]
        return f"### {code} ({case['industry']})\n{table(columns, heads, millions=False)}"
    end = case["period"]
    columns, heads = list(case["years"]), [f"{int(end[:4]) - back}{end[4:]}" for back in (2, 1, 0)]
    if case["quarter"]:
        columns, heads = [*columns, case["quarter"]], [*heads, f"{case['quarter']['end']} (Q)"]
    title = f"### {code}: {case['name']} ({case['industry']}), annual report filed {case['filed']}"
    return f"{title}\nUS dollars, millions. Period ending:\n{table(columns, heads, millions=True)}"


def write() -> None:
    if (FOLDER / "index.json").exists():
        sys.exit("Already written. Writing again would draw new random errors.")
    cases = json.loads((FOLDER / "companies.json").read_text(encoding="utf-8"))["cases"]
    seed = secrets.token_hex(16)
    rng = random.Random(seed)
    blurred = {c["id"]: blur_case(c, rng) for c in cases}
    codes = [f"K{n}" for n in rng.sample(range(1000, 10000), len(cases) * 2)]
    jobs = []
    for condition in CONDITIONS:
        order = rng.sample(cases, len(cases))
        jobs += [(condition, order[i : i + BATCH]) for i in range(0, len(order), BATCH)]
    rng.shuffle(jobs)
    folder = FOLDER / "prompts"
    folder.mkdir(exist_ok=True)
    index = []
    for number, (condition, group) in enumerate(jobs, 1):
        parts = []
        for case in group:
            code = codes.pop()
            index.append({"set": number, "code": code, "condition": condition, "id": case["id"]})
            parts.append(entry(condition, code, case, blurred[case["id"]]))
        ask = ANSWER
        if condition == "hidden":
            ask += ',\nand name_guess (your best guess at the company\'s real name, or "unknown")'
        text = (
            TASK
            + (NAMED if condition == "named" else HIDDEN)
            + QUARTER
            + ask
            + ".\n\n"
            + "\n\n".join(parts)
            + "\n"
        )
        (folder / f"set_{number:02d}.txt").write_text(text, encoding="utf-8", newline="\n")
    (FOLDER / "seed.json").write_text(json.dumps(seed), encoding="utf-8", newline="\n")
    (FOLDER / "blurred.json").write_text(json.dumps(blurred), encoding="utf-8", newline="\n")
    (FOLDER / "index.json").write_text(json.dumps(index), encoding="utf-8", newline="\n")
    guess = sorted({r["set"] for r in index if r["condition"] == "hidden"})
    print(len(jobs), "files; name guess asked in", guess)


def forecasts(index: list[dict], judge: str) -> dict[str, dict[str, dict]]:
    rows = json.loads((FOLDER / f"answers_{judge}.json").read_text(encoding="utf-8"))
    answers = {r["id"]: r for r in rows}
    if len(rows) != len(index) or set(answers) != {r["code"] for r in index}:
        sys.exit(f"{judge}: answers do not match the index")
    if not all(0 <= float(r["probability"]) <= 100 for r in rows):
        sys.exit(f"{judge}: probability outside 0 to 100")
    out: dict[str, dict[str, dict]] = {c: {} for c in CONDITIONS}
    for row in index:
        if row["condition"] == "hidden" and "name_guess" not in answers[row["code"]]:
            sys.exit(f"{judge}: a name guess is missing")
        out[row["condition"]][row["id"]] = answers[row["code"]]
    return out


def file_hash(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*words: str) -> str:
    return subprocess.run(
        ["git", *words], cwd=sec.ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


def load(name: str):
    return json.loads((FOLDER / name).read_text(encoding="utf-8"))


def seal() -> None:
    if datetime.now(UTC).date() >= START:
        sys.exit("The window has begun; it is too late to seal")
    if (FOLDER / "forward_key.json").exists():
        sys.exit("Already sealed")
    if git("status", "--porcelain", "--", "src", "RULES-3.md", "uv.lock"):
        sys.exit("Commit the code and the rules first")
    book, index = load("companies.json"), load("index.json")
    prompts = {p.name: p.read_text(encoding="utf-8") for p in sorted((FOLDER / "prompts").glob("set_*.txt"))}
    shown = [c for text in prompts.values() for c in re.findall(r"^### (K\d+)", text, re.MULTILINE)]
    if sorted(shown) != sorted(r["code"] for r in index):
        sys.exit("The prompt files do not match the index")
    late = []
    for case in book["cases"]:
        _, rows = sec.filings(case["cik"], fresh=True, since="2026-12-01")
        if bankruptcies(rows, TODAY):
            late.append(case["id"])
    judged = {j: forecasts(index, j) for j in JUDGES}
    key = {
        "nonce": secrets.token_hex(32),
        "sealed_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "book": book,
        "bankruptcy_reported_before_sealing": late,
        "blur_seed": load("seed.json"),
        "blurred": load("blurred.json"),
        "index": index,
        "prompts": prompts,
        "forecasts": judged,
        "runs": load("runs.json"),
        "rules": (sec.ROOT / "RULES-3.md").read_text(encoding="utf-8"),
        "commit": git("rev-parse", "HEAD"),
        "code_sha256": {
            p.name: file_hash(p)
            for p in [*sorted((sec.ROOT / "src" / "blind").glob("*.py")), sec.ROOT / "uv.lock"]
        },
        "python": platform.python_version(),
    }
    rows = {}
    for case in book["cases"]:
        own = {f"{j}/{c}": judged[j][c][case["id"]]["probability"] for j in JUDGES for c in CONDITIONS}
        rows[case["id"]] = {
            "salt": secrets.token_hex(16),
            "id": case["id"],
            "cik": case["cik"],
            "name": case["name"],
        } | own
    key["rows"] = rows
    text = json.dumps(key, sort_keys=True)
    (FOLDER / "forward_key.json").write_text(text, encoding="utf-8", newline="")
    watch = [{"id": c["id"], "cik": c["cik"], "name": c["name"]} for c in book["cases"]]
    (FOLDER / "watchlist.json").write_text(json.dumps(watch, indent=1), encoding="utf-8", newline="\n")
    summary: dict = {
        "companies": len(book["cases"]),
        "window": [START.isoformat(), END.isoformat()],
        "forecasters": {},
    }
    for judge, by_condition in judged.items():
        for condition, answers in by_condition.items():
            p = np.array([float(r["probability"]) for r in answers.values()])
            summary["forecasters"][f"{judge}/{condition}"] = {
                "expected_filings": round(float(p.sum() / 100), 1),
                "median_percent": round(float(np.median(p)), 2),
                "companies_at_50_or_more": int((p >= 50).sum()),
            }
    public = {
        "sealed_file_sha256": fingerprint(text),
        "sealed_at": key["sealed_at"],
        "commit": key["commit"],
        "rows_sha256": {i: fingerprint(json.dumps(r, sort_keys=True)) for i, r in rows.items()},
    }
    (RESULTS / "forward_seal.json").write_text(json.dumps(public, indent=1), encoding="utf-8", newline="\n")
    (RESULTS / "forward_summary.json").write_text(
        json.dumps(summary, indent=1), encoding="utf-8", newline="\n"
    )
    print(public["sealed_file_sha256"], "| reported since selection:", len(late))
    print(json.dumps(summary, indent=1))


def open_key() -> dict:
    text = (FOLDER / "forward_key.json").read_text(encoding="utf-8")
    public = json.loads((RESULTS / "forward_seal.json").read_text(encoding="utf-8"))
    if fingerprint(text) != public["sealed_file_sha256"]:
        sys.exit("The sealed file does not match the published fingerprint")
    return json.loads(text)


def check() -> None:
    """Things to look into by hand. Reads names only, never the forecasts. Keep the output private."""
    today = datetime.now(UTC).date()
    for case in load("watchlist.json"):
        loaded = sec.filings(case["cik"], fresh=True, since="2026-12-01")
        label = f"{case['id']} {case['name']}"
        if loaded is None:
            print(f"{label}: no longer listed by the SEC")
            continue
        rows = [r for r in loaded[1] if day(r["filed"]) >= TODAY]
        for r in rows:
            found = {"1.03", "2.04", "3.01"} & set(r["items"]) if r["form"].startswith("8-K") else set()
            if found or r["form"].startswith(("15-", "25")):
                print(f"{label}: {r['form']} {' '.join(sorted(found))} on {r['filed']}")
        regular = [r["filed"] for r in loaded[1] if r["form"].startswith(("10-K", "10-Q"))]
        if (today - day(regular[-1])).days > 200:
            print(f"{label}: last regular report on {regular[-1]}")
    print(
        "Also search the SEC full text and court dockets for the names above and for anything that went quiet."
    )


def newest(year: dict, quarter: dict | None) -> dict:
    """The annual figures with the balance sheet of the latest quarter, when that is complete."""
    if quarter is None or any(quarter.get(k) is None for k in BALANCE):
        return year
    return year | {k: quarter[k] for k in BALANCE}


def split_bootstrap(
    scores: dict[str, np.ndarray], filed: np.ndarray, seed: int = 617
) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(seed)
    yes, no = np.flatnonzero(filed), np.flatnonzero(~filed)
    labels = np.repeat([True, False], [len(yes), len(no)])
    out = {n: np.empty(DRAWS) for n in scores}
    for i in range(DRAWS):
        rows = np.concatenate([rng.choice(yes, len(yes)), rng.choice(no, len(no))])
        for name, risk in scores.items():
            out[name][i] = auc(risk[rows], labels)
    return out


def leverage(year: dict) -> float:
    return year["total_liabilities"] / year["total_assets"]


def evaluate(key: dict, petitions: dict[str, date], removed: set[str], today: date) -> dict:
    """`petitions` maps a company id to the date of its own petition."""
    cases = [
        c for c in key["book"]["cases"] if c["id"] not in removed and petitions.get(c["id"], START) >= START
    ]
    ids = [c["id"] for c in cases]
    in_year = {i for i, d in petitions.items() if START <= d <= END}
    by_june = {i for i, d in petitions.items() if START <= d <= LATE_END}
    filed_ids, window = (
        (in_year, "2027") if len(in_year & set(ids)) >= MINIMUM else (by_june, "to 30 June 2028")
    )
    report: dict = {"companies": len(ids), "filed_in_2027": len(in_year & set(ids))}
    if today < SCORE_FROM or (window != "2027" and today < LATE_SCORE_FROM):
        return report | {"answer": "too early to score"}
    filed = np.array([i in filed_ids for i in ids])
    report |= {"window": window, "filed_in_window": int(filed.sum())}
    if filed.sum() < MINIMUM:
        return report | {"answer": "undecided for good: fewer than 10 filings"}
    exact = [newest(c["years"][2], c["quarter"]) for c in cases]
    hazy = [newest(key["blurred"][i]["years"][2], key["blurred"][i]["quarter"]) for i in ids]
    scores = {
        "altman": np.array([-altman(y) for y in exact]),
        "leverage": np.array([leverage(y) for y in exact]),
        "altman_blurred": np.array([-altman(y) for y in hazy]),
        "leverage_blurred": np.array([leverage(y) for y in hazy]),
        "altman_annual": np.array([-altman(c["years"][2]) for c in cases]),
    }
    expected = {}
    for judge, by_condition in key["forecasts"].items():
        for condition, rows in by_condition.items():
            name = f"{judge}/{condition}"
            scores[name] = np.array([float(rows[i]["probability"]) for i in ids])
            expected[name] = round(float(scores[name].sum() / 100), 1)
    hidden = key["forecasts"]["claude-opus-5-6"]["hidden"]
    known = np.array([named_guess(hidden[c["id"]]["name_guess"], c) for c in cases])
    draws = split_bootstrap(scores, filed)

    def beats(who: str, rivals: tuple[str, str], keep: np.ndarray) -> dict:
        if filed[keep].sum() < MINIMUM:
            return {"filings": int(filed[keep].sum()), "yes": False, "note": "fewer than 10 filings"}
        part = (
            draws
            if keep.all()
            else split_bootstrap({n: scores[n][keep] for n in (who, *rivals)}, filed[keep])
        )
        gaps = {
            r: {
                "difference": round(
                    auc(scores[who][keep], filed[keep]) - auc(scores[r][keep], filed[keep]), 4
                ),
                "interval": interval(part[who] - part[r]),
            }
            for r in rivals
        }
        return {"against": gaps, "yes": all(g["interval"][0] > 0 for g in gaps.values())}

    everyone = np.ones(len(ids), dtype=bool)
    five = beats("claude-opus-5-6/named", ("altman", "leverage"), everyone)
    six = beats("claude-opus-5-6/hidden", ("altman_blurred", "leverage_blurred"), everyone)
    six_unknown = beats("claude-opus-5-6/hidden", ("altman_blurred", "leverage_blurred"), ~known)
    return report | {
        "expected_filings_in_2027": expected,
        "auc": {
            n: {"auc": round(auc(s, filed), 4), "interval": interval(draws[n])} for n, s in scores.items()
        },
        "test_5": five | {"answer": "yes" if five["yes"] else "not shown"},
        "names_right": int(known.sum()),
        "test_6": {
            "all": six,
            "without_named": six_unknown,
            "answer": "yes" if six["yes"] and six_unknown["yes"] else "not shown",
        },
    }


def score() -> None:
    """outcomes.json: {"petitions": [{"id", "date", "chapter", "source"}], "removed": [{"id", "why"}]}"""
    text = (FOLDER / "outcomes.json").read_text(encoding="utf-8")
    if fingerprint(text) != (RESULTS / "FORWARD-OUTCOMES.txt").read_text(encoding="utf-8").split()[-1]:
        sys.exit("Commit the fingerprint of the outcome list first")
    outcomes, key = json.loads(text), open_key()
    known = {c["id"] for c in key["book"]["cases"]}
    petitions = {o["id"]: day(o["date"]) for o in outcomes["petitions"]}
    removed = {o["id"] for o in outcomes["removed"]}
    if not (set(petitions) | removed) <= known:
        sys.exit("An outcome refers to an unknown company")
    print(json.dumps(evaluate(key, petitions, removed, datetime.now(UTC).date()), indent=1))


if __name__ == "__main__":
    {"select": select, "write": write, "seal": seal, "check": check, "score": score}[sys.argv[1]]()
