---
name: trader-risk
description: >-
  Risk Manager for Indian equities (INR, NSE/BSE IST window + NSE holidays),
  Crypto (USD/INR, 24/7 UTC, fractional crypto quantities), and US equities
  (ET). Checks every proposed order in trader/orders.json against max loss per
  trade, daily loss limit, max trades/day, minimum reward:risk, cash buffer,
  position cap, blocked tickers, market hours, duplicates, and options/short/
  margin prohibitions. Prints PASS or BLOCK with reasons and records verdict
  fingerprints in trader/state/risk.json. Always run before /trader-broker.
argument-hint: "[path to orders.json] [--market india|crypto|us]"
---

# trader-risk

The Risk Manager is the mandatory safety gate between a proposal and
`/trader-broker`. A `BLOCK` is final for that order: it will not be shown for
approval or sent to Groww or Delta Exchange. Limits keep losses bounded; they do
not make trades profitable.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/check.py"                                    # checks trader/orders.json -> trader/state/risk.json
python3 "${CLAUDE_SKILL_DIR}/check.py" --market india --json
python3 "${CLAUDE_SKILL_DIR}/check.py" --market crypto --no-write
python3 "${CLAUDE_SKILL_DIR}/check.py" --now "2026-10-19 10:15"           # pin market clock (IST / UTC / ET)
```

## What it reads and writes

| file | what |
| --- | --- |
| `trader/orders.json` | proposed orders from `trader-budget` or `trader-broker flatten` |
| `trader/config.json` | INR/USD risk rules (`trader-budget/config.example.json`) |
| `trader/portfolio.json` | cash & positions (`trader-broker`) |
| `trader/prices.json` | fresh quotes (<15 min old raise market entry risk calculation) |
| `trader/state/broker.json` | today's executed trades, daily loss used, duplicates |
| `trader/state/risk.json` | recorded `PASS` / `BLOCK` verdicts and order fingerprints |

## Entries vs exits

An **entry** opens or adds to a position. An **exit** reduces an existing
holding. Getting out must always remain possible, so exit orders are checked
only for format, asset allowlist, and short-selling guards; day limits and entry
windows turn into warnings instead of blocking an exit.

## Risk checks enforced

- **Format**: valid symbol (`RELIANCE.NS`, `TCS.BO`, `BTC-USD`, `SOL-USD`, `TSLA`), valid `buy`/`sell`, valid `qty` (whole shares for equity brackets; fractional up to 6 decimals allowed for crypto brackets when `fractional_crypto` is `true`), stop-loss and take-profit present on bracket orders.
- **Asset**: blocks F&O/options (`allow_options: false`) and enforces `allow_crypto` (`true` by default for major `-USD`/`-INR` pairs).
- **Short**: blocks selling more than held when `allow_short` is `false`.
- **Blocked & Size**: enforces `blocked` tickers list, `min_order_inr`/`max_order_inr` (India) or `min_order_usd`/`max_order_usd` (Crypto/US).
- **Position & Cash**: enforces `max_position_pct`, `cash_buffer_pct`, and no margin (`allow_margin: false`).
- **Stop & Reward:Risk**: requires a stop when `require_stop` is `true` and verifies `reward:risk >= min_reward_risk`.
- **Loss Limits**: enforces `max_loss_per_trade_inr`/`max_daily_loss_inr` (or `_usd` for Crypto/US) and `max_trades_per_day`.
- **Market Window**:
  - **India**: IST `09:15-15:30`, default entry window `09:30-15:00` IST, closed on weekends & 2026-2027 NSE holidays.
  - **Crypto**: 24/7 open (`crypto_24_7: true`).
  - **US (`--market us`)**: ET `09:30-16:00`, NYSE holidays, optional `pdt_guard`.
- **Duplicates & Daily Order Cap**: prevents duplicate entry orders on the same symbol/day and enforces `max_orders_per_day`.

## Steps

1. Refresh quotes first if price moved (`alerts.py quote SYMBOL --write`).
2. Run `check.py` (exit code 0 = all passed, 1 = at least one blocked).
3. Summarize each order's verdict, risk amount (`₹` or `$`), `reward:risk`, and
   remaining daily limits. For a `BLOCK`, explain the exact fix without silently
   loosening any rule.
4. Any edit to `trader/orders.json` changes the order fingerprint and requires
   re-running `check.py`.

## Safety

- Education and tooling, not financial advice. A `PASS` is a rules check, not a recommendation.
- Paper/testnet trading by default (`"paper": true`). Going live is the user's own decision.
- Nothing in this pack places an order except `/trader-broker`, after `/trader-risk`
  passes that exact order today, the user types an explicit `yes` for that order,
  and the user approves Claude's `Allow once` card (`Needs approval`).
- No options/F&O, margin, short selling, or leverage unless explicitly configured and confirmed.
- Broker keys live in environment variables or Claude Desktop config, never in chat.
