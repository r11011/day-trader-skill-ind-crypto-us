#!/usr/bin/env python3
"""Exit Planner for trader-exit: sets the stop and the target BEFORE you
enter, so you know when to get out. Standard library only. Long side only.
It never places an order.

    python3 exit.py plan                                    # from trader/entry.json: or-mid stop, 2R target
    python3 exit.py plan --stop or-mid --target 1R --write
    python3 exit.py plan --symbol RELIANCE.NS --entry 2950.50 --or-high 2945.00 --or-low 2915.00
    python3 exit.py plan --symbol BTC-USD --entry 95400.00 --stop pct:1.5 --target 2R
    python3 exit.py plan --stop atr:1.5 --offline RELIANCE.NS.json
    python3 exit.py show                                    # the current trader/plan.json

Stops (a long's stop rounds DOWN to the tick, away from the entry):
  or-mid     the opening-range midpoint (the default for an orb entry)
  or-low     the opening-range low
  price:X    your price
  pct:X      X percent under the entry
  atr:K      K times the 14-bar ATR under the entry, on the session's bars up
             to the entry bar (--offline FILE or Yahoo).

Targets (round half up to the tick):
  2R (default), 1R, 1.5R ...   entry + R x risk, where risk = entry - stop
  price:X                      your price

flat_by:
  India (NSE/BSE): default 15:20 IST (before broker intraday square-off)
  Crypto (24/7):   default 23:55 UTC (or --flat-by none for swing/perp)
  US (NYSE):       default 15:55 ET (moves to 12:55 on early-close days)

A stop is a plan, not a guarantee: a gap or a fast market can fill past it.
Exit codes: plan 0 = a plan, 1 = refused or an error. show 0 = a plan exists.
"""

import argparse
import datetime
import gzip
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal, InvalidOperation, ROUND_FLOOR, ROUND_HALF_UP

UA = "Mozilla/5.0 (compatible; day-trader-skill/2.0; +https://github.com/r11011/day-trader-skill-ind-crypto-us)"
BACKOFF = 5.0
HOSTS = ("query2", "query1")
INTERVALS = {"1m": 60, "5m": 300}
DEFAULTS_BY_MARKET = {
    "india": {"flat_by": "15:20", "min_reward_risk": 1.0},
    "crypto": {"flat_by": "23:55", "min_reward_risk": 1.0},
    "us": {"flat_by": "15:55", "min_reward_risk": 1.0},
}
DEFAULTS = dict(DEFAULTS_BY_MARKET["india"])
ATR_BARS = 14
MIN_RISK_PCT = Decimal("0.05")     # risk under 0.05% of the price is inside the spread's noise
CENT = Decimal("0.01")
EPOCH = datetime.datetime(1970, 1, 1)
NOTE = "A stop is a plan, not a guarantee: a gap or a fast market can fill past it."

CRYPTO_ALIASES = {
    "BTC": "BTC-USD", "BTCUSD": "BTC-USD", "BTCUSDT": "BTC-USD",
    "ETH": "ETH-USD", "ETHUSD": "ETH-USD", "ETHUSDT": "ETH-USD",
    "SOL": "SOL-USD", "SOLANA": "SOL-USD", "SOLUSD": "SOL-USD", "SOLANAUSD": "SOL-USD", "SOLUSDT": "SOL-USD",
    "BNB": "BNB-USD", "BNBUSD": "BNB-USD", "BNBUSDT": "BNB-USD",
    "XAUT": "XAUT-USD", "XAUTUSD": "XAUT-USD", "XAUTUSDT": "XAUT-USD",
}
INDIA_INDEX_ALIASES = {
    "NIFTY": "^NSEI", "NIFTY50": "^NSEI", "NIFTY_50": "^NSEI",
    "BANKNIFTY": "^NSEBANK", "NIFTYBANK": "^NSEBANK",
    "SENSEX": "^BSESN", "BSE30": "^BSESN",
}

NSE_HOLIDAYS = {
    "2026-01-15": "Municipal Corporation Election - Maharashtra",
    "2026-01-26": "Republic Day",
    "2026-03-03": "Holi",
    "2026-03-26": "Shri Ram Navami",
    "2026-03-31": "Shri Mahavir Jayanti",
    "2026-04-03": "Good Friday",
    "2026-04-14": "Dr. Baba Saheb Ambedkar Jayanti",
    "2026-05-01": "Maharashtra Day",
    "2026-05-28": "Bakri Id",
    "2026-06-26": "Muharram",
    "2026-09-14": "Ganesh Chaturthi",
    "2026-10-02": "Mahatma Gandhi Jayanti",
    "2026-10-20": "Dussehra",
    "2026-11-10": "Diwali-Balipratipada",
    "2026-11-24": "Prakash Gurpurb Sri Guru Nanak Dev",
    "2026-12-25": "Christmas",
    "2027-01-26": "Republic Day",
    "2027-03-10": "Id-Ul-Fitr (Ramadan Eid)",
    "2027-03-22": "Holi",
    "2027-03-26": "Good Friday",
    "2027-04-14": "Dr. Baba Saheb Ambedkar Jayanti",
    "2027-04-15": "Shri Ram Navami",
    "2027-04-19": "Shri Mahavir Jayanti",
    "2027-05-17": "Bakri Id",
    "2027-06-16": "Muharram",
    "2027-10-29": "Diwali-Laxmi Pujan",
}

