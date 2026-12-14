---
name: trader-timemachine
description: >-
  Time Machine for Indian equities (NSE/BSE, 75 five-minute bars 09:15-15:30
  IST), Crypto (288 five-minute bars 00:00-24:00 UTC), and US equities (78
  bars 09:30-16:00 ET). Replays trader/plan.json 10,000 times from the asset's
  own recent 60 days of 5-minute bars plus the historical record of the same
  rule on every past session. Prints target-first, stop-first, neither, green
  odds, median close, average R, and an honest verdict. Use after /trader-exit
  and before /trader-budget.
argument-hint: "[--market india|crypto|us] [--until HH:MM]"
---

# trader-timemachine

The Time Machine sits between the exit plan and risking real money. Before
sizing an order, it replays the rest of the session 10,000 times from the
asset's own last 60 days of 5-minute candles and runs the exact same rule on
every complete historical session in that pool. It is a historical simulation,
never a prediction.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run --write                        # reads trader/plan.json, 10,000 replays, seed 19
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run --until 15:20                  # end replays at India flat-by time (IST)
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run --market crypto --until 23:55  # 288-bar UTC crypto day
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run --symbol RELIANCE.NS --date 2026-10-19 --entry 2850 --stop 2832 --target 2886 --entry-time "09:45"
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" chart --from                       # ASCII fan chart of trader/timemachine.json
```

Flags: `--market auto|india|nse|bse|crypto|us`, `--replays N`, `--seed N`
(default `19`), `--window N` (default `2`), `--offline FILE`, `--now`, `--json`.

## What it reads and writes

| file | what |
| --- | --- |
| `trader/plan.json` | plan from `trader-exit` (`symbol`, `market`, `currency`, `date`, `entry`, `stop`, `target`, `opening_range`) |
| Yahoo chart API | `range=60d&interval=5m` (free, unofficial, can lag) |
| `trader/timemachine.json` | saved Monte Carlo odds, fan-chart bands, sample paths, history stats, and verdict |

## Market sessions

- **India (`india` / `nse` / `bse`)**: Keeps complete 75-bar sessions (`09:15` to `15:30` IST). Needs at least 20 complete past sessions.
- **Crypto (`crypto`)**: Keeps complete 288-bar UTC sessions (`00:00` to `24:00` UTC).
- **US (`us`)**: Keeps complete 78-bar sessions (`09:30` to `16:00` ET), excluding half-days.

Bars touching both stop and target in the same 5-minute candle are counted conservatively as hitting the stop first. Replays are deterministic for a given `--seed` (`19` by default).

## Steps

1. Ensure `trader/plan.json` exists from `/trader-exit`.
2. Run `timemachine.py run --write` (passing `--until 15:20` for India intraday plans).
3. Report all four odds (`target first`, `stop first`, `neither`, `green`), median close & 5-95% range, `Average R`, historical session results, the exact verdict line, and the `--seed`.
4. Never spin a coin-flip or negative-expectancy verdict into an edge. State plainly that past 60-day bars cannot anticipate RBI/Fed events, results, halts, or macro shocks.
5. Hand off to `/trader-budget` if the user still wants to size the trade.

## Safety

- Education and tooling, not financial advice. Simulated odds are not promises.
- Paper/testnet trading by default (`"paper": true`). Going live is the user's own decision.
- Nothing in this pack places an order except `/trader-broker`, after `/trader-risk`
  passes that exact order today, the user types an explicit `yes` for that order,
  and the user approves Claude's `Allow once` card (`Needs approval`).
- No options/F&O, margin, short selling, or leverage unless explicitly configured and confirmed.
- Broker keys live in environment variables or Claude Desktop config, never in chat.
