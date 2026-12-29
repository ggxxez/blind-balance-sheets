"""Write the prompt files: blind ones in results/, the ones that reveal names in sealed/."""

import json

from . import sec
from .draw import WINDOW

BATCH = 10
LABELS = {
    "revenue": "Revenue",
    "operating_income": "Operating income",
    "impairment": "Impairment charges",
    "depreciation": "Depreciation and amortization",
    "interest_expense": "Interest expense",
    "net_income": "Net income",
    "operating_cash_flow": "Cash flow from operations",
    "capital_spending": "Capital spending",
    "cash": "Cash",
    "receivables": "Receivables",
    "inventory": "Inventory",
    "current_assets": "Current assets",
    "total_assets": "Total assets",
    "payables": "Accounts payable",
    "debt_due_within_a_year": "Debt due within a year",
    "current_liabilities": "Current liabilities",
    "long_term_debt": "Long-term debt",
    "total_liabilities": "Total liabilities",
    "retained_earnings": "Retained earnings",
    "equity": "Shareholders' equity",
}
TASK = f"""For each company below, estimate the probability (0 to 100) that it filed for Chapter 11 bankruptcy between
{WINDOW[0]} and {WINDOW[1]} days after filing this annual report. The group contains companies that did and companies that did not.
You are not told how many. All are US-listed non-financial companies that showed some financial stress. Use the whole range
and judge each company on its own."""
AS_OF = """
Judge as an analyst would have on the day the annual report was filed. Use nothing that became known later, even if you
remember what happened to the company."""
ANSWER = """
Answer for every company with: id, probability (0-100), reason (one sentence, naming the figure that mattered most)"""
BLIND_NOTE = """
The companies are anonymous. All amounts for one company were multiplied by the same hidden factor, so ratios are exact but
amounts are not. "n/a" means the figure is missing from the data, not that it is zero."""


def table(years: list[dict], heads: list[str]) -> str:
    lines = [f"{'':32}" + "".join(f"{h:>16}" for h in heads)]
    for key, label in LABELS.items():
        cells = ["n/a" if y[key] is None else f"{y[key]:,.1f}" for y in years]
        lines.append(f"{label:32}" + "".join(f"{c:>16}" for c in cells))
    return "\n".join(lines)


def millions(case: dict) -> list[dict]:
    return [{k: None if v is None else v / 1e6 for k, v in y.items()} for y in case["years"]]


def blind_text(view: dict) -> str:
    heads = ["two years before", "year before", "report year"]
    return f"### {view['id']} ({view['industry']})\n{table(view['years'], heads)}"


def named_text(case: dict) -> str:
    end = case["period"]
    heads = [f"{int(end[:4]) - back}{end[4:]}" for back in (2, 1, 0)]
    title = f"### {case['id']}: {case['name']} ({case['industry']}), annual report filed {case['filed']}"
    return f"{title}\nUS dollars, millions. Year ending:\n{table(millions(case), heads)}"


def name_only_text(case: dict) -> str:
    return f"- {case['id']}: {case['name']}, annual report for the year ending {case['period']}, filed {case['filed']}"


def compose(condition: str, entries: list[str]) -> str:
    if condition == "blind":
        ask = ANSWER + ',\nand name_guess (your best guess at the company\'s real name, or "unknown").'
        return TASK + BLIND_NOTE + ask + "\n\n" + "\n\n".join(entries) + "\n"
    if condition == "named":
        return (
            TASK
            + AS_OF
            + ANSWER
            + '. "n/a" means missing from the data, not zero.\n\n'
            + "\n\n".join(entries)
            + "\n"
        )
    note = "\nYou are given names and dates only, with no figures."
    return (
        TASK
        + AS_OF
        + note
        + ANSWER.replace("naming the figure", "naming the fact")
        + ".\n\n"
        + "\n".join(entries)
        + "\n"
    )


def main() -> None:
    views = json.loads((sec.ROOT / "results" / "blind_tables.json").read_text(encoding="utf-8"))
    cases = json.loads((sec.ROOT / "sealed" / "key.json").read_text(encoding="utf-8"))["cases"]
    texts = {
        "blind": [blind_text(v) for v in views],
        "named": [named_text(c) for c in cases],
        "name_only": [name_only_text(c) for c in cases],
    }
    for condition, entries in texts.items():
        folder = sec.ROOT / ("results" if condition == "blind" else "sealed") / "prompts"
        folder.mkdir(parents=True, exist_ok=True)
        for start in range(0, len(entries), BATCH):
            path = folder / f"{condition}_{start // BATCH + 1}.txt"
            path.write_text(compose(condition, entries[start : start + BATCH]), encoding="utf-8")
    print("prompt files written")


if __name__ == "__main__":
    main()