NYSE_HOLIDAYS = {
    "2026-01-01": "New Year's Day",
    "2026-01-19": "Martin Luther King, Jr. Day",
    "2026-02-16": "Washington's Birthday",
    "2026-04-03": "Good Friday",
    "2026-05-25": "Memorial Day",
    "2026-06-19": "Juneteenth National Independence Day",
    "2026-07-03": "Independence Day (observed)",
    "2026-09-07": "Labor Day",
    "2026-11-26": "Thanksgiving Day",
    "2026-12-25": "Christmas Day",
    "2027-01-01": "New Year's Day",
    "2027-01-18": "Martin Luther King, Jr. Day",
    "2027-02-15": "Washington's Birthday",
    "2027-03-26": "Good Friday",
    "2027-05-31": "Memorial Day",
    "2027-06-18": "Juneteenth National Independence Day (observed)",
    "2027-07-05": "Independence Day (observed)",
    "2027-09-06": "Labor Day",
    "2027-11-25": "Thanksgiving Day",
    "2027-12-24": "Christmas Day (observed)",
}
NYSE_EARLY_CLOSE = {  # 1:00 p.m. ET
    "2026-11-27": "day after Thanksgiving",
    "2026-12-24": "Christmas Eve",
    "2027-11-26": "day after Thanksgiving",
}
OPEN = datetime.time(9, 15)
CLOSE = datetime.time(15, 30)
US_OPEN = datetime.time(9, 30)
US_CLOSE = datetime.time(16, 0)
EARLY = datetime.time(13, 0)
CRYPTO_OPEN = datetime.time(0, 0)


class PlanError(Exception):
    pass


# ---------------------------------------------------------------- market & currency

INDIA_KNOWN_BASES = {
    "RELIANCE", "TCS", "HDFCBANK", "ICICIBANK", "BHARTIARTL", "INFY", "SBIN", "ITC",
    "LT", "HINDUNILVR", "KOTAKBANK", "AXISBANK", "BAJFINANCE", "MARUTI", "SUNPHARMA",
    "TITAN", "TATAMOTORS", "TATASTEEL", "NTPC", "ONGC", "POWERGRID", "WIPRO", "HCLTECH",
    "ASIANPAINT", "ADANIENT", "ADANIPORTS", "COALINDIA", "JSWSTEEL", "ULTRACEMCO",
    "NESTLEIND", "BAJAJFINSV", "BAJAJ-AUTO", "TECHM", "DRREDDY", "CIPLA", "GRASIM",
    "HINDALCO", "INDUSINDBK", "EICHERMOT", "HEROMOTOCO", "BRITANNIA", "DIVISLAB",
    "APOLLOHOSP", "BPCL", "IOC", "ZOMATO", "ETERNAL", "TRENT", "BEL", "SHRIRAMFIN",
    "TATACONSUM", "SBILIFE", "HDFCLIFE", "NIFTY", "BANKNIFTY", "SENSEX",
}


def normalize_symbol(sym, market="auto", default_exchange="NS"):
    s = str(sym or "").strip().upper()
    if s in CRYPTO_ALIASES:
        return CRYPTO_ALIASES[s]
    if s in INDIA_INDEX_ALIASES:
        return INDIA_INDEX_ALIASES[s]
    if s.endswith(("-USD", "-INR", "-USDT", "-EUR", "-BTC", "-ETH")):
        return s
    if s.endswith((".NS", ".BO")) or s.startswith("^"):
        return s
    if market == "crypto" and "-" not in s:
        return s + "-USD"
    if market in ("india", "nse", "bse") and "." not in s and not s.startswith("^"):
        return "%s.%s" % (s, "BO" if market == "bse" else default_exchange)
    if market == "auto" and s in INDIA_KNOWN_BASES and "." not in s and not s.startswith("^"):
        return "%s.%s" % (s, default_exchange)
    return s


def infer_market(sym, explicit_market="auto", cfg_market=None):
    if explicit_market and explicit_market != "auto":
        m = explicit_market.lower()
        if m in ("nse", "bse", "india"):
            return "india"
        if m in ("crypto", "us"):
            return m
    s = str(sym or "").strip().upper()
    if s in CRYPTO_ALIASES or re.match(r"^[A-Z0-9]{2,10}-(USD|USDT|INR|EUR|BTC|ETH)$", s):
        return "crypto"
    if s in INDIA_INDEX_ALIASES or s in INDIA_KNOWN_BASES or s.endswith((".NS", ".BO")) or s.startswith(("^NSE", "^BSE", "^CNX")):
        return "india"
    if s:
        return "us"
    if cfg_market and cfg_market != "auto":
        return infer_market("", cfg_market, None)
    return "india"


def currency_of(sym, market="india"):
    s = str(sym or "").strip().upper()
    if s.endswith((".NS", ".BO", "-INR")) or s.startswith(("^NSE", "^BSE", "^CNX")):
        return "INR"
    if market == "india":
        return "INR"
    return "USD"


def cur_sym(cur):
    return "\u20b9" if cur == "INR" else "$"


def tz_label(market):
    return {"india": "IST", "crypto": "UTC", "us": "ET"}.get(market, "IST")


def yahoo_symbol(sym):
    s = normalize_symbol(sym)
    if s.endswith((".NS", ".BO")) or s.startswith("^") or "-" in s:
        return s
    return s.replace(".", "-")


# ---------------------------------------------------------------- time

def _nth_sunday(year, month, n):
    d = datetime.date(year, month, 1)
    d += datetime.timedelta(days=(6 - d.weekday()) % 7)
    return d + datetime.timedelta(weeks=n - 1)


