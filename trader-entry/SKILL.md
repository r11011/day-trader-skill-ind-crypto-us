---
name: trader-entry
description: >-
  Entry Timer for Indian equities (NSE/BSE in IST), Crypto (24/7 in UTC), and
  US equities (ET). Reads free Yahoo 1-minute or 5-minute bars, builds the
  opening range (09:15-09:30 IST for India, 00:00-00:15 UTC for Crypto, or
  09:30-09:45 ET for US), and calls the entry on the first completed bar that
  CLOSES above the range high or a specified level. Writes trader/entry.json
  for /trader-exit. Long side only. Never places an order. Use when the user
  says "tell me when to get in", "watch RELIANCE.NS", "watch BTC-USD", "did it
  break out", "entry signal", "time my entry", or before /trader-exit.
argument-hint: "[TICKER] [--market india|crypto|us] [--setup orb|level] [--interval 5m|1m]"
---

# trader-entry

The Entry Timer turns a setup into one moment: the completed candle that
confirms it. A price that wicks above a level mid-candle is not an entry; a
completed bar closing above the level is. It writes `trader/entry.json` for
`/trader-exit` and never places orders.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/entry.py" check RELIANCE.NS                 # NSE 15m ORB (09:15-09:30 IST), 5m bars
python3 "${CLAUDE_SKILL_DIR}/entry.py" check RELIANCE.NS --write         # also save trader/entry.json
python3 "${CLAUDE_SKILL_DIR}/entry.py" check SOL-USD --market crypto     # Crypto 24/7 UTC (00:00-00:15 UTC ORB)
python3 "${CLAUDE_SKILL_DIR}/entry.py" check TCS.NS --setup level --level 3950.00
python3 "${CLAUDE_SKILL_DIR}/entry.py" check RELIANCE.NS --interval 1m --min-volume-x 1.5
python3 "${CLAUDE_SKILL_DIR}/entry.py" watch RELIANCE.NS --until 15:00   # waits bar by bar, stops on trigger
python3 "${CLAUDE_SKILL_DIR}/entry.py" watchlist                         # checks every hit in trader/watchlist.json
```

Flags: `--market auto|india|nse|bse|crypto|us`, `--or-minutes N` (default 15),
`--interval 5m|1m`, `--min-volume-x K`, `--json`, `--offline FILE`,
`--now "2026-10-19 10:15"`.

## What it reads and writes

| file | what |
| --- | --- |
| `trader/watchlist.json` | scanner hits (`hits[].symbol`), for `watchlist` |
| `trader/config.json` | `no_entries_before`, `no_entries_after`, and default `market` |
| Yahoo chart API | `range=1d&interval=5m` (or `1m`): free, unofficial, can lag |
| `trader/entry.json` | saved trigger details (`symbol`, `market`, `currency`, `timezone`, `price`, `level`, `opening_range`) |

## The rule

- **Opening range (`orb`)**:
  - **India (NSE/BSE)**: first 15 minutes from **09:15 IST** (`09:15`, `09:20`, `09:25` 5-minute bars). Earliest trigger at **09:35 IST** (the 09:30 bar close). Closed on weekends and NSE holidays.
  - **Crypto**: first 15 minutes from **00:00 UTC** (`00:00`, `00:05`, `00:10` 5-minute bars) on the 24/7 UTC session.
  - **US (`--market us`)**: first 15 minutes from **09:30 ET**, respecting NYSE holidays and 13:00 early closes.
- **Level (`--setup level --level PRICE`)**: breakout above a horizontal level (e.g. 20-day high).
- **Closed bars only**: an in-progress bar is ignored. A bar counts only after its full `interval` completes.
- **Currency formatting**: INR (`₹`) for `.NS`/`.BO`/`-INR`, USD (`$`) for crypto `-USD` and US stocks; sub-$1 prices keep 4-decimal precision.

## Steps

1. Confirm ticker and check `/trader-news` first.
2. Run `entry.py check SYMBOL` (or `entry.py watchlist`). Report status in one
   line: `WAITING` (with distance), `TRIGGERED` (with time and close price),
   `EXPIRED`, or market closed/range forming.
3. For live monitoring, run `entry.py watch SYMBOL --until 15:00` (or `23:55` for crypto).
4. Once triggered, state that nothing was placed and hand off to `/trader-exit`.

## Rules

- Bar by bar on free Yahoo data (delayed, unofficial). Say so when timing matters.
- Long side only in v2. If the user asks for a short, state that clearly.
- One trigger per setup per session; never call a bar before it closes.

## Safety

- Education and tooling, not financial advice. A `PASS` is a rules check, not a recommendation.
- Paper/testnet trading by default (`"paper": true`). Going live is the user's own decision.
- Nothing in this pack places an order except `/trader-broker`, after `/trader-risk`
  passes that exact order today, the user types an explicit `yes` for that order,
  and the user approves Claude's `Allow once` card (`Needs approval`).
- No options/F&O, margin, short selling, or leverage unless explicitly configured and confirmed.
- Broker keys live in environment variables or Claude Desktop config, never in chat.
