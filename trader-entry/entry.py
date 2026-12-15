#!/usr/bin/env python3
"""Entry Timer for trader-entry: watches a setup bar by bar and says the
moment to get in. Standard library only. Long side only. It never places an order.

    python3 entry.py check RELIANCE.NS                    # NSE opening-range breakout (IST)
    python3 entry.py check BTC-USD                        # Crypto 24/7 UTC opening-range breakout
    python3 entry.py check TSLA --market us --now "2026-10-19 10:15" --offline TSLA.json
    python3 entry.py check TCS.NS --setup level --level 4150.00
    python3 entry.py watch RELIANCE.NS --every 30 --until 15:00
    python3 entry.py watchlist                            # every hit in trader/watchlist.json

Setups (longs only):
  orb    opening-range breakout. The range is the high and low of the first
         --or-minutes (default 15).
         India (NSE/BSE): 09:15, 09:20 and 09:25 IST bars (range closes 09:30).
         Crypto (24/7):   00:00, 00:05 and 00:10 UTC bars (range closes 00:15).
         US (NYSE):       09:30, 09:35 and 09:40 ET bars (range closes 09:45).
         It triggers on the first COMPLETED bar after the range that CLOSES
         above the range high. A wick above the high is not a trigger.
  level  the first completed bar that closes above --level.
  --min-volume-x X  the trigger bar also needs at least X times the average
         volume of the opening-range bars.

Exit codes: check 0 = triggered, 1 = anything else or an error. watch 0 on a
trigger, 1 otherwise. watchlist 0 when at least one symbol triggered.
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

UA = "Mozilla/5.0 (compatible; day-trader-skill/2.0; +https://github.com/r11011/day-trader-skill-ind-crypto-us)"
PAUSE = 0.5      # seconds between requests to the free endpoint
BACKOFF = 5.0    # seconds before the one retry after an HTTP 429
GRACE = 2        # seconds after a bar closes before watch asks for it
SETTLE = 60      # seconds a closed bar may wait for Yahoo's data to catch up
HOSTS = ("query2", "query1")
INTERVALS = {"1m": 60, "5m": 300}
DEFAULTS_BY_MARKET = {
    "india": {"no_entries_before": "09:30", "no_entries_after": "15:00"},
    "crypto": {"no_entries_before": "00:15", "no_entries_after": "23:45"},
    "us": {"no_entries_before": "09:45", "no_entries_after": "15:30"},
}
DEFAULTS = dict(DEFAULTS_BY_MARKET["india"])
EPOCH = datetime.datetime(1970, 1, 1)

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
CALENDAR_YEARS = (2026, 2027)
OPEN = datetime.time(9, 15)
CLOSE = datetime.time(15, 30)
US_OPEN = datetime.time(9, 30)
US_CLOSE = datetime.time(16, 0)
EARLY = datetime.time(13, 0)
CRYPTO_OPEN = datetime.time(0, 0)


class EntryError(Exception):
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


def fmt_price(x, cur="INR", nd=None):
    if x is None:
        return "-"
    cs = cur_sym(cur)
    val = float(x)
    if nd is None:
        nd = 4 if (0 < abs(val) < 1) else 2
    return ("%s%." + str(nd) + "f") % (cs, val)


def tz_label(market):
    return {"india": "IST", "crypto": "UTC", "us": "ET"}.get(market, "IST")


def tz_name(market):
    return {"india": "IST", "crypto": "UTC", "us": "New York"}.get(market, "IST")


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
    """Unix seconds -> naive UTC, without the machine's time zone."""
    return EPOCH + datetime.timedelta(seconds=int(ts))


def ts_of(utc):
    return int((utc.replace(tzinfo=None) - EPOCH).total_seconds())


def iso(utc):
    return utc.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_now(text, market="india"):
    """--now -> naive UTC. "2026-10-19 10:15" (or just 10:15 for today) is market time;
    an offset or Z makes it absolute."""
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
        raise EntryError('--now wants a %s time like "2026-10-19 09:45" (or ...Z for UTC)' % tz_name(market))
    if dt.tzinfo is None:
        return market_to_utc(dt, market)
    return (dt - dt.utcoffset()).replace(tzinfo=None)


def parse_hhmm(text, what):
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", str(text))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise EntryError("%s wants a time like 15:00, not %r" % (what, text))
    return datetime.time(int(m.group(1)), int(m.group(2)))


def hm(t):
    """10:10, 09:45: the contract's wall-clock form."""
    return "%02d:%02d" % (t.hour, t.minute)


def short(t):
    """9:45, 10:10: for sentences."""
    return "%d:%02d" % (t.hour, t.minute)


def ampm(t):
    h = t.hour % 12 or 12
    return "%d:%02d %s" % (h, t.minute, "AM" if t.hour < 12 else "PM")


def trading_day(d, market="india"):
    """(is_trading_day, reason)."""
    if market == "crypto":
        return True, ""
    if d.weekday() >= 5:
        return False, "weekend"
    if market == "us":
        name = NYSE_HOLIDAYS.get(d.isoformat())
        if name:
            return False, "NYSE holiday: " + name
        return True, ""
    name = NSE_HOLIDAYS.get(d.isoformat())
    if name:
        return False, "NSE/BSE holiday: " + name
    return True, ""