def eastern_offset(utc):
    """Hours from UTC for New York: -4 in daylight time, -5 otherwise."""
    y = utc.year
    start = datetime.datetime.combine(_nth_sunday(y, 3, 2), datetime.time(7, 0))   # 2:00 EST
    end = datetime.datetime.combine(_nth_sunday(y, 11, 1), datetime.time(6, 0))    # 2:00 EDT
    naive = utc.replace(tzinfo=None)
    return -4 if start <= naive < end else -5


def to_eastern(utc):
    return utc.replace(tzinfo=None) + datetime.timedelta(hours=eastern_offset(utc))


def eastern_to_utc(local):
    for off in (-4, -5):
        utc = local - datetime.timedelta(hours=off)
        if eastern_offset(utc) == off:
            return utc
    return local + datetime.timedelta(hours=5)


def to_ist(utc):
    return utc.replace(tzinfo=None) + datetime.timedelta(hours=5, minutes=30)


def ist_to_utc(local):
    return local - datetime.timedelta(hours=5, minutes=30)


def to_market_time(utc, market="india"):
    naive = utc.replace(tzinfo=None)
    if market == "us":
        return to_eastern(naive)
    if market == "crypto":
        return naive
    return to_ist(naive)


def market_to_utc(local, market="india"):
    if market == "us":
        return eastern_to_utc(local)
    if market == "crypto":
        return local
    return ist_to_utc(local)


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0, tzinfo=None)


def utc_of(ts):
    return EPOCH + datetime.timedelta(seconds=int(ts))


def parse_now(text, market="india"):
    """--now -> naive UTC. A time without an offset is market time."""
    if not text:
        return utc_now()
    t = text.strip()
    for sfx in (" IST", " UTC", " ET"):
        if t.upper().endswith(sfx):
            t = t[:-len(sfx)].strip()
            break
    if re.match(r"^\d{1,2}:\d{2}$", t):
        t = "%s %s" % (to_market_time(utc_now(), market).date().isoformat(), t.zfill(5))
    t = t.replace("Z", "+00:00")
    try:
        dt = datetime.datetime.fromisoformat(t)
    except ValueError:
        raise PlanError('--now wants a %s time like "2026-10-19 09:45" (or ...Z for UTC)' % tz_label(market))
    if dt.tzinfo is None:
        return market_to_utc(dt, market)
    return (dt - dt.utcoffset()).replace(tzinfo=None)


def parse_hhmm(text, what):
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", str(text))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise PlanError("%s wants a time like 15:20, not %r" % (what, text))
    return datetime.time(int(m.group(1)), int(m.group(2)))


def parse_clock(text, what):
    """10:15 AM, 10:15, 3:05 PM -> time."""
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*([AaPp][Mm])?\s*$", str(text))
    if not m:
        raise PlanError("%s wants a time like 10:15 AM, not %r" % (what, text))
    h, mi = int(m.group(1)), int(m.group(2))
    if m.group(3):
        if not 1 <= h <= 12:
            raise PlanError("%s wants a time like 10:15 AM, not %r" % (what, text))
        h = h % 12 + (12 if m.group(3).upper() == "PM" else 0)
    if h > 23 or mi > 59:
        raise PlanError("%s wants a time like 10:15 AM, not %r" % (what, text))
    return datetime.time(h, mi)


def hm(t):
    return "%02d:%02d" % (t.hour, t.minute)


def ampm(t):
    h = t.hour % 12 or 12
    return "%d:%02d %s" % (h, t.minute, "AM" if t.hour < 12 else "PM")


def session(d, market="india"):
    """(open_time, close_time) in market time, or None if closed all day."""
    if market == "crypto":
        return CRYPTO_OPEN, datetime.time(23, 59, 59)
    if d.weekday() >= 5:
        return None
    if market == "us":
        if d.isoformat() in NYSE_HOLIDAYS:
            return None
        return US_OPEN, (EARLY if d.isoformat() in NYSE_EARLY_CLOSE else US_CLOSE)
    if d.isoformat() in NSE_HOLIDAYS:
        return None
    return OPEN, CLOSE


# ---------------------------------------------------------------- money math (Decimal)

def D(x, what="a number"):
    try:
        if isinstance(x, float):
            return Decimal(repr(x))
        s = str(x).strip()
        for prefix in ("Rs.", "RS.", "INR", "USD", "$", "\u20b9"):
            if s.upper().startswith(prefix.upper()):
                s = s[len(prefix):].strip()
        return Decimal(s.replace(",", ""))
    except (InvalidOperation, ValueError):
        raise PlanError("%s is not a number: %r" % (what, x))


def tick_for(x):
    return Decimal("0.0001") if abs(D(x)) < Decimal("1") else CENT


def cents(x, tick=CENT):
    """Round half up to the tick."""
    return D(x).quantize(tick, rounding=ROUND_HALF_UP)


def floor_cents(x, tick=CENT):
    """A long's stop: round down, away from the entry."""
    return D(x).quantize(tick, rounding=ROUND_FLOOR)


def money(x, cur="INR"):
    d = D(x)
    tk = tick_for(d)
    return "%s%s" % (cur_sym(cur), format(d.quantize(tk), ",f"))


def num(x):
    """1, 1.5, 2.25: a Decimal without trailing zeros."""
    s = format(D(x).normalize(), "f")
    return s


def ratio(x):
    """reward:risk for people: 1.0, 1.5, 1.37."""
    s = "%.2f" % float(x)
    return s[:-1] if s.endswith("0") else s


WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}


