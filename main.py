"""
Automated Financial Analysis Tool
Moradeyo Adetosoye -- radeyo509@gmail.com

Pulls 10-K financial data for a peer group of companies from the SEC
EDGAR API, computes standard financial ratios, and scores each
company-year for anomaly risk using a DIF-inspired z-score model
(see add_risk_scores below). Run this to rebuild peer_group.csv, then
push the data to the live dashboard (see README) to view the results.
"""

import json
import math
from datetime import date

import pandas as pd
import requests

HEADERS = {
    "User-Agent": "Moradeyo Adetosoye moradeyoadetosoye@gmail.com"
}

APPLE_CIK = "0000320193"

# Companies report on staggered fiscal calendars, so whatever window we pull,
# its first year always lacks a prior year to compute revenue growth from,
# and its last year is missing for whichever filers haven't reported yet --
# those two edge years never get a usable risk score (see add_risk_scores).
# Pulling more than the 5 years we actually need lets those edge years land
# further back in history we don't care much about, instead of eating into
# the handful of recent years we actually want ranked.
YEARS_OF_HISTORY = 8

# Large-cap tech peer group, used so each company's ratios can later be
# compared against a group norm instead of judged in isolation.
COMPANIES = {
    "Apple": "0000320193",
    "Microsoft": "0000789019",
    "Alphabet": "0001652044",
    "Amazon": "0001018724",
    "Meta": "0001326801",
    "Nvidia": "0001045810",
}


def get_company_submissions(cik):
    url = f"https://data.sec.gov/submissions/CIK{cik}.json"
    response = requests.get(url, headers=HEADERS)
    return response.json()


def get_company_facts(cik):
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
    response = requests.get(url, headers=HEADERS)
    return response.json()


def _period_days(entry):
    start = date.fromisoformat(entry["start"])
    end = date.fromisoformat(entry["end"])
    return (end - start).days


def get_annual_values(facts, tag, taxonomy="us-gaap", unit="USD"):
    entries = facts["facts"][taxonomy][tag]["units"][unit]

    # A 10-K also carries quarterly comparative figures under the same
    # tag/form/fp, so "fp == FY" alone doesn't mean "this fact is a full
    # year" -- filter on the actual reporting period length instead.
    annual = [e for e in entries if e.get("form") == "10-K" and 350 <= _period_days(e) <= 380]

    # A later filing can restate a prior fiscal year, so the same period
    # end date can appear more than once; keep the most recently filed value.
    by_end_date = {}
    for entry in sorted(annual, key=lambda e: e["filed"]):
        by_end_date[entry["end"]] = entry["val"]

    return dict(sorted(by_end_date.items())[-YEARS_OF_HISTORY:])


def get_revenue_series(facts):
    # Apple (and most companies) switched GAAP tags from "Revenues" to
    # "RevenueFromContractWithCustomerExcludingAssessedTax" around FY2018
    # when ASC 606 took effect, so years span both tags.
    combined = {}
    for tag in ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"):
        try:
            combined.update(get_annual_values(facts, tag))
        except KeyError:
            continue
    return dict(sorted(combined.items())[-YEARS_OF_HISTORY:])


def get_instant_values(facts, tag, taxonomy="us-gaap", unit="USD"):
    # Balance-sheet tags like Assets/Liabilities are point-in-time facts
    # (only an "end" date, no "start"), unlike the duration facts above.
    entries = facts["facts"][taxonomy][tag]["units"][unit]
    annual = [e for e in entries if e.get("form") == "10-K"]

    by_end_date = {}
    for entry in sorted(annual, key=lambda e: e["filed"]):
        by_end_date[entry["end"]] = entry["val"]

    return dict(sorted(by_end_date.items())[-YEARS_OF_HISTORY:])


def get_liabilities_series(facts):
    # Some filers (e.g. Amazon) never tag a total "Liabilities" figure
    # directly -- fall back to the balance-sheet identity, which always
    # holds: Assets = Liabilities + StockholdersEquity.
    try:
        return get_instant_values(facts, "Liabilities")
    except KeyError:
        assets = get_instant_values(facts, "Assets")
        equity = get_instant_values(facts, "StockholdersEquity")
        return {end: assets[end] - equity[end] for end in assets if end in equity}


