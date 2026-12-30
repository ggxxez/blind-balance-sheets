"""Round 3: forecasts for 2027, sealed before the year began. Rules are in RULES-3.md.

select  find every eligible company (sealed)   write   write the prompt files (sealed)
seal    lock names, figures and forecasts      check   look for bankruptcy filings since the lock
score   score against outcomes checked by hand open    write the rows that anyone may see after the final score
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
from .score import DRAWS, auc, interval, words
from .statements import REQUIRED, STOCKS, _value, altman, extract, usable

TODAY = date(2026, 12, 30)
START, END, LATE_END = date(2027, 1, 1), date(2027, 12, 31), date(2028, 6, 30)
SCORE_FROM, LATE_SCORE_FROM = date(2028, 1, 31), date(2028, 8, 1)
MINIMUM = 10
BANDS = (1, 2, 5, 10, 20)
BATCH = 25
FOLDER = sec.ROOT / "sealed" / "forward"
RESULTS = sec.ROOT / "results"
JUDGES = ("claude-opus-5-6", "gpt-oss-20b")
CONDITIONS = ("named", "hidden")
RIVALS = {
    f"{JUDGES[0]}/named": ("altman", "leverage"),
    f"{JUDGES[0]}/hidden": ("altman_blurred", "leverage_blurred"),
}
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


def recognised(guess: str, names: list[str], label: str) -> bool:
    """True when the guess is one of the company's names, present or former. Words that the prompt already
    gave in the industry label do not count."""
    if guess.strip().lower().startswith("unknown"):
        return False
    own = " ".join(words(guess) - words(label))
    return any(named_guess(own, {"name": n}) or (words(guess) and words(guess) == words(n)) for n in names)


def public_codes(ids: list[str]) -> dict[str, str]:
    """Random codes, because the F numbers follow the SEC's company numbers and would give the names away."""
    order = list(ids)
    secrets.SystemRandom().shuffle(order)
    return {i: f"P{n:03d}" for n, i in enumerate(order, 1)}


def simple_rules(case: dict, blurred: dict) -> dict[str, float]:
    exact, hazy = newest(case["years"][2], case["quarter"]), newest(blurred["years"][2], blurred["quarter"])
    return {
        "altman": altman(exact),
        "leverage": leverage(exact),
        "altman_blurred": altman(hazy),
        "leverage_blurred": leverage(hazy),
        "altman_annual": altman(case["years"][2]),
    }


def row_parts(case: dict, code: str, blurred: dict, judged: dict, known: dict[str, list[str]]) -> dict:
    """Three rows per company, each with its own salt, so that one can be shown to a checker without the others."""
    odds = {f"{j}/{c}": judged[j][c][case["id"]]["probability"] for j in judged for c in CONDITIONS}
    named = {f"{j} named it": case["id"] in known[j] for j in judged}
    parts = {
        "name": {"cik": case["cik"], "name": case["name"]},
        "odds": odds | named,
        "ratios": simple_rules(case, blurred),
    }
    return {part: {"salt": secrets.token_hex(16), "code": code} | row for part, row in parts.items()}


def row_hash(row: dict) -> str:
    return fingerprint(json.dumps(row, sort_keys=True))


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
    runs, seeds = load("runs.json"), load("local_seeds.json")
    stems = {name.removesuffix(".txt") for name in prompts}
    if set(runs) != set(JUDGES) or set(seeds) != stems or set(runs[JUDGES[0]]["session_log_sha256"]) != stems:
        sys.exit("The run records are not complete")
    late, missing, names = [], [], {}
    for case in book["cases"]:
        names[case["id"]] = [case["name"]]
        loaded = sec.filings(case["cik"], fresh=True, since="2026-12-01")
        if loaded is None:
            missing.append(case["id"])
            continue
        names[case["id"]] += [f["name"] for f in loaded[0].get("formerNames") or []]
        if bankruptcies(loaded[1], TODAY):
            late.append(case["id"])
    judged = {j: forecasts(index, j) for j in JUDGES}
    label = {c["id"]: c["industry"] for c in book["cases"]}
    known = {
        j: [i for i, r in judged[j]["hidden"].items() if recognised(r["name_guess"], names[i], label[i])]
        for j in JUDGES
    }
    codes, blurred = public_codes([c["id"] for c in book["cases"]]), load("blurred.json")
    key = {
        "nonce": secrets.token_hex(32),
        "sealed_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "book": book,
        "bankruptcy_reported_before_sealing": late,
        "not_found_at_sealing": missing,
        "known_data_errors": load("data_errors.json"),
        "names": names,
        "named_correctly": known,
        "public_codes": codes,
        "blur_seed": load("seed.json"),
        "blurred": blurred,
        "index": index,
        "prompts": prompts,
        "forecasts": judged,
        "runs": runs,
        "local_seeds": seeds,
        "rules": (sec.ROOT / "RULES-3.md").read_text(encoding="utf-8"),
        "commit": git("rev-parse", "HEAD"),
        "code_sha256": {
            p.name: file_hash(p)
            for p in [*sorted((sec.ROOT / "src" / "blind").glob("*.py")), sec.ROOT / "uv.lock"]
        },
        "python": platform.python_version(),
    }
    key["rows"] = {
        c["id"]: row_parts(c, codes[c["id"]], blurred[c["id"]], judged, known) for c in book["cases"]
    }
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
            if condition == "hidden":
                summary["forecasters"][f"{judge}/{condition}"]["named_correctly"] = len(known[judge])
    public = {
        "sealed_file_sha256": fingerprint(text),
        "sealed_at": key["sealed_at"],
        "commit": key["commit"],
        "rows_sha256": {
            codes[i]: {part: row_hash(row) for part, row in key["rows"][i].items()}
            for i in sorted(codes, key=codes.get)
        },
    }
    (RESULTS / "forward_seal.json").write_text(json.dumps(public, indent=1), encoding="utf-8", newline="\n")
    (RESULTS / "forward_summary.json").write_text(
        json.dumps(summary, indent=1), encoding="utf-8", newline="\n"
    )
    print(
        public["sealed_file_sha256"], "| reported since selection:", len(late), "| not found:", len(missing)
    )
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
            if found or r["form"].startswith(("15-", "25", "NT 10-")):
                print(f"{label}: {r['form']} {' '.join(sorted(found))} on {r['filed']}")
        regular = [r["filed"] for r in loaded[1] if r["form"].startswith(("10-K", "10-Q"))]
        if not regular or (today - day(regular[-1])).days > 150:
            print(f"{label}: last regular report on {regular[-1] if regular else 'unknown'}")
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