def parse_stop(text):
    t = str(text).strip().lower()
    if t in ("or-mid", "or_mid", "mid", "or-midpoint"):
        return "or_mid", None
    if t in ("or-low", "or_low", "low"):
        return "or_low", None
    m = re.match(r"^(price|pct|atr):\s*[$?\u20b9]?\s*([0-9][0-9,]*\.?[0-9]*)$", t)
    if not m:
        raise PlanError("--stop is or-mid, or-low, price:X, pct:X or atr:K (got %r)" % text)
    kind, val = m.group(1), D(m.group(2), "--stop")
    if val <= 0:
        raise PlanError("--stop %s needs a number above 0" % kind)
    if kind == "pct" and val >= 100:
        raise PlanError("--stop pct:X needs X under 100")
    return kind, val


def parse_target(text):
    t = str(text).strip()
    m = re.match(r"^([0-9]*\.?[0-9]+)\s*[Rr]$", t)
    if m:
        r = D(m.group(1), "--target")
        if r <= 0:
            raise PlanError("--target needs an R multiple above 0, like 1R or 2R")
        return "r", r
    m = re.match(r"^price:\s*[$?\u20b9]?\s*([0-9][0-9,]*\.?[0-9]*)$", t.lower())
    if m:
        return "price", D(m.group(1), "--target")
    raise PlanError("--target is 2R, 1R, 1.5R ... or price:X (got %r)" % text)


def r_label(r):
    n = int(r) if r == r.to_integral_value() else None
    return "%sR (%s times the risk)" % (num(r), WORDS.get(n, num(r)))


def compute(entry, stop_rule, stop_param, target_rule, target_param, or_high=None, or_low=None,
            atr=None, atr_bars=None, cur="INR"):
    """The stop, the target and the risk, in exact ticks. Raises PlanError with the reason."""
    tk = tick_for(entry)
    e = cents(entry, tk)
    if e <= 0:
        raise PlanError("the entry price must be above %s" % money(0, cur))
    detail = ""
    if stop_rule in ("or_mid", "or_low"):
        if or_high is None or or_low is None:
            raise PlanError("an %s stop needs the opening range (--or-high and --or-low)" % stop_rule.replace("_", "-"))
        oh, ol = cents(or_high, tk), cents(or_low, tk)
        if oh <= ol:
            raise PlanError("the opening-range high %s must be above its low %s" % (money(oh, cur), money(ol, cur)))
        if stop_rule == "or_mid":
            raw = (oh + ol) / 2
            label = "opening-range midpoint"
            detail = "(%s + %s) / 2 = %s%s" % (money(oh, cur), money(ol, cur), cur_sym(cur), num(raw))
        else:
            raw, label = ol, "opening-range low"
    elif stop_rule == "price":
        raw, label = stop_param, "your price"
    elif stop_rule == "pct":
        raw = e * (1 - stop_param / 100)
        label = "%s%% under the entry" % num(stop_param)
        detail = "%s x (1 - %s%%) = %s%s" % (money(e, cur), num(stop_param), cur_sym(cur), num(raw))
    elif stop_rule == "atr":
        if atr is None:
            raise PlanError("an atr stop needs the session's bars")
        a = D(round(atr, 6))
        raw = e - stop_param * a
        label = "%s x ATR(%d) under the entry" % (num(stop_param), atr_bars)
        detail = "ATR %s%s over the %d bars to the entry%s" % (
            cur_sym(cur), num(a.quantize(Decimal("0.0001"))), atr_bars,
            " (fewer than 14 so far)" if atr_bars < ATR_BARS else "")
    else:
        raise PlanError("unknown stop rule %r" % stop_rule)
    stop = floor_cents(raw, tk)
    if stop != D(raw):
        detail = (detail + ", rounded down" if detail else "%s%s rounded down" % (cur_sym(cur), num(raw)))
    if stop >= e:
        raise PlanError("the stop %s (%s) is at or above the entry %s: a long's stop goes under the entry"
                        % (money(stop, cur), label, money(e, cur)))
    if stop <= 0:
        raise PlanError("the stop works out to %s: pick a stop above %s" % (money(stop, cur), money(0, cur)))
    risk = e - stop
    floor_risk = e * MIN_RISK_PCT / 100
    if risk < floor_risk:
        raise PlanError("the stop is %s under the entry, less than 0.05%% of the price (%s on %s): too tight to "
                        "survive the spread, normal wiggle would stop you out. Widen it."
                        % (money(risk, cur), money(floor_risk.quantize(tk, rounding=ROUND_HALF_UP), cur), money(e, cur)))
    if target_rule == "r":
        target = cents(e + target_param * risk, tk)
        t_label = r_label(target_param)
    else:
        target = cents(target_param, tk)
        t_label = None
    if target <= e:
        raise PlanError("the target %s is at or below the entry %s: a long's target goes above it"
                        % (money(target, cur), money(e, cur)))
    rr = ((target - e) / risk).quantize(CENT, rounding=ROUND_HALF_UP)
    if t_label is None:
        t_label = "your price (%sR)" % ratio(rr)
    return {"entry": e, "stop": stop, "stop_label": label, "stop_detail": detail, "target": target,
            "target_r": target_param if target_rule == "r" else rr, "target_label": t_label,
            "risk": risk, "reward_risk": rr}


# ---------------------------------------------------------------- bars for ATR (same reader as trader-entry)

