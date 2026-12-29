"""Open the key, check it against the committed fingerprint and score every judge."""

import json
import re
import sys

import numpy as np

from . import sec
from .draw import fingerprint
from .statements import altman

DRAWS = 10_000


def auc(risk: np.ndarray, failed: np.ndarray) -> float:
    gaps = risk[failed][:, None] - risk[~failed][None, :]
    return float((gaps > 0).mean() + 0.5 * (gaps == 0).mean())


def bootstrap(scores: dict[str, np.ndarray], failed: np.ndarray, pair: np.ndarray, seed: int = 617) -> dict:
    """AUC of every score on the same resampled pairs, so that differences are paired."""
    rng = np.random.default_rng(seed)
    pairs = np.unique(pair)
    members = np.array([np.flatnonzero(pair == p) for p in pairs])
    out = {name: np.empty(DRAWS) for name in scores}
    for i in range(DRAWS):
        rows = members[rng.integers(0, len(pairs), len(pairs))].ravel()
        for name, risk in scores.items():
            out[name][i] = auc(risk[rows], failed[rows])
    return out


def interval(values: np.ndarray) -> list[float]:
    return [round(float(v), 4) for v in np.percentile(values, [2.5, 97.5])]


def words(name: str) -> set[str]:
    drop = {
        "inc",
        "corp",
        "corporation",
        "company",
        "co",
        "holdings",
        "holding",
        "group",
        "ltd",
        "llc",
        "plc",
        "the",
    }
    drop |= {
        "international",
        "industries",
        "energy",
        "resources",
        "de",
        "new",
        "stores",
        "and",
        "of",
        "services",
    }
    return set(re.sub(r"[^a-z0-9 ]", " ", name.lower().replace("'", "")).split()) - drop


def load_judge(path, ids: list[str]) -> dict[str, dict]:
    judged = json.loads(path.read_text(encoding="utf-8"))
    out = {}
    for condition, rows in judged.items():
        by_id = {r["id"]: r for r in rows}
        if sorted(by_id) != sorted(ids) or len(rows) != len(ids):
            sys.exit(f"{path.name} {condition}: ids do not match the 80 companies")
        out[condition] = by_id
    return out


def main() -> None:
    results = sec.ROOT / "results"
    key_path = results / "key.json"
    text = (key_path if key_path.exists() else sec.ROOT / "sealed" / "key.json").read_text(encoding="utf-8")
    committed = (results / "FINGERPRINT.txt").read_text(encoding="utf-8").split()[-1]
    if fingerprint(text) != committed:
        sys.exit("The key does not match the committed fingerprint")
    cases = json.loads(text)["cases"]
    ids = [c["id"] for c in cases]
    failed = np.array([c["failed"] for c in cases])
    pair = np.array([c["pair"] for c in cases])
    now = [c["years"][2] for c in cases]
    scores = {
        "altman": np.array([-altman(y) for y in now]),
        "leverage": np.array([y["total_liabilities"] / y["total_assets"] for y in now]),
    }
    detail, guesses = {}, {}
    for path in sorted(results.glob("judgments_*.json")):
        judge = path.stem.removeprefix("judgments_")
        for condition, rows in load_judge(path, ids).items():
            name = f"{judge}/{condition}"
            scores[name] = np.array([float(rows[i]["probability"]) for i in ids])
            chance = scores[name] / 100
            detail[name] = {
                "brier": round(float(((chance - failed) ** 2).mean()), 4),
                "right_at_50": int(((scores[name] > 50) == failed).sum()),
                "failed_above_50": int((scores[name][failed] > 50).sum()),
                "survivors_above_50": int((scores[name][~failed] > 50).sum()),
            }
            if condition == "blind":
                hits = [i for i, c in zip(ids, cases) if words(rows[i]["name_guess"]) & words(c["name"])]
                named = [
                    i for i in ids if not rows[i]["name_guess"].strip().lower().startswith(("unknown", "n/a"))
                ]
                guesses[name] = {"offered": len(named), "right": hits}
    draws = bootstrap(scores, failed, pair)
    table = {
        n: {"auc": round(auc(s, failed), 4), "interval": interval(draws[n])} | detail.get(n, {})
        for n, s in scores.items()
    }

    def compare(a: str, b: str) -> dict:
        gap = interval(draws[a] - draws[b])
        return {
            "difference": round(auc(scores[a], failed) - auc(scores[b], failed), 4),
            "interval": gap,
            "yes": gap[0] > 0,
        }

    main_judge = "claude-opus-5-6"
    report = {
        "companies": len(cases),
        "fingerprint_checked": committed,
        "scores": table,
        "test_1_blind_beats_altman": compare(f"{main_judge}/blind", "altman"),
        "test_2_name_helps": compare(f"{main_judge}/named", f"{main_judge}/blind"),
        "description": {
            "name_only_minus_blind": compare(f"{main_judge}/name_only", f"{main_judge}/blind"),
            "name_only_minus_altman": compare(f"{main_judge}/name_only", "altman"),
        },
        "name_guesses": guesses,
    }
    (results / "scores.json").write_text(json.dumps(report, indent=1), encoding="utf-8", newline="\n")
    if not key_path.exists():
        key_path.write_text(text, encoding="utf-8", newline="")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