def session(d, market="india"):
    """(open_time, close_time) in market time, or None if closed all day."""
    ok, _ = trading_day(d, market)
    if not ok:
        return None
    if market == "crypto":
        return CRYPTO_OPEN, datetime.time(23, 59, 59)
    if market == "us":
        return US_OPEN, (EARLY if d.isoformat() in NYSE_EARLY_CLOSE else US_CLOSE)
    return OPEN, CLOSE


def session_bounds(day, market="india"):
    s = session(day, market)
    if not s:
        return None
    o, c = s
    open_dt = datetime.datetime.combine(day, o)
    if market == "crypto":
        close_dt = open_dt + datetime.timedelta(days=1)
    else:
        close_dt = datetime.datetime.combine(day, c)
    return open_dt, close_dt


def next_open(d, market="india"):
    if market == "crypto":
        return None
    nd = d + datetime.timedelta(days=1)
    op = "09:30" if market == "us" else "09:15"
    for _ in range(15):
        if session(nd, market):
            return "%s %s" % (nd.isoformat(), op)
        nd += datetime.timedelta(days=1)
    return None


# ---------------------------------------------------------------- Yahoo

def yahoo_symbol(sym):
    s = normalize_symbol(sym)
    if s.endswith((".NS", ".BO")) or s.startswith("^") or "-" in s:
        return s
    return s.replace(".", "-")


def chart_path(sym, rng, interval):
    return "/v8/finance/chart/%s?range=%s&interval=%s" % (yahoo_symbol(sym), rng, interval)


def chart_range(day, today, interval):
    """The smallest Yahoo range that still holds the session of `day`."""
    back = (today - day).days
    if back <= 0:
        return "1d"
    if back <= 6:
        return "5d"
    if interval == "1m":
        raise EntryError("Yahoo keeps 1-minute bars for about a week: use --interval 5m for %s" % day)
    if back <= 28:
        return "1mo"
    if back <= 58:
        return "60d"
    raise EntryError("Yahoo keeps 5-minute bars for about 60 days: %s is too far back" % day)


def _open_url(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _sleep(seconds):
    time.sleep(seconds)


def yahoo_get(path):
    """GET a Yahoo path: query2 first, query1 when query2 answers 429 or 5xx.
    An HTTP 429 gets one retry on the same host after BACKOFF seconds."""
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
                    raise EntryError("Yahoo has no chart at %s (HTTP 404)" % url.split("?")[0])
                last = "HTTP %d" % code
                if code == 429 and attempt == 0:
                    _sleep(BACKOFF)
                    continue
                if code == 429 or code >= 500:
                    break
                raise EntryError("Yahoo answered HTTP %d for %s" % (code, url.split("?")[0]))
            except urllib.error.URLError as e:
                last = "could not connect: %s" % (e.reason,)
                break
            except OSError as e:
                last = "network error: %s" % (e,)
                break
    raise EntryError("Yahoo did not answer (%s on query2 and query1): wait a minute and try again" % last)


def parse_chart(text, sym):
    """Yahoo chart JSON v8 -> {symbol, meta, bars, prev_close, data_time}.
    Bars with a null close are dropped here; off-grid ticks later."""
    try:
        data = json.loads(text)
        res = data["chart"]["result"]
    except (ValueError, KeyError, TypeError):
        raise EntryError("Yahoo returned something unexpected for %s" % sym)
    if not res:
        err = (data.get("chart") or {}).get("error") or {}
        raise EntryError("Yahoo has no data for %s: %s" % (sym, err.get("description") or "unknown ticker"))
    r = res[0] or {}
    meta = r.get("meta") or {}
    q = ((r.get("indicators") or {}).get("quote") or [{}])[0] or {}

    def at(key, i):
        arr = q.get(key) or []
        return arr[i] if i < len(arr) else None

    bars = []
    for i, t in enumerate(r.get("timestamp") or []):
        c = at("close", i)
        if t is None or c is None:
            continue
        o, h, lo = at("open", i), at("high", i), at("low", i)
        bars.append({"t": int(t), "o": float(c if o is None else o), "h": float(c if h is None else h),
                     "l": float(c if lo is None else lo), "c": float(c), "v": int(at("volume", i) or 0)})
    return {"symbol": str(meta.get("symbol") or sym).upper(), "meta": meta, "bars": bars,
            "prev_close": meta.get("previousClose") or meta.get("chartPreviousClose"),
            "data_time": meta.get("regularMarketTime")}


def read_text(path):
    if path.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return fh.read()
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def offline_file(path, sym):
    if os.path.isdir(path):
        for name in (sym + ".json", sym + ".json.gz", yahoo_symbol(sym) + ".json", yahoo_symbol(sym) + ".json.gz"):
            p = os.path.join(path, name)
            if os.path.exists(p):
                return p
        raise EntryError("no offline file for %s in %s (want %s.json)" % (sym, path, sym))
    if not os.path.exists(path):
        raise EntryError("no offline file %s" % path)
    return path


def _crypto_bars_yahoo_json(sym, interval):
    """Try live Binance Vision klines then Delta Exchange candles; return Yahoo-shaped JSON or None."""
    s = str(sym or "").upper()
    base = s.split("-")[0]
    quote = s.split("-")[1] if "-" in s else "USD"
    b_pair = urllib.parse.quote(base + ("USDT" if quote in ("USD", "USDT") else quote))
    d_pair = urllib.parse.quote(base + ("USD" if quote in ("USD", "USDT") else quote))
    ts, opens, highs, lows, closes, vols = [], [], [], [], [], []
    # 1. Binance Vision public klines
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
    # 2. Delta Exchange fallback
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
            "meta": {
                "symbol": yahoo_symbol(sym),
                "dataGranularity": interval,
                "currency": currency_of(sym, "crypto"),
                "regularMarketPrice": closes[-1],
                "regularMarketTime": ts[-1],
            },
            "timestamp": ts,
            "indicators": {"quote": [{"open": opens, "high": highs, "low": lows, "close": closes, "volume": vols}]},
        }]}
    })


