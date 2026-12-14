---
name: trader-exit
description: >-
  Exit Planner for Indian equities (NSE/BSE in INR), Crypto (USD/INR), and US
  equities. Sets your stop and target BEFORE you enter so nothing is decided
  emotionally mid-trade. Reads trader/entry.json (or an explicit entry price),
  calculates or-mid, or-low, price:X, pct:X, or atr:K stops, rounds cleanly
  (paisa/cent, or 4 decimals on sub-$1 crypto), sets 2R/1R/price targets, sets
  flat_by (15:20 IST for India intraday square-off, 23:55 UTC or none for
  Crypto, 15:55 ET for US), and writes trader/plan.json. Long side only. Use
  after /trader-entry triggers and before /trader-timemachine.
argument-hint: "[--stop or-mid|or-low|price:X|pct:X|atr:K] [--target 2R|1R|price:X]"
---

# trader-exit

The Exit Planner sets where the trade ends before the entry, before any rupee or dollar is
risked. A stop is a plan, not a guarantee: circuit limits, gaps, or fast
crypto swings can fill worse than the stop price. Day trading loses most people
money, and a clean plan does not change that.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan                                         # reads trader/entry.json, or-mid + 2R
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan --stop or-mid --target 1R --write
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan --stop atr:1.5                          # uses intraday 5m bars
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan --symbol RELIANCE.NS --entry 2850 --or-high 2845 --or-low 2820
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan --symbol SOL-USD --market crypto --entry 182.50 --stop pct:1.5 --target 2R --write
python3 "${CLAUDE_SKILL_DIR}/exit.py" show                                         # inspect trader/plan.json
```

Flags: `--market auto|india|nse|bse|crypto|us`, `--flat-by HH:MM` (or `none`
for crypto), `--json`, `--now "YYYY-MM-DD HH:MM"`, `--entry PRICE`,
`--setup level`, `--offline FILE`.

## What it reads and writes

| file | what |
| --- | --- |
| `trader/entry.json` | trigger from `trader-entry`: symbol, market, currency, entry, bar, opening range |
| `trader/config.json` | `flat_by` (`15:20` India default) and `min_reward_risk` (`1.0`) |
| Yahoo chart API | fetched only for `atr:K` stops |
| `trader/plan.json` | saved exit plan: `market`, `currency`, `timezone`, `entry`, `stop`, `target`, `risk_per_share`, `reward_risk`, `flat_by` |

## Stops, targets, and flat-by

- **Stops**: `or-mid` (opening-range midpoint, default for ORB), `or-low`, `price:X`, `pct:X`, `atr:K`.
- **Precision**: Stops round away from entry (down for a long) to 2 decimals (`0.01`) for standard stocks/coins, or 4 decimals (`0.0001`) for sub-$1/sub-₹1 crypto tokens.
- **Refusals**: Refuses stop >= entry, target <= entry, risk under `0.05%` (too tight for bid-ask spread), untriggered `entry.json` without `--entry`, or short setups (v2 is long-only).
- **Flat by**:
  - **India (NSE/BSE)**: default `15:20` IST (10 minutes before NSE 15:30 close, avoiding broker `MIS` auto-square-off).
  - **Crypto**: default `23:55` UTC (or config override / `--flat-by none` if swinging 24/7).
  - **US (`--market us`)**: default `15:55` ET (12:55 on NYSE 13:00 early closes).

## Steps

1. Run right after `/trader-entry` triggers (or pass `--entry` beforehand to plan ahead).
2. Confirm entry, stop rule, target (`2R` default, or `1R` / `price:X`), risk per unit, `reward:risk`, and `flat_by` time in the asset's currency (`₹` or `$`).
3. Hand off to `/trader-timemachine` to replay the plan, then `/trader-budget` and `/trader-alerts`.

## Safety

- Education and tooling, not financial advice. A `PASS` is a rules check, not a recommendation.
- Paper/testnet trading by default (`"paper": true`). Going live is the user's own decision.
- Nothing in this pack places an order except `/trader-broker`, after `/trader-risk`
  passes that exact order today, the user types an explicit `yes` for that order,
  and the user approves Claude's `Allow once` card (`Needs approval`).
- No options/F&O, margin, short selling, or leverage unless explicitly configured and confirmed.
- Broker keys live in environment variables or Claude Desktop config, never in chat.
