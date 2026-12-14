# The Day Trader skill

11 Claude skills for day trading: scan US, all Indian (NSE/BSE), Crypto charts & option chains, track news/disclosures, time entries/exits, and replay 10,000 sessions before risking a dollar or rupee.

Free, MIT, no signup, no API key required for the data tools. Standard-library Python only (Python 3.8+): keeps **all original US capabilities** (Nasdaq Trader stocks, SEC EDGAR 8-K/XBRL, House Clerk PTRs, CBOE option chains, Alpaca / IBKR paper trading) and includes **India & Crypto addons** (all ~2,000 NSE `EQUITY_L.csv` + ~4,500 BSE active listed equities, NSE Option Chain, SEBI PIT & NSE Bulk/Block Deals, IST clock & NSE holidays, Groww paper tickets; plus 24/7 Crypto pairs `BTC-USD`/`ETH-USD`/`SOL-USD`/`BNB-USD`/`XAUT-USD`, Delta Exchange option chain & testnet tickets).

And no trade goes through until you say yes. Nothing in this pack can place an order on its own. Paper/testnet trading is the default across all three markets.

> **Looking for the original Trader skill?** Copy an investor's 13F, the
> stock screener, tax lots and rebalancing live in
> [github.com/Jakeschincariol/trader-skill](https://github.com/Jakeschincariol/trader-skill).
> This repo builds on its day-trading v2 pack with US + Indian + Crypto support and option chain analytics.

## Install

Paste this into Claude:

```
https://github.com/r11011/day-trader-skill-ind-crypto-us

install skill
```

Or as a plugin, in Claude Code:

```
/plugin marketplace add r11011/day-trader-skill-ind-crypto-us
/plugin install day-trader-skill@day-trader-skill
```

Claude Code namespaces plugin skills, so installed as a plugin they show up as
`/day-trader-skill:trader-scanner` and so on. Copy the folders instead if you want
plain `/trader-scanner`:

```bash
git clone https://github.com/r11011/day-trader-skill-ind-crypto-us.git
cp -r day-trader-skill-ind-crypto-us/trader-* ~/.claude/skills/
```

Project-local instead of global: copy the same folders into your repo's
`.claude/skills/`. No Claude Code at all? Paste any single `SKILL.md` at the
top of a chat and it runs as a mode.

The tools need Python 3.8 or newer with zero third-party packages. The US SEC tools (`trader-news`, `trader-analyst`) ask you to identify yourself with `"sec_user_agent": "Your Name you@example.com"` in `trader/config.json` or `SEC_USER_AGENT`.

## Supported Markets, Option Chains & Brokers

| Market | Stocks / Pairs | Option Chain Feed | Session Clock | Currency | Default Paper Broker |
| --- | --- | --- | --- | --- | --- |
| **US (Base)** | ~5,900 Nasdaq Trader US stocks (`TSLA`, `AAPL`, `SPY`) | **CBOE Delayed Quotes** (`SPY`, `SPX`, `TSLA`) | 09:30 - 16:00 ET (NYSE calendar + early closes) | USD (`$`) | **Alpaca** / **IBKR** |
| **India (Addon)** | **All listed NSE (`EQUITY_L.csv`) + BSE (`ListofScripData`)** equities (`RELIANCE.NS`, `TCS.BO`, `^NSEI`) | **NSE Option Chain** (`NIFTY`, `BANKNIFTY`, `FINNIFTY`, `RELIANCE`, ...) | 09:15 - 15:30 IST (Mon-Fri, NSE 2026-2027 holidays) | INR (`₹`) | **Groww** (`MIS` / `CASH`, whole shares) |
| **Crypto (Addon)** | `BTC-USD`, `ETH-USD`, `SOL-USD`, `BNB-USD`, `XAUT-USD` & `-INR` pairs | **Delta Exchange v2** (`BTC`, `ETH`, `SOL`) | 24/7 UTC (00:00 - 23:55, 288 5m bars/day) | USD (`$`) or INR (`₹`) | **Delta Exchange** (fractional up to 6 decimals) |

Market mode auto-detects from ticker syntax (`TSLA` -> US, `RELIANCE.NS`/`TCS.BO`/`NIFTY` -> India, `BTC-USD`/`SOL-USD` -> Crypto) or can be forced via `--market us|india|crypto|all`.

## The eleven

| command | job | what it does |
| --- | --- | --- |
| `/trader-scanner` | Chart Scanner & Option Chain | Scans ~5,900 US stocks, **all NSE + BSE listed Indian stocks**, and Crypto pairs for daily setups & ORBs; analyzes India NSE, Crypto Delta, and US CBOE **option chains** (`PCR`, `Max Pain`, `OI`, `IV`). |
| `/trader-news` | News Monitor | Tracks Yahoo Finance (US/India/Crypto RSS) headlines, US SEC 8-K filings, RBI/SEBI/FII/halving tags, and % move vs previous close in ET/IST/UTC. |
| `/trader-entry` | Entry Timer | Watches a setup bar by bar (5m/1m) in ET (09:30), IST (09:15), or UTC (00:00 24/7) and triggers on closed-bar breakouts. |
| `/trader-exit` | Exit Planner | Sets stop and target before entry (USD or INR, 4-decimal sub-$1 crypto support) and writes `trader/plan.json` (`15:55` ET / `15:20` IST / `23:55` UTC). |
| `/trader-timemachine` | Time Machine | Replays the rest of the session 10,000 times from the last 60 days of 5m bars plus past real sessions (`us`: 78 bars ET, `india`: 75 bars IST, `crypto`: 288 bars UTC). |
| `/trader-risk` | Risk Manager | Enforces US (`$`), India (`₹`), and Crypto (`$`) risk caps, market clocks/holidays, fractional crypto vs whole equity shares, stops, and duplicates (`PASS` or `BLOCK`). |
| `/trader-budget` | Budget Manager | Reads unified US + India + Crypto limits in `config.example.json` (US `$5,000`/`$50`, India `₹1,00,000`/`₹1,000`, Crypto `$1,000`/`$20`) and proposes broker-formatted orders. |
| `/trader-broker` | Order Executor | Renders **Alpaca** / **IBKR** (US), **Groww** (India), and **Delta Exchange** (Crypto) tickets in paper/testnet mode by default, never without your explicit `yes`. |
| `/trader-alerts` | Price Alerts | Rings once on stops, targets, percent moves, flat-by times (`15:55` ET / `15:20` IST), and opening bells across NYSE, NSE/BSE, and 24/7 Crypto. |
| `/trader-analyst` | Analyst | Reads US SEC EDGAR XBRL filings + 8-K Item 2.02 AND Yahoo Finance 1Y chart/quarterly financials for Indian stocks (`₹ Cr`) and Crypto. |
| `/trader-pelosi` | Disclosure Tracker | Tracks US House Clerk PTR filings alongside **India NSE Bulk/Block Deals** (`bulk-deals`) and **SEBI PIT Insider Disclosures** (`insider`). |

## How to use it

Everything lands in a `trader/` folder in your project, and each skill reads what the last one wrote:

```
scanner (+ option chain) -> news -> entry -> exit -> timemachine -> budget -> risk -> broker
alerts: stop, target, flat by close (15:55 ET / 15:20 IST)
news / analyst / pelosi (US PTR + India bulk-deals / SEBI PIT insider)
```

- **US Flow (`TSLA`, Alpaca Paper)**:
  `scan.py orb --market us` -> `news.py --tickers TSLA` -> `entry.py check TSLA` -> `exit.py plan --write` (`15:55 ET`) -> `timemachine.py run --write` -> `size.py --write` -> `check.py` -> `ticket.py show` (Alpaca).
- **India Addon (`RELIANCE.NS` / `NIFTY`, Groww Paper)**:
  `scan.py universe --market india` (all NSE + BSE listed stocks) -> `scan.py options NIFTY` (NSE Option Chain: Max Pain, PCR, OI ladder) -> `entry.py check RELIANCE.NS` -> `exit.py plan --write` (`15:20 IST`) -> `timemachine.py run --write` -> `size.py --write` (whole shares in INR, Groww `MIS`) -> `check.py` -> `ticket.py show`.
- **Crypto Addon (`BTC-USD` / `SOL-USD`, Delta Exchange Testnet)**:
  `scan.py options BTC` (Delta Exchange option chain) -> `entry.py check SOL-USD --market crypto` -> `exit.py plan --write` -> `size.py --write` (fractional up to 6 decimals) -> `check.py` -> `ticket.py show` (Delta Exchange).

## The tools

All standard-library Python. Public endpoints only.

```bash
python3 trader-scanner/scan.py universe --market us                    # ~5,900 US Nasdaq Trader stocks
python3 trader-scanner/scan.py universe --market india                 # ALL NSE + BSE listed Indian equities
python3 trader-scanner/scan.py universe --market all                   # US + all NSE/BSE India + Crypto combined
python3 trader-scanner/scan.py daily --market us                       # US pre-market scan (use --market india / crypto)
python3 trader-scanner/scan.py orb --at 10:15                          # ORB scan (ET for US, IST for India, UTC for Crypto)
python3 trader-scanner/options.py NIFTY                                 # India NSE option chain (PCR, Max Pain, OI)
python3 trader-scanner/options.py BTC --market crypto                   # Crypto Delta Exchange option chain
python3 trader-scanner/options.py SPY --market us                       # US CBOE delayed option chain
python3 trader-news/news.py --tickers TSLA RELIANCE.NS BTC-USD         # headlines, 8-Ks, moves across ET/IST/UTC
python3 trader-entry/entry.py check TSLA --setup orb                   # or RELIANCE.NS / SOL-USD
python3 trader-exit/exit.py plan --stop or-mid --target 1R --write     # -> trader/plan.json
python3 trader-timemachine/timemachine.py run --write                  # 10,000 replays + history
python3 trader-budget/size.py --write                                  # -> trader/orders.json (Alpaca / Groww / Delta)
python3 trader-risk/check.py                                           # PASS / BLOCK per order
python3 trader-broker/ticket.py show                                   # READY check + broker payload
python3 trader-alerts/alerts.py clock --market us                      # or --market india / --market crypto
python3 trader-analyst/facts.py TSLA RELIANCE.NS BTC-USD               # SEC EDGAR XBRL + Yahoo India/Crypto
python3 trader-pelosi/ptr.py index --member pelosi                     # US Congress PTR disclosures
python3 trader-pelosi/ptr.py bulk-deals --symbol RELIANCE              # India NSE Bulk & Block Deals
python3 trader-pelosi/ptr.py insider --symbol TCS                      # India SEBI PIT Insider Disclosures
```

```bash
python3 -m unittest discover -s tests -v
```

## Fine print

**Not financial advice.** This is software that reads public data and does
arithmetic. It does not know your situation and it cannot see the future.
Most people who day trade lose money (both US FINRA/broker statistics and
SEBI Indian intraday/F&O studies show the majority lose money). Decide for
yourself, and talk to a licensed professional or SEBI-registered adviser if
you need advice.

**No trade goes through until you say yes.** Only `/trader-broker` can lead to
an order, and only after `/trader-risk` passes that exact order and you type
yes for it in the chat. Set your brokerage tools (**Alpaca**, **IBKR**,
**Groww**, **Delta Exchange**) to "Needs approval" in Claude (Customize,
Connectors, tool permissions), never "Always allow", so Claude's own
"Allow once / Deny" card is a second check. `"allow_options": false`,
`"allow_short": false`, and `"allow_margin": false` remain off by default
unless you explicitly turn them on (the option chain tool is read-only).

**Paper and testnet first.** `"paper": true` is the default in `config.example.json`,
and `claude_desktop_config.example.json` configures Alpaca Paper, Groww Paper,
and Delta Exchange Testnet by default. Keys live in environment variables or
local config, never in the chat.

**The Time Machine is a simulation, not a prediction.** It is built from the
asset's own last 60 days of 5-minute bars. Future earnings, RBI/Fed policy,
halts, or shocks can do things those 60 days never did.

**A stop is a plan, not a guarantee.** Gaps, circuit limits, and thin
liquidity can fill a stop worse than its trigger price.

**The data is free and unofficial.** Yahoo Finance, NSE/BSE web endpoints,
Delta Exchange public tickers, and CBOE delayed JSON can lag, rate-limit,
or change. Always confirm live quotes on your broker before trading.

**Trading & tax rules.** US PDT rules (`"pdt_guard": true`), Indian NSE
intraday auto-square-off (`india_flat_by: "15:20"` IST before 15:30 close),
and short-term / speculative / crypto VDA tax rules differ by jurisdiction.
Nothing here is tax or legal advice.

## Files

```
trader-scanner/     SKILL.md, scan.py, options.py
trader-news/        SKILL.md, news.py
trader-entry/       SKILL.md, entry.py
trader-exit/        SKILL.md, exit.py
trader-timemachine/ SKILL.md, timemachine.py
trader-risk/        SKILL.md, check.py
trader-budget/      SKILL.md, size.py, config.example.json, targets.example.json, targets.india.example.json
trader-broker/      SKILL.md, ticket.py, claude_desktop_config.example.json
trader-alerts/      SKILL.md, alerts.py, alerts.example.json
trader-analyst/     SKILL.md, facts.py, metrics.example.json
trader-pelosi/      SKILL.md, ptr.py
tests/              unittest suite + offline fixtures
```

MIT. Based on [Jake Schincariol](https://opusjake.ai)'s day-trader-skill v2, extended with India (all NSE/BSE equities, NSE Option Chain, Bulk/SEBI PIT, Groww) and Crypto (24/7 pairs, Delta Exchange Option Chain & Testnet) addons.