def get_chart(sym, interval, day=None, offline=None, today=None, market="auto"):
    """Bars for one ticker, from live exchange / Yahoo (range=1d for today) or a saved file."""
    sym = normalize_symbol(sym, market)
    mkt = infer_market(sym, market)
    if offline:
        f = offline_file(offline, sym)
        try:
            text = read_text(f)
        except (OSError, ValueError) as e:
            raise EntryError("could not read %s: %s" % (f, e))
    else:
        today = today or to_market_time(utc_now(), mkt).date()
        target_day = day or today
        text = None
        if mkt == "crypto" and interval in ("1m", "5m") and (today - target_day).days <= 2:
            text = _crypto_bars_yahoo_json(sym, interval)
        if text is None:
            text = yahoo_get(chart_path(sym, chart_range(target_day, today, interval), interval))
    ch = parse_chart(text, sym)
    if ch["symbol"] != yahoo_symbol(sym):
        raise EntryError("the chart file holds %s, not %s" % (ch["symbol"], sym))
    gran = ch["meta"].get("dataGranularity")
    if gran and gran != interval:
        raise EntryError("%s has %s bars, not %s: use --interval %s" % (sym, gran, interval, gran))
    return ch


# ---------------------------------------------------------------- the rule

def read_config(path, market="india"):
    cfg = dict(DEFAULTS_BY_MARKET.get(market, DEFAULTS))
    if path and os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
        except ValueError as e:
            raise EntryError("%s is not valid JSON: %s" % (path, e))
        if doc.get("market") and market == "auto":
            mkt = infer_market("", doc.get("market"))
            cfg = dict(DEFAULTS_BY_MARKET.get(mkt, DEFAULTS))
        for k in DEFAULTS:
            if market == "india" and doc.get("market") != "india" and doc.get("india_" + k) is not None:
                cfg[k] = doc["india_" + k]
            elif doc.get(k) is not None and (market != "crypto" or k not in ("no_entries_before", "no_entries_after")):
                if not (market == "india" and doc.get("market") == "us" and k in ("no_entries_before", "no_entries_after")):
                    cfg[k] = doc[k]
        if doc.get("market"):
            cfg["market"] = doc["market"]
    for k in DEFAULTS:
        parse_hhmm(cfg[k], k)
    return cfg


def r2(x, nd=2):
    return None if x is None else round(float(x), nd) + 0.0   # + 0.0 turns -0.0 into 0.0


def early_cutoff(day, t, close_dt, market="india"):
    """A cutoff on an early-close day moves up with the close."""
    at = datetime.datetime.combine(day, t)
    if at < close_dt or market == "crypto":
        return at
    std_close = US_CLOSE if market == "us" else CLOSE
    std_open = US_OPEN if market == "us" else OPEN
    moved = at - (datetime.datetime.combine(day, std_close) - close_dt)
    return moved if moved.time() > std_open else close_dt


