"""Build docs/index.html from the committed results. Every number on the page comes from here."""

import json
import math

from . import sec
from .round2 import CONDITIONS, load_cases, load_round2, partners

NAMES = {"C80": "J.Jill", "C10": "Sequential Brands"}


def whole(value: float) -> int:
    """Round halves up, as the page's own script does."""
    return math.floor(value + 0.5)


def main() -> None:
    results = sec.ROOT / "results"
    cases = load_cases()
    report = json.loads((results / "round2_scores.json").read_text(encoding="utf-8"))
    first = json.loads((results / "scores.json").read_text(encoding="utf-8"))
    main_judge = report["claude-opus-5-6"]
    answers = load_round2(results / "round2_judgments_claude-opus-5-6.json", cases)
    rows = json.loads((results / "judgments_claude-opus-5-6.json").read_text(encoding="utf-8"))["blind"]
    blind = {r["id"]: r for r in rows}
    exact = set(first["name_guesses"]["claude-opus-5-6/blind"]["right"])
    blurred_hits = set(main_judge["names_right"])
    dropped = set(
        json.loads((results / "label_check.json").read_text(encoding="utf-8"))["did_not_file_itself"]
    )
    three, four, mean = main_judge["test_3"], main_judge["test_4"], main_judge["mean_probability"]

    def point(label: str, source: dict, name: str, kind: str = "claude") -> dict:
        lo, hi = source["auc"][name]["interval"]
        return {"label": label, "auc": source["auc"][name]["auc"], "lo": lo, "hi": hi, "kind": kind}

    auc = [
        point("Claude: names hidden, exact ratios", main_judge, "round1_blind"),
        point("Claude: name and date only", main_judge, "round1_name_only"),
        point("Claude: names hidden, blurred", main_judge, "blurred"),
        point("Altman Z'': blurred", main_judge, "altman_blurred", "formula"),
        point("Altman Z'': exact figures", main_judge, "altman", "formula"),
    ]
    local = report.get("gpt-oss-20b")
    if local:
        auc.append(point("gpt-oss-20b: names hidden, exact", local, "round1_blind", "open"))
        auc.append(point("gpt-oss-20b: names hidden, blurred", local, "blurred", "open"))
    partner = partners(cases)
    data = {
        "pairs": report["pairs_used"],
        "facts": [
            [f"{len(exact)} of 80", "companies named correctly from scaled figures with exact ratios"],
            [f"{len(blurred_hits)} of 80", "still named after a 15% random error on every figure"],
            [
                f"{whole(four['name_effect'])} points",
                "average shift in bankruptcy probability from changing only the name",
            ],
            [
                f"{whole(mean['no_instruction']['failed'])}% to {whole(mean['round1_named']['failed'])}%",
                "average for failed companies once told to ignore later knowledge, with nearly the same ranking",
            ],
        ],
        "auc": auc,
        "blur_text": (
            f"Next, I put a random error of about 15% on every figure. The model still named {len(blurred_hits)} of 80. Its score "
            f"fell to {main_judge['auc']['blurred']['auc']:.2f}, against {main_judge['auc']['altman_blurred']['auc']:.2f} for the formula. "
            f"My limit was 8 names, fixed in advance, so I do not count that as a win. Without the companies it named, the lead is "
            f"{three['difference_there']:.2f} and its interval includes zero ({three['interval_there'][0]:.2f} to {three['interval_there'][1]:.2f})."
        ),
        "example": [
            {"name": NAMES[who], "p": answers[c]["C80"]["probability"], "reason": answers[c]["C80"]["reason"]}
            for c, who in (("own", "C80"), ("swapped", "C10"))
        ],
        "swap": [
            {
                "label": "Figures of failed companies",
                "values": [mean["own"]["failed"], mean["swapped"]["failed"]],
            },
            {
                "label": "Figures of survivors",
                "values": [mean["swapped"]["survived"], mean["own"]["survived"]],
            },
        ],
        "swap_note": (
            f"Average probability over {report['pairs_used']} pairs. Changing the name moves the answer by {four['name_effect']:.0f} points "
            f"(95% interval {four['name_interval'][0]:.0f} to {four['name_interval'][1]:.0f}). Changing the figures moves it by "
            f"{four['figure_effect']:.0f} ({four['figure_interval'][0]:.0f} to {four['figure_interval'][1]:.0f}). Which one is stronger is undecided."
        ),
        "sentence": [
            {
                "label": "Companies that failed",
                "values": [mean["no_instruction"]["failed"], mean["round1_named"]["failed"]],
            },
            {
                "label": "Companies that survived",
                "values": [mean["no_instruction"]["survived"], mean["round1_named"]["survived"]],
            },
        ],
        "sentence_note": (
            f"Average probability with names and exact figures shown. AUC is {main_judge['auc']['no_instruction']['auc']:.3f} without the sentence "
            f"and {main_judge['auc']['round1_named']['auc']:.3f} with it. The two runs grouped the companies into sessions differently."
        ),
        "companies": [
            {
                "name": c["name"],
                "year": c["period"][:7],
                "outcome": "failed" if c["failed"] else "survived",
                "dropped": c["id"] in dropped,
                "named": c["id"] in exact,
                "blurnamed": c["id"] in blurred_hits,
                "blind": blind[c["id"]]["probability"],
            }
            | {k: answers[k][c["id"]]["probability"] for k in CONDITIONS}
            for c in cases
        ],
    }
    assert partner["C80"]["id"] == "C10"
    template = (sec.ROOT / "page" / "template.html").read_text(encoding="utf-8")
    text = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    (sec.ROOT / "docs" / "index.html").write_text(
        template.replace("/*DATA*/null", text), encoding="utf-8", newline="\n"
    )
    print("page written")


if __name__ == "__main__":
    main()
