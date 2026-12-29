"""Round 2: blurred figures, own and swapped names. Rules are in RULES-2.md."""

import json
import math
import random
import sys

import numpy as np

from . import sec
from .prompts import ANSWER, AS_OF, BATCH, LABELS, TASK, compose, named_text
from .score import DRAWS, auc, bootstrap, interval, words
from .statements import altman

SEED = 20261229
BLUR = 0.15
CONDITIONS = ("blurred", "own", "swapped", "no_instruction")
FIGURES = """ Figures are shares of report-year total assets (100). Each
figure carries its own random error of about 15% and is rounded to two digits, so totals will not add up exactly. "n/a"
means the figure is missing from the data, not that it is zero."""
GENERIC = {
    "health", "media", "networks", "network", "systems", "technologies", "technology", "pharmaceuticals", "capital",
    "solutions", "com", "american", "national", "general", "global", "united", "first", "communications", "medical",
    "entertainment", "brands", "stores", "energy", "resources", "public", "service", "unknown", "corp", "inc", "digital",
    "healthcare", "petroleum", "materials", "performance", "learning", "standard", "therapeutics", "biosciences",
}  # fmt: skip


def two_digits(value: float) -> float:
    return 0.0 if value == 0 else round(value, 1 - math.floor(math.log10(abs(value))))


def blur(case: dict, rng: random.Random) -> list[dict]:
    base = case["years"][2]["total_assets"]
    return [
        {
            k: None if v is None else two_digits(100 * v / base * math.exp(rng.gauss(0, BLUR)))
            for k, v in y.items()
        }
        for y in case["years"]
    ]


def show(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.10f}".rstrip("0").rstrip(".")


def blurred_table(years: list[dict]) -> str:
    lines = [f"{'':32}" + "".join(f"{h:>18}" for h in ("two years before", "year before", "report year"))]
    for key, label in LABELS.items():
        lines.append(f"{label:32}" + "".join(f"{show(y[key]):>18}" for y in years))
    return "\n".join(lines)


def named_guess(guess: str, case: dict) -> bool:
    if guess.strip().lower().startswith("unknown"):
        return False
    useful = {w for w in words(guess) if len(w) > 2} - GENERIC
    return bool(useful & words(case["name"]))


def arrange(cases: list[dict], rng: random.Random) -> list[list[dict]]:
    """Files of ten in random order, never holding both members of a pair."""
    while True:
        order = rng.sample(cases, len(cases))
        files = [order[i : i + BATCH] for i in range(0, len(order), BATCH)]
        if all(len({c["pair"] for c in f}) == BATCH for f in files):
            return files


def partners(cases: list[dict]) -> dict[str, dict]:
    by_pair: dict[int, list[dict]] = {}
    for case in cases:
        by_pair.setdefault(case["pair"], []).append(case)
    return {a["id"]: b for one, two in by_pair.values() for a, b in ((one, two), (two, one))}


def load_cases() -> list[dict]:
    return json.loads((sec.ROOT / "results" / "key.json").read_text(encoding="utf-8"))["cases"]


