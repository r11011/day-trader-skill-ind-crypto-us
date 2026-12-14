---
name: trader-analyst
description: >-
  Financial & Earnings Analyst for Indian equities (NSE/BSE), Crypto (BTC-USD,
  ETH-USD, SOL-USD, BNB-USD, XAUT-USD), and US equities (SEC EDGAR XBRL).
  Reads quarterly financials, margins, valuation ratios, 52-week range, 20/50/200
  moving averages, and 1Y return from Yahoo Finance for Indian stocks & Crypto
  (formatting INR figures in Cr / ₹), and full SEC XBRL 10-Q/10-K/8-K filings
  for US tickers. Use before trading around earnings or checking fundamentals.
argument-hint: "[tickers] [--market india|crypto|us]"
---

# trader-analyst

Earnings announcements and macro/token catalysts move prices sharply overnight.
For Indian equities and Crypto, this skill pulls structured market & quarterly
income data from Yahoo Finance (`v8/finance/chart` + `quoteSummary`), reporting
Indian numbers cleanly in Crores (`Cr`) and INR (`₹`) or USD (`$`) for Crypto.
For US stocks (`--market us` or plain US tickers), it preserves full SEC EDGAR
XBRL companyfacts, 10-Q/10-K, and 8-K Item 2.02 analysis.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/facts.py" RELIANCE.NS TCS.NS                 # Indian stocks (INR Cr, margins, 52W, MAs)
python3 "${CLAUDE_SKILL_DIR}/facts.py" BTC-USD SOL-USD XAUT-USD          # Crypto 1Y price metrics, MAs, 52W range
python3 "${CLAUDE_SKILL_DIR}/facts.py" TSLA --market us                  # US SEC EDGAR XBRL (needs sec_user_agent)
python3 "${CLAUDE_SKILL_DIR}/facts.py" RELIANCE.NS BTC-USD --metrics trader/metrics.json --json
```

## What it reads and writes

- **India & Crypto (`analyse_yahoo`)**: Reads Yahoo `v8/finance/chart` (1-year
  daily bars for 52W high/low, 20/50/200-day SMAs, 1M/3M/1Y returns) and
  `quoteSummary` (`incomeStatementHistoryQuarterly`, `earnings`, `financialData`,
  `defaultKeyStatistics`) when available without cookies, computing revenue
  growth, operating/net margins, EPS, P/E, and Market Cap in `₹ Cr` or `$`.
- **US (`--market us`)**: Reads `data.sec.gov/api/xbrl/companyfacts/` and 8-K
  Item 2.02 EX-99.1 releases (requires `sec_user_agent` in `trader/config.json`
  or `SEC_USER_AGENT`).
- **`--metrics FILE`**: Merges one summary row per ticker into `trader/metrics.json`.

## Rules

- Report only numbers present in the fetched data or filings; state clearly when
  Yahoo `quoteSummary` fundamentals are unavailable/rate-limited (falling back
  to price/MA/52W chart metrics).
- Compare YoY quarters cleanly rather than quarter-on-quarter alone where
  businesses are seasonal.
- Warn before `/trader-exit` if upcoming quarterly results or a major macro/RBI
  event sit inside an overnight hold (a stop does not protect against a gap).

## What it never does

- Never calls an asset cheap, expensive, a buy, or a sell.
- Never invents missing financials or forecasts future earnings.

## Safety

Education and tooling, not financial advice. This skill only reads public data
and filings. Nothing places an order except `/trader-broker`, after `/trader-risk`
passes and the user types an explicit `yes` for that order.