def evaluate(chart, now_utc, setup="orb", or_minutes=15, interval="5m", level=None,
             min_volume_x=None, cfg=None, market="auto"):
    """Pure function: the setup's status at now_utc from one session's bars."""
    cfg = cfg or {}
    mkt = infer_market(chart["symbol"], market, cfg.get("market"))
    cur = currency_of(chart["symbol"], mkt)
    mkt_defaults = DEFAULTS_BY_MARKET.get(mkt, DEFAULTS)
    eff_cfg = dict(mkt_defaults)
    if mkt != "crypto":
        for k in DEFAULTS:
            if cfg.get(k):
                eff_cfg[k] = cfg[k]
    if interval not in INTERVALS:
        raise EntryError("--interval is 5m or 1m")
    step = INTERVALS[interval]
    if or_minutes <= 0 or (or_minutes * 60) % step:
        raise EntryError("--or-minutes must be a whole number of %s bars" % interval)
    if setup not in ("orb", "level"):
        raise EntryError("--setup is orb or level")
    if setup == "level" and level is None:
        raise EntryError("--setup level needs --level PRICE (for example a 20-day high)")
    n_or = or_minutes * 60 // step
    local = to_market_time(now_utc, mkt)
    day = local.date()
    res = {"symbol": chart["symbol"], "market": mkt, "currency": cur, "timezone": tz_label(mkt),
           "setup": setup, "side": "buy", "date": day.isoformat(),
           "interval": interval, "or_minutes": or_minutes, "now": local.strftime("%Y-%m-%d %H:%M:%S"), "status": "waiting",
           "phase": "", "reason": "", "opening_range": None, "level": None, "trigger": None,
           "last": None, "forming": None, "min_volume_x": min_volume_x,
           "prev_close": chart.get("prev_close"), "calendar_known": True if mkt == "crypto" else (day.year in CALENDAR_YEARS),
           "_bars": []}
    dt = chart.get("data_time")
    res["data_time"] = to_market_time(utc_of(dt), mkt).strftime("%Y-%m-%d %H:%M:%S") if dt else None
    ok, why = trading_day(day, mkt)
    ex_name = {"india": "NSE/BSE", "us": "NYSE", "crypto": "Crypto"}.get(mkt, "market")
    if not ok:
        res.update(status="no-data", phase="closed", reason="the %s is closed today (%s)" % (ex_name, why),
                   next_open=next_open(day, mkt))
        return res
    open_dt, close_dt = session_bounds(day, mkt)
    o = open_dt.time()
    c = datetime.time(23, 59) if mkt == "crypto" else close_dt.time()
    early = (mkt == "us" and c != US_CLOSE)
    before = datetime.datetime.combine(day, parse_hhmm(eff_cfg["no_entries_before"], "no_entries_before"))
    cutoff = early_cutoff(day, parse_hhmm(eff_cfg["no_entries_after"], "no_entries_after"), close_dt, mkt)
    or_end = open_dt + datetime.timedelta(minutes=or_minutes)
    res.update(opens=hm(o), closes=hm(c),
               early_close=(NYSE_EARLY_CLOSE.get(day.isoformat()) if mkt == "us" else None),
               no_entries_before=hm(before), no_entries_after=hm(cutoff))

    by_slot = {}
    for b in chart["bars"]:
        if b["t"] % step:
            continue                       # Yahoo's live tick (10:49:45) is not a bar
        mt = to_market_time(utc_of(b["t"]), mkt)
        if mt.date() != day or not (open_dt <= mt < close_dt):
            continue
        slot = int((mt - open_dt).total_seconds()) // step
        by_slot[slot] = dict(b, et=mt, end=mt + datetime.timedelta(seconds=step), slot=slot)
    bars, pending = [], None
    now_ts = ts_of(now_utc)
    top = max(by_slot) if by_slot else -1
    for slot in sorted(by_slot):
        b = by_slot[slot]
        end_ts = b["t"] + step
        if end_ts <= now_ts:
            if dt is None or dt >= end_ts or slot < top or now_ts >= end_ts + SETTLE:
                bars.append(b)
            else:
                pending = b
                nd_p = 4 if b["c"] < 1 else 2
                res["forming"] = {"bar_start": hm(b["et"]), "closes": ampm(b["end"]), "price": r2(b["c"], nd_p)}
                res["lag_note"] = ("Yahoo's last trade is %s, before the %s bar's close: it counts once Yahoo "
                                   "catches up (a minute at most)" % (to_market_time(utc_of(dt), mkt).strftime("%H:%M:%S"),
                                                                       short(b["et"])))
        elif b["et"] <= local:
            nd_p = 4 if b["c"] < 1 else 2
            res["forming"] = {"bar_start": hm(b["et"]), "closes": ampm(b["end"]), "price": r2(b["c"], nd_p)}
    res["_bars"] = bars
    res["bars_closed"] = len(bars)

    if local < open_dt:
        res.update(phase="pre-open", reason="the %s opens at %s%s" % (
            ex_name, short(o),
            " and the %d-minute range is set at %s" % (or_minutes, short(or_end)) if setup == "orb" else ""))
        return res

    or_bars = [b for b in bars if b["slot"] < n_or]
    avg_vol = (sum(b["v"] for b in or_bars) / float(len(or_bars))) if or_bars else None
    if or_bars:
        oh = max(b["h"] for b in or_bars)
        ol = min(b["l"] for b in or_bars)
        nd_or = 4 if oh < 1 else 2
        res["opening_range"] = {"high": r2(oh, nd_or), "low": r2(ol, nd_or),
                                "minutes": or_minutes, "bars": len(or_bars), "of": n_or,
                                "complete": local >= or_end, "avg_volume": int(round(avg_vol))}
    if setup == "orb":
        if local < or_end:
            res.update(phase="forming", reason="%d of %d range bars closed; the range is set at %s" % (
                len(or_bars), n_or, short(or_end)))
            return res
        if not or_bars:
            res.update(status="no-data", phase="open", reason="Yahoo sent no bars for the opening range")
            return res
        lvl = max(b["h"] for b in or_bars)
    else:
        lvl = float(level)
    nd = 4 if lvl < 1 else 2
    res["level"] = r2(lvl, nd)

    first_slot = n_or if setup == "orb" else 0
    trig, thin = None, []
    for b in bars:
        if b["slot"] < first_slot or b["end"] < before or b["end"] > cutoff:
            continue
        if b["c"] > lvl:
            vx = (b["v"] / avg_vol) if avg_vol else None
            if min_volume_x and (vx is None or vx < min_volume_x):
                thin.append(b)
                continue
            trig = b
            break
    last = bars[-1] if bars else None
    if last:
        res["last"] = {"bar_start": hm(last["et"]), "close": r2(last["c"], nd),
                       "vs_level_pct": r2(100.0 * (last["c"] / lvl - 1))}

    if trig:
        vx = (trig["v"] / avg_vol) if avg_vol else None
        res.update(status="triggered", phase="open" if local < close_dt else "after-close",
                   reason="the %s bar closed above %s" % (short(trig["et"]), "the range high" if setup == "orb" else "the level"))
        res["trigger"] = {"time": ampm(trig["end"]), "close_time": hm(trig["end"]), "bar_start": hm(trig["et"]),
                          "bar_index": trig["slot"], "price": r2(trig["c"], nd), "close": trig["c"],
                          "volume": trig["v"], "volume_x": r2(vx), "pct_over": r2(100.0 * (trig["c"] / lvl - 1))}
        res["minutes_since"] = int((local - trig["end"]).total_seconds() // 60)
        if dt and utc_of(dt) < market_to_utc(trig["end"], mkt):
            res["data_note"] = ("Yahoo's last trade is %s, before this bar closed: its close can still move slightly"
                                % to_market_time(utc_of(dt), mkt).strftime("%H:%M:%S"))
        return res
    if not bars:
        res.update(status="no-data", phase="open", reason="Yahoo sent no bars for %s yet" % day.isoformat())
        return res
    lvl_s = fmt_price(lvl, cur)
    what = "close above the range high %s" % lvl_s if setup == "orb" else "close above %s" % lvl_s
    if local >= cutoff and not (pending and pending["end"] <= cutoff):
        res.update(status="expired", phase="after-close" if local >= close_dt else "after-cutoff",
                   reason="no %s by %s, the last time for a new entry%s" % (
                       what, short(cutoff), " (1:00 p.m. early close today)" if early else ""))
        return res
    res["phase"] = "open"
    if last["c"] > lvl and last in thin:
        res["reason"] = "the %s bar closed above at %s but on %.2fx the range's volume, under your %.2fx" % (
            short(last["et"]), fmt_price(last["c"], cur), last["v"] / avg_vol if avg_vol else 0, min_volume_x)
    elif last["c"] > lvl and last["end"] < before:
        res["reason"] = "the %s bar closed above at %s, but no entries before %s (config)" % (
            short(last["et"]), fmt_price(last["c"], cur), short(before))
    else:
        gap = lvl - last["c"]
        res["reason"] = "last close %s (%s bar), %s %s %s (%+.2f%%)" % (
            fmt_price(last["c"], cur), short(last["et"]), fmt_price(abs(gap), cur, 4 if abs(lvl) < 1 else 2),
            "under" if gap >= 0 else "over",
            "the range high %s" % lvl_s if setup == "orb" else "the level %s" % lvl_s,
            100.0 * (last["c"] / lvl - 1))
    return res


def public(res):
    """The result without the internal bar list, ready for JSON."""
    return {k: v for k, v in res.items() if not k.startswith("_")}


def entry_doc(res, now_utc):
    """trader/entry.json, the contract shape (plus market, currency, and reason)."""
    t = res.get("trigger") or {}
    orr = res.get("opening_range")
    return {"created_by": "trader-entry", "symbol": res["symbol"], "market": res.get("market", "india"),
            "currency": res.get("currency", "INR"), "timezone": res.get("timezone", "IST"),
            "setup": res["setup"], "side": "buy",
            "date": res["date"], "status": res["status"], "time": t.get("time"), "bar_start": t.get("bar_start"),
            "bar_index": t.get("bar_index"), "price": t.get("price"), "level": res.get("level"),
            "interval": res["interval"],
            "opening_range": {"high": orr["high"], "low": orr["low"], "minutes": orr["minutes"]} if orr else None,
            "source": "yahoo", "checked_at": iso(now_utc), "reason": res.get("reason")}


def write_json(path, doc):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2)
        fh.write("\n")