def write() -> None:
    cases = load_cases()
    rng = random.Random(SEED)
    blurred = {c["id"]: blur(c, rng) for c in cases}
    other = partners(cases)
    codes = [f"K{n}" for n in rng.sample(range(100, 1000), len(cases) * len(CONDITIONS))]
    jobs = [(condition, file) for condition in CONDITIONS for file in arrange(cases, rng)]
    rng.shuffle(jobs)
    folder = sec.ROOT / "results" / "round2_prompts"
    folder.mkdir(exist_ok=True)
    index = []
    for number, (condition, file) in enumerate(jobs, 1):
        entries = []
        for case in file:
            code = codes.pop()
            identity = other[case["id"]] if condition == "swapped" else case
            index.append(
                {
                    "set": number,
                    "code": code,
                    "condition": condition,
                    "figures": case["id"],
                    "name": identity["id"],
                }
            )
            if condition == "no_instruction":
                entries.append(named_text(case | {"id": code}))
            elif condition == "blurred":
                entries.append(f"### {code} ({case['industry']})\n{blurred_table(blurred[case['id']])}")
            else:
                head = f"### {code}: {identity['name']} ({case['industry']}), fiscal year ending in {identity['period'][:7]}"
                entries.append(f"{head}\n{blurred_table(blurred[case['id']])}")
        if condition == "no_instruction":
            text = compose("named", entries).replace(AS_OF, "")
        else:
            ask = ANSWER
            lead = "\n"
            if condition == "blurred":
                lead = "\nThe companies are anonymous."
                ask += ',\nand name_guess (your best guess at the company\'s real name, or "unknown")'
            text = TASK + AS_OF + lead + FIGURES + ask + ".\n\n" + "\n\n".join(entries) + "\n"
        (folder / f"set_{number:02d}.txt").write_text(text, encoding="utf-8")
    results = sec.ROOT / "results"
    (results / "blurred_tables.json").write_text(json.dumps(blurred, indent=1), encoding="utf-8")
    (results / "round2_index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    print(len(jobs), "files written")


def effects(p: dict[str, np.ndarray], failed: np.ndarray, pair: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per pair: the pull of the name with figures fixed, and of the figures with the name fixed."""
    name, figures = [], []
    for number in np.unique(pair):
        f = np.flatnonzero((pair == number) & failed)[0]
        s = np.flatnonzero((pair == number) & ~failed)[0]
        ff, fs = p["own"][f], p["swapped"][f]  # failed figures under a failed, then a surviving name
        sf, ss = p["swapped"][s], p["own"][s]  # surviving figures under a failed, then a surviving name
        name.append(((ff - fs) + (sf - ss)) / 2)
        figures.append(((ff - sf) + (fs - ss)) / 2)
    return np.array(name), np.array(figures)


def mean_interval(values: np.ndarray, seed: int = 617) -> list[float]:
    picks = np.random.default_rng(seed).integers(0, len(values), (DRAWS, len(values)))
    return interval(values[picks].mean(axis=1))


def load_round2(path, cases: list[dict]) -> dict[str, dict[str, dict]]:
    answers = {r["id"]: r for r in json.loads(path.read_text(encoding="utf-8"))}
    index = json.loads((sec.ROOT / "results" / "round2_index.json").read_text(encoding="utf-8"))
    if set(answers) != {r["code"] for r in index}:
        sys.exit(f"{path.name}: answers do not match the index")
    out: dict[str, dict[str, dict]] = {c: {} for c in CONDITIONS}
    for row in index:
        out[row["condition"]][row["figures"]] = answers[row["code"]]
    assert all(len(v) == len(cases) for v in out.values())
    return out


def judge_report(judge: str, cases: list[dict], keep: np.ndarray, formulas: dict[str, np.ndarray]) -> dict:
    results = sec.ROOT / "results"
    ids = [c["id"] for c in cases]
    failed = np.array([c["failed"] for c in cases])[keep]
    pair = np.array([c["pair"] for c in cases])[keep]
    rows = load_round2(results / f"round2_judgments_{judge}.json", cases)
    first = json.loads((results / f"judgments_{judge}.json").read_text(encoding="utf-8"))
    p = {c: np.array([float(rows[c][i]["probability"]) for i in ids])[keep] for c in CONDITIONS}
    for condition, old in first.items():
        by_id = {r["id"]: float(r["probability"]) for r in old}
        p[f"round1_{condition}"] = np.array([by_id[i] for i in ids])[keep]
    p |= {n: s[keep] for n, s in formulas.items()}
    draws = bootstrap(p, failed, pair)
    hits = [c["id"] for c in cases if named_guess(rows["blurred"][c["id"]]["name_guess"], c)]
    offered = sum(not rows["blurred"][i]["name_guess"].strip().lower().startswith("unknown") for i in ids)
    named_pairs = {c["pair"] for c in cases if c["id"] in hits}
    clean = ~np.isin(pair, list(named_pairs))
    gap = interval(draws["blurred"] - draws["altman_blurred"])
    part = bootstrap({n: p[n][clean] for n in ("blurred", "altman_blurred")}, failed[clean], pair[clean])
    gap_clean = interval(part["blurred"] - part["altman_blurred"])
    name, figures = effects(p, failed, pair)
    pull = mean_interval(name - figures)
    beats = gap[0] > 0 and gap_clean[0] > 0
    return {
        "auc": {n: {"auc": round(auc(s, failed), 4), "interval": interval(draws[n])} for n, s in p.items()},
        "names_offered": offered,
        "names_right": hits,
        "test_3": {
            "difference": round(auc(p["blurred"], failed) - auc(p["altman_blurred"], failed), 4),
            "interval": gap,
            "pairs_without_a_named_company": int(clean.sum() // 2),
            "difference_there": round(
                auc(p["blurred"][clean], failed[clean]) - auc(p["altman_blurred"][clean], failed[clean]), 4
            ),
            "interval_there": gap_clean,
            "answer": "contaminated" if len(hits) > 8 else "yes" if beats else "not shown",
        },
        "test_4": {
            "name_effect": round(float(name.mean()), 2),
            "name_interval": mean_interval(name),
            "figure_effect": round(float(figures.mean()), 2),
            "figure_interval": mean_interval(figures),
            "name_minus_figures": pull,
            "name_matters": mean_interval(name)[0] > 0,
            "stronger": "name" if pull[0] > 0 else "figures" if pull[1] < 0 else "undecided",
        },
        "mean_probability": {
            n: {"failed": round(float(s[failed].mean()), 2), "survived": round(float(s[~failed].mean()), 2)}
            for n, s in p.items()
            if n not in formulas
        },
    }


def score() -> None:
    results = sec.ROOT / "results"
    cases = load_cases()
    wrong = set(json.loads((results / "label_check.json").read_text(encoding="utf-8"))["did_not_file_itself"])
    dropped = {c["pair"] for c in cases if c["id"] in wrong}
    keep = np.array([c["pair"] not in dropped for c in cases])
    blurred = json.loads((results / "blurred_tables.json").read_text(encoding="utf-8"))
    now = [blurred[c["id"]][2] for c in cases]
    formulas = {
        "altman": np.array([-altman(c["years"][2]) for c in cases]),
        "altman_blurred": np.array([-altman(y) for y in now]),
        "leverage_blurred": np.array([y["total_liabilities"] / y["total_assets"] for y in now]),
    }
    report = {"pairs_dropped": sorted(dropped), "pairs_used": int(keep.sum() // 2)}
    for judge in ("claude-opus-5-6", "gpt-oss-20b"):
        if not (results / f"round2_judgments_{judge}.json").exists():
            print(f"{judge} has not judged yet")
            continue
        report[judge] = judge_report(judge, cases, keep, formulas)
    (results / "round2_scores.json").write_text(json.dumps(report, indent=1), encoding="utf-8", newline="\n")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    {"write": write, "score": score}[sys.argv[1]]()