def beats(scores: dict, draws: dict, who: str, filed: np.ndarray) -> dict:
    gaps = {
        r: {
            "difference": round(auc(scores[who], filed) - auc(scores[r], filed), 4),
            "interval": interval(draws[who] - draws[r]),
        }
        for r in scores
        if r in RIVALS[who]
    }
    return {"against": gaps, "yes": all(g["interval"][0] > 0 for g in gaps.values())}


def evaluate(
    key: dict,
    petitions: dict[str, date],
    removed: set[str],
    today: date,
    chapter_7: frozenset[str] = frozenset(),
    left: frozenset[str] = frozenset(),
) -> dict:
    """`petitions` maps a company id to the date of its own petition."""
    ids = [
        c["id"]
        for c in key["book"]["cases"]
        if c["id"] not in removed and petitions.get(c["id"], START) >= START
    ]
    in_year = np.array([START <= petitions.get(i, date.max) <= END for i in ids])
    by_june = np.array([START <= petitions.get(i, date.max) <= LATE_END for i in ids])
    known = np.isin(ids, key["named_correctly"][JUDGES[0]])
    report: dict = {"companies": len(ids), "filed_in_2027": int(in_year.sum())}
    if today < SCORE_FROM:
        return report | {"answer": "too early to score"}
    cases = {c["id"]: c for c in key["book"]["cases"]}
    rules = [simple_rules(cases[i], key["blurred"][i]) for i in ids]
    scores = {n: np.array([(-1 if n.startswith("altman") else 1) * r[n] for r in rules]) for n in rules[0]}
    expected = {}
    for judge, by_condition in key["forecasts"].items():
        for condition, rows in by_condition.items():
            name = f"{judge}/{condition}"
            scores[name] = np.array([float(rows[i]["probability"]) for i in ids])
            expected[name] = round(float(scores[name].sum() / 100), 1)
    out7, gone = np.isin(ids, list(chapter_7)), np.isin(ids, list(left))

    def table(group: dict, filed: np.ndarray, keep: np.ndarray) -> dict:
        if filed[keep].sum() < MINIMUM:
            return {
                "companies": int(keep.sum()),
                "filed": int(filed[keep].sum()),
                "note": "fewer than 10 filings",
            }
        aucs = {n: round(auc(v[keep], filed[keep]), 4) for n, v in group.items()}
        return {"companies": int(keep.sum()), "filed": int(filed[keep].sum()), "auc": aucs}

    def bands(risk: np.ndarray, filed: np.ndarray) -> list[dict]:
        """Forecast against outcome in groups, since single rows of companies that did not file stay closed."""
        groups = np.digitize(risk, BANDS)
        return [
            {
                "percent": f"{low} to {high}",
                "companies": int((groups == n).sum()),
                "expected": round(float(risk[groups == n].sum() / 100), 1),
                "filed": int(filed[groups == n].sum()),
            }
            for n, (low, high) in enumerate(zip((0, *BANDS), (*BANDS, 100), strict=True))
        ]

    def test(names: tuple[str, ...], who: str, subsets: dict[str, np.ndarray]) -> dict:
        """One test in its own window: 2027, or to June 2028 if any part of it has fewer than 10 filings."""
        late = any(in_year[keep].sum() < MINIMUM for keep in subsets.values())
        filed = by_june if late else in_year
        counts = {n: int(filed[keep].sum()) for n, keep in subsets.items()}
        result: dict = {"window": "to 30 June 2028" if late else "2027", "filed": counts}
        if late and today < LATE_SCORE_FROM:
            return result | {"answer": "waiting for the longer window"}
        if min(counts.values()) < MINIMUM:
            return result | {"answer": "undecided for good: fewer than 10 filings"}
        group = {n: scores[n] for n in names}
        parts = {}
        for subset, keep in subsets.items():
            part = {n: v[keep] for n, v in group.items()}
            draws = split_bootstrap(part, filed[keep])
            parts[subset] = beats(part, draws, who, filed[keep]) | {
                "auc": {
                    n: {"auc": round(auc(v, filed[keep]), 4), "interval": interval(draws[n])}
                    for n, v in part.items()
                }
            }
        return result | {
            "parts": parts,
            "bands": {n: bands(v, filed) for n, v in group.items() if n in expected},
            "chapter_11_only": table(group, filed, ~(filed & out7)),
            "without_companies_that_left": table(group, filed, ~(gone & ~filed)),
            "answer": "yes" if all(p["yes"] for p in parts.values()) else "not shown",
        }

    everyone = np.ones(len(ids), dtype=bool)
    five = ("altman", "leverage", "altman_annual", *(f"{j}/named" for j in JUDGES))
    six = ("altman_blurred", "leverage_blurred", *(f"{j}/hidden" for j in JUDGES))
    report |= {
        "test_5": test(five, f"{JUDGES[0]}/named", {"all": everyone}),
        "test_6": test(six, f"{JUDGES[0]}/hidden", {"all": everyone, "without_named": ~known}),
    }
    if report["test_5"]["answer"] in ("yes", "not shown"):
        report |= {"expected_filings_in_2027": expected, "names_right": int(known.sum())}
    return report


