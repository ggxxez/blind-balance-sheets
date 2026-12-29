"""Three years of figures as they stood on the day an annual report was filed."""

from datetime import date, timedelta

FLOWS = {
    "revenue": [
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
        "SalesRevenueGoodsNet",
        "SalesRevenueServicesNet",
    ],
    "operating_income": ["OperatingIncomeLoss"],
    "interest_expense": [
        "InterestExpense",
        "InterestExpenseDebt",
        "InterestExpenseNonoperating",
        "InterestAndDebtExpense",
    ],
    "net_income": ["NetIncomeLoss", "ProfitLoss"],
    "depreciation": [
        "DepreciationDepletionAndAmortization",
        "DepreciationAmortizationAndAccretionNet",
        "DepreciationAndAmortization",
        "Depreciation",
    ],
    "impairment": [
        "AssetImpairmentCharges",
        "GoodwillAndIntangibleAssetImpairment",
        "GoodwillImpairmentLoss",
        "ImpairmentOfOilAndGasProperties",
        "ImpairmentOfLongLivedAssetsHeldForUse",
    ],
    "operating_cash_flow": [
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ],
    "capital_spending": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
        "PaymentsToAcquireOilAndGasPropertyAndEquipment",
        "PaymentsToExploreAndDevelopOilAndGasProperties",
    ],
}
STOCKS = {
    "cash": [
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        "Cash",
    ],
    "receivables": ["AccountsReceivableNetCurrent", "ReceivablesNetCurrent"],
    "inventory": ["InventoryNet", "RetailRelatedInventoryMerchandise"],
    "current_assets": ["AssetsCurrent"],
    "total_assets": ["Assets"],
    "payables": ["AccountsPayableCurrent", "AccountsPayableAndAccruedLiabilitiesCurrent"],
    "debt_due_within_a_year": [
        "DebtCurrent",
        "LongTermDebtCurrent",
        "LongTermDebtAndCapitalLeaseObligationsCurrent",
        "NotesPayableCurrent",
    ],
    "short_term_borrowings": ["ShortTermBorrowings", "CommercialPaper"],
    "current_liabilities": ["LiabilitiesCurrent"],
    "long_term_debt": [
        "LongTermDebtNoncurrent",
        "LongTermDebtAndCapitalLeaseObligations",
        "LongTermDebt",
        "SeniorLongTermNotes",
        "LongTermLineOfCredit",
        "LongTermNotesPayable",
        "ConvertibleLongTermNotesPayable",
    ],
    "equity": [
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        "StockholdersEquity",
    ],
    "retained_earnings": ["RetainedEarningsAccumulatedDeficit"],
}
TAKE_LARGEST = {"revenue", "debt_due_within_a_year", "impairment"}
REQUIRED = [
    "revenue",
    "operating_income",
    "net_income",
    "operating_cash_flow",
    "cash",
    "current_assets",
    "total_assets",
    "current_liabilities",
    "equity",
    "retained_earnings",
]


def _day(text: str) -> date:
    return date.fromisoformat(text)


def _value(gaap: dict, tag: str, end: date, filed: str, flow: bool) -> float | None:
    """Latest figure for the period that was already public on `filed`."""
    best = None
    for unit in gaap.get(tag, {}).get("units", {}).get("USD", []):
        if unit["filed"] > filed or not unit["form"].startswith("10-K"):
            continue
        if abs((_day(unit["end"]) - end).days) > 8:
            continue
        if flow and "start" not in unit:
            continue
        if flow and not 340 <= (_day(unit["end"]) - _day(unit["start"])).days <= 385:
            continue
        if best is None or unit["filed"] >= best["filed"]:
            best = unit
    return None if best is None else float(best["val"])


def _debt_due(gaap: dict, end: date, filed: str, row: dict) -> float | None:
    """DebtCurrent already includes short-term borrowings; the narrower tags do not."""
    borrowings = row.pop("short_term_borrowings")
    whole = _value(gaap, "DebtCurrent", end, filed, flow=False)
    if whole is not None:
        return whole
    parts = [v for v in (row["debt_due_within_a_year"], borrowings) if v is not None]
    return sum(parts) if parts else None


def extract(gaap: dict, period_end: str, filed: str) -> list[dict]:
    """Figures for the report year and the two before it, oldest first. Missing figures are None."""
    years = []
    for back in (2, 1, 0):
        end = _day(period_end) - timedelta(days=round(365.25 * back))
        row = {}
        for table, flow in ((FLOWS, True), (STOCKS, False)):
            for name, tags in table.items():
                found = [v for t in tags if (v := _value(gaap, t, end, filed, flow)) is not None]
                row[name] = None if not found else max(found) if name in TAKE_LARGEST else found[0]
        if row["interest_expense"] is not None:
            row["interest_expense"] = abs(row["interest_expense"])
        row["debt_due_within_a_year"] = _debt_due(gaap, end, filed, row)
        both = row["total_assets"] is not None and row["equity"] is not None
        row["total_liabilities"] = row["total_assets"] - row["equity"] if both else None
        years.append(row)
    return years


def usable(years: list[dict]) -> bool:
    now, before = years[2], years[1]
    if any(now[k] is None or before[k] is None for k in REQUIRED):
        return False
    if all(now[k] is None for k in ("interest_expense", "long_term_debt", "debt_due_within_a_year")):
        return False
    return now["total_assets"] >= 100e6 and now["revenue"] >= 50e6


def stressed(now: dict) -> bool:
    interest = now["interest_expense"] or 0.0
    return (
        now["net_income"] < 0
        or now["current_liabilities"] > now["current_assets"]
        or now["operating_income"] < interest
    )


def altman(now: dict) -> float:
    """Altman's Z'' for non-manufacturers (1995). Higher is safer."""
    assets = now["total_assets"]
    return (
        6.56 * (now["current_assets"] - now["current_liabilities"]) / assets
        + 3.26 * now["retained_earnings"] / assets
        + 6.72 * now["operating_income"] / assets
        + 1.05 * now["equity"] / now["total_liabilities"]
    )
