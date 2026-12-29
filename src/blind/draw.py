"""Draw the companies, seal the key and write the blind tables.

Never prints a company name, identifier or outcome.
"""

import hashlib
import json
import math
import random
import secrets
import sys
from collections import Counter
from datetime import date, timedelta
from urllib.parse import quote

from . import sec
from .statements import extract, stressed, usable

PAIRS = 40
PER_INDUSTRY = 4
START, STOP = date(2012, 7, 1), date(2024, 6, 30)
WINDOW = (30, 540)

INDUSTRIES = {
    range(1, 10): "Agriculture",
    range(10, 13): "Metal and coal mining",
    range(13, 14): "Oil and gas extraction and services",
    range(14, 15): "Mining of other minerals",
    range(15, 18): "Construction",
    range(20, 22): "Food, drink and tobacco products",
    range(22, 24): "Textiles and clothing",
    range(24, 26): "Wood products and furniture",
    range(26, 27): "Paper and packaging",
    range(27, 28): "Printing and publishing",
    range(28, 29): "Chemicals and pharmaceuticals",
    range(29, 30): "Petroleum refining",
    range(30, 33): "Rubber, plastics, leather, stone and glass",
    range(33, 35): "Metals and metal products",
    range(35, 36): "Industrial and computer machinery",
    range(36, 37): "Electronics",
    range(37, 38): "Vehicles and transport equipment",
    range(38, 40): "Instruments and other manufacturing",
    range(40, 48): "Transport",
    range(48, 49): "Communications and broadcasting",
    range(49, 50): "Utilities and waste services",
    range(50, 52): "Wholesale",
    range(52, 60): "Retail and restaurants",
    range(70, 80): "Business, leisure and personal services",
    range(80, 90): "Health, education and professional services",
}


def industry(sic: str) -> str:
    code = int(sic[:2])
    return next((name for codes, name in INDUSTRIES.items() if code in codes), "Other")


def allowed(sic: str | None) -> bool:
    return bool(sic) and len(sic) == 4 and not sic.startswith("6") and industry(sic) != "Other"


def day(text: str) -> date:
    return date.fromisoformat(text)


def bankruptcy_filers() -> dict[int, str]:
    """Each company number with the date of its first Item 1.03 filing found by the full-text search."""
    first: dict[int, str] = {}
    start = START
    while start <= STOP:
        end = min(STOP, start + timedelta(days=45))
        offset = 0
        while True:
            page = sec.get(
                "https://efts.sec.gov/LATEST/search-index?q="
                + quote('"chapter 11"')
                + f"&forms=8-K&dateRange=custom&startdt={start}&enddt={end}&from={offset}"
            )
            hits = page["hits"]["hits"]
            for hit in hits:
                source = hit["_source"]
                if "1.03" in (source.get("items") or []):
                    for cik in source["ciks"]:
                        if int(cik) not in first or source["file_date"] < first[int(cik)]:
                            first[int(cik)] = source["file_date"]
            offset += len(hits)
            if not hits or offset >= page["hits"]["total"]["value"]:
                break
        start = end + timedelta(days=1)
    return first


def failed_case(cik: int, found: str) -> dict | None:
    loaded = sec.filings(cik)
    if loaded is None or not allowed(loaded[0].get("sic")):
        return None
    head, rows = loaded
    events = [r["filed"] for r in rows if r["form"].startswith("8-K") and "1.03" in r["items"]]
    if not events or min(events) != found:
        return None
    reports = [
        r
        for r in rows
        if r["form"] == "10-K" and WINDOW[0] <= (day(found) - day(r["filed"])).days <= WINDOW[1]
    ]
    return describe(cik, head, reports[-1], failed=True, event=found) if reports else None


def survivor_case(cik: int, match: dict) -> dict | None:
    loaded = sec.filings(cik)
    if loaded is None or not allowed(loaded[0].get("sic")) or loaded[0]["sic"][:2] != match["sic"][:2]:
        return None
    head, rows = loaded
    near = [
        r
        for r in rows
        if r["form"] == "10-K" and r["period"] and abs((day(r["period"]) - day(match["period"])).days) <= 46
    ]
    if not near:
        return None
    report = near[0]
    later = [r for r in rows if r["form"] == "10-K" and r["filed"] > report["filed"]]
    if len(later) < 3 or (day(later[-1]["filed"]) - day(report["filed"])).days < 1000:
        return None
    for r in rows:
        near_report = abs((day(r["filed"]) - day(report["filed"])).days) <= 1096
        if near_report and r["form"].startswith("8-K") and "1.03" in r["items"]:
            return None
    case = describe(cik, head, report, failed=False, event=None)
    if case is None or not stressed(case["years"][2]):
        return None
    ratio = case["years"][2]["total_assets"] / match["years"][2]["total_assets"]
    return case if 1 / 3 <= ratio <= 3 else None