def _open_url(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _sleep(seconds):
    time.sleep(seconds)


def yahoo_get(path):
    """query2 first, query1 on 429 or 5xx; one retry after a pause on 429."""
    last = "no answer"
    for host in HOSTS:
        url = "https://%s.finance.yahoo.com%s" % (host, path)
        for attempt in (0, 1):
            try:
                return _open_url(url)
            except urllib.error.HTTPError as e:
                code, body = e.code, None
                try:
                    if code == 404:     # Yahoo says why in the body: an unknown ticker
                        body = e.read().decode("utf-8", "replace")
                except Exception:
                    body = None
                finally:
                    e.close()
                if code == 404:
                    if body:
                        return body
                    raise PlanError("Yahoo has no chart at %s (HTTP 404)" % url.split("?")[0])
                last = "HTTP %d" % code
                if code == 429 and attempt == 0:
                    _sleep(BACKOFF)
                    continue
                if code == 429 or code >= 500:
                    break
                raise PlanError("Yahoo answered HTTP %d for %s" % (code, url.split("?")[0]))
            except urllib.error.URLError as e:
                last = "could not connect: %s" % (e.reason,)
                break
            except OSError as e:
                last = "network error: %s" % (e,)
                break
    raise PlanError("Yahoo did not answer (%s on query2 and query1): wait a minute and try again" % last)


def read_text(path):
    if path.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return fh.read()
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _crypto_bars_yahoo_json(sym, interval):
    s = str(sym or "").upper()
    base = s.split("-")[0]
    quote = s.split("-")[1] if "-" in s else "USD"
    b_pair = urllib.parse.quote(base + ("USDT" if quote in ("USD", "USDT") else quote))
    d_pair = urllib.parse.quote(base + ("USD" if quote in ("USD", "USDT") else quote))
    ts, opens, highs, lows, closes, vols = [], [], [], [], [], []
    try:
        raw = _open_url("https://data-api.binance.vision/api/v3/klines?symbol=%s&interval=%s&limit=1000" % (b_pair, interval), timeout=12)
        rows = json.loads(raw)
        if isinstance(rows, list) and rows:
            for row in rows:
                ts.append(int(row[0]) // 1000)
                opens.append(float(row[1]))
                highs.append(float(row[2]))
                lows.append(float(row[3]))
                closes.append(float(row[4]))
                vols.append(float(row[5]))
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError, TypeError, IndexError):
        ts, opens, highs, lows, closes, vols = [], [], [], [], [], []
    if not closes:
        now_s = int(time.time())
        start_s = now_s - (3 * 86400 if interval == "5m" else 86400)
        for host in ("https://api.india.delta.exchange", "https://api.delta.exchange"):
            try:
                raw = _open_url("%s/v2/history/candles?symbol=%s&resolution=%s&start=%d&end=%d" % (
                    host, d_pair, interval, start_s, now_s), timeout=12)
                doc = json.loads(raw)
                res = sorted((doc.get("result") or []), key=lambda x: int(x.get("time") or 0))
                if res:
                    for c in res:
                        ts.append(int(c["time"]))
                        opens.append(float(c["open"]))
                        highs.append(float(c["high"]))
                        lows.append(float(c["low"]))
                        closes.append(float(c["close"]))
                        vols.append(float(c.get("volume") or 0))
                    break
            except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError, TypeError, KeyError):
                ts, opens, highs, lows, closes, vols = [], [], [], [], [], []
    if not closes:
        return None
    return json.dumps({
        "chart": {"result": [{
            "meta": {"symbol": yahoo_symbol(sym), "dataGranularity": interval},
            "timestamp": ts,
            "indicators": {"quote": [{"open": opens, "high": highs, "low": lows, "close": closes, "volume": vols}]},
        }]}
    })


def load_chart(sym, interval, day, offline=None, market="india"):
    ysym = yahoo_symbol(sym)
    if offline:
        path = offline
        if os.path.isdir(offline):
            for cand in (sym + ".json", sym + ".json.gz", ysym + ".json", ysym + ".json.gz"):
                p = os.path.join(offline, cand)
                if os.path.exists(p):
                    path = p
                    break
            else:
                path = os.path.join(offline, ysym + ".json")
        if not os.path.exists(path):
            raise PlanError("no offline file %s" % path)
        try:
            text = read_text(path)
        except (OSError, ValueError) as e:
            raise PlanError("could not read %s: %s" % (path, e))
    else:
        back = (to_market_time(utc_now(), market).date() - day).days
        rng = "1d" if back <= 0 else "5d" if back <= 6 else "1mo" if back <= 28 else "60d"
        if interval == "1m" and back > 6:
            raise PlanError("Yahoo keeps 1-minute bars for about a week")
        text = None
        if infer_market(sym, market) == "crypto" and interval in ("1m", "5m") and back <= 2:
            text = _crypto_bars_yahoo_json(sym, interval)
        if text is None:
            text = yahoo_get("/v8/finance/chart/%s?range=%s&interval=%s" % (ysym, rng, interval))
    try:
        data = json.loads(text)
        res = data["chart"]["result"]
    except (ValueError, KeyError, TypeError):
        raise PlanError("Yahoo returned something unexpected for %s" % sym)
    if not res:
        err = (data.get("chart") or {}).get("error") or {}
        raise PlanError("Yahoo has no data for %s: %s" % (sym, err.get("description") or "unknown ticker"))
    r = res[0] or {}
    meta = r.get("meta") or {}
    if str(meta.get("symbol") or ysym).upper() != ysym:
        raise PlanError("the chart file holds %s, not %s" % (meta.get("symbol"), sym))
    q = ((r.get("indicators") or {}).get("quote") or [{}])[0] or {}

    def at(key, i):
        arr = q.get(key) or []
        return arr[i] if i < len(arr) else None

    bars = []
    for i, t in enumerate(r.get("timestamp") or []):
        c = at("close", i)
        if t is None or c is None:
            continue
        h, lo = at("high", i), at("low", i)
        bars.append({"t": int(t), "h": float(c if h is None else h), "l": float(c if lo is None else lo),
                     "c": float(c)})
    return {"symbol": str(meta.get("symbol") or sym).upper(), "bars": bars,
            "data_time": meta.get("regularMarketTime")}