# ---------------------------------------------------------------- words

LABEL = {"triggered": "TRIGGERED", "waiting": "WAITING", "expired": "EXPIRED", "no-data": "NO DATA"}
PHASE_LABEL = {"pre-open": "NOT OPEN YET", "forming": "RANGE FORMING", "closed": "MARKET CLOSED"}
SHORT = {"pre-open": "not open", "forming": "forming", "closed": "closed"}


def setup_name(res):
    cur = res.get("currency", "INR")
    if res["setup"] == "orb":
        return "opening-range breakout (%d-minute range)" % res["or_minutes"]
    return "close above %s" % fmt_price(res["level"], cur) if res["level"] is not None else "close above a level"


def describe(res):
    """Plain lines for a person."""
    cur = res.get("currency", "INR")
    tzn = res.get("timezone", "IST")
    mkt = res.get("market", "india")
    when = datetime.datetime.strptime(res["now"], "%Y-%m-%d %H:%M:%S")
    bars = "5-minute" if res["interval"] == "5m" else "1-minute"
    head = "%s  %s %s %s  %s on %s bars (Yahoo, free, can lag)" % (
        res["symbol"], when.strftime("%a %Y-%m-%d"), when.strftime("%H:%M"), tzn, setup_name(res), bars)
    if res.get("data_time") and res["data_time"] <= res["now"] and res["data_time"][:10] == res["date"]:
        head += ", data to %s" % res["data_time"][11:]
    out = [head]
    orr = res.get("opening_range")
    if orr:
        start = datetime.datetime.strptime(res["opens"], "%H:%M")
        end = start + datetime.timedelta(minutes=orr["minutes"])
        out.append("Opening range %s-%s: high %s, low %s (%d of %d bars%s)." % (
            short(start), short(end), fmt_price(orr["high"], cur), fmt_price(orr["low"], cur),
            orr["bars"], orr["of"], "" if orr["complete"] else ", still forming"))
    label = PHASE_LABEL.get(res["phase"]) or LABEL.get(res["status"], res["status"].upper())
    t = res.get("trigger")
    if t:
        out.append("TRIGGERED %s at %s: the %s bar (bar %d) closed above %s %s (%+.2f%%%s)." % (
            t["time"], fmt_price(t["price"], cur), short(datetime.datetime.strptime(t["bar_start"], "%H:%M")),
            t["bar_index"], "the range high" if res["setup"] == "orb" else "the level",
            fmt_price(res["level"], cur), t["pct_over"],
            (", %.2fx the range's volume" % t["volume_x"]) if res.get("min_volume_x") and t.get("volume_x") else ""))
        step = INTERVALS[res["interval"]] // 60
        if res.get("minutes_since", 0) > step and res.get("last"):
            out.append("That was %d minutes ago; the last close is %s (%s bar). A late entry is a different "
                       "trade: the price, the stop distance and the odds have moved." % (
                           res["minutes_since"], fmt_price(res["last"]["close"], cur), res["last"]["bar_start"]))
        if res.get("data_note"):
            out.append(res["data_note"] + ".")
        if res.get("minutes_since", 0) > step:
            out.append("Nothing was placed.")
        else:
            out.append("This is the moment to get in, if you take the trade. Nothing was placed.")
        out.append("Next: set the stop and target BEFORE you buy: /trader-exit "
                   "(exit.py plan --from trader/entry.json).")
    else:
        out.append("%s  %s." % (label, res["reason"]))
        f = res.get("forming")
        if res.get("lag_note") and res["status"] == "waiting":
            out.append(res["lag_note"] + ".")
        elif f and res["status"] == "waiting" and res["phase"] in ("open", "forming"):
            out.append("The %s bar is still forming (%s so far, closes %s); it does not count until it closes." % (
                f["bar_start"].lstrip("0") or "0:00", fmt_price(f["price"], cur), f["closes"]))
        if res["status"] == "expired":
            out.append("No entry on this setup today. Nothing was placed.")
        if res.get("next_open"):
            out.append("Next open: %s %s." % (res["next_open"], tz_name(mkt)))
    if res.get("early_close"):
        out.append("Early close today at 1:00 p.m. (%s): no new entries after %s." % (
            res["early_close"], res["no_entries_after"]))
    if not res.get("calendar_known"):
        site = "nseindia.com" if mkt == "india" else "nyse.com"
        out.append("Holiday list covers %s only: check %s for this date." % (" and ".join(map(str, CALENDAR_YEARS)), site))
    return out