def describe(cik: int, head: dict, report: dict, failed: bool, event: str | None) -> dict | None:
    loaded = sec.facts(cik)
    if not loaded or "us-gaap" not in loaded["facts"] or not report["period"]:
        return None
    years = extract(loaded["facts"]["us-gaap"], report["period"], report["filed"])
    if not usable(years):
        return None
    name = head["name"]
    for former in head.get("formerNames") or []:
        if former["from"][:10] <= report["filed"] <= former["to"][:10]:
            name = former["name"]
    return {
        "cik": cik,
        "name": name,
        "sic": head["sic"],
        "industry": industry(head["sic"]),
        "period": report["period"],
        "filed": report["filed"],
        "accession": report["accn"],
        "failed": failed,
        "bankruptcy_filed": event,
        "years": years,
    }


def quarter_frame(period: str) -> list[dict]:
    middle = day(period) - timedelta(days=20)
    frame = sec.get(
        f"https://data.sec.gov/api/xbrl/frames/us-gaap/Assets/USD/CY{middle.year}Q{(middle.month - 1) // 3 + 1}I.json"
    )
    return frame["data"] if frame else []


def find_survivor(match: dict, taken: set[int], rng: random.Random) -> dict | None:
    size = match["years"][2]["total_assets"]
    pool = [r["cik"] for r in quarter_frame(match["period"]) if size / 3 <= r["val"] <= size * 3]
    pool = [cik for cik in pool if cik != match["cik"]]
    rng.shuffle(pool)
    for cik in pool:
        if cik not in taken and (case := survivor_case(cik, match)):
            return case
    return None


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def blind_view(case: dict) -> dict:
    scaled = [
        {k: None if v is None else round(v * case["factor"] / 1e6, 2) for k, v in year.items()}
        for year in case["years"]
    ]
    return {"id": case["id"], "industry": case["industry"], "years": scaled}


def main() -> None:
    key_path = sec.ROOT / "sealed" / "key.json"
    if key_path.exists():
        sys.exit("A key already exists. Drawing again would allow choosing a convenient sample.")
    seed = secrets.token_hex(16)
    rng = random.Random(seed)
    filers = bankruptcy_filers()
    print(f"{len(filers)} registrants with an Item 1.03 filing", flush=True)
    order = sorted(filers)
    rng.shuffle(order)
    cases, taken, industries, usable_failures, unmatched = [], set(), Counter(), 0, 0
    for cik in order:
        if len(cases) == 2 * PAIRS:
            break
        if cik in taken:
            continue
        failure = failed_case(cik, filers[cik])
        if failure is None or industries[failure["sic"][:2]] >= PER_INDUSTRY:
            continue
        usable_failures += 1
        survivor = find_survivor(failure, taken, rng)
        if survivor is None:
            unmatched += 1
            continue
        taken |= {cik, survivor["cik"]}
        industries[failure["sic"][:2]] += 1
        for case in (failure, survivor):
            case["pair"] = len(cases) // 2 + 1 if case is failure else failure["pair"]
            cases.append(case)
        print(f"pair {len(cases) // 2} done", flush=True)
    print(f"usable failures tried {usable_failures}, without a match {unmatched}")
    if len(cases) < 2 * PAIRS:
        sys.exit("Not enough pairs; nothing written")
    rng.shuffle(cases)
    for number, case in enumerate(cases, 1):
        case["id"] = f"C{number:02d}"
        case["factor"] = math.exp(rng.uniform(math.log(0.4), math.log(2.5)))
    key = json.dumps({"nonce": secrets.token_hex(32), "seed": seed, "cases": cases}, sort_keys=True)
    key_path.write_text(key, encoding="utf-8", newline="")
    results = sec.ROOT / "results"
    (results / "blind_tables.json").write_text(
        json.dumps([blind_view(c) for c in cases], indent=1), encoding="utf-8"
    )
    (results / "FINGERPRINT.txt").write_text(
        f"sha256 of the sealed key: {fingerprint(key)}\n", encoding="utf-8"
    )
    print("sealed", fingerprint(key))


if __name__ == "__main__":
    main()