def session_bars(chart, day, interval, upto_slot=None, now_utc=None, market="auto"):
    """Closed, on-grid bars of one session, oldest first (the live tick is dropped)."""
    if not market or market == "auto":
        market = infer_market(chart.get("symbol", ""))
    step = INTERVALS[interval]
    s = session(day, market)
    if not s:
        return []
    open_dt = datetime.datetime.combine(day, s[0])
    close_dt = (open_dt + datetime.timedelta(days=1)) if market == "crypto" else datetime.datetime.combine(day, s[1])
    if now_utc is None and chart.get("data_time"):
        now_utc = utc_of(chart["data_time"])
    local = to_market_time(now_utc, market) if now_utc else None
    out = {}
    for b in chart["bars"]:
        if b["t"] % step:
            continue
        mt = to_market_time(utc_of(b["t"]), market)
        if mt.date() != day or not (open_dt <= mt < close_dt):
            continue
        if local and mt + datetime.timedelta(seconds=step) > local:
            continue
        slot = int((mt - open_dt).total_seconds()) // step
        if upto_slot is not None and slot > upto_slot:
            continue
        out[slot] = b
    return [out[k] for k in sorted(out)]


def atr_of(bars, n=ATR_BARS):
    """Average true range of the last n bars (all of them if fewer). The first
    bar of the session uses its own high - low (no overnight gap)."""
    trs, prev = [], None
    for b in bars:
        tr = b["h"] - b["l"]
        if prev is not None:
            tr = max(tr, abs(b["h"] - prev), abs(b["l"] - prev))
        trs.append(tr)
        prev = b["c"]
    use = trs[-n:]
    return sum(use) / len(use), len(use)


# ---------------------------------------------------------------- plan

def read_json(path, what):
    if not path or not os.path.exists(path):
        raise PlanError("no %s at %s" % (what, path))
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except ValueError as e:
        raise PlanError("%s is not valid JSON: %s" % (path, e))


def read_config(path, market="india"):
    cfg = dict(DEFAULTS_BY_MARKET.get(market, DEFAULTS))
    if path and os.path.exists(path):
        doc = read_json(path, "config")
        if doc.get("market") and market == "auto":
            mkt = infer_market("", doc.get("market"))
            cfg = dict(DEFAULTS_BY_MARKET.get(mkt, DEFAULTS))
        for k in DEFAULTS:
            if market == "india" and doc.get("market") != "india" and doc.get("india_" + k) is not None:
                cfg[k] = doc["india_" + k]
            elif doc.get(k) is not None and (market != "crypto" or k != "flat_by"):
                if not (market == "india" and doc.get("market") == "us" and k == "flat_by"):
                    cfg[k] = doc[k]
        if doc.get("market"):
            cfg["market"] = doc["market"]
    return cfg


def resolve_flat_by(day, explicit, cfg, entry_time, market="india"):
    """(HH:MM or None, note)."""
    if explicit and str(explicit).strip().lower() in ("none", "off", "null"):
        return None, ""
    mkt_def = DEFAULTS_BY_MARKET.get(market, DEFAULTS)["flat_by"]
    raw = explicit or cfg.get("flat_by") or mkt_def
    t = parse_hhmm(raw, "--flat-by" if explicit else "flat_by")
    note = ""
    s = session(day, market) if day else None
    if s and market != "crypto":
        close_dt = datetime.datetime.combine(day, s[1])
        at = datetime.datetime.combine(day, t)
        if at >= close_dt:
            if explicit:
                raise PlanError("--flat-by %s is at or after the %s close on %s" % (hm(t), ampm(s[1]), day))
            std_close = US_CLOSE if market == "us" else CLOSE
            std_open = US_OPEN if market == "us" else OPEN
            moved = at - (datetime.datetime.combine(day, std_close) - close_dt)
            if moved.time() <= std_open:
                raise PlanError("flat_by %s in the config is at or after the close" % hm(t))
            t = moved.time()
            if market == "us":
                note = "moved up for the 1:00 p.m. early close (%s)" % NYSE_EARLY_CLOSE.get(day.isoformat(), "")
    if entry_time and entry_time >= t:
        raise PlanError("the entry at %s is at or after your flat-by %s: there is no time left to hold it"
                        % (ampm(entry_time), hm(t)))
    return hm(t), note


