---
name: trader-pelosi
description: >-
  Indian Bulk/Block Deals, SEBI PIT Insider Disclosure & US Congress Trade
  Tracker. Tracks NSE Bulk Deals, NSE Block Deals, and SEBI PIT promoter/KMP
  insider disclosures for Indian equities (RELIANCE, TCS, HDFCBANK, etc.),
  plus US House Clerk Periodic Transaction Reports (STOCK Act PTRs) for US
  members of Congress. Runs live or offline against saved CSV/JSON/XML/PDF
  files. Use when the user asks "NSE bulk deals", "block deals today", "insider
  buying in India", "SEBI PIT disclosures", "what did Pelosi buy", or "check
  Congress trades".
argument-hint: "[bulk-deals | insider | index | new | fetch | parse]"
---

# trader-pelosi

Tracks public post-trade disclosures in both **India (NSE & SEBI)** and the
**United States (House Clerk PTRs)**:

1. **India - NSE Bulk & Block Deals (`bulk-deals`)**: Reads NSE large-deal
   archives/APIs (`large-deal` endpoint or `--offline` JSON/CSV) showing client
   name, deal type (`BULK` / `BLOCK`), buy/sell side, quantity, weighted price in
   INR (`₹`), and deal value in Crores (`Cr`).
2. **India - SEBI PIT Insider Disclosures (`insider`)**: Reads NSE/SEBI Regulation
   7(2) Continual Disclosures (`--symbol`, `--offline` JSON/CSV) showing
   acquirer/promoter/director category, acquisition/disposal mode, securities
   transacted, value (`₹ Cr`), and post-transaction shareholding %.
3. **US - House Clerk PTR Tracker (`index` / `new` / `fetch` / `parse`)**:
   Reads the US House Clerk yearly XML index and PTR PDF filings (`STOCK Act`,
   disclosed up to 45 days after execution).

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/ptr.py" bulk-deals                                # India: today's NSE bulk & block deals
python3 "${CLAUDE_SKILL_DIR}/ptr.py" bulk-deals --symbol RELIANCE              # filter by NSE symbol
python3 "${CLAUDE_SKILL_DIR}/ptr.py" bulk-deals --offline bulk.csv --json
python3 "${CLAUDE_SKILL_DIR}/ptr.py" insider --symbol TCS                    # India: SEBI PIT promoter/insider trades
python3 "${CLAUDE_SKILL_DIR}/ptr.py" insider --offline pit.json --json
python3 "${CLAUDE_SKILL_DIR}/ptr.py" index --member pelosi                     # US Congress: PTR index
python3 "${CLAUDE_SKILL_DIR}/ptr.py" new --year 2026 --write                   # US Congress: new filings since last check
python3 "${CLAUDE_SKILL_DIR}/ptr.py" fetch 20034219                            # US Congress: download & parse PTR PDF
```

## Notes on Indian & US disclosures

- **Lag**: SEBI PIT Regulation 7(2) filings are reported within 2 trading days of
  intimation; NSE bulk/block deals publish after market hours; US Congress PTRs
  may be filed up to 45 days after trade execution. Always state the filing date
  and transaction date separately.
- **Public data only**: NSE APIs occasionally require session cookies or fail in
  restricted environments; `ptr.py` supports `--offline FILE` for NSE/SEBI CSV or
  JSON exports downloaded manually.
- **No copy-trading hype**: Report who disclosed what, quantity, price/value, and
  date as plain facts. Never recommend buying or selling based on an insider or
  bulk deal alone.

## Safety

- Education and tooling, not financial advice. Disclosures are historical public records, never trade signals.
- Paper/testnet trading by default (`"paper": true`). Going live is the user's own decision.
- Nothing in this pack places an order except `/trader-broker`, after `/trader-risk`
  passes that exact order today, the user types an explicit `yes` for that order,
  and the user approves Claude's `Allow once` card (`Needs approval`).
- No options/F&O, margin, short selling, or leverage unless explicitly configured and confirmed.
- Broker keys live in environment variables or Claude Desktop config, never in chat.