def bar_line(b, res):
    """One watch line for a bar that just closed."""
    cur = res.get("currency", "INR")
    start = short(b["et"])
    orr = res.get("opening_range") or {}
    lvl = res.get("level")
    t = res.get("trigger")
    n_or = orr.get("of") or 0
    if res["setup"] == "orb" and b["slot"] < n_or:
        seen = [x for x in res["_bars"] if x["slot"] <= b["slot"]]
        note = "range so far %s to %s" % (fmt_price(min(x["l"] for x in seen), cur),
                                          fmt_price(max(x["h"] for x in seen), cur))
        if b["slot"] == n_or - 1:
            note = "opening range set: high %s, low %s" % (fmt_price(orr["high"], cur), fmt_price(orr["low"], cur))
    elif t and t["bar_index"] == b["slot"]:
        note = "TRIGGERED: closed above %s (%+.2f%%). Get in now if you take it: %s, %s" % (
            fmt_price(lvl, cur), t["pct_over"], t["time"], fmt_price(t["price"], cur))
    elif lvl is None:
        note = ""
    elif b["c"] > lvl:
        note = "above %s" % fmt_price(lvl, cur)
        if res["setup"] == "level" or b["slot"] >= n_or:
            avg = orr.get("avg_volume")
            if res.get("min_volume_x") and avg:
                note += ", but volume %.2fx is under %.2fx" % (b["v"] / float(avg), res["min_volume_x"])
            elif b["end"] < datetime.datetime.combine(b["et"].date(), parse_hhmm(res["no_entries_before"], "x")):
                note += ", but no entries before %s" % res["no_entries_before"]
    else:
        note = "%s under %s" % (fmt_price(lvl - b["c"], cur, 4 if abs(lvl) < 1 else 2), fmt_price(lvl, cur))
    return "%5s bar  closed %s  %s" % (start, fmt_price(b["c"], cur), note)


# ---------------------------------------------------------------- watch

class SimClock(object):
    """A clock that moves only when it sleeps: replays a day without waiting."""

    def __init__(self, start):
        self.t = start

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.t += datetime.timedelta(seconds=max(1, int(round(seconds))))