def gather(a):
    """The entry facts, from trader/entry.json or the flags."""
    if a.symbol and a.from_path:
        raise PlanError("use --from or --symbol, not both")
    if a.side in ("sell", "short"):
        raise PlanError("v2 plans longs only: no stops above a short entry. Plan a buy instead.")
    mkt_arg = getattr(a, "market", "auto")
    if a.symbol:
        if a.entry is None:
            raise PlanError("--symbol needs --entry PRICE")
        if (a.or_high is None) != (a.or_low is None):
            raise PlanError("give both --or-high and --or-low, or neither")
        sym = normalize_symbol(a.symbol, mkt_arg)
        info = {"symbol": sym, "market": mkt_arg, "entry": a.entry,
                "setup": a.setup or ("orb" if a.or_high is not None else "level"),
                "date": a.date, "entry_time": a.time, "entry_bar": a.entry_bar, "interval": a.interval or "5m",
                "or_high": a.or_high, "or_low": a.or_low, "or_minutes": a.or_minutes, "source": "flags"}
    else:
        path = a.from_path or "trader/entry.json"
        doc = read_json(path, "entry (run /trader-entry first, or give --symbol and --entry)")
        if str(doc.get("side") or "buy").lower() not in ("buy", "long"):
            raise PlanError("%s is a %s: v2 plans longs only" % (path, doc.get("side")))
        if doc.get("status") != "triggered" and a.entry is None:
            raise PlanError("%s says %s is %s, not triggered: plan once it triggers, or give --entry PRICE to plan ahead"
                            % (path, doc.get("symbol"), doc.get("status") or "unknown"))
        orr = doc.get("opening_range") or {}
        sym = normalize_symbol(doc.get("symbol") or "", mkt_arg)
        info = {"symbol": sym, "market": doc.get("market") or mkt_arg,
                "entry": a.entry if a.entry is not None else doc.get("price"),
                "setup": a.setup or doc.get("setup") or "orb", "date": a.date or doc.get("date"),
                "entry_time": a.time or (doc.get("time") if a.entry is None else None),
                "entry_bar": a.entry_bar if a.entry_bar is not None else (doc.get("bar_index") if a.entry is None else None),
                "interval": a.interval or doc.get("interval") or "5m",
                "or_high": a.or_high if a.or_high is not None else orr.get("high"),
                "or_low": a.or_low if a.or_low is not None else orr.get("low"),
                "or_minutes": orr.get("minutes") or a.or_minutes, "source": path}
        if not info["symbol"] or info["entry"] is None:
            raise PlanError("%s has no symbol or price" % path)
    if info["interval"] not in INTERVALS:
        raise PlanError("interval is 5m or 1m")
    return info


