---
name: trader-alerts
description: >-
  Price Alerts and Market Clock for India (NSE/BSE in IST with 2026-2027 NSE
  holidays), Crypto (24/7 UTC), and US equities (NYSE ET). Converts
  trader/plan.json into stop, target, and flat-by alerts (15:20 IST square-off
  reminder for India), watches above/below/stop/target/percent-move levels and
  the opening bell (09:15 IST), fetches delayed Yahoo quotes, and writes
  trader/prices.json for sizing and risk checks. An alert is information, never
  an order. Use right after /trader-exit or when asked "is NSE open", "get price",
  or "watch my stop".
argument-hint: "[clock | check | quote SYMBOL | add ...]"
---

# trader-alerts

Price Alerts monitors quotes and market clocks so the user does not have to
stare at charts. An alert is informational only: when a stop or flat-by alert
triggers, nothing is automatically bought or sold.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/alerts.py" clock                           # US NYSE open/closed (base default)
python3 "${CLAUDE_SKILL_DIR}/alerts.py" clock --market india            # India NSE/BSE open/closed in IST + next open
python3 "${CLAUDE_SKILL_DIR}/alerts.py" clock --market crypto           # Crypto 24/7 UTC status
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --from-plan                 # stop, target, flat-by from trader/plan.json
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --opening-bell --market india # 09:15 IST NSE opening bell
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --symbol RELIANCE.NS --stop 2832.00
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --symbol BTC-USD --target 95000 --market crypto
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --at 15:20 --label "NSE intraday square-off"
python3 "${CLAUDE_SKILL_DIR}/alerts.py" quote RELIANCE.NS BTC-USD --write # updates trader/prices.json
python3 "${CLAUDE_SKILL_DIR}/alerts.py" check                             # exit 0 = alert(s) triggered
python3 "${CLAUDE_SKILL_DIR}/alerts.py" list
```

## What it reads and writes

| file | what |
| --- | --- |
| `trader/plan.json` | trade plan from `trader-exit` for `add --from-plan` |
| `trader/alerts.json` | active rules (`alerts.example.json` shows NSE & Crypto samples) |
| `trader/state/alerts.json` | trigger history so each rule rings once |
| `trader/prices.json` | latest delayed quotes (`as_of`, `prices{}`) used by `trader-budget` & `trader-risk` |
| `trader/portfolio.json` | holdings scanned by `quote --holdings` |

## Clocks & Holidays

- **India (`--market india` / `nse` / `bse`)**: Regular equity session **09:15 to 15:30 IST** (`UTC+05:30`), Monday-Friday excluding built-in **2026-2027 NSE holidays** (Republic Day, Maha Shivaratri, Holi, Ram Navami, Mahavir Jayanti, Good Friday, Ambedkar Jayanti, Maharashtra Day, Bakri Id, Muharram, Independence Day, Ganesh Chaturthi, Gandhi Jayanti, Dussehra, Diwali/Laxmi Pujan, Gurunanak Jayanti, Christmas, etc.).
- **Crypto (`--market crypto`)**: Always open (`24/7` UTC). `add --from-plan` skips `flat_by` when `flat_by` is `null` or `"none"`.
- **US (`--market us`)**: 09:30 to 16:00 ET with DST and NYSE holidays + 13:00 early closes.

## Steps

1. Run `alerts.py add --from-plan` immediately after `/trader-exit` creates a plan and confirm the stop, target, and `flat_by` alerts back to the user.
2. Periodically run `alerts.py check` (or schedule via `/schedule`).
3. When a stop/target/flat-by alert fires, inform the user clearly. To exit an open position, route through `trader-broker flatten` -> `trader-risk` -> user's explicit `yes`.

## Safety

- Education and tooling, not financial advice. Free Yahoo/Stooq quotes are unofficial and delayed; verify live fills on Groww or Delta Exchange.
- Paper/testnet trading by default (`"paper": true`). Going live is the user's own decision.
- Nothing in this pack places an order except `/trader-broker`, after `/trader-risk`
  passes that exact order today, the user types an explicit `yes` for that order,
  and the user approves Claude's `Allow once` card (`Needs approval`).
- No options/F&O, margin, short selling, or leverage unless explicitly configured and confirmed.
- Broker keys live in environment variables or Claude Desktop config, never in chat.