def watch_loop(provider, clock, sleep, emit, opts, every=30, until=None, max_errors=5, on_trigger=None):
    """Poll bar by bar until a trigger (0), expiry, the close or --until (1)."""
    step = INTERVALS[opts.get("interval", "5m")]
    mkt = opts.get("market", "india")
    tzn = tz_label(mkt)
    printed, errors, said_preopen, first = -1, 0, False, True
    next_fetch = None
    while True:
        now = clock()
        if next_fetch is not None and now < next_fetch:
            sleep(max(1, min(every, (next_fetch - now).total_seconds())))
            continue
        local = to_market_time(now, mkt)
        day = local.date()
        s = session_bounds(day, mkt)
        if not s:
            emit("%s: market closed today (%s). Nothing to watch." % (day.isoformat(), trading_day(day, mkt)[1]))
            return 1, None
        open_dt, close_dt = s
        if local < open_dt + datetime.timedelta(seconds=step):
            if not said_preopen:
                emit("%s %s  %s: watching from the first bar's close at %s." % (
                    local.strftime("%H:%M"), tzn,
                    "not open yet" if local < open_dt else "open, no bar closed yet",
                    short(open_dt + datetime.timedelta(seconds=step))))
                said_preopen = True
            next_fetch = market_to_utc(open_dt, mkt) + datetime.timedelta(seconds=step + GRACE)
            continue
        try:
            chart = provider(now)
            errors = 0
        except EntryError as e:
            errors += 1
            emit("%s %s  could not read bars: %s" % (local.strftime("%H:%M:%S"), tzn, e))
            if errors >= max_errors:
                emit("Stopping after %d failed reads in a row." % errors)
                return 1, None
            next_fetch = now + datetime.timedelta(seconds=every)
            continue
        res = evaluate(chart, now, **opts)
        bars = res["_bars"]
        lines = describe(res)
        fresh = first
        if first:
            emit(lines[0])
            if len(lines) > 1 and lines[1].startswith("Opening range"):
                emit(lines[1])
            if bars and not res.get("trigger"):
                emit(bar_line(bars[-1], res))
            printed = bars[-1]["slot"] if bars else -1
            first = False
        else:
            for b in bars:
                if b["slot"] > printed:
                    emit(bar_line(b, res))
                    printed = b["slot"]
        if res["status"] == "triggered":
            for line in lines[1:]:
                if line.startswith("Opening range") or (line.startswith("TRIGGERED") and not fresh):
                    continue
                emit(line)
            if on_trigger:
                on_trigger(res, now)
            return 0, res
        if res["status"] == "expired" or local >= close_dt:
            emit("EXPIRED  %s." % (res["reason"] or "the market closed without a trigger"))
            return 1, res
        if until and local >= until:
            emit("Stopped at --until %s without a trigger. %s." % (short(until), res["reason"]))
            return 1, res
        cur_slot = int((local - open_dt).total_seconds()) // step
        expected_last = cur_slot - 1
        behind = (not bars) or bars[-1]["slot"] < expected_last
        if behind:
            wait = every
        else:
            nxt = open_dt + datetime.timedelta(seconds=(cur_slot + 1) * step + GRACE)
            wait = (nxt - local).total_seconds()
        cutoff = datetime.datetime.combine(day, parse_hhmm(res.get("no_entries_after") or "15:00", "cutoff"))
        for stop_at in (until, cutoff, close_dt):
            if stop_at and stop_at > local:
                wait = min(wait, (stop_at - local).total_seconds())
        next_fetch = now + datetime.timedelta(seconds=max(1, wait))


# ---------------------------------------------------------------- commands

def _opts(a, cfg, mkt="india"):
    if a.side in ("sell", "short"):
        raise EntryError("v2 plans longs only: no short entries. Watch for a buy (--side buy) instead.")
    if a.setup == "orb" and a.level is not None:
        raise EntryError("--level is for --setup level (an orb's level is its range high)")
    if a.min_volume_x is not None and a.min_volume_x <= 0:
        raise EntryError("--min-volume-x must be above 0")
    if a.level is not None and a.level <= 0:
        raise EntryError("--level must be a price above 0")
    return {"setup": a.setup, "or_minutes": a.or_minutes, "interval": a.interval, "level": a.level,
            "min_volume_x": a.min_volume_x, "cfg": cfg, "market": mkt}


def _load(a, sym, now, mkt):
    """(chart, now). An offline file without --now is read as of its own time."""
    real_today = to_market_time(utc_now(), mkt).date()
    if a.offline and now is None:
        ch = get_chart(sym, a.interval, offline=a.offline, market=mkt)
        return ch, (utc_of(ch["data_time"]) if ch.get("data_time") else utc_now())
    now = now or utc_now()
    return get_chart(sym, a.interval, to_market_time(now, mkt).date(), a.offline, real_today, market=mkt), now


def cmd_check(a):
    mkt_arg = getattr(a, "market", "auto")
    cfg_raw = read_config(a.config, "india")
    sym = normalize_symbol(a.symbol, mkt_arg)
    mkt = infer_market(sym, mkt_arg, cfg_raw.get("market"))
    cfg = read_config(a.config, mkt)
    opts = _opts(a, cfg, mkt)
    chart, now = _load(a, sym, parse_now(a.now, mkt) if a.now else None, mkt)
    res = evaluate(chart, now, **opts)
    if a.write:
        write_json(a.write, entry_doc(res, now))
    if a.json:
        print(json.dumps(public(res), indent=2))
    else:
        for line in describe(res):
            print(line)
        if a.write:
            print("Wrote %s (status %s)." % (a.write, res["status"]))
    return 0 if res["status"] == "triggered" else 1


def cmd_watch(a):
    mkt_arg = getattr(a, "market", "auto")
    cfg_raw = read_config(a.config, "india")
    sym = normalize_symbol(a.symbol, mkt_arg)
    mkt = infer_market(sym, mkt_arg, cfg_raw.get("market"))
    cfg = read_config(a.config, mkt)
    opts = _opts(a, cfg, mkt)
    if a.every <= 0:
        raise EntryError("--every must be above 0 seconds")
    start = parse_now(a.now, mkt) if a.now else None
    if a.offline or start is not None:
        if start is None:
            start = _load(a, sym, None, mkt)[1]
        clock = SimClock(start)
        now_fn, sleep_fn = clock.now, clock.sleep
    else:
        now_fn, sleep_fn = utc_now, _sleep
    real_today = to_market_time(utc_now(), mkt).date()

    def provider(now):
        return get_chart(sym, a.interval, to_market_time(now, mkt).date(), a.offline, real_today, market=mkt)

    until = None
    if a.until:
        t = parse_hhmm(a.until, "--until")
        until = datetime.datetime.combine(to_market_time(now_fn(), mkt).date(), t)

    def on_trigger(res, now):
        write_json(a.out, entry_doc(res, now))
        print("Wrote %s." % a.out, flush=True)

    def emit(line):
        print(line, flush=True)

    code, _ = watch_loop(provider, now_fn, sleep_fn, emit, opts, every=a.every, until=until,
                         on_trigger=on_trigger)
    return code


