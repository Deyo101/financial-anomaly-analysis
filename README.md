# Automated Financial Analysis Tool

LIVE DEMO: https://deyo101.github.io/financial-anomaly-analysis/

A Python tool that pulls 10-K financial data straight from the SEC's EDGAR
API, computes standard financial ratios across a peer group of companies,
and scores each company-year for anomaly risk using a model inspired by the
IRS's Discriminant Index Function (DIF) -- the system the IRS uses to flag
tax returns for audit.

## Why I built this

I wanted a project that combined accounting fundamentals (ratio analysis,
financial statements) with a real data pipeline and a forensic-accounting
style risk model, instead of just another CSV-and-matplotlib exercise.
Pulling live data from EDGAR's public API means the numbers are always
real filings, not a toy dataset.

## How it works

1. **`main.py`** pulls company and financial-statement data from two EDGAR
   endpoints (`submissions` and `companyfacts`) for a peer group of
   large-cap tech companies (Apple, Microsoft, Alphabet, Amazon, Meta,
   Nvidia), computes up to 8 years (per company) of:
   - Net Profit Margin, Return on Assets, Return on Equity
   - Debt-to-Equity, Current Ratio
   - Year-over-year Revenue Growth

   It then scores every company-year against its peer group for that year
   (see below) and saves everything to `peer_group.csv`.

2. The **[live dashboard](https://deyo101.github.io/financial-anomaly-analysis/)**
   (`docs/index.html`, hosted on GitHub Pages) is a standalone web page that
   shows:
   - A ratio table and trend charts for a selected company
   - A risk leaderboard ranking every company-year by anomaly score,
     flagging any company-year whose score clears a fixed threshold
     (not just whoever ranked #1 that year)

   It fetches `docs/data.json` fresh on every load rather than shipping a
   fixed snapshot, so refreshing the dashboard is just: rerun `main.py`
   (which regenerates `docs/data.json` alongside `peer_group.csv`), commit,
   push.

## The risk score (DIF-inspired)

The IRS's DIF doesn't flag a single suspicious number on a tax return --
it scores how far a return deviates from statistical norms across many
dimensions at once, then ranks by that composite score. This project
applies the same idea to financial ratios:

1. For each ratio and each year, compute the peer group's average and
   standard deviation.
2. Convert each company's ratio into a **z-score**: how many standard
   deviations it sits from the peer average that year.
   ```
   z_score = (company_value - peer_mean) / peer_std_dev
   ```
3. Combine four ratios' z-scores into one weighted composite risk score:
   ```
   risk_score = 0.3 * abs(z_margin) + 0.3 * abs(z_debt_to_equity)
              + 0.2 * abs(z_roa)    + 0.2 * abs(z_revenue_growth)
   ```
   Margin and leverage are weighted highest since they're most directly
   tied to earnings-quality and solvency red flags. The weights are a
   judgment call, not a derived constant -- the real DIF's weights are a
   closely-guarded IRS secret for the same reason: a known formula is a
   formula people can game.

A high score means a company's ratios are unusual relative to its peers
that year, not that something is necessarily wrong -- same as a DIF score
just means "worth a closer look."

## Running it

```bash
pip install -r requirements.txt   # or: pip install requests pandas
python main.py                    # pulls fresh EDGAR data, rebuilds peer_group.csv and docs/data.json
```

Then open the [live dashboard](https://deyo101.github.io/financial-anomaly-analysis/)
to see the results, or open `docs/index.html` directly to view a local copy
(it falls back to a bundled snapshot when not served over http).

## Screenshot

_Add a screenshot of the dashboard here._

## Known limitations

- The peer group is a hand-picked "big tech" set, not a single SIC-code
  industry -- these six companies actually carry five different SIC
  codes. Treated as one peer group anyway, documented in `main.py`.
- Companies report on different fiscal calendars (Apple: Sept,
  Microsoft: June, Nvidia: Jan, ...), so "same year" across companies is
  an approximation based on calendar year of fiscal year-end, not a
  perfect lineup.
- A fiscal year only gets ranked if all 6 companies have a valid score
  that year -- a z-score against a partial peer group isn't a meaningful
  comparison. In practice this excludes the earliest 2-3 years of
  whatever window is pulled (no prior year to compute revenue growth
  from) and the most recent year once any filer hasn't yet reported.
