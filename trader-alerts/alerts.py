#!/usr/bin/env python3
"""Price alerts and market clock (NSE/BSE, Crypto 24/7, NYSE) for trader-alerts. Standard library only.

    python3 alerts.py clock                          # is NSE/BSE open? (IST)
    python3 alerts.py clock --market crypto          # 24/7 Crypto status
    python3 alerts.py quote RELIANCE.NS BTC-USD --write
    python3 alerts.py quote --holdings --write
    python3 alerts.py add --from-plan
    python3 alerts.py add --symbol RELIANCE.NS --stop 2930.00
    python3 alerts.py add --symbol BTC-USD --target 98000
    python3 alerts.py add --at 15:20 --label "flat by close" --before-close
    python3 alerts.py check
    python3 alerts.py list
    python3 alerts.py reset reliance-plan-stop
"""

import argparse
import csv
import datetime
import gzip
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (compatible; day-trader-skill/2.0; +https://github.com/r11011/day-trader-skill-ind-crypto-us)"
PAUSE = 0.5    # seconds between requests: be polite to free endpoints
BACKOFF = 2.0  # seconds to wait before the one retry after a 429
YAHOO_HOSTS = ("query2.finance.yahoo.com", "query1.finance.yahoo.com")
BINANCE_TICKER_URL = "https://data-api.binance.vision/api/v3/ticker/24hr?symbol=%s"
DELTA_HOSTS = ("https://api.india.delta.exchange", "https://api.delta.exchange")
DELTA_TICKER_PATH = "/v2/tickers/%s"
COINBASE_TICKER_URL = "https://api.exchange.coinbase.com/products/%s/ticker"
HHMM = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")

NSE_HOLIDAYS = {
    "2026-01-15": "Municipal Corporation Election - Maharashtra",
    "2026-01-26": "Republic Day", "2026-03-03": "Holi", "2026-03-26": "Shri Ram Navami",
    "2026-03-31": "Shri Mahavir Jayanti", "2026-04-03": "Good Friday",
    "2026-04-14": "Dr. Baba Saheb Ambedkar Jayanti", "2026-05-01": "Maharashtra Day",
    "2026-05-28": "Bakri Id", "2026-06-26": "Muharram", "2026-09-14": "Ganesh Chaturthi",
    "2026-10-02": "Mahatma Gandhi Jayanti", "2026-10-20": "Dussehra",
    "2026-11-10": "Diwali-Balipratipada", "2026-11-24": "Prakash Gurpurb Sri Guru Nanak Dev",
    "2026-12-25": "Christmas",
    "2027-01-26": "Republic Day", "2027-03-10": "Id-Ul-Fitr (Ramadan Eid)",
    "2027-03-22": "Holi", "2027-03-26": "Good Friday",
    "2027-04-14": "Dr. Baba Saheb Ambedkar Jayanti", "2027-04-15": "Shri Ram Navami",
    "2027-04-19": "Shri Mahavir Jayanti", "2027-05-17": "Bakri Id",
    "2027-06-16": "Muharram", "2027-10-29": "Diwali-Laxmi Pujan",
}
NYSE_HOLIDAYS = {
    "2026-01-01": "New Year's Day", "2026-01-19": "Martin Luther King, Jr. Day",
    "2026-02-16": "Washington's Birthday", "2026-04-03": "Good Friday",
    "2026-05-25": "Memorial Day", "2026-06-19": "Juneteenth National Independence Day",
    "2026-07-03": "Independence Day (observed)", "2026-09-07": "Labor Day",
    "2026-11-26": "Thanksgiving Day", "2026-12-25": "Christmas Day",
    "2027-01-01": "New Year's Day", "2027-01-18": "Martin Luther King, Jr. Day",
    "2027-02-15": "Washington's Birthday", "2027-03-26": "Good Friday",
    "2027-05-31": "Memorial Day", "2027-06-18": "Juneteenth National Independence Day (observed)",
    "2027-07-05": "Independence Day (observed)", "2027-09-06": "Labor Day",
    "2027-11-25": "Thanksgiving Day", "2027-12-24": "Christmas Day (observed)",
}
NYSE_EARLY_CLOSE = {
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


class AlertError(Exception):
    pass


# ---------------------------------------------------------------- market & symbols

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


def infer_market(sym, explicit="auto"):
    if explicit and explicit != "auto":
        m = str(explicit).lower()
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


def fmt_price(x, cur="INR"):
    cs = cur_sym(cur)
    val = float(x)
    if 0 < abs(val) < 1:
        return "%s%.4f" % (cs, val)
    return "%s%.2f" % (cs, val)


# ---------------------------------------------------------------- time

def _nth_sunday(year, month, n):
    d = datetime.date(year, month, 1)
    d += datetime.timedelta(days=(6 - d.weekday()) % 7)
    return d + datetime.timedelta(weeks=n - 1)


def eastern_offset(utc):
    """Hours from UTC for New York: -4 in daylight time, -5 otherwise.
    DST runs from 2:00 a.m. on the second Sunday of March to 2:00 a.m. on the
    first Sunday of November (US rule since 2007)."""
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


def parse_now(text, market="india"):
    """ISO time -> naive UTC. A time without an offset is taken as market time."""
    if not text:
        return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0, tzinfo=None)
    t = text.strip().replace("Z", "+00:00")
    try:
        dt = datetime.datetime.fromisoformat(t)
    except ValueError:
        raise AlertError("--now wants a time like \"2026-10-19 09:45\" (IST) or ...Z (UTC)")
    if dt.tzinfo is None:
        return market_to_utc(dt, market)
    return (dt - dt.utcoffset()).replace(tzinfo=None)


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
        return datetime.time(0, 0), datetime.time(23, 59, 59)
    if market == "us":
        return US_OPEN, (EARLY if d.isoformat() in NYSE_EARLY_CLOSE else US_CLOSE)
    return OPEN, CLOSE


def market_status(now_utc, market="india"):
    local = to_market_time(now_utc, market)
    d = local.date()
    tzn = {"india": "IST", "crypto": "UTC", "us": "New York"}.get(market, "IST")
    ex = {"india": "NSE/BSE", "crypto": "Crypto", "us": "NYSE"}.get(market, "NSE/BSE")
    ok, reason = trading_day(d, market)
    st = {"market": market, "exchange": ex, "timezone": tzn,
          "now_local": local.strftime("%Y-%m-%d %H:%M"),
          "now_new_york": to_eastern(now_utc).strftime("%Y-%m-%d %H:%M"),
          "date": d.isoformat(), "weekday": local.strftime("%A"),
          "calendar_known": True if market == "crypto" else (d.year in CALENDAR_YEARS),
          "open": False, "reason": reason,
          "early_close": NYSE_EARLY_CLOSE.get(d.isoformat()) if market == "us" else None}
    s = session(d, market)
    if market == "crypto":
        st.update(open=True, reason="24/7 continuous session", opens="00:00", closes="23:59")
        return st
    if s:
        o, c = s
        st["opens"], st["closes"] = o.strftime("%H:%M"), c.strftime("%H:%M")
        if o <= local.time() < c:
            st["open"] = True
            st["reason"] = "regular session"
        elif local.time() < o:
            st["reason"] = "before the open"
        else:
            st["reason"] = "after the close"
    nd = d if (s and local.time() < s[0]) else d + datetime.timedelta(days=1)
    op_str = "09:30" if market == "us" else "09:15"
    for _ in range(15):
        if session(nd, market):
            st["next_open"] = "%s %s" % (nd.isoformat(), op_str)
            break
        nd += datetime.timedelta(days=1)
    return st


# ---------------------------------------------------------------- quotes

def yahoo_symbol(sym):
    s = normalize_symbol(sym)
    if s.endswith((".NS", ".BO")) or s.startswith("^") or "-" in s:
        return s
    return s.replace(".", "-")


def stooq_url(sym):
    return "https://stooq.com/q/l/?s=%s.us&f=sd2t2ohlcv&h&e=csv" % sym.lower().replace(".", "-")


def yahoo_url(sym, host=YAHOO_HOSTS[0]):
    return "https://%s/v8/finance/chart/%s?range=1d&interval=1d" % (host, yahoo_symbol(sym))


def parse_stooq(text, sym):
    """Symbol,Date,Time,Open,High,Low,Close,Volume -> quote. N/D means no data."""
    rows = list(csv.DictReader(io.StringIO(text.strip())))
    if not rows:
        raise AlertError("Stooq returned no rows for %s" % sym)
    r = {k.strip().lower(): (v or "").strip() for k, v in rows[0].items() if k}
    close = r.get("close", "")
    if not close or close.upper() == "N/D":
        raise AlertError("Stooq has no data for %s (check the ticker)" % sym)

    def f(k):
        v = r.get(k, "")
        try:
            return float(v)
        except ValueError:
            return None
    return {"symbol": sym.upper(), "price": float(close), "open": f("open"), "high": f("high"),
            "low": f("low"), "prev_close": None, "time": ("%s %s" % (r.get("date", ""), r.get("time", ""))).strip(),
            "source": "stooq"}


def parse_yahoo(text, sym):
    try:
        data = json.loads(text)
        res = data["chart"]["result"]
    except (ValueError, KeyError, TypeError):
        raise AlertError("Yahoo returned something unexpected for %s" % sym)
    if not res:
        err = (data.get("chart") or {}).get("error") or {}
        raise AlertError("Yahoo has no data for %s: %s" % (sym, err.get("description", "unknown ticker")))
    m = res[0].get("meta", {})
    price = m.get("regularMarketPrice")
    if price is None:
        raise AlertError("Yahoo has no price for %s" % sym)
    t = m.get("regularMarketTime")
    when = (datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            if t else "")
    q = (res[0].get("indicators", {}).get("quote") or [{}])[0]
    opens = [x for x in (q.get("open") or []) if x is not None]
    return {"symbol": sym.upper(), "price": float(price), "open": opens[0] if opens else None,
            "high": m.get("regularMarketDayHigh"), "low": m.get("regularMarketDayLow"),
            "prev_close": m.get("previousClose") or m.get("chartPreviousClose"), "time": when,
            "currency": m.get("currency"), "source": "yahoo"}


def _crypto_pair_candidates(sym):
    s = str(sym or "").strip().upper()
    base = s.split("-")[0]
    quote = s.split("-")[1] if "-" in s else "USD"
    return s, base, quote


def parse_binance(text, sym):
    try:
        d = json.loads(text)
        price = d.get("lastPrice")
        if price is None:
            raise ValueError("missing lastPrice")
    except (ValueError, TypeError):
        raise AlertError("Binance returned something unexpected for %s" % sym)
    t_ms = d.get("closeTime")
    when = (datetime.datetime.fromtimestamp(int(t_ms) / 1000.0, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            if t_ms else "")
    def _fl(k):
        v = d.get(k)
        try:
            return float(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            return None
    return {"symbol": sym.upper(), "price": float(price), "open": _fl("openPrice"),
            "high": _fl("highPrice"), "low": _fl("lowPrice"), "prev_close": _fl("prevClosePrice"),
            "time": when, "currency": "USD", "source": "binance"}


def parse_delta(text, sym):
    try:
        doc = json.loads(text)
        d = doc.get("result") if isinstance(doc, dict) else doc
        if not isinstance(d, dict):
            raise ValueError("missing result")
        price = d.get("close") or d.get("mark_price") or d.get("spot_price")
        if price is None:
            raise ValueError("missing close")
    except (ValueError, TypeError):
        raise AlertError("Delta Exchange returned something unexpected for %s" % sym)
    t_raw = str(d.get("time") or "")
    when = t_raw[:19] + "Z" if len(t_raw) >= 19 and "T" in t_raw else ""
    def _fl(k):
        v = d.get(k)
        try:
            return float(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            return None
    return {"symbol": sym.upper(), "price": float(price), "open": _fl("open"),
            "high": _fl("high"), "low": _fl("low"), "prev_close": _fl("open"),
            "time": when, "currency": "USD", "source": "delta"}


def parse_coinbase(text, sym):
    try:
        d = json.loads(text)
        price = d.get("price")
        if price is None:
            raise ValueError("missing price")
    except (ValueError, TypeError):
        raise AlertError("Coinbase returned something unexpected for %s" % sym)
    t_raw = str(d.get("time") or "")
    when = t_raw[:19] + "Z" if len(t_raw) >= 19 and "T" in t_raw else ""
    return {"symbol": sym.upper(), "price": float(price), "open": None,
            "high": None, "low": None, "prev_close": None,
            "time": when, "currency": "USD", "source": "coinbase"}


_urlopen = urllib.request.urlopen   # tests swap these two
_sleep = time.sleep


def _get(url, timeout=20):
    """(HTTP status, body). A network failure is an AlertError."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    try:
        with _urlopen(req, timeout=timeout) as r:
            return 200, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", "replace")
        except Exception:
            body = ""
        finally:
            try:
                e.close()
            except Exception:
                pass
        return e.code, body
    except urllib.error.URLError as e:
        raise AlertError("could not reach %s: %s" % (url.split("/")[2], e.reason))


def fetch(url, timeout=20):
    code, text = _get(url, timeout)
    if code != 200:
        raise AlertError("%s answered HTTP %d" % (url.split("?")[0], code))
    return text


def fetch_yahoo(sym, timeout=20):
    """query2 first. A 429 waits BACKOFF seconds and tries once more; a 429 or a 5xx
    after that moves on to query1. A 404 comes back as Yahoo's own error JSON."""
    last = None
    for host in YAHOO_HOSTS:
        url = yahoo_url(sym, host)
        code, text = _get(url, timeout)
        if code == 429:
            _sleep(BACKOFF)
            code, text = _get(url, timeout)
        if code == 200:
            return text
        if code == 404 and text.strip().startswith("{"):
            return text
        last = (url, code)
        if code != 429 and code < 500:
            break
    raise AlertError("%s answered HTTP %d" % (last[0].split("?")[0], last[1]))


def fetch_binance_quote(sym, timeout=12):
    _, base, quote = _crypto_pair_candidates(sym)
    q = "USDT" if quote in ("USD", "USDT") else quote
    url = BINANCE_TICKER_URL % urllib.parse.quote(base + q)
    return parse_binance(fetch(url, timeout=timeout), sym)


def fetch_delta_quote(sym, timeout=12):
    _, base, quote = _crypto_pair_candidates(sym)
    q = "USD" if quote in ("USD", "USDT") else quote
    last = None
    for host in DELTA_HOSTS:
        try:
            url = host + (DELTA_TICKER_PATH % urllib.parse.quote(base + q))
            return parse_delta(fetch(url, timeout=timeout), sym)
        except AlertError as e:
            last = e
    raise last or AlertError("Delta Exchange unavailable for %s" % sym)


def fetch_coinbase_quote(sym, timeout=12):
    _, base, quote = _crypto_pair_candidates(sym)
    pair = "%s-%s" % (base, "USD" if quote in ("USD", "USDT") else quote)
    url = COINBASE_TICKER_URL % urllib.parse.quote(pair)
    return parse_coinbase(fetch(url, timeout=timeout), sym)


def fetch_auto_quote(sym):
    mkt = infer_market(sym)
    if mkt == "crypto":
        errs = []
        for fn in (fetch_binance_quote, fetch_delta_quote, fetch_coinbase_quote):
            try:
                return fn(sym)
            except AlertError as e:
                errs.append(str(e))
        try:
            return parse_yahoo(fetch_yahoo(sym), sym)
        except AlertError as e:
            errs.append(str(e))
        raise AlertError("%s: %s" % (sym, "; ".join(errs)))
    try:
        return parse_yahoo(fetch_yahoo(sym), sym)
    except AlertError as ye:
        if mkt == "us":
            try:
                return parse_stooq(fetch(stooq_url(sym)), sym)
            except AlertError:
                pass
        raise ye


def _offline_text(folder, source, sym):
    src = "yahoo" if source == "auto" else source
    ext = "csv" if src == "stooq" else "json"
    base = os.path.join(folder, "%s-%s.%s" % (src, sym, ext))
    if os.path.exists(base):
        with open(base, encoding="utf-8") as fh:
            return fh.read()
    if os.path.exists(base + ".gz"):
        with gzip.open(base + ".gz", "rt", encoding="utf-8") as fh:
            return fh.read()
    raise AlertError("no offline quote file %s" % base)


def get_quotes(symbols, source="yahoo", offline=None, pause=PAUSE):
    """{SYM: quote} and [errors]. One request per ticker, with a pause between."""
    quotes, errors = {}, []
    for i, sym in enumerate(symbols):
        sym = sym.upper()
        try:
            if offline:
                text = _offline_text(offline, source, sym)
                if source == "stooq":
                    quotes[sym] = parse_stooq(text, sym)
                elif source == "binance":
                    quotes[sym] = parse_binance(text, sym)
                elif source == "delta":
                    quotes[sym] = parse_delta(text, sym)
                elif source == "coinbase":
                    quotes[sym] = parse_coinbase(text, sym)
                else:
                    quotes[sym] = parse_yahoo(text, sym)
            else:
                if i and pause:
                    _sleep(pause)
                if source == "auto":
                    quotes[sym] = fetch_auto_quote(sym)
                elif source == "binance":
                    quotes[sym] = fetch_binance_quote(sym)
                elif source == "delta":
                    quotes[sym] = fetch_delta_quote(sym)
                elif source == "coinbase":
                    quotes[sym] = fetch_coinbase_quote(sym)
                elif source == "stooq":
                    quotes[sym] = parse_stooq(fetch(stooq_url(sym)), sym)
                else:
                    quotes[sym] = parse_yahoo(fetch_yahoo(sym), sym)
        except AlertError as e:
            errors.append(str(e))
    return quotes, errors


def write_prices(path, quotes, now_utc, source):
    old = {}
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                old = json.load(fh)
        except (ValueError, OSError):
            old = {}
    prices = dict(old.get("prices", {}))
    detail = dict(old.get("detail", {}))
    stamp = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    for s, q in quotes.items():
        prices[s] = q["price"]
        detail[s] = {"prev_close": q.get("prev_close"), "time": q.get("time"), "source": q.get("source"),
                     "fetched": stamp}
    doc = {"as_of": stamp, "source": source,
           "note": ("Delayed quotes for alerts and sizing checks. Your broker's price is the one that fills. "
                    "detail.fetched is when each price was read."),
           "prices": prices, "detail": detail}
    _write(path, doc)
    return doc


def _write(path, doc):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def _read(path, default):
    if not path or not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except ValueError as e:
        raise AlertError("%s is not valid JSON: %s" % (path, e))


# ---------------------------------------------------------------- rules

PRICE_TYPES = {"above", "below", "stop", "target", "pct_move", "opening_bell", "time"}
NO_QUOTE = {"opening_bell", "time"}


def _hhmm(text):
    m = HHMM.match(str(text or "").strip())
    if not m:
        return None
    return datetime.time(int(m.group(1)), int(m.group(2)))


def validate(rule):
    t = rule.get("type")
    if t not in PRICE_TYPES:
        raise AlertError("rule %s: unknown type %r" % (rule.get("id"), t))
    if t not in NO_QUOTE and not rule.get("symbol"):
        raise AlertError("rule %s needs a symbol" % rule.get("id"))
    if t in ("above", "below", "stop", "target") and not isinstance(rule.get("price"), (int, float)):
        raise AlertError("rule %s needs a numeric price" % rule.get("id"))
    if t == "pct_move" and not isinstance(rule.get("pct"), (int, float)):
        raise AlertError("rule %s needs a numeric pct" % rule.get("id"))
    if t == "time" and _hhmm(rule.get("at")) is None:
        raise AlertError("rule %s needs \"at\" as a New York time like \"15:55\"" % rule.get("id"))
    if rule.get("date") and not re.match(r"^\d{4}-\d{2}-\d{2}$", str(rule["date"])):
        raise AlertError("rule %s: date must be YYYY-MM-DD" % rule.get("id"))


def active(rule, today):
    """A rule with a "date" is watched on that New York date only."""
    return not rule.get("date") or str(rule["date"]) == today


def _rang_today(stamp, today, market="india"):
    """Did a rule that rang at this UTC stamp ring on this market date?"""
    if not stamp:
        return False
    try:
        utc = datetime.datetime.strptime(stamp[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return stamp[:10] == today
    return to_market_time(utc, market).date().isoformat() == today


def ring_time(rule, status):
    """The time a time rule rings today, moved 3 hours earlier on an early close if "before_close"."""
    at = _hhmm(rule.get("at"))
    if rule.get("before_close") and status.get("early_close"):
        at = (datetime.datetime.combine(datetime.date(2000, 1, 1), at) - datetime.timedelta(hours=3)).time()
    return at


def evaluate(rules, quotes, status, state, now_utc):
    """Pure function. Returns (rings, new_state). Each ring: {id, symbol, message}."""
    state = json.loads(json.dumps(state or {}))
    rung = state.setdefault("rung", {})
    mkt = status.get("market", "india")
    tzn = status.get("timezone", "IST")
    ex = status.get("exchange", "NSE/BSE")
    today = status["date"]
    local = to_market_time(now_utc, mkt)
    stamp = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    rings = []
    for r in rules:
        validate(r)
        rid = r.get("id") or "%s-%s" % (r.get("symbol", "market"), r["type"])
        if not active(r, today):
            continue
        typ = {"stop": "below", "target": "above"}.get(r["type"], r["type"])
        if typ == "opening_bell":
            if status["open"] and not _rang_today(rung.get(rid), today, mkt):
                rings.append({"id": rid, "symbol": "", "message": "Opening bell: the %s is open (%s %s)%s."
                              % (ex, status["now_local"], tzn,
                                 (", early close at 1:00 p.m. today, " + status["early_close"])
                                 if status.get("early_close") else "")})
                rung[rid] = stamp
            continue
        if typ == "time":
            at = ring_time(r, status)
            if status.get("opens") and local.time() >= at and not _rang_today(rung.get(rid), today, mkt):
                label = r.get("label") or "time alert"
                msg = "%s%s: it is %s %s (set for %s)" % (label[:1].upper(), label[1:],
                                                          local.strftime("%H:%M"), tzn, at.strftime("%H:%M"))
                msg += (", the market closes at %s." % status["closes"]) if status["open"] else \
                    ", the market has closed."
                sym = str(r.get("symbol") or "").upper()
                if sym:
                    msg += (" If %s is still open, close it: trader-broker flatten --symbol %s builds the sell "
                            "ticket, then trader-risk and your yes." % (sym, sym))
                rings.append({"id": rid, "symbol": sym, "message": msg})
                rung[rid] = stamp
            continue
        sym = r["symbol"].upper()
        q = quotes.get(sym)
        if not q:
            continue
        cur = q.get("currency") or currency_of(sym, infer_market(sym))
        p = q["price"]
        if typ in ("above", "below"):
            hit = p >= r["price"] if typ == "above" else p <= r["price"]
            if hit and rid not in rung:
                word = "at or above" if typ == "above" else "at or below"
                label = {"stop": "stop", "target": "target"}.get(r["type"], "alert level")
                rings.append({"id": rid, "symbol": sym, "message": "%s %s %s: %s your %s %s%s."
                              % (sym, "is" if status["open"] else "last", fmt_price(p, cur), word, label,
                                 fmt_price(r["price"], cur), (" (" + r["note"] + ")") if r.get("note") else "")})
                rung[rid] = stamp
            elif not hit and rid in rung and r.get("rearm"):
                del rung[rid]
        elif typ == "pct_move":
            ref = r.get("ref") or q.get("prev_close") or q.get("open")
            if not ref:
                continue
            move = 100.0 * (p / float(ref) - 1)
            want = r.get("direction")
            hit = abs(move) >= r["pct"] and (not want or (want == "up") == (move > 0))
            if hit and not _rang_today(rung.get(rid), today, mkt):
                rings.append({"id": rid, "symbol": sym, "message": "%s moved %+.2f%% to %s (from %s)."
                              % (sym, move, fmt_price(p, cur), fmt_price(float(ref), cur))})
                rung[rid] = stamp
    state["last_check"] = stamp
    return rings, state


def _n(x):
    x = float(x)
    return str(int(x)) if x == int(x) else "%.2f" % x


def rules_from_plan(plan, cfg_flat_by=None):
    """trader/plan.json -> a stop alert, a target alert and a flat-by-close time alert, for the plan's day."""
    if not isinstance(plan, dict) or not plan.get("symbol"):
        raise AlertError("the plan has no symbol (run trader-exit first)")
    sym = str(plan["symbol"]).upper()
    out = []
    for key, typ, word in (("stop", "stop", "plan stop"), ("target", "target", "plan target")):
        v = plan.get(key)
        if not isinstance(v, (int, float)) or v <= 0:
            raise AlertError("the plan has no %s (run trader-exit)" % key)
        label = plan.get("%s_label" % key)
        out.append({"id": "%s-plan-%s" % (sym.lower(), key), "symbol": sym, "type": typ, "price": float(v),
                    "note": word + (": " + label if label else "")})
    mkt = plan.get("market") or infer_market(sym)
    flat = plan.get("flat_by")
    if flat is None and "flat_by" not in plan:
        flat = cfg_flat_by or ("23:55" if mkt == "crypto" else ("15:55" if mkt == "us" else "15:20"))
    if flat is not None:
        if _hhmm(flat) is None:
            raise AlertError("the plan's flat_by %r is not a time like 15:20" % flat)
        out.append({"id": "%s-flat-by" % sym.lower(), "symbol": sym, "type": "time", "at": flat,
                    "label": "flat by close", "before_close": True})
    if plan.get("date"):
        for r in out:
            r["date"] = str(plan["date"])
    return out


# ---------------------------------------------------------------- commands

def holdings(a):
    syms = []
    pf = _read(a.portfolio, {})
    for p in pf.get("positions", []) if isinstance(pf, dict) else []:
        syms.append(str(p.get("ticker") or p.get("symbol") or "").upper())
    plan = _read(a.plan, {})
    if isinstance(plan, dict) and plan.get("symbol"):
        syms.append(str(plan["symbol"]).upper())
    return [s for s in syms if s]


def _dedupe(items):
    out = []
    for s in items:
        if s and s not in out:
            out.append(s)
    return out


def cmd_clock(a):
    mkt = infer_market("", getattr(a, "market", "india"))
    st = market_status(parse_now(a.now, mkt), mkt)
    if a.json:
        print(json.dumps(st, indent=2))
    else:
        print("%s %s (%s): %s %s, %s." % (st["timezone"], st["now_local"], st["weekday"], st["exchange"],
                                          "OPEN" if st["open"] else "closed", st["reason"]))
        if st.get("opens"):
            print("Today's session: %s to %s%s." % (st["opens"], st["closes"],
                                                    (" (early close: %s)" % st["early_close"]) if st.get("early_close") else ""))
        if not st["open"] and st.get("next_open"):
            print("Next open: %s %s." % (st["next_open"], st["timezone"]))
        if not st["calendar_known"]:
            site = "nyse.com" if mkt == "us" else "nseindia.com"
            print("Holiday list covers %s only: check %s for this date." % (" and ".join(map(str, CALENDAR_YEARS)), site))
    return 0 if st["open"] else 1


def cmd_quote(a):
    mkt_arg = getattr(a, "market", "auto")
    syms = _dedupe([normalize_symbol(s, mkt_arg) for s in a.symbols] + (holdings(a) if a.holdings else []))
    if not syms:
        raise AlertError("which tickers? alerts.py quote RELIANCE.NS BTC-USD, or --holdings")
    mkt = infer_market(syms[0], mkt_arg)
    now = parse_now(a.now, mkt)
    quotes, errors = get_quotes(syms, a.source, a.offline)
    if a.write and quotes:
        write_prices(a.write, quotes, now, a.source)
    if a.json:
        print(json.dumps({"quotes": quotes, "errors": errors}, indent=2))
    else:
        for s in syms:
            q = quotes.get(s)
            if q:
                cur = q.get("currency") or currency_of(s, infer_market(s, mkt_arg))
                chg = ""
                if q.get("prev_close"):
                    chg = " (%+.2f%% vs prev close %s)" % (
                        100.0 * (q["price"] / q["prev_close"] - 1), fmt_price(q["prev_close"], cur))
                print("%-14s %s%s  %s  [%s]" % (s, fmt_price(q["price"], cur), chg, q.get("time", ""), q["source"]))
        for e in errors:
            print("error: " + e)
        if a.write and quotes:
            print("Wrote %d price(s) to %s." % (len(quotes), a.write))
        print("Quotes are free, delayed and unofficial: for alerts only. Your broker's price is the one that fills.")
    return 0 if quotes else 1


def cmd_check(a):
    doc = _read(a.rules, None)
    if not doc or not doc.get("rules"):
        raise AlertError("no rules in %s: add some with alerts.py add --from-plan" % a.rules)
    rules = doc["rules"]
    mkt_arg = getattr(a, "market", "auto")
    syms_all = [str(r.get("symbol", "")).upper() for r in rules if r.get("symbol")]
    mkt = infer_market(syms_all[0] if syms_all else "", mkt_arg)
    now = parse_now(a.now, mkt)
    status = market_status(now, mkt)
    watched = [r for r in rules if active(r, status["date"])]
    syms = _dedupe([str(r.get("symbol", "")).upper() for r in watched if r.get("type") not in NO_QUOTE])
    quotes, errors = (get_quotes(syms, a.source, a.offline) if syms else ({}, []))
    state = _read(a.state, {})
    rings, state = evaluate(rules, quotes, status, state, now)
    if not a.no_write:
        _write(a.state, state)
        if quotes:
            write_prices(a.prices_out, quotes, now, a.source)
    if a.json:
        print(json.dumps({"market": status, "rings": rings, "errors": errors,
                          "quotes": {s: q["price"] for s, q in quotes.items()}}, indent=2))
    else:
        print("%s %s (%s %s, %s)." % (status["exchange"], "OPEN" if status["open"] else "closed",
                                      status["now_local"], status["timezone"], status["reason"]))
        for r in rings:
            print("ALERT " + r["message"])
        if not rings:
            print("Nothing hit. %d rule(s) watched today%s." % (
                len(watched), (", " + ", ".join("%s %s" % (s, fmt_price(quotes[s]["price"], quotes[s].get("currency") or currency_of(s))) for s in syms if s in quotes))
                if quotes else ""))
        for e in errors:
            print("error: " + e)
        if rings:
            print("An alert is information, not an order. Check your broker position and record any fill "
                  "(ticket.py fill). To close a position yourself: ticket.py flatten, then trader-risk and your yes.")
    return 0 if rings else 1


def cmd_add(a):
    doc = _read(a.rules, {"rules": []})
    doc.setdefault("rules", [])
    if a.from_plan:
        plan = _read(a.plan, None)
        if plan is None:
            raise AlertError("no plan at %s (run trader-exit first)" % a.plan)
        cfg = _read(a.config, {}) if a.config else {}
        new = rules_from_plan(plan, (cfg or {}).get("flat_by"))
        ids = {r["id"] for r in new}
        doc["rules"] = [r for r in doc["rules"] if r.get("id") not in ids] + new
        state = _read(a.state, {})
        if state.get("rung"):
            for i in ids:
                state["rung"].pop(i, None)
            _write(a.state, state)
        _write(a.rules, doc)
        for r in new:
            print("Added %s: %s" % (r["id"], json.dumps(r)))
        print("Run alerts.py check every few minutes while the trade is open (a scheduled task or /loop). "
              "Free quotes are delayed; the broker's bracket orders are what actually stop you out.")
        return 0
    if a.opening_bell:
        rule = {"id": a.id or "opening-bell", "type": "opening_bell"}
    elif a.at:
        if _hhmm(a.at) is None:
            raise AlertError("--at wants a New York time like 15:55")
        rule = {"id": a.id or ("time-%s" % a.at.replace(":", "")), "type": "time", "at": a.at,
                "label": a.label or "time alert"}
        if a.symbol:
            rule["symbol"] = a.symbol.upper()
        if a.before_close:
            rule["before_close"] = True
    else:
        if not a.symbol:
            raise AlertError("--symbol is required (or --from-plan, --at, --opening-bell)")
        sym = normalize_symbol(a.symbol)
        if a.above is not None:
            rule = {"type": "above", "price": a.above}
        elif a.below is not None:
            rule = {"type": "below", "price": a.below}
        elif a.stop is not None:
            rule = {"type": "stop", "price": a.stop}
        elif a.target is not None:
            rule = {"type": "target", "price": a.target}
        elif a.pct is not None:
            rule = {"type": "pct_move", "pct": a.pct}
            if a.direction:
                rule["direction"] = a.direction
        else:
            raise AlertError("give one of --above, --below, --stop, --target or --pct")
        val = rule.get("price", rule.get("pct"))
        rule = dict({"id": a.id or ("%s-%s-%s" % (sym.lower(), rule["type"], _n(val)))}, symbol=sym, **rule)
        if a.rearm:
            rule["rearm"] = True
        if a.note:
            rule["note"] = a.note
    if a.date:
        rule["date"] = a.date
    validate(rule)
    if any(r.get("id") == rule["id"] for r in doc["rules"]):
        raise AlertError("a rule with id %s already exists" % rule["id"])
    doc["rules"].append(rule)
    _write(a.rules, doc)
    print("Added %s: %s" % (rule["id"], json.dumps(rule)))
    return 0


def cmd_list(a):
    doc = _read(a.rules, {"rules": []})
    state = _read(a.state, {})
    if not doc.get("rules"):
        print("No rules yet.")
        return 1
    for r in doc["rules"]:
        rid = r.get("id")
        rung = state.get("rung", {}).get(rid)
        print("%-24s %s%s" % (rid, json.dumps({k: v for k, v in r.items() if k != "id"}),
                              ("  (rang %s)" % rung) if rung else ""))
    return 0


def cmd_reset(a):
    state = _read(a.state, {})
    if a.id not in state.get("rung", {}):
        print("%s has not rung (nothing to reset)." % a.id)
        return 1
    del state["rung"][a.id]
    _write(a.state, state)
    print("Re-armed %s." % a.id)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Price alerts and the NYSE clock (trader-alerts).")
    sub = ap.add_subparsers(dest="cmd")

    def net(p):
        p.add_argument("--market", default="auto", choices=["auto", "india", "nse", "bse", "crypto", "us"])
        p.add_argument("--source", default="auto",
                       choices=["auto", "yahoo", "stooq", "binance", "delta", "coinbase"])
        p.add_argument("--offline", metavar="DIR", help="read <source>-<TICKER>.json|csv files, no network")
        p.add_argument("--now", help="pretend it is this time (no offset = market time)")
        p.add_argument("--json", action="store_true")

    p = sub.add_parser("clock", help="is the market open?")
    p.add_argument("--market", default="us", choices=["us", "india", "nse", "bse", "crypto"])
    p.add_argument("--now")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("quote", help="latest delayed quotes")
    net(p)
    p.add_argument("symbols", nargs="*")
    p.add_argument("--holdings", action="store_true", help="add tickers from your portfolio and plan")
    p.add_argument("--portfolio", default="trader/portfolio.json")
    p.add_argument("--plan", default="trader/plan.json")
    p.add_argument("--write", nargs="?", const="trader/prices.json", metavar="PATH",
                   help="save to prices.json (default trader/prices.json)")
    p = sub.add_parser("check", help="check every rule, ring what hit")
    net(p)
    p.add_argument("--rules", default="trader/alerts.json")
    p.add_argument("--state", default="trader/state/alerts.json")
    p.add_argument("--prices-out", default="trader/prices.json")
    p.add_argument("--no-write", action="store_true")
    p = sub.add_parser("add", help="add a rule")
    p.add_argument("--rules", default="trader/alerts.json")
    p.add_argument("--state", default="trader/state/alerts.json")
    p.add_argument("--symbol")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--above", type=float)
    g.add_argument("--below", type=float)
    g.add_argument("--stop", type=float)
    g.add_argument("--target", type=float)
    g.add_argument("--pct", type=float)
    g.add_argument("--opening-bell", action="store_true")
    g.add_argument("--at", metavar="HH:MM", help="a time alert, New York time")
    g.add_argument("--from-plan", action="store_true", help="stop, target and flat-by-close from the plan")
    p.add_argument("--plan", default="trader/plan.json")
    p.add_argument("--config", default="trader/config.json", help="flat_by when the plan has none")
    p.add_argument("--label", help="what a time alert says, e.g. \"flat by close\"")
    p.add_argument("--before-close", action="store_true",
                   help="a time alert that moves 3 hours earlier on a 1:00 p.m. early close")
    p.add_argument("--date", help="watch this rule on this New York date only (YYYY-MM-DD)")
    p.add_argument("--direction", choices=["up", "down"])
    p.add_argument("--rearm", action="store_true")
    p.add_argument("--note")
    p.add_argument("--id")
    p = sub.add_parser("list", help="list the rules")
    p.add_argument("--rules", default="trader/alerts.json")
    p.add_argument("--state", default="trader/state/alerts.json")
    p = sub.add_parser("reset", help="re-arm a rule that rang")
    p.add_argument("id")
    p.add_argument("--state", default="trader/state/alerts.json")
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    try:
        return {"clock": cmd_clock, "quote": cmd_quote, "check": cmd_check, "add": cmd_add,
                "list": cmd_list, "reset": cmd_reset}[a.cmd](a)
    except AlertError as e:
        print("alerts.py: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