def cmd_watchlist(a):
    mkt_arg = getattr(a, "market", "auto")
    cfg_raw = read_config(a.config, "india")
    if not os.path.exists(a.watchlist):
        raise EntryError("no watchlist at %s: run /trader-scanner first (it writes the hits there)" % a.watchlist)
    try:
        with open(a.watchlist, encoding="utf-8") as fh:
            doc = json.load(fh)
    except ValueError as e:
        raise EntryError("%s is not valid JSON: %s" % (a.watchlist, e))
    hits = [h for h in (doc.get("hits") or []) if isinstance(h, dict) and h.get("symbol")]
    if not hits:
        raise EntryError("no hits in %s: the scanner found nothing to watch" % a.watchlist)
    if a.offline and not os.path.isdir(a.offline):
        raise EntryError("watchlist --offline wants a folder of <TICKER>.json files")
    rows = []
    for i, h in enumerate(hits):
        sym = normalize_symbol(h["symbol"], mkt_arg)
        mkt = infer_market(sym, h.get("market") or mkt_arg, cfg_raw.get("market"))
        cfg = read_config(a.config, mkt)
        o = _opts(a, cfg, mkt)
        now = parse_now(a.now, mkt) if a.now else None
        if a.setup == "level" and o["level"] is None:
            o["level"] = h.get("level")
        try:
            if a.setup == "level" and o["level"] is None:
                raise EntryError("needs a level: --level PRICE or a \"level\" in the watchlist")
            if i and not a.offline:
                _sleep(PAUSE)
            chart, when = _load(a, sym, now, mkt)
            rows.append((sym, evaluate(chart, when, **o), None))
        except EntryError as e:
            rows.append((sym, None, str(e)))
    if a.json:
        print(json.dumps([{"symbol": s, "result": public(r) if r else None, "error": e} for s, r, e in rows], indent=2))
    else:
        print("%-14s  %-9s  %-8s  %-10s  %-10s  %-10s  %s" % ("SYMBOL", "STATUS", "TIME", "PRICE", "LEVEL", "LAST", "VS LEVEL"))
        for s, r, e in rows:
            if e:
                print("%-14s  error: %s" % (s, e))
                continue
            cur = r.get("currency", "INR")
            t = r.get("trigger") or {}
            last = r.get("last") or {}
            status = SHORT.get(r["phase"], r["status"]) if r["status"] != "triggered" else "triggered"
            print("%-14s  %-9s  %-8s  %-10s  %-10s  %-10s  %s" % (
                s, status[:9], t.get("time") or "-", fmt_price(t["price"], cur) if t else "-",
                fmt_price(r["level"], cur) if r.get("level") is not None else "-",
                fmt_price(last["close"], cur) if last else "-",
                ("%+.2f%%" % last["vs_level_pct"]) if last.get("vs_level_pct") is not None else "-"))
        n = sum(1 for _, r, _ in rows if r and r["status"] == "triggered")
        print("%d of %d triggered. Pick one, then: entry.py check <TICKER> --write, and /trader-exit." % (n, len(rows)))
        print("Free Yahoo bars, unofficial and can lag. Nothing was placed.")
    return 0 if any(r and r["status"] == "triggered" for _, r, _ in rows) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="Entry Timer (trader-entry): Indian (NSE/BSE) & Crypto bar-by-bar setups.")
    sub = ap.add_subparsers(dest="cmd")

    def common(p):
        p.add_argument("--market", default="auto", choices=["auto", "india", "nse", "bse", "crypto", "us"])
        p.add_argument("--setup", choices=["orb", "level"], default="orb")
        p.add_argument("--or-minutes", type=int, default=15, help="opening range length (default 15)")
        p.add_argument("--interval", choices=["5m", "1m"], default="5m")
        p.add_argument("--level", type=float, help="the price to close above (--setup level)")
        p.add_argument("--min-volume-x", type=float, help="trigger bar volume vs the range bars' average")
        p.add_argument("--side", default="buy", choices=["buy", "long", "sell", "short"], help="v2: buy only")
        p.add_argument("--now", help='pretend it is this market time, e.g. "2026-10-19 09:45"')
        p.add_argument("--offline", metavar="PATH", help="saved Yahoo chart JSON (.json/.json.gz) or a folder")
        p.add_argument("--config", default="trader/config.json")

    p = sub.add_parser("check", help="the setup's status right now")
    p.add_argument("symbol")
    common(p)
    p.add_argument("--write", nargs="?", const="trader/entry.json", metavar="PATH",
                   help="save the result (default trader/entry.json)")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("watch", help="poll bar by bar until it triggers or expires")
    p.add_argument("symbol")
    common(p)
    p.add_argument("--every", type=float, default=30, help="seconds between polls while Yahoo is behind")
    p.add_argument("--until", help="stop at this market time (HH:MM)")
    p.add_argument("--out", default="trader/entry.json", help="where a trigger is written")
    p = sub.add_parser("watchlist", help="check every hit in trader/watchlist.json")
    common(p)
    p.add_argument("--watchlist", default="trader/watchlist.json")
    p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    try:
        return {"check": cmd_check, "watch": cmd_watch, "watchlist": cmd_watchlist}[a.cmd](a)
    except EntryError as e:
        print("entry.py: %s" % e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("entry.py: stopped.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
