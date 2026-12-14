---
name: trader-broker
description: >-
  Order Executor for Alpaca / IBKR (US Equities), Groww (Indian Equities addon),
  and Delta Exchange (Crypto addon). Shows checked orders from trader/orders.json,
  prints the exact MCP tool payload, verifies a matching PASS from trader-risk
  for today, asks the user for an explicit yes for that exact order, logs
  approval, and updates trader/portfolio.json after fills. Paper/testnet trading
  by default. Never places an order without all three safety gates.
argument-hint: "[show | flatten SYMBOL | fill | log]"
---

# trader-broker

The Order Executor is the ONLY skill in this pack that connects to broker MCP
tools. `ticket.py` itself stays 100% offline: it checks the safety gates,
formats the broker-specific order ticket, records explicit user consent, and
logs fills in `trader/portfolio.json`.

```
trader-risk PASS (fingerprint matches today)
   + user types explicit "yes" for that exact order
   + Claude tool permission card ("Needs approval" -> Allow once)
   = broker MCP call (paper / testnet by default)
```

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/ticket.py" show                                          # verify PASS + print Alpaca/Groww/Delta payload
python3 "${CLAUDE_SKILL_DIR}/ticket.py" approve --text "yes buy 8 TSLA"
python3 "${CLAUDE_SKILL_DIR}/ticket.py" approve --text "yes buy 25 RELIANCE.NS"
python3 "${CLAUDE_SKILL_DIR}/ticket.py" result --index 1 --status placed --broker-id ord123
python3 "${CLAUDE_SKILL_DIR}/ticket.py" fill --symbol TSLA --side buy --qty 8 --price 364.20 --write
python3 "${CLAUDE_SKILL_DIR}/ticket.py" flatten --symbol TSLA --write                 # square-off exit ticket
python3 "${CLAUDE_SKILL_DIR}/ticket.py" log
```

## Supported Brokers (`claude_desktop_config.example.json`)

| Market | Broker | Paper / Testnet Default | MCP Env Vars |
| --- | --- | --- | --- |
| **US Equities (Base)** | **Alpaca** (`place_stock_order`) or **IBKR** | `ALPACA_PAPER_TRADE="true"`, `"paper": true` | `ALPACA_API_KEY`, `ALPACA_SECRET_KEY` |
| **Indian Equities (Addon)** | **Groww** (`place_order`, `NSE`/`BSE`, `MIS`) | `GROWW_PAPER_TRADE="true"`, `"paper": true` | `GROWW_API_KEY`, `GROWW_API_SECRET` |
| **Crypto (Addon)** | **Delta Exchange** (`place_order`, `BTCUSD`/`SOLUSD`) | `DELTA_TESTNET="true"`, `"paper": true` | `DELTA_API_KEY`, `DELTA_API_SECRET` |

Setup rules:
1. Keep API keys only in environment variables or Claude Desktop config. **Never paste keys into chat.**
2. Set every order-placing tool (`place_stock_order`, `place_order`, `cancel_order`, etc.) to **"Needs approval"** in Claude (`Customize > Connectors > tool permissions`). **Never set to "Always allow".**

## Steps

1. Run `ticket.py show`. If not `READY`, return to `/trader-risk`.
2. Show the user the exact plain ticket (broker, symbol, side, qty, type, stop, target, notional in `$` or `₹`, paper/testnet status) and ask them to type `yes` for that one order.
3. Wait for explicit `yes`. Run `ticket.py approve`, invoke the broker MCP tool (`Allow once`), then record via `ticket.py result` and `ticket.py fill --write`.

## Safety

- Education and tooling, not financial advice.
- Paper and testnet trading by default (`"paper": true`). Going live is the user's own decision.
- Never bypass `trader-risk`, never auto-approve on the user's behalf, and never set broker order tools to `"Always allow"`.
- No options, margin, short selling, or leverage unless explicitly configured in `trader/config.json` and confirmed by the user.
- Broker keys live in environment variables or Claude Desktop config, never in chat.
