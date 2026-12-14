---
name: trader-budget
description: >-
  Budget Manager for US Equities (Alpaca/IBKR, USD), Indian Equities (Groww
  addon, INR), and Crypto (Delta Exchange addon, USD/INR). Reads trader/plan.json
  and trader/config.json, enforces max loss per trade, position cap, max order,
  and cash buffer, and writes ONE bracket order proposal to trader/orders.json.
  Sizes whole shares for US & Indian stocks and fractional units up to 6
  decimals for Crypto. Never places an order. Use after /trader-exit and
  /trader-timemachine, before /trader-risk.
argument-hint: "[budget]"
---

# trader-budget

The Budget Manager turns an exit plan into an exact quantity inside rules the
user configures once. The stop distance decides the size: a wider stop means
fewer shares or coins. It writes a proposal only; `/trader-risk` checks it and
`/trader-broker` requires your explicit `yes`.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/size.py"                                    # sizes US, India, or Crypto from plan + config
python3 "${CLAUDE_SKILL_DIR}/size.py" --write                            # write trader/orders.json
python3 "${CLAUDE_SKILL_DIR}/size.py" --limit --write                    # limit order at plan's entry
python3 "${CLAUDE_SKILL_DIR}/size.py" --weights AAPL=40,KO=60 --targets trader-budget/targets.example.json
python3 "${CLAUDE_SKILL_DIR}/size.py" --targets trader-budget/targets.india.example.json --budget 100000
```

## Unified Config (`config.example.json`)

One config ships **US base defaults** alongside **India & Crypto addons**:
- **US (Base, Alpaca / USD)**: `budget: 5000`, `max_loss_per_trade_usd: 50`, `max_daily_loss_usd: 150`, `max_order_usd: 4000`, `min_order_usd: 5`, `no_entries_before: "09:45"`, `no_entries_after: "15:30"`, `flat_by: "15:55"`, `fractional: false`, `broker: "alpaca"`.
- **India (Addon, Groww / INR)**: `india_budget_inr: 100000`, `max_loss_per_trade_inr: 1000`, `max_daily_loss_inr: 3000`, `max_order_inr: 80000`, `min_order_inr: 500`, `india_no_entries_before: "09:30"`, `india_no_entries_after: "15:00"`, `india_flat_by: "15:20"`, `india_broker: "groww"` (whole shares, `NSE`/`BSE`, `MIS`, `day`).
- **Crypto (Addon, Delta Exchange / USD)**: `crypto_budget_usd: 1000`, `crypto_max_loss_per_trade_usd: 20`, `crypto_max_daily_loss_usd: 60`, `crypto_max_order_usd: 800`, `crypto_min_order_usd: 10`, `fractional_crypto: true` (up to 6 decimals), `allow_crypto: true`, `crypto_broker: "delta_exchange"` (`DELTA`, `gtc`).

## What it reads and writes

| file | what |
| --- | --- |
| `trader/config.json` | rules (`config.example.json` ships US base + India & Crypto addons) |
| `trader/plan.json` | entry, stop, target, setup, market, currency, flat-by (`trader-exit`) |
| `trader/prices.json` | optional fresh quote (`trader-alerts`); higher current price reduces size |
| `trader/portfolio.json` | optional cash balance (`trader-broker`) |
| `trader/orders.json` | one proposed Alpaca/IBKR, Groww, or Delta Exchange bracket order written by `--write` |

## Limits checked

Size is `min(max loss limit, position cap, max order, available cash after buffer)`,
floored to whole shares for US/India equities or 6 decimals for Crypto. Refuses if
qty is 0, notional is under minimum order, reward:risk < `min_reward_risk`, stop
or target is invalid, plan date != today, or ticker is blocked.

## Safety

- Education and tooling, not financial advice. Proposals only; never places orders.
- Paper/testnet trading by default (`"paper": true`). Going live is the user's own decision.
- Nothing in this pack places an order except `/trader-broker`, after `/trader-risk` passes that exact order today, the user types an explicit `yes` for that order, and the user approves Claude's `Allow once` card (`Needs approval`).
- No options, margin, short selling, or leverage unless explicitly configured and confirmed.
- Broker keys live in environment variables or Claude Desktop config, never in chat.