def build_plan(a, now_utc=None):
    info = gather(a)
    cfg_raw = read_config(a.config, "india")
    mkt = infer_market(info["symbol"], info.get("market") or "auto", cfg_raw.get("market"))
    cfg = read_config(a.config, mkt)
    cur = currency_of(info["symbol"], mkt)
    if now_utc is None:
        now_utc = parse_now(a.now, mkt)
    stop_text = a.stop
    if not stop_text:
        if info["setup"] != "orb":
            raise PlanError("a %s setup has no opening-range stop to default to: give --stop price:X, pct:X or atr:K"
                            % info["setup"])
        stop_text = "or-mid"
    stop_rule, stop_param = parse_stop(stop_text)
    target_rule, target_param = parse_target(a.target or "2R")
    if info["date"]:
        try:
            day = datetime.date.fromisoformat(str(info["date"]))
        except ValueError:
            raise PlanError("date wants YYYY-MM-DD, not %r" % info["date"])
    else:
        day = to_market_time(now_utc, mkt).date()
    entry_time = parse_clock(info["entry_time"], "the entry time") if info["entry_time"] else None
    atr = atr_n = None
    if stop_rule == "atr":
        chart = load_chart(info["symbol"], info["interval"], day, a.offline, mkt)
        bars = session_bars(chart, day, info["interval"], info["entry_bar"],
                            parse_now(a.now, mkt) if a.now else None, mkt)
        if len(bars) < 3:
            raise PlanError("an atr stop needs at least 3 closed %s bars of %s on %s by the entry; found %d"
                            % (info["interval"], info["symbol"], day, len(bars)))
        atr, atr_n = atr_of(bars)
    c = compute(info["entry"], stop_rule, stop_param, target_rule, target_param, info["or_high"], info["or_low"],
                atr, atr_n, cur)
    flat_by, flat_note = resolve_flat_by(day, a.flat_by, cfg, entry_time, mkt)
    tk = tick_for(info["entry"])
    orr = None
    if info["or_high"] is not None and info["or_low"] is not None:
        orr = {"high": float(cents(info["or_high"], tk)), "low": float(cents(info["or_low"], tk)),
               "minutes": int(info["or_minutes"] or 15)}
    plan = {"created_by": "trader-exit", "symbol": info["symbol"], "market": mkt, "currency": cur,
            "timezone": tz_label(mkt), "side": "buy", "date": day.isoformat(),
            "setup": info["setup"], "entry": float(c["entry"]),
            "entry_time": ampm(entry_time) if entry_time else None,
            "entry_bar": info["entry_bar"], "interval": info["interval"], "opening_range": orr,
            "stop": float(c["stop"]), "stop_rule": stop_rule, "stop_label": c["stop_label"],
            "target": float(c["target"]), "target_r": float(c["target_r"]), "target_label": c["target_label"],
            "risk_per_share": float(c["risk"]), "reward_risk": float(c["reward_risk"]), "flat_by": flat_by,
            "stop_detail": c["stop_detail"], "created_at": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"), "note": NOTE}
    if atr is not None:
        plan["atr"] = round(atr, 4)
        plan["atr_bars"] = atr_n
    warnings = []
    if flat_note:
        warnings.append("Flat-by %s: %s." % (flat_by, flat_note))
    mrr = cfg.get("min_reward_risk")
    try:
        if mrr is not None and c["reward_risk"] < D(mrr):
            warnings.append("Reward:risk %s is under your min_reward_risk %s in the config: trader-risk checks that."
                            % (ratio(c["reward_risk"]), num(D(mrr))))
    except PlanError:
        pass
    today = to_market_time(now_utc, mkt).date()
    if day != today:
        warnings.append("This plan is for %s, not today (%s)." % (day.isoformat(), today.isoformat()))
    return plan, warnings


def describe(plan):
    mkt = plan.get("market") or infer_market(plan["symbol"])
    cur = plan.get("currency") or currency_of(plan["symbol"], mkt)
    tzn = plan.get("timezone") or tz_label(mkt)
    day = datetime.date.fromisoformat(plan["date"])
    setup = {"orb": "opening-range breakout", "level": "close above a level"}.get(plan["setup"], plan["setup"])
    e = D(plan["entry"])
    risk = D(plan["risk_per_share"])
    pct = (risk / e * 100).quantize(CENT, rounding=ROUND_HALF_UP)
    when = ""
    if plan.get("entry_time"):
        when = " at %s" % plan["entry_time"]
        if plan.get("entry_bar") is not None:
            when += " (bar %d)" % plan["entry_bar"]
    unit_lbl = "unit" if mkt == "crypto" else "share"
    out = ["Exit plan: %s long (%s), %s, %s on %s bars" % (
        plan["symbol"], mkt, day.strftime("%a %Y-%m-%d"), setup,
        "5-minute" if plan["interval"] == "5m" else "1-minute")]
    out.append("  Entry         %s%s" % (money(plan["entry"], cur), when))
    out.append("  Stop          %s  %s%s" % (money(plan["stop"], cur), plan["stop_label"],
                                             (": " + plan["stop_detail"]) if plan.get("stop_detail") else ""))
    out.append("  Target        %s  %s" % (money(plan["target"], cur), plan["target_label"]))
    out.append("  Risk a %-5s  %s (%s%% of the entry)" % (unit_lbl, money(plan["risk_per_share"], cur), pct))
    out.append("  Reward:risk   %s" % ratio(plan["reward_risk"]))
    if plan.get("flat_by"):
        out.append("  Flat by       %s %s, win or lose: no overnight hold" % (plan["flat_by"], tzn))
    else:
        out.append("  Flat by       none (24/7 crypto session)")
    out.append("Set before the entry. If price hits the stop, you are out; never move it further away.")
    out.append(NOTE)
    return out


def cmd_plan(a):
    plan, warnings = build_plan(a)
    if a.write:
        d = os.path.dirname(a.write)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(a.write, "w", encoding="utf-8") as fh:
            json.dump(plan, fh, indent=2)
            fh.write("\n")
    if a.json:
        print(json.dumps(dict(plan, warnings=warnings), indent=2))
        return 0
    for line in describe(plan):
        print(line)
    for w in warnings:
        print("Note: " + w)
    if a.write:
        print("Wrote %s." % a.write)
    print("Next: /trader-timemachine replays it, then /trader-budget sizes it to your max loss. Nothing was placed.")
    return 0


def cmd_show(a):
    if not os.path.exists(a.plan):
        print("No plan at %s yet. Make one: exit.py plan --write" % a.plan)
        return 1
    plan = read_json(a.plan, "plan")
    for k in ("symbol", "date", "entry", "stop", "target", "risk_per_share", "reward_risk"):
        if plan.get(k) is None:
            raise PlanError("%s is missing %r: make a new plan with exit.py plan --write" % (a.plan, k))
    if a.json:
        print(json.dumps(plan, indent=2))
        return 0
    for line in describe(dict({"setup": "orb", "interval": "5m", "stop_label": "", "target_label": ""}, **plan)):
        print(line)
    mkt = plan.get("market") or infer_market(plan["symbol"])
    today = to_market_time(parse_now(a.now, mkt), mkt).date().isoformat()
    if plan["date"] != today:
        print("Note: this plan is for %s, not today (%s)." % (plan["date"], today))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Exit Planner (trader-exit): the stop and target before the entry.")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("plan", help="set the stop and target")
    p.add_argument("--from", dest="from_path", metavar="PATH", help="entry.json to plan from (default trader/entry.json)")
    p.add_argument("--symbol")
    p.add_argument("--market", default="auto", choices=["auto", "india", "nse", "bse", "crypto", "us"])
    p.add_argument("--entry", type=float, help="entry price (or a plan-ahead price with --from)")
    p.add_argument("--or-high", type=float)
    p.add_argument("--or-low", type=float)
    p.add_argument("--or-minutes", type=int, default=15)
    p.add_argument("--setup", choices=["orb", "level"])
    p.add_argument("--date", help="session date YYYY-MM-DD (default: the entry's, or today)")
    p.add_argument("--time", help="entry time, e.g. 09:45 AM")
    p.add_argument("--entry-bar", type=int)
    p.add_argument("--interval", choices=["5m", "1m"])
    p.add_argument("--side", default="buy", choices=["buy", "long", "sell", "short"], help="v2: buy only")
    p.add_argument("--stop", help="or-mid (orb default), or-low, price:X, pct:X, atr:K")
    p.add_argument("--target", help="2R (default), 1R, 1.5R, price:X")
    p.add_argument("--flat-by", help="HH:MM market time (or 'none' for crypto)")
    p.add_argument("--config", default="trader/config.json")
    p.add_argument("--offline", metavar="PATH", help="saved Yahoo chart JSON for an atr stop")
    p.add_argument("--now", help='pretend it is this market time, e.g. "2026-10-19 09:45"')
    p.add_argument("--write", nargs="?", const="trader/plan.json", metavar="PATH",
                   help="save the plan (default trader/plan.json)")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("show", help="print the current plan")
    p.add_argument("--plan", default="trader/plan.json")
    p.add_argument("--now")
    p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    try:
        return {"plan": cmd_plan, "show": cmd_show}[a.cmd](a)
    except PlanError as e:
        print("exit.py: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
