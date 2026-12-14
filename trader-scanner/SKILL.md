---
name: trader-scanner
description: >-
  Chart Scanner & Option Chain Analyzer for US stocks (Nasdaq Trader ~5,900
  stocks), all Indian NSE & BSE listed equities (EQUITY_L.csv + BSE
  ListofScripData), and Crypto (BTC-USD, ETH-USD, SOL-USD, BNB-USD, XAUT-USD).
  Runs daily setups, intraday opening-range breakouts (ET / IST / 24x7 UTC),
  and multi-market Option Chains (India NSE Indices/F&O stocks, Crypto Delta
  Exchange, US CBOE: PCR, Max Pain, Call Resistance, Put Support, OI/IV
  strike ladder). Use when asked to scan stocks/crypto or inspect an option
  chain.
argument-hint: "[universe | daily | orb | options] [--market all|us|india|crypto]"
---

# trader-scanner

The Chart Scanner and Option Chain Analyzer scans US, Indian (NSE + BSE), and
Crypto charts for rule matches, and inspects live/delayed option chains. A scan
or option-chain view is information, never a buy or sell recommendation. Most
people who day trade lose money; tools do not change that.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/scan.py" universe --market us                    # ~5,900 US stocks (Nasdaq Trader)
python3 "${CLAUDE_SKILL_DIR}/scan.py" universe --market india                 # ALL NSE + BSE listed Indian stocks (~6,500+)
python3 "${CLAUDE_SKILL_DIR}/scan.py" universe --market all                   # US + ALL India NSE/BSE + Crypto combined
python3 "${CLAUDE_SKILL_DIR}/scan.py" universe --market crypto                # Crypto pairs (BTC-USD, ETH-USD, SOL-USD, XAUT-USD...)
python3 "${CLAUDE_SKILL_DIR}/scan.py" daily --market us                       # US pre-market setups (or --market india / crypto)
python3 "${CLAUDE_SKILL_DIR}/scan.py" orb --at 10:15                          # ORB setups (ET / IST / UTC)
python3 "${CLAUDE_SKILL_DIR}/options.py" NIFTY                                # India NSE Option Chain (PCR, Max Pain, OI ladder)
python3 "${CLAUDE_SKILL_DIR}/options.py" RELIANCE.NS                          # India NSE Stock F&O Option Chain
python3 "${CLAUDE_SKILL_DIR}/options.py" BTC --market crypto                  # Crypto Delta Exchange Option Chain
python3 "${CLAUDE_SKILL_DIR}/options.py" SPY --market us                      # US CBOE Delayed Option Chain
python3 "${CLAUDE_SKILL_DIR}/scan.py" options NIFTY                           # alias for options.py
```

## Market Universes

- **US (`--market us`)**: Downloads Nasdaq Trader `nasdaqlisted.txt` and `otherlisted.txt` (~5,900 common stocks/ADRs); ET session `09:30-16:00` with NYSE holidays and 13:00 early closes.
- **India (`--market india` / `nse` / `bse`)**: Downloads **all listed NSE equities** (`EQUITY_L.csv`, ~2,000+ `.NS`) AND **all active BSE equities** (`api.bseindia.com/BseIndiaAPI/api/ListofScripData/w`, ~4,500+ `.BO`), plus Nifty 50 / Sensex 30 fallbacks if offline/blocked. IST session `09:15-15:30` with 2026-2027 `NSE_HOLIDAYS`.
- **Crypto (`--market crypto`)**: Built-in majors (`BTC-USD`, `ETH-USD`, `SOL-USD`, `BNB-USD`, `XAUT-USD`, etc.) on 24/7 UTC (`00:00-23:55`).
- **Combined (`--market all`)**: Combines US + ALL Indian NSE/BSE equities + Crypto into `trader/universe.txt`.

## Option Chain (`options.py` / `scan.py options`)

Reads public option chain feeds with zero API keys required (`--expiry DATE`, `--strikes N`, `--offline FILE`, `--json`):
- **India NSE**: `NIFTY`, `BANKNIFTY`, `FINNIFTY`, `MIDCPNIFTY`, `NIFTYNXT50`, and NSE F&O stocks (`RELIANCE`, `TCS`, `HDFCBANK`, etc.) via NSE option chain API (cookie-session initialized).
- **Crypto**: `BTC`, `ETH`, `SOL` via Delta Exchange public `/v2/tickers` (`call_options,put_options`).
- **US**: `SPY`, `SPX`, `VIX`, `QQQ`, `TSLA`, `AAPL`, `NVDA` via CBOE delayed option chain JSON.
- **Outputs**: Spot price, ATM strike, **PCR (OI & Volume)**, **Max Pain strike**, Top 3 **Call Resistance** & **Put Support** strikes, available expiries, and centered CE/PE strike ladder (OI, Vol, IV, LTP).

## Daily & ORB rules

| setup | rule on closes |
| --- | --- |
| `breakout_20d` | last close above every close of the 20 sessions before it |
| `bull_flag` | up >10% over the 10 sessions before the last 5, then last 5 closes within 5% |
| `reclaim_ma20` | previous close below 20-day SMA, last close above it |
| `oversold` | RSI 14 (Wilder) under 30 |
| `oversold_bounce` | RSI 14 under 30 yesterday and today closed higher |

## Safety

- Education and tooling, not financial advice. A chart match or option chain metric is never a recommendation.
- `"allow_options": false` and `"paper": true` by default in `config.example.json`: the option chain analyzer is read-only.
- Nothing in this pack places an order except `/trader-broker`, after `/trader-risk` passes that exact order today, the user types an explicit `yes` for that order, and approves Claude's `Allow once` card (`Needs approval`).
- Broker keys live in environment variables or Claude Desktop config, never in chat.