def outcomes() -> tuple[dict, dict, dict]:
    """The sealed file, the outcome list and the first petition of each company. outcomes.json holds
    {"petitions": [{"id", "date", "chapter", "source"}], "removed": [{"id", "why"}], "left": [{"id", "why"}],
    "relatives": [{"id", "what"}]}"""
    text = (FOLDER / "outcomes.json").read_text(encoding="utf-8")
    if fingerprint(text) != (RESULTS / "FORWARD-OUTCOMES.txt").read_text(encoding="utf-8").split()[-1]:
        sys.exit("Commit the fingerprint of the outcome list first")
    found, key = json.loads(text), open_key()
    if set(found) != {"petitions", "removed", "left", "relatives"}:
        sys.exit("The outcome list needs petitions, removed, left and relatives")
    if not {o["id"] for rows in found.values() for o in rows} <= {c["id"] for c in key["book"]["cases"]}:
        sys.exit("An outcome refers to an unknown company")
    if any(o["chapter"] not in (7, 11) for o in found["petitions"]):
        sys.exit("The chapter must be 7 or 11")
    first: dict = {}
    for o in sorted(found["petitions"], key=lambda o: o["date"]):
        first.setdefault(o["id"], o)
    return key, found, first


def score() -> dict:
    key, found, first = outcomes()
    return evaluate(
        key,
        {i: day(o["date"]) for i, o in first.items()},
        {o["id"] for o in found["removed"]},
        datetime.now(UTC).date(),
        frozenset(i for i, o in first.items() if o["chapter"] == 7),
        frozenset(o["id"] for o in found["left"]),
    )


def opened_rows(key: dict, petitions: dict[str, date], last: date) -> dict:
    """Name and odds of the companies that filed in the window. No other odds are opened: asking the same
    models again could show whose they are."""
    out = {}
    for i, filed in petitions.items():
        if START <= filed <= last:
            row = {"filed": filed.isoformat(), "name": key["rows"][i]["name"], "odds": key["rows"][i]["odds"]}
            out[key["public_codes"][i]] = row
    return dict(sorted(out.items()))


def open_rows() -> None:
    report = score()
    answers = [report.get(t, {}).get("answer", "waiting") for t in ("test_5", "test_6")]
    if any(a.startswith("waiting") for a in answers):
        sys.exit("A test is still waiting; nothing may be opened")
    key, found, first = outcomes()
    last = LATE_END if any(report[t]["window"] != "2027" for t in ("test_5", "test_6")) else END
    removed = {o["id"] for o in found["removed"]}
    petitions = {i: day(o["date"]) for i, o in first.items() if i not in removed}
    rows = opened_rows(key, petitions, last)
    (RESULTS / "forward_rows.json").write_text(json.dumps(rows, indent=1), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    if sys.argv[1] == "score":
        print(json.dumps(score(), indent=1))
    else:
        {"select": select, "write": write, "seal": seal, "check": check, "open": open_rows}[sys.argv[1]]()
