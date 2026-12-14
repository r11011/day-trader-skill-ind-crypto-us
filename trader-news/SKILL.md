---
name: trader-news
description: >-
  News Monitor for Indian stocks (NSE/BSE), Crypto (BTC, ETH, SOL, BNB, XAUT),
  and US stocks. Tracks breaking Yahoo Finance headlines (Yahoo India RSS for
  NSE/BSE tickers, Crypto RSS for crypto pairs, plus optional SEC EDGAR 8-Ks
  when checking US tickers) and prints each asset's move vs yesterday's close in
  IST, UTC, or ET. Tags RBI, SEBI, FII/DII, earnings, deals, halving,
  liquidations, halts, and regulatory items. Use when the user says "any news
  on RELIANCE", "why is SOL moving", "news on my watchlist", "morning
  briefing", or after /trader-scanner finds setups.
argument-hint: "[tickers]"
---

# trader-news

A chart can look clean right before quarterly results, an RBI policy surprise,
a SEBI circular, or a crypto exchange event. Before a setup becomes a trade,
this skill checks headlines and percentage moves for your watchlist, plan, and
holdings, showing only what is new since the last run.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/news.py"                                    # watchlist + plan + portfolio
python3 "${CLAUDE_SKILL_DIR}/news.py" --tickers RELIANCE.NS TCS.NS --hours 12
python3 "${CLAUDE_SKILL_DIR}/news.py" --tickers BTC-USD SOL-USD --market crypto
python3 "${CLAUDE_SKILL_DIR}/news.py" --tickers TSLA --market us --no-sec --json
```

## What it reads and writes

| file / feed | what |
| --- | --- |
| `--tickers`, else `trader/watchlist.json` | scanner hits (`trader-scanner`) |
| `trader/plan.json` | planned trade (`trader-exit`) |
| `trader/portfolio.json` | current positions (`trader-broker`) |
| Yahoo Finance India / US RSS | `region=IN&lang=en-IN` for NSE/BSE stocks; global/US RSS for crypto & US stocks |
| Yahoo Finance chart endpoint | last price vs yesterday's close (unofficial, delayed) in INR (`₹`) or USD (`$`) |
| SEC EDGAR Atom feed | only queried for US tickers (skipped automatically for `.NS`, `.BO`, and crypto) |
| `trader/state/news.json` | seen items (kept 30 days) |

## The rules

- **Headlines are leads, not facts.** Read the linked source before summarizing.
  Quote the source and URL. Never guess behind a paywall.
- **Say what it touches.** Tags include `earnings` (results, Q1/Q2/Q3/Q4, EBITDA,
  guidance), `regulatory` (SEBI, RBI, MPC, GST, SEC, ETF), `macro` (FII, DII,
  CPI, GDP, Fed, halving, liquidation, ETF flow), `deal` (merger, order win,
  block deal), `capital` (QIP, dividend, split, bonus, buyback, fundraising),
  `people`, `legal`, `halt`, `risk`.
- **MOVING** flags tickers moving 3% or more from yesterday's close (`--move-pct`).
  A big move with no headline should be stated clearly.
- **Clocks.** Prints timestamps in IST for Indian stocks, UTC for crypto, and
  ET for US stocks.
- **No predictions.** Report published facts and price change only.

## Steps

1. Run `python3 "${CLAUDE_SKILL_DIR}/news.py"`. Exit code 1 means nothing new
   (`--all` shows already-seen items, `--dry-run` skips state writes, `--json`
   prints machine-readable JSON).
2. Read urgent items first: `earnings`, `halt`, `regulatory`, `risk`, `legal`,
   and any `MOVING` ticker.
3. Summarize briefly per ticker: headline/source/link, percentage move in IST/UTC,
   and whether an earnings date or SEBI/RBI/macro event sits inside the trade.
4. Hand off to `/trader-entry` before `/trader-exit`.

## Safety

Education and tooling, not financial advice. This skill only reads and reports.
Nothing places an order except `/trader-broker`, after `/trader-risk` passes
and the user types an explicit `yes` for that order.
