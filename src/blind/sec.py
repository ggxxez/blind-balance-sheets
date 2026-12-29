"""Cached, polite access to the SEC's public JSON endpoints."""

import gzip
import hashlib
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "data" / "cache"
AGENT = "blind-balance-sheets/0.1 (educational research script)"
_last = 0.0
_turn = threading.Lock()


def get(url: str, fresh: bool = False) -> dict | None:
    """Return parsed JSON, or None when the SEC has no such document. `fresh` skips the cache."""
    global _last
    path = CACHE / (hashlib.sha256(url.encode()).hexdigest()[:24] + ".json.gz")
    if path.exists() and not fresh:
        return json.loads(gzip.decompress(path.read_bytes()))
    for attempt in range(5):
        with _turn:
            time.sleep(max(0.0, 0.14 - (time.monotonic() - _last)))
            _last = time.monotonic()
        request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                body = response.read()
                if response.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
            break
        except urllib.error.HTTPError as error:
            if error.code == 404:
                body = b"null"
                break
            if error.code == 403:
                raise
            time.sleep(2 * (attempt + 1))
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            time.sleep(2 * (attempt + 1))
    else:
        raise RuntimeError("SEC request failed repeatedly")
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(body))
    return json.loads(body)


def facts(cik: int, fresh: bool = False) -> dict | None:
    return get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json", fresh)


def filings(cik: int, fresh: bool = False, since: str = "") -> tuple[dict, list[dict]] | None:
    """Company header and every filing, oldest first. Older blocks that end before `since` are skipped."""
    head = get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", fresh)
    if head is None:
        return None
    blocks = [head["filings"]["recent"]]
    for extra in head["filings"]["files"]:
        if extra["filingTo"] < since:
            continue
        block = get("https://data.sec.gov/submissions/" + extra["name"], fresh)
        if block:
            blocks.append(block)
    rows = []
    for block in blocks:
        for i, form in enumerate(block["form"]):
            rows.append(
                {
                    "form": form,
                    "filed": block["filingDate"][i],
                    "period": block["reportDate"][i],
                    "accn": block["accessionNumber"][i],
                    "items": block["items"][i].split(","),
                }
            )
    rows.sort(key=lambda r: r["filed"])
    return head, rows