def build_company_frame(name, cik):
    facts = get_company_facts(cik)

    frame = pd.DataFrame({
        "revenue": pd.Series(get_revenue_series(facts)),
        "net_income": pd.Series(get_annual_values(facts, "NetIncomeLoss")),
        "assets": pd.Series(get_instant_values(facts, "Assets")),
        "liabilities": pd.Series(get_liabilities_series(facts)),
        "equity": pd.Series(get_instant_values(facts, "StockholdersEquity")),
        "current_assets": pd.Series(get_instant_values(facts, "AssetsCurrent")),
        "current_liabilities": pd.Series(get_instant_values(facts, "LiabilitiesCurrent")),
    })
    frame.index.name = "fiscal_year_end"
    frame = frame.sort_index().tail(YEARS_OF_HISTORY)
    frame.insert(0, "company", name)
    return frame.reset_index()


def add_ratios(ledger):
    ledger["net_profit_margin"] = ledger["net_income"] / ledger["revenue"]
    ledger["return_on_assets"] = ledger["net_income"] / ledger["assets"]
    ledger["return_on_equity"] = ledger["net_income"] / ledger["equity"]
    ledger["debt_to_equity"] = ledger["liabilities"] / ledger["equity"]
    ledger["current_ratio"] = ledger["current_assets"] / ledger["current_liabilities"]

    # Companies report on different fiscal calendars (Apple: Sept,
    # Microsoft: June, Nvidia: Jan, ...), so there's no single shared
    # "year" to group by. Bucketing by the calendar year of each fiscal
    # year-end is an approximation, not a perfect lineup.
    ledger["fiscal_year"] = pd.to_datetime(ledger["fiscal_year_end"]).dt.year
    ledger["revenue_growth"] = ledger.groupby("company")["revenue"].pct_change()
    return ledger


# --- Risk scoring (DIF-inspired) ---------------------------------------
# The IRS's Discriminant Index Function doesn't flag a single bad number;
# it scores how far a return deviates from statistical norms across many
# dimensions, then ranks by that composite score. Here, each ratio is
# converted into a z-score against this year's peer group (how many
# standard deviations a company sits from the group average), and the
# z-scores are combined into one weighted risk score. The weights below
# are a judgment call, not a derived constant -- margin and leverage are
# weighted highest because they're the ratios most directly tied to
# earnings-quality and solvency red flags; ROA and revenue growth get a
# supporting weight. The real DIF's weights are a closely-guarded IRS
# secret for the same reason: a known formula is a formula people can
# game.
RATIO_COLUMNS = ["net_profit_margin", "debt_to_equity", "return_on_assets", "revenue_growth"]
RISK_WEIGHTS = {
    "net_profit_margin": 0.3,
    "debt_to_equity": 0.3,
    "return_on_assets": 0.2,
    "revenue_growth": 0.2,
}


def add_risk_scores(ledger):
    for col in RATIO_COLUMNS:
        peer_year = ledger.groupby("fiscal_year")[col]
        ledger[f"z_{col}"] = (ledger[col] - peer_year.transform("mean")) / peer_year.transform("std")

    ledger["risk_score"] = sum(
        weight * ledger[f"z_{col}"].abs() for col, weight in RISK_WEIGHTS.items()
    )

    # A z-score is only meaningful against a full peer group. Some years have
    # fewer companies -- either a company's first pulled year (no prior-year
    # revenue to compute growth from) or a company's most recent fiscal year
    # not yet filed (calendar-year filers lag Sept/June/Jan filers by months).
    # Ranking 3 companies against each other isn't the same comparison as
    # ranking 6, so years short of the full group don't get a score at all.
    coverage = ledger.groupby("fiscal_year")["risk_score"].transform("count")
    ledger.loc[coverage < len(COMPANIES), "risk_score"] = float("nan")

    ledger["risk_rank"] = ledger.groupby("fiscal_year")["risk_score"].rank(ascending=False)
    return ledger


DASHBOARD_COLUMNS = [
    "company", "fiscal_year", "fiscal_year_end", "revenue", "net_income",
    "net_profit_margin", "return_on_assets", "return_on_equity",
    "debt_to_equity", "current_ratio", "revenue_growth", "risk_score", "risk_rank",
]


def write_dashboard_data(ledger, path="docs/data.json"):
    records = ledger[DASHBOARD_COLUMNS].to_dict("records")
    for record in records:
        for key, value in record.items():
            if isinstance(value, float) and math.isnan(value):
                record[key] = None
    with open(path, "w") as f:
        json.dump(records, f, separators=(",", ":"))


if __name__ == "__main__":
    peer_frames = [build_company_frame(name, cik) for name, cik in COMPANIES.items()]
    ledger = pd.concat(peer_frames, ignore_index=True)
    ledger = add_ratios(ledger)
    ledger = add_risk_scores(ledger)

    print(ledger.sort_values(["fiscal_year", "risk_rank"])[
        ["company", "fiscal_year", "risk_score", "risk_rank"]
    ])
    ledger.to_csv("peer_group.csv", index=False)
    write_dashboard_data(ledger)
