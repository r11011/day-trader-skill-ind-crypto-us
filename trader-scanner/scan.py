#!/usr/bin/env python3
"""Chart Scanner for trader-scanner: scan Indian (NSE/BSE) & Crypto charts for setups. Standard library only.

    python3 scan.py universe                                  # NSE/Nifty50 + BSE/Sensex + Crypto -> trader/universe.txt
    python3 scan.py universe --market nifty50                 # Nifty 50 (.NS) only
    python3 scan.py universe --market sensex                  # BSE Sensex (.BO) only
    python3 scan.py universe --market crypto                  # BTC, ETH, SOL, BNB, XAUTUSD & major crypto
    python3 scan.py daily                                     # daily setups -> trader/watchlist.json
    python3 scan.py daily --symbols RELIANCE.NS,TCS.NS,BTC-USD,SOL-USD,ETH-USD,BNB-USD,XAUT-USD
    python3 scan.py orb --market india --at 09:45             # NSE/BSE opening-range breakouts (IST)
    python3 scan.py orb --market crypto --at 01:00            # Crypto 24/7 UTC opening-range breakouts
    python3 scan.py orb --offline wall5m.json.gz --market us --now "2026-10-19 10:15" --min-price 0

universe  Builds the symbol list for Indian stocks and/or Crypto:
            india / nse  Downloads NSE's EQUITY_L.csv (series EQ -> .NS), or
                         uses the built-in Nifty 50 list with --market nifty50
            bse / sensex Built-in BSE Sensex 30 (.BO) or offline BSE CSV
            crypto       BTC-USD, ETH-USD, SOL-USD, BNB-USD, XAUT-USD and liquid pairs
            us           Nasdaq Trader lists (nasdaqlisted.txt, otherlisted.txt)

daily     Scan of daily CLOSES (Yahoo spark: 20 symbols a request, 3 months of
          1-day bars, closes only). Setups, from closes only:
            breakout_20d     the last close is above every close of the 20 before it
            bull_flag        up more than 10 % over the 10 sessions before the
                             last 5, then the last 5 closes inside a 5 % range
            reclaim_ma20     closed under the 20-day average, then closed above it
            oversold         RSI 14 (Wilder) under 30
            oversold_bounce  RSI 14 was under 30 yesterday and today closed up
          Today's daily bar is dropped until the session's close.

orb       Opening-range breakouts, 5-minute bars.
          India (NSE/BSE): 09:15 to 15:30 IST (UTC+05:30), 15-min range 09:15-09:30.
          Crypto (24/7):   00:00 to 23:55 UTC, 15-min range 00:00-00:15.
          US (NYSE):       09:30 to 16:00 ET, 15-min range 09:30-09:45.

A scan is a list of charts that match a rule, not a list of stocks or coins to buy.
Exit code 0 when the scan found something, 1 when it did not or could not run.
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
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
YAHOO_HOSTS = ("https://query2.finance.yahoo.com", "https://query1.finance.yahoo.com")
NSE_EQUITY_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
BSE_EQUITY_URL = "https://api.bseindia.com/BseIndiaAPI/api/ListofScripData/w?Group=&Scripcode=&industry=&segment=Equity&status=Active"
NASDAQ_FILES = ("nasdaqlisted.txt", "otherlisted.txt")
NASDAQ_URL = "https://www.nasdaqtrader.com/dynamic/SymDir/"
SPARK_MAX = 20      # Yahoo's spark answers 400 above 20 symbols
PAUSE = 0.3         # seconds between requests: be polite to free endpoints
BACKOFF = 5.0       # seconds to wait before the one retry after a 429
SLEEP = time.sleep  # tests swap this out
BAR_MIN = 5
MAX_CONFIRM = 200   # stage-2 v8 charts per orb scan, most traded first
MIN_DAILY_BARS = 30
DEFAULT_UNIVERSE = "trader/universe.txt"
NOTE = "A scan is a list of charts that match a rule, not a list of stocks to buy."

CRYPTO_ALIASES = {
    "BTC": "BTC-USD", "BTCUSD": "BTC-USD", "BTCUSDT": "BTC-USD",
    "ETH": "ETH-USD", "ETHUSD": "ETH-USD", "ETHUSDT": "ETH-USD",
    "SOL": "SOL-USD", "SOLANA": "SOL-USD", "SOLUSD": "SOL-USD", "SOLANAUSD": "SOL-USD", "SOLUSDT": "SOL-USD",
    "BNB": "BNB-USD", "BNBUSD": "BNB-USD", "BNBUSDT": "BNB-USD",
    "XAUT": "XAUT-USD", "XAUTUSD": "XAUT-USD", "XAUTUSDT": "XAUT-USD",
    "XRP": "XRP-USD", "XRPUSD": "XRP-USD",
    "ADA": "ADA-USD", "ADAUSD": "ADA-USD",
    "DOGE": "DOGE-USD", "DOGEUSD": "DOGE-USD",
    "AVAX": "AVAX-USD", "AVAXUSD": "AVAX-USD",
    "LINK": "LINK-USD", "LINKUSD": "LINK-USD",
    "SUI": "SUI-USD", "SUIUSD": "SUI-USD",
    "LTC": "LTC-USD", "LTCUSD": "LTC-USD",
}

INDIA_INDEX_ALIASES = {
    "NIFTY": "^NSEI", "NIFTY50": "^NSEI", "NIFTY_50": "^NSEI",
    "BANKNIFTY": "^NSEBANK", "NIFTYBANK": "^NSEBANK",
    "SENSEX": "^BSESN", "BSE30": "^BSESN",
}

NIFTY50_STOCKS = [
    ("ADANIENT.NS", "Adani Enterprises Ltd"), ("ADANIPORTS.NS", "Adani Ports and Special Economic Zone Ltd"),
    ("APOLLOHOSP.NS", "Apollo Hospitals Enterprise Ltd"), ("ASIANPAINT.NS", "Asian Paints Ltd"),
    ("AXISBANK.NS", "Axis Bank Ltd"), ("BAJAJ-AUTO.NS", "Bajaj Auto Ltd"),
    ("BAJFINANCE.NS", "Bajaj Finance Ltd"), ("BAJAJFINSV.NS", "Bajaj Finserv Ltd"),
    ("BEL.NS", "Bharat Electronics Ltd"), ("BHARTIARTL.NS", "Bharti Airtel Ltd"),
    ("CIPLA.NS", "Cipla Ltd"), ("COALINDIA.NS", "Coal India Ltd"),
    ("DRREDDY.NS", "Dr. Reddy's Laboratories Ltd"), ("EICHERMOT.NS", "Eicher Motors Ltd"),
    ("ETERNAL.NS", "Eternal Ltd"), ("GRASIM.NS", "Grasim Industries Ltd"),
    ("HCLTECH.NS", "HCL Technologies Ltd"), ("HDFCBANK.NS", "HDFC Bank Ltd"),
    ("HDFCLIFE.NS", "HDFC Life Insurance Company Ltd"), ("HEROMOTOCO.NS", "Hero MotoCorp Ltd"),
    ("HINDALCO.NS", "Hindalco Industries Ltd"), ("HINDUNILVR.NS", "Hindustan Unilever Ltd"),
    ("ICICIBANK.NS", "ICICI Bank Ltd"), ("INDUSINDBK.NS", "IndusInd Bank Ltd"),
    ("INFY.NS", "Infosys Ltd"), ("ITC.NS", "ITC Ltd"),
    ("JIOFIN.NS", "Jio Financial Services Ltd"), ("JSWSTEEL.NS", "JSW Steel Ltd"),
    ("KOTAKBANK.NS", "Kotak Mahindra Bank Ltd"), ("LT.NS", "Larsen & Toubro Ltd"),
    ("M&M.NS", "Mahindra & Mahindra Ltd"), ("MARUTI.NS", "Maruti Suzuki India Ltd"),
    ("NESTLEIND.NS", "Nestle India Ltd"), ("NTPC.NS", "NTPC Ltd"),
    ("ONGC.NS", "Oil and Natural Gas Corporation Ltd"), ("POWERGRID.NS", "Power Grid Corporation of India Ltd"),
    ("RELIANCE.NS", "Reliance Industries Ltd"), ("SBILIFE.NS", "SBI Life Insurance Company Ltd"),
    ("SBIN.NS", "State Bank of India"), ("SHRIRAMFIN.NS", "Shriram Finance Ltd"),
    ("SUNPHARMA.NS", "Sun Pharmaceutical Industries Ltd"), ("TATACONSUM.NS", "Tata Consumer Products Ltd"),
    ("TATAMOTORS.NS", "Tata Motors Ltd"), ("TATASTEEL.NS", "Tata Steel Ltd"),
    ("TCS.NS", "Tata Consultancy Services Ltd"), ("TECHM.NS", "Tech Mahindra Ltd"),
    ("TITAN.NS", "Titan Company Ltd"), ("TRENT.NS", "Trent Ltd"),
    ("ULTRACEMCO.NS", "UltraTech Cement Ltd"), ("WIPRO.NS", "Wipro Ltd"),
]

SENSEX_STOCKS = [
    ("ADANIPORTS.BO", "Adani Ports and Special Economic Zone Ltd"),
    ("ASIANPAINT.BO", "Asian Paints Ltd"), ("AXISBANK.BO", "Axis Bank Ltd"),
    ("BAJAJ-AUTO.BO", "Bajaj Auto Ltd"), ("BAJFINANCE.BO", "Bajaj Finance Ltd"),
    ("BAJAJFINSV.BO", "Bajaj Finserv Ltd"), ("BHARTIARTL.BO", "Bharti Airtel Ltd"),
    ("ETERNAL.BO", "Eternal Ltd"), ("HCLTECH.BO", "HCL Technologies Ltd"),
    ("HDFCBANK.BO", "HDFC Bank Ltd"), ("HINDUNILVR.BO", "Hindustan Unilever Ltd"),
    ("ICICIBANK.BO", "ICICI Bank Ltd"), ("INDUSINDBK.BO", "IndusInd Bank Ltd"),
    ("INFY.BO", "Infosys Ltd"), ("ITC.BO", "ITC Ltd"),
    ("JSWSTEEL.BO", "JSW Steel Ltd"), ("KOTAKBANK.BO", "Kotak Mahindra Bank Ltd"),
    ("LT.BO", "Larsen & Toubro Ltd"), ("M&M.BO", "Mahindra & Mahindra Ltd"),
    ("MARUTI.BO", "Maruti Suzuki India Ltd"), ("NESTLEIND.BO", "Nestle India Ltd"),
    ("NTPC.BO", "NTPC Ltd"), ("POWERGRID.BO", "Power Grid Corporation of India Ltd"),
    ("RELIANCE.BO", "Reliance Industries Ltd"), ("SBIN.BO", "State Bank of India"),
    ("SUNPHARMA.BO", "Sun Pharmaceutical Industries Ltd"), ("TATAMOTORS.BO", "Tata Motors Ltd"),
    ("TATASTEEL.BO", "Tata Steel Ltd"), ("TCS.BO", "Tata Consultancy Services Ltd"),
    ("TITAN.BO", "Titan Company Ltd"),
]

CRYPTO_PAIRS = [
    ("BTC-USD", "Bitcoin USD"),
    ("ETH-USD", "Ethereum USD"),
    ("SOL-USD", "Solana USD"),
    ("BNB-USD", "BNB USD"),
    ("XAUT-USD", "Tether Gold XAUTUSD"),
    ("XRP-USD", "XRP USD"),
    ("ADA-USD", "Cardano USD"),
    ("DOGE-USD", "Dogecoin USD"),
    ("AVAX-USD", "Avalanche USD"),
    ("LINK-USD", "Chainlink USD"),
    ("SUI-USD", "Sui USD"),
    ("LTC-USD", "Litecoin USD"),
    ("BTC-INR", "Bitcoin INR"),
    ("ETH-INR", "Ethereum INR"),
    ("SOL-INR", "Solana INR"),
]

INDIA_INDICES = [
    ("^NSEI", "Nifty 50 Index"),
    ("^NSEBANK", "Nifty Bank Index"),
    ("^BSESN", "BSE Sensex 30 Index"),
]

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
CRYPTO_CLOSE = datetime.time(23, 55)

SETUPS = [
    ("breakout_20d", "20-day closing-high breakout"),
    ("bull_flag", "bull flag"),
    ("reclaim_ma20", "reclaimed the 20-day average"),
    ("oversold", "oversold (RSI under 30)"),
    ("oversold_bounce", "oversold bounce"),
]
LABEL = dict(SETUPS)


class ScanError(Exception):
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


def infer_market(sym, explicit_market="auto"):
    if explicit_market and explicit_market != "auto":
        m = explicit_market.lower()
        if m in ("nse", "bse", "nifty50", "sensex", "india", "all"):
            return "india"
        if m == "crypto":
            return "crypto"
        if m == "us":
            return "us"
    s = str(sym or "").strip().upper()
    if s in CRYPTO_ALIASES or re.match(r"^[A-Z0-9]{2,10}-(USD|USDT|INR|EUR|BTC|ETH)$", s):
        return "crypto"
    if s in INDIA_INDEX_ALIASES or s in INDIA_KNOWN_BASES or s.endswith((".NS", ".BO")) or s.startswith(("^NSE", "^BSE", "^CNX")):
        return "india"
    if s:
        return "us"
    return "india"


def _call_parse_now(text, mkt):
    try:
        return parse_now(text, mkt)
    except TypeError:
        return parse_now(text)


def currency_of(sym, market="auto"):
    s = str(sym or "").strip().upper()
    if s.endswith((".NS", ".BO", "-INR")) or s.startswith(("^NSE", "^BSE", "^CNX")):
        return "INR"
    if infer_market(s, market) == "india":
        return "INR"
    return "USD"


def money(x, cur="INR"):
    sym = "\u20b9" if cur == "INR" else "$"
    val = float(x)
    if abs(val) > 0 and abs(val) < 1:
        return "%s%.4f" % (sym, val)
    return "%s%s" % (sym, "{:,.2f}".format(val))


def tz_label(market):
    return {"india": "IST", "crypto": "UTC", "us": "ET"}.get(market, "IST")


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


def ts_to_market(ts, market="india"):
    """Unix seconds -> naive market wall-clock time."""
    return to_market_time(datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=int(ts)), market)


def ts_to_eastern(ts):
    """Unix seconds -> naive New York time. Never uses the machine's time zone."""
    return to_eastern(datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=int(ts)))


def parse_now(text, market="india"):
    """ISO time -> naive UTC. A time without an offset is taken as market time."""
    if not text:
        return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0, tzinfo=None)
    t = text.strip().replace("Z", "+00:00")
    try:
        dt = datetime.datetime.fromisoformat(t)
    except ValueError:
        raise ScanError('--now wants a time like "2026-10-19 10:15" (%s) or ...Z (UTC)' % tz_label(market))
    if dt.tzinfo is None:
        return market_to_utc(dt, market)
    return (dt - dt.utcoffset()).replace(tzinfo=None)


def parse_hhmm(text, flag="--at"):
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", text or "")
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ScanError("%s wants a time like 10:15" % flag)
    return datetime.time(int(m.group(1)), int(m.group(2)))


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


def market_open_time(market="india"):
    if market == "crypto":
        return CRYPTO_OPEN
    if market == "us":
        return US_OPEN
    return OPEN


def clock_label(t):
    """datetime or time -> '10:15 AM'."""
    h = t.hour % 12 or 12
    return "%d:%02d %s" % (h, t.minute, "AM" if t.hour < 12 else "PM")


def day_label(d):
    return "%s %s" % (d.strftime("%a"), d.isoformat())


# ---------------------------------------------------------------- network

def http_get(url, timeout=20, headers=None):
    hdrs = {"User-Agent": UA, "Accept": "*/*"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def yahoo_get(path):
    """GET a Yahoo Finance path. query2 first, query1 on a 429 or 5xx, and one
    more round after BACKOFF seconds if a 429 was seen. 4xx other than 429 is final."""
    last = "no answer"
    for attempt in (0, 1):
        saw_429 = False
        for host in YAHOO_HOSTS:
            try:
                return http_get(host + path)
            except urllib.error.HTTPError as e:
                last = "HTTP %d" % e.code
                try:
                    body = e.read().decode("utf-8", "replace") if 400 <= e.code < 500 and e.code != 429 else ""
                except Exception:
                    body = ""
                finally:
                    e.close()
                if e.code == 429:
                    saw_429 = True
                    continue
                if e.code >= 500:
                    continue
                if body.strip().startswith("{"):
                    return body  # Yahoo's JSON error ("No data found"), parsed by the caller
                raise ScanError("Yahoo answered %s for %s" % (last, path.split("?")[0]))
            except (urllib.error.URLError, OSError) as e:
                last = str(getattr(e, "reason", e))
                continue
        if attempt == 0 and saw_429:
            SLEEP(BACKOFF)
            continue
        break
    raise ScanError("Yahoo answered %s for %s" % (last, path.split("?")[0]))


def to_yahoo(sym):
    s = normalize_symbol(sym)
    if s.endswith((".NS", ".BO")) or s.startswith("^") or "-" in s:
        return s
    return s.replace(".", "-")


def from_yahoo(ysym):
    s = str(ysym or "").upper()
    if s.endswith((".NS", ".BO")) or s.startswith("^"):
        return s
    if re.match(r"^[A-Z0-9]{2,10}-(USD|USDT|INR|EUR|BTC|ETH)$", s):
        return s
    return s.replace("-", ".")


def spark_path(symbols, rng, interval):
    return "/v7/finance/spark?symbols=%s&range=%s&interval=%s" % (
        ",".join(to_yahoo(s) for s in symbols), rng, interval)


def chart_path(sym, rng, interval):
    return "/v8/finance/chart/%s?range=%s&interval=%s" % (to_yahoo(sym), rng, interval)


# ---------------------------------------------------------------- parsing

def series_from_result(res):
    """A Yahoo chart result (v8 or one spark response) -> plain lists."""
    q = ((res.get("indicators") or {}).get("quote") or [{}])[0] or {}
    t = res.get("timestamp") or []
    n = len(t)

    def col(k):
        v = q.get(k)
        return list(v) + [None] * (n - len(v)) if isinstance(v, list) else None
    return {"t": list(t), "c": col("close") or [None] * n, "o": col("open"), "h": col("high"),
            "l": col("low"), "v": col("volume"), "meta": res.get("meta") or {}}


def parse_spark(text_or_doc, wanted=None):
    """Spark JSON -> {SYM: series}. Symbols Yahoo does not know are simply missing
    from the answer. `wanted` maps Yahoo symbols back to ours (BRK-B -> BRK.B)."""
    doc = json.loads(text_or_doc) if isinstance(text_or_doc, str) else text_or_doc
    sp = (doc or {}).get("spark") if isinstance(doc, dict) else None
    if not isinstance(sp, dict):
        raise ScanError("Yahoo's spark answer is not the shape this tool knows")
    err = sp.get("error")
    out = {}
    for item in sp.get("result") or []:
        resp = item.get("response") or []
        if not resp:
            continue
        ysym = item.get("symbol") or (resp[0].get("meta") or {}).get("symbol") or ""
        sym = (wanted or {}).get(ysym.upper(), from_yahoo(ysym))
        out[sym] = series_from_result(resp[0])
    if err and not out:
        raise ScanError("Yahoo spark: %s" % (err.get("description") or err.get("code") or err))
    return out


def parse_chart(text_or_doc, sym=""):
    """v8 chart JSON -> series. Raises ScanError for Yahoo's 'no data' answers."""
    try:
        doc = json.loads(text_or_doc) if isinstance(text_or_doc, str) else text_or_doc
        chart = doc["chart"]
    except (ValueError, KeyError, TypeError):
        raise ScanError("Yahoo returned something unexpected for %s" % sym)
    res = chart.get("result")
    if not res:
        err = chart.get("error") or {}
        raise ScanError("no data for %s: %s" % (sym, err.get("description", "unknown ticker")))
    return series_from_result(res[0])


def _read_maybe_gz(path):
    if path.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return fh.read()
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _stem(name):
    for ext in (".json.gz", ".json"):
        if name.endswith(ext):
            return name[:-len(ext)]
    return name


def _absorb(doc, name_hint, data, errors):
    """One parsed offline JSON doc -> data / errors."""
    if isinstance(doc, dict) and "spark" in doc:
        data.update(parse_spark(doc))
    elif isinstance(doc, dict) and "chart" in doc:
        sym = name_hint
        if not sym:
            try:
                sym = (doc["chart"].get("result") or [{}])[0]["meta"]["symbol"]
            except (AttributeError, KeyError, TypeError, IndexError):
                raise ScanError("an offline v8 chart without a symbol: name the file <TICKER>.json")
        sym = from_yahoo(sym)
        try:
            data[sym] = parse_chart(doc, sym)
        except ScanError as e:
            errors[sym] = str(e)
    elif isinstance(doc, dict):
        for k, v in doc.items():
            _absorb(v, k, data, errors)
    else:
        raise ScanError("offline file %s is not a spark answer, a v8 chart or a bundle" % name_hint)


def load_offline(path):
    """A folder of <T>.json(.gz) files or one file -> ({SYM: series}, {SYM: error})."""
    data, errors = {}, {}
    if os.path.isdir(path):
        names = sorted(f for f in os.listdir(path) if f.endswith((".json", ".json.gz")))
        if not names:
            raise ScanError("no .json files in %s" % path)
        for f in names:
            try:
                doc = json.loads(_read_maybe_gz(os.path.join(path, f)))
            except ValueError as e:
                raise ScanError("%s is not valid JSON: %s" % (f, e))
            if isinstance(doc, dict) and ("chart" in doc or "spark" in doc):
                _absorb(doc, "" if "spark" in doc else _stem(f), data, errors)
            else:
                _absorb(doc, "", data, errors)
    elif os.path.isfile(path):
        try:
            doc = json.loads(_read_maybe_gz(path))
        except ValueError as e:
            raise ScanError("%s is not valid JSON: %s" % (path, e))
        _absorb(doc, "", data, errors)
    else:
        raise ScanError("no offline file or folder at %s" % path)
    return data, errors


# ---------------------------------------------------------------- universe

TICKER = re.compile(r"^[A-Z]{1,5}$|^[A-Z]{1,4}\.[A-Z]$")
ALWAYS_OUT = [
    ("warrant", re.compile(r"\bwarrants?\b")),
    ("unit or right", re.compile(r"\b(units?|rights?),? (each|that|entitling)\b|(?<!the )\brights? to\b")),
    ("note", re.compile(r"\b(notes?|etns?|debentures?)\b")),
    ("coupon", re.compile(r"%")),
    ("depositary", re.compile(r"(?<!american )(?<!global )\bdepositary shares?\b")),
]
COMMON = re.compile(
    r"\bcommon (stock|shares?|units?)\b|\bord(inary)? shares?\b|\bshares? of beneficial interest\b"
    r"|\b(american|global) deposit[ao]ry\b|\bads[s]?\b|\badrs?\b"
    r"|\b(limited partnership|partnership|trust) units?\b|\bl\.?p\.? units?\b"
    r"|\bunits? (of|representing)\b.*\b(limited partner|partnership|beneficial interest|limited liability)")
SOFT_OUT = [
    ("unit", re.compile(r"\bunits?\b")),
    ("right", re.compile(r"\brights?\b")),
    ("bond", re.compile(r"\bbonds?\b")),
    ("preferred", re.compile(r"\bpreferred\b|\bpreference\b")),
]


def classify(row):
    """One symbol-directory row -> 'keep' or the rule that drops it."""
    sym = (row.get("Symbol") or row.get("ACT Symbol") or "").strip()
    if (row.get("Test Issue") or "").strip() != "N":
        return "test issue"
    if (row.get("ETF") or "").strip() != "N":
        return "ETF"
    if (row.get("NextShares") or "N").strip() != "N":
        return "NextShares"
    if not TICKER.match(sym):
        return "not a plain ticker"
    if re.search(r"\.[UWR]$", sym):
        return "unit / warrant / right suffix"
    name = " ".join((row.get("Security Name") or "").lower().split())
    for tag, rx in ALWAYS_OUT:
        if rx.search(name):
            return tag
    if COMMON.search(name):
        return "keep"
    for tag, rx in SOFT_OUT:
        if rx.search(name):
            return tag
    return "keep"


def parse_symdir(text):
    """Nasdaq Trader pipe file -> (rows, file_created). The last line is 'File Creation Time: ...'."""
    lines = [ln for ln in text.replace("\r", "").split("\n") if ln.strip()]
    if not lines or "|" not in lines[0]:
        raise ScanError("not a Nasdaq Trader symbol directory")
    hdr = [h.strip() for h in lines[0].split("|")]
    if "Security Name" not in hdr or not ({"Symbol", "ACT Symbol"} & set(hdr)):
        raise ScanError("not a Nasdaq Trader symbol directory (header %s)" % lines[0][:60])
    rows, created = [], None
    for ln in lines[1:]:
        if ln.startswith("File Creation Time"):
            m = re.search(r"(\d{2})(\d{2})(\d{4})(\d{2}):(\d{2})", ln)
            if m:
                created = "%s-%s-%s %s:%s" % (m.group(3), m.group(1), m.group(2), m.group(4), m.group(5))
            continue
        rows.append(dict(zip(hdr, ln.split("|"))))
    return rows, created


def build_universe(texts):
    """{filename: text} -> (kept [(SYM, name)], counts, created)."""
    kept, counts, created = {}, {}, None
    for fname in NASDAQ_FILES:
        if fname not in texts:
            raise ScanError("missing %s" % fname)
        rows, c = parse_symdir(texts[fname])
        created = created or c
        counts["rows"] = counts.get("rows", 0) + len(rows)
        for r in rows:
            why = classify(r)
            counts[why] = counts.get(why, 0) + 1
            if why == "keep":
                sym = (r.get("Symbol") or r.get("ACT Symbol")).strip()
                kept[sym] = " ".join((r.get("Security Name") or "").split())
    return sorted(kept.items()), counts, created


# ---------------------------------------------------------------- daily setups

def rsi(closes, n=14):
    """Wilder's RSI on closes (the same math as the reel's refs/scan.py)."""
    if len(closes) < n + 1:
        return None
    g = [max(0.0, closes[i] - closes[i - 1]) for i in range(1, len(closes))]
    lo = [max(0.0, closes[i - 1] - closes[i]) for i in range(1, len(closes))]
    ag, al = sum(g[:n]) / n, sum(lo[:n]) / n
    for i in range(n, len(g)):
        ag = (ag * (n - 1) + g[i]) / n
        al = (al * (n - 1) + lo[i]) / n
    return 100 - 100 / (1 + ag / al) if al else 100.0


def parse_nse_equity_csv(text):
    """NSE EQUITY_L.csv -> [(SYMBOL.NS, company_name)], keeping EQ / BE / SM series."""
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    kept = []
    seen = set()
    for row in reader:
        norm = {str(k or "").strip().upper(): str(v or "").strip() for k, v in row.items()}
        sym = norm.get("SYMBOL") or ""
        series = norm.get("SERIES") or "EQ"
        name = norm.get("NAME OF COMPANY") or norm.get("COMPANY NAME") or sym
        if not sym or series not in ("EQ", "BE", "SM", "ST"):
            continue
        full = sym.upper() + ".NS"
        if full not in seen:
            seen.add(full)
            kept.append((full, " ".join(name.split())))
    return sorted(kept)


def parse_bse_scrip_list(text_or_data):
    """BSE ListofScripData JSON or CSV -> [(SYMBOL.BO, company_name)] for all active equities."""
    if isinstance(text_or_data, str):
        raw = text_or_data.strip()
        if raw.startswith(("[", "{")):
            doc = json.loads(raw)
        else:
            rows = list(csv.DictReader(io.StringIO(raw.lstrip("\ufeff"))))
            doc = rows
    else:
        doc = text_or_data
    if isinstance(doc, dict):
        doc = doc.get("Table") or doc.get("data") or doc.get("rows") or []
    kept = []
    seen = set()
    for row in (doc or []):
        if not isinstance(row, dict):
            continue
        norm = {str(k or "").strip().upper(): str(v or "").strip() for k, v in row.items()}
        status = (norm.get("STATUS") or "Active").lower()
        if status and status != "active":
            continue
        seg = (norm.get("SEGMENT") or "Equity").lower()
        if seg and seg != "equity":
            continue
        sym = (norm.get("SCRIP_ID") or norm.get("SECURITY ID") or norm.get("SYMBOL") or norm.get("SCRIP_CD") or "").upper()
        sym = re.sub(r"\s+", "", sym)
        if not sym or sym.endswith("$"):
            continue
        name = norm.get("SCRIP_NAME") or norm.get("ISSUER_NAME") or norm.get("SECURITY NAME") or sym
        full = sym if sym.endswith(".BO") else (sym + ".BO")
        if full not in seen:
            seen.add(full)
            kept.append((full, " ".join(name.split())))
    return sorted(kept)


def daily_closes(series, now_utc, market="india"):
    """[(date, close)] of COMPLETE daily bars: null closes dropped, today's bar dropped
    until the session closes, anything dated after the clock dropped."""
    now = to_market_time(now_utc, market)
    today = now.date()
    s = session(today, market)
    today_done = s is None or now.time() >= s[1]
    out = {}
    for ts, c in zip(series["t"], series["c"]):
        if c is None:
            continue
        d = ts_to_market(ts, market).date()
        if d > today or (d == today and not today_done):
            continue
        out[d] = float(c)  # one bar a day: a late duplicate (the live tick) wins
    return sorted(out.items())


def find_setups(closes):
    """closes (oldest first, >= 30) -> (setup keys, numbers)."""
    c = closes
    last = c[-1]
    hi20 = max(c[-21:-1])
    ma20 = sum(c[-20:]) / 20.0
    ma20_prev = sum(c[-21:-1]) / 20.0
    run = c[-6] / c[-16] - 1
    rng5 = (max(c[-5:]) - min(c[-5:])) / last
    r = rsi(c)
    r_prev = rsi(c[:-1])
    tags = []
    if last > hi20:
        tags.append("breakout_20d")
    if run > 0.10 and rng5 < 0.05:
        tags.append("bull_flag")
    if c[-2] < ma20_prev and last > ma20:
        tags.append("reclaim_ma20")
    if r is not None and r < 30:
        tags.append("oversold")
    if r_prev is not None and r_prev < 30 and last > c[-2]:
        tags.append("oversold_bounce")
    return tags, {"rsi": r, "rsi_prev": r_prev, "high20": hi20, "ma20": ma20,
                  "run_pct": run * 100, "range5_pct": rng5 * 100}


def scan_daily(data, symbols, now_utc, min_price, min_volume, market="auto"):
    """Pure. data = {SYM: series}. Returns (hits, counts, last_date)."""
    hits, dates = [], {}
    counts = {"requested": len(symbols), "fetched": 0, "illiquid": 0, "short": 0, "scanned": 0}
    for sym in symbols:
        s = data.get(sym)
        if not s:
            continue
        counts["fetched"] += 1
        m = infer_market(sym, market)
        bars = daily_closes(s, now_utc, m)
        meta = s.get("meta") or {}
        price = meta.get("regularMarketPrice")
        if price is None and bars:
            price = bars[-1][1]
        vol = meta.get("regularMarketVolume")
        eff_min_vol = 0 if (m == "crypto" and min_volume == 100000) else min_volume
        if price is None or price < min_price or (eff_min_vol > 0 and (vol is None or vol < eff_min_vol)):
            counts["illiquid"] += 1
            continue
        if len(bars) < MIN_DAILY_BARS:
            counts["short"] += 1
            continue
        counts["scanned"] += 1
        d_last = bars[-1][0]
        dates[d_last] = dates.get(d_last, 0) + 1
        closes = [c for _, c in bars]
        tags, nums = find_setups(closes)
        if tags:
            cur = currency_of(sym, m)
            p_round = round(closes[-1], 4 if closes[-1] < 1 else 2)
            hits.append({"symbol": sym, "market": m, "currency": cur, "setups": tags, "price": p_round,
                         "close_date": d_last.isoformat(), "rsi": round(nums["rsi"], 1),
                         "volume": int(vol) if vol is not None else None})
    hits.sort(key=lambda h: (-(h["price"] * (h["volume"] or 0)), h["symbol"]))
    last_date = max(dates, key=lambda d: (dates[d], d)) if dates else None
    counts["hits"] = len(hits)
    return hits, counts, last_date


# ---------------------------------------------------------------- opening-range breakout

def slot(day, k, market="india"):
    return datetime.datetime.combine(day, market_open_time(market)) + datetime.timedelta(minutes=BAR_MIN * k)


def session_bars(series, day, cutoff, market="india"):
    """5-minute bars of `day` that are complete at `cutoff` (naive market time),
    on the grid, with a close. Sorted, one per slot."""
    s = session(day, market)
    open_t = market_open_time(market)
    close_t = s[1] if s else (datetime.time(23, 59, 59) if market == "crypto" else (US_CLOSE if market == "us" else CLOSE))
    out = {}
    hs, ls = series.get("h"), series.get("l")
    for i, ts in enumerate(series["t"]):
        c = series["c"][i]
        if c is None:
            continue
        mt = ts_to_market(ts, market)
        if mt.date() != day or mt.second or mt.minute % BAR_MIN:
            continue  # another day, or the live tick off the grid
        if mt.time() < open_t or mt.time() > close_t or (market != "crypto" and mt.time() >= close_t):
            continue  # pre-market, after hours, closing print
        if mt + datetime.timedelta(minutes=BAR_MIN) > cutoff:
            continue  # still in progress at the cutoff
        v = series.get("v")
        out[mt] = {"start": mt, "c": float(c),
                   "h": None if not hs or hs[i] is None else float(hs[i]),
                   "l": None if not ls or ls[i] is None else float(ls[i]),
                   "v": (v[i] or 0) if v else 0}
    return [out[k] for k in sorted(out)]


def usable(bars, day, cutoff, n_range, market="india"):
    """Every slot from session open to the cutoff is there, and at least the range."""
    want = int((cutoff - slot(day, 0, market)).total_seconds() // (BAR_MIN * 60))
    s = session(day, market)
    if s:
        end_dt = (datetime.datetime.combine(day, CRYPTO_CLOSE) + datetime.timedelta(minutes=BAR_MIN)) if market == "crypto" else datetime.datetime.combine(day, s[1])
        want = min(want, int((end_dt - slot(day, 0, market)).total_seconds() // (BAR_MIN * 60)))
    if want < n_range or len(bars) != want:
        return False
    return all(b["start"] == slot(day, k, market) for k, b in enumerate(bars))


def orb_candidate(bars, n_range):
    """Stage 1, closes only: some completed bar after the range closed at or above
    the highest close of the range. Necessary for a breakout (range high >= any range close)."""
    top = max(b["c"] for b in bars[:n_range])
    return any(b["c"] >= top for b in bars[n_range:])


def orb_hit(bars, n_range, sym="", market="india"):
    """Stage 2, real highs and lows: the first completed bar to CLOSE above the range high."""
    rng = bars[:n_range]
    if any(b["h"] is None or b["l"] is None for b in rng):
        return None
    oh = max(b["h"] for b in rng)
    ol = min(b["l"] for b in rng)
    nd = 4 if oh < 1 else 2
    for k in range(n_range, len(bars)):
        b = bars[k]
        if b["c"] > oh:
            closes_at = b["start"] + datetime.timedelta(minutes=BAR_MIN)
            return {"price": round(b["c"], nd), "at": clock_label(closes_at),
                    "bar_start": b["start"].strftime("%H:%M"), "bar_index": k,
                    "or_high": round(oh, nd), "or_low": round(ol, nd),
                    "pct_over": round((b["c"] / oh - 1) * 100, 2), "_t": closes_at}
    return None


def orb_window(now_utc, at, or_minutes, until, explicit_day=None, market="india"):
    """-> (day, cutoff naive market time) or raise ScanError with the plain message."""
    now = to_market_time(now_utc, market)
    day = explicit_day or now.date()
    tzn = tz_label(market)
    open_lbl = market_open_time(market).strftime("%H:%M").lstrip("0") if market != "crypto" else "0:00"
    if or_minutes < BAR_MIN or or_minutes % BAR_MIN or or_minutes > 120:
        raise ScanError("--or-minutes wants a multiple of 5 from 5 to 120 (15 is the classic)")
    ok, why = trading_day(day, market)
    if not ok:
        raise ScanError("No session on %s (%s): the market is closed. Run orb on a trading day "
                        "after the opening range, or replay a past day with --offline." % (day_label(day), why))
    s = session(day, market)
    range_end = slot(day, or_minutes // BAR_MIN, market)
    first_close = range_end + datetime.timedelta(minutes=BAR_MIN)
    close_dt = (datetime.datetime.combine(day, datetime.time(23, 59, 59))
                if market == "crypto" else datetime.datetime.combine(day, s[1]))
    if at is not None:
        cutoff = datetime.datetime.combine(day, at)
        if explicit_day is None and cutoff > now + datetime.timedelta(seconds=59):
            raise ScanError("--at %s is later than now (%s %s)." % (at.strftime("%H:%M"), clock_label(now), tzn))
        if cutoff > close_dt:
            raise ScanError("--at %s is after the %s close on %s." % (at.strftime("%H:%M"), clock_label(close_dt),
                                                                       day_label(day)))
    else:
        cutoff = now.replace(second=0, microsecond=0)
        if market != "crypto" and cutoff >= close_dt:
            replay_at = "09:45" if market == "india" else "10:15"
            raise ScanError("The market closed at %s %s on %s. Replay the session with --at %s."
                            % (clock_label(close_dt), tzn, day_label(day), replay_at))
    if cutoff < first_close:
        raise ScanError("It is %s %s: the %d-minute opening range runs %s to %s and the first bar after it "
                        "closes at %s. Run orb again after %s."
                        % (clock_label(cutoff), tzn, or_minutes, open_lbl, clock_label(range_end),
                           clock_label(first_close), clock_label(first_close)))
    if until is not None and cutoff.time() > until:
        raise ScanError("It is %s %s, after %s, your last time for new entries (no_entries_after): an "
                        "opening-range breakout found now is expired. Run orb tomorrow after %s."
                        % (clock_label(cutoff), tzn, until.strftime("%H:%M"), clock_label(first_close)))
    return day, cutoff


def scan_orb(stage1, symbols, day, cutoff, or_minutes, min_price=0.0, min_volume=0, confirm=None,
             max_confirm=None, market="auto"):
    """stage1 = {SYM: series} with closes (spark or v8). confirm(sym) -> series with highs/lows
    (None = use the stage-1 series). Returns (hits, counts, failed {sym: why})."""
    n_range = or_minutes // BAR_MIN
    counts = {"requested": len(symbols), "fetched": 0, "unusable": 0, "illiquid": 0, "scanned": 0,
              "candidates": 0, "confirmed": 0, "unconfirmed": 0}
    hits, failed, cands = [], {}, []
    for sym in symbols:
        s = stage1.get(sym)
        if not s:
            continue
        counts["fetched"] += 1
        m = infer_market(sym, market)
        bars = session_bars(s, day, cutoff, m)
        if not usable(bars, day, cutoff, n_range, m):
            counts["unusable"] += 1
            continue
        vol = sum(b["v"] for b in bars) if s.get("v") else (s.get("meta") or {}).get("regularMarketVolume") or 0
        if bars[-1]["c"] < min_price or vol < min_volume:
            counts["illiquid"] += 1
            continue
        counts["scanned"] += 1
        if orb_candidate(bars, n_range):
            cands.append((sym, bars, bars[-1]["c"] * vol))
    counts["candidates"] = len(cands)
    if confirm is not None and max_confirm and len(cands) > max_confirm:
        cands.sort(key=lambda x: -x[2])
        counts["unconfirmed"] = len(cands) - max_confirm
        cands = cands[:max_confirm]
    for sym, bars, _ in cands:
        full = bars
        m = infer_market(sym, market)
        if confirm is not None:
            try:
                s2 = confirm(sym)
            except ScanError as e:
                failed[sym] = str(e)
                continue
            full = session_bars(s2, day, cutoff, m)
            if not usable(full, day, cutoff, n_range, m):
                failed[sym] = "the v8 chart has a missing bar"
                continue
        counts["confirmed"] += 1
        h = orb_hit(full, n_range, sym, m)
        if h:
            hits.append(dict({"symbol": sym, "market": m, "currency": currency_of(sym, m), "setups": ["orb"]}, **h))
    hits.sort(key=lambda x: (x["_t"], x["symbol"]))
    for h in hits:
        del h["_t"]
    counts["hits"] = len(hits)
    return hits, counts, failed


# ---------------------------------------------------------------- fetching

def progress(a, msg):
    if not getattr(a, "json", False) and not getattr(a, "quiet", False):
        print(msg, file=sys.stderr)


def _fetch_crypto_series(sym, rng, interval):
    """Live Binance Vision klines -> Delta Exchange candles -> None (falls back to Yahoo)."""
    s = str(sym or "").upper()
    base = s.split("-")[0]
    quote = s.split("-")[1] if "-" in s else "USD"
    b_pair = urllib.parse.quote(base + ("USDT" if quote in ("USD", "USDT") else quote))
    d_pair = urllib.parse.quote(base + ("USD" if quote in ("USD", "USDT") else quote))
    b_int = "1d" if interval == "1d" else "5m"
    limit = 90 if interval == "1d" else (300 if rng == "1d" else 600)
    ts, o, h, lo, c, v = [], [], [], [], [], []
    try:
        raw = http_get("https://data-api.binance.vision/api/v3/klines?symbol=%s&interval=%s&limit=%d" % (
            b_pair, b_int, limit), timeout=12)
        rows = json.loads(raw)
        if isinstance(rows, list) and rows:
            for row in rows:
                ts.append(int(row[0]) // 1000)
                o.append(float(row[1]))
                h.append(float(row[2]))
                lo.append(float(row[3]))
                c.append(float(row[4]))
                v.append(float(row[5]))
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError, TypeError, IndexError):
        ts, o, h, lo, c, v = [], [], [], [], [], []
    if not c:
        now_s = int(time.time())
        span = (90 * 86400) if interval == "1d" else (2 * 86400)
        for host in ("https://api.india.delta.exchange", "https://api.delta.exchange"):
            try:
                raw = http_get("%s/v2/history/candles?symbol=%s&resolution=%s&start=%d&end=%d" % (
                    host, d_pair, b_int, now_s - span, now_s), timeout=12)
                doc = json.loads(raw)
                rows = sorted((doc.get("result") or []), key=lambda x: int(x.get("time") or 0))
                if rows:
                    for row in rows:
                        ts.append(int(row["time"]))
                        o.append(float(row["open"]))
                        h.append(float(row["high"]))
                        lo.append(float(row["low"]))
                        c.append(float(row["close"]))
                        v.append(float(row.get("volume") or 0))
                    break
            except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError, TypeError, KeyError):
                ts, o, h, lo, c, v = [], [], [], [], [], []
    if not c:
        return None
    return {"t": ts, "c": c, "o": o, "h": h, "l": lo, "v": v, "meta": {"symbol": to_yahoo(sym)}}


def fetch_spark(symbols, rng, interval, pause, a=None):
    """Batches of 20. -> ({SYM: series}, {SYM: error})."""
    data, failed = {}, {}
    rem = []
    for s in symbols:
        if infer_market(s) == "crypto":
            series = _fetch_crypto_series(s, rng, interval)
            if series is not None:
                data[s] = series
                continue
        rem.append(s)
    batches = [rem[i:i + SPARK_MAX] for i in range(0, len(rem), SPARK_MAX)]
    for k, batch in enumerate(batches):
        if k and pause:
            SLEEP(pause)
        wanted = {to_yahoo(s): s for s in batch}
        try:
            got = parse_spark(yahoo_get(spark_path(batch, rng, interval)), wanted)
        except (ScanError, ValueError) as e:
            for s in batch:
                failed[s] = str(e)
            continue
        for s in batch:
            if s in got:
                data[s] = got[s]
            else:
                failed[s] = "no data from Yahoo"
        if a is not None and len(batches) > 25 and (k + 1) % 50 == 0:
            progress(a, "  spark %d of %d requests" % (k + 1, len(batches)))
    return data, failed


def read_symbols(a, offline_syms=None):
    mkt = getattr(a, "market", "auto")
    if a.symbols:
        syms = [normalize_symbol(s, mkt) for s in re.split(r"[,\s]+", a.symbols.upper()) if s]
    elif a.watchlist:
        syms = [normalize_symbol(s, mkt) for s in symbols_from_file(a.watchlist)]
    elif offline_syms is not None and not a.universe:
        syms = sorted(offline_syms)  # offline: every chart in the file, unless a list was given
    else:
        path = a.universe or DEFAULT_UNIVERSE
        if not os.path.exists(path):
            raise ScanError("no %s yet: run `scan.py universe` first, or pass --symbols" % path)
        syms = [normalize_symbol(s, mkt) for s in symbols_from_file(path)]
    out = []
    for s in syms:
        if s not in out:
            out.append(s)
    if a.limit:
        out = out[:a.limit]
    if not out:
        raise ScanError("no symbols to scan")
    return out


def symbols_from_file(path):
    if not os.path.exists(path):
        raise ScanError("no file at %s" % path)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if text.lstrip().startswith(("{", "[")):
        try:
            doc = json.loads(text)
        except ValueError as e:
            raise ScanError("%s is not valid JSON: %s" % (path, e))
        items = doc.get("hits", []) if isinstance(doc, dict) else doc
        return [str(x.get("symbol") if isinstance(x, dict) else x).upper() for x in items if x]
    out = []
    for ln in text.splitlines():
        ln = ln.strip()
        if ln and not ln.startswith("#"):
            out.append(ln.split("|")[0].strip().upper())
    return out


def read_config(path):
    if not path or not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except ValueError as e:
        raise ScanError("%s is not valid JSON: %s" % (path, e))
    return cfg if isinstance(cfg, dict) else {}


def write_json(path, doc):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2)
        fh.write("\n")


# ---------------------------------------------------------------- commands

def cmd_universe(a):
    t0 = time.time()
    mkt = (a.market or "all").lower()
    if mkt == "us":
        texts = {}
        for k, fname in enumerate(NASDAQ_FILES):
            if a.offline:
                p = os.path.join(a.offline, fname)
                if not os.path.exists(p):
                    raise ScanError("no %s in %s" % (fname, a.offline))
                with open(p, encoding="utf-8", errors="replace") as fh:
                    texts[fname] = fh.read()
            else:
                if k and a.pause:
                    SLEEP(a.pause)
                try:
                    texts[fname] = http_get(NASDAQ_URL + fname, timeout=60)
                except urllib.error.HTTPError as e:
                    raise ScanError("nasdaqtrader.com answered HTTP %d for %s" % (e.code, fname))
                except (urllib.error.URLError, OSError) as e:
                    raise ScanError("could not reach nasdaqtrader.com: %s" % getattr(e, "reason", e))
        kept, counts, created = build_universe(texts)
        if not a.no_write:
            d = os.path.dirname(a.out)
            if d:
                os.makedirs(d, exist_ok=True)
            with open(a.out, "w", encoding="utf-8") as fh:
                for sym, name in kept:
                    fh.write("%s|%s\n" % (sym, name))
        dropped = {k: v for k, v in counts.items() if k not in ("keep", "rows")}
        if a.json:
            print(json.dumps({"market": "us", "count": len(kept), "rows": counts.get("rows", 0), "files_created": created,
                              "dropped": dropped, "out": None if a.no_write else a.out,
                              "seconds": round(time.time() - t0, 1)}, indent=2))
        else:
            print("Nasdaq Trader symbol directories%s: %s rows." % (
                (", files of %s ET" % created) if created else "", "{:,}".format(counts.get("rows", 0))))
            print("Kept %s US-listed common stocks, ordinary shares and ADRs." % "{:,}".format(len(kept)))
            print("Dropped: " + ", ".join("%s %s" % ("{:,}".format(v), k)
                                          for k, v in sorted(dropped.items(), key=lambda kv: -kv[1])) + ".")
            if not a.no_write:
                print("Wrote %s (one SYMBOL|Name a line)." % a.out)
        return 0 if kept else 1

    kept_map = {}
    sources = []
    notes = []

    if mkt in ("all", "india", "nse"):
        nse_rows = []
        if a.offline:
            p = os.path.join(a.offline, "EQUITY_L.csv")
            if os.path.exists(p):
                with open(p, encoding="utf-8", errors="replace") as fh:
                    nse_rows = parse_nse_equity_csv(fh.read())
                sources.append("NSE EQUITY_L.csv (offline)")
            elif mkt == "nse":
                raise ScanError("no EQUITY_L.csv in %s" % a.offline)
        else:
            try:
                nse_rows = parse_nse_equity_csv(http_get(
                    NSE_EQUITY_URL, timeout=30, headers={"User-Agent": BROWSER_UA, "Referer": "https://www.nseindia.com/"}))
                sources.append("NSE EQUITY_L.csv (%d)" % len(nse_rows))
            except (urllib.error.HTTPError, urllib.error.URLError, OSError) as e:
                notes.append("NSE EQUITY_L.csv unavailable (%s); fell back to built-in Nifty 50" % e)
        if not nse_rows:
            nse_rows = list(NIFTY50_STOCKS)
            if "built-in Nifty 50" not in sources:
                sources.append("built-in Nifty 50")
        for sym, name in nse_rows:
            kept_map[sym] = name

    if mkt == "nifty50":
        for sym, name in NIFTY50_STOCKS:
            kept_map[sym] = name
        sources.append("Nifty 50")

    if mkt in ("all", "india", "bse"):
        bse_rows = []
        if a.offline:
            for fname in ("BSE_EQUITY.json", "BSE_EQUITY.csv"):
                p = os.path.join(a.offline, fname)
                if os.path.exists(p):
                    with open(p, encoding="utf-8", errors="replace") as fh:
                        bse_rows = parse_bse_scrip_list(fh.read())
                    sources.append("BSE %s (offline)" % fname)
                    break
            if not bse_rows and mkt == "bse":
                raise ScanError("no BSE_EQUITY.json or BSE_EQUITY.csv in %s" % a.offline)
        else:
            try:
                bse_rows = parse_bse_scrip_list(http_get(
                    BSE_EQUITY_URL, timeout=30,
                    headers={"User-Agent": BROWSER_UA, "Referer": "https://www.bseindia.com/", "Accept": "application/json"}))
                sources.append("BSE all active equities (%d)" % len(bse_rows))
            except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as e:
                notes.append("BSE ListofScripData unavailable (%s); fell back to built-in Sensex 30" % e)
        if not bse_rows:
            bse_rows = list(SENSEX_STOCKS)
            sources.append("BSE Sensex 30")
        for sym, name in bse_rows:
            kept_map[sym] = name

    if mkt == "sensex":
        for sym, name in SENSEX_STOCKS:
            kept_map[sym] = name
        sources.append("BSE Sensex 30")

    if mkt in ("all", "india", "nifty50", "sensex"):
        for sym, name in INDIA_INDICES:
            kept_map[sym] = name

    if mkt == "all":
        us_texts = {}
        try:
            for k, fname in enumerate(NASDAQ_FILES):
                if a.offline:
                    p = os.path.join(a.offline, fname)
                    if os.path.exists(p):
                        with open(p, encoding="utf-8", errors="replace") as fh:
                            us_texts[fname] = fh.read()
                else:
                    if k and a.pause:
                        SLEEP(a.pause)
                    us_texts[fname] = http_get(NASDAQ_URL + fname, timeout=30)
            if len(us_texts) == len(NASDAQ_FILES):
                us_kept, _, _ = build_universe(us_texts)
                for sym, name in us_kept:
                    kept_map[sym] = name
                sources.append("US Nasdaq Trader (%d)" % len(us_kept))
        except (urllib.error.HTTPError, urllib.error.URLError, OSError, ScanError) as e:
            notes.append("US Nasdaq Trader skipped (%s)" % e)

    if mkt in ("all", "crypto"):
        for sym, name in CRYPTO_PAIRS:
            kept_map[sym] = name
        sources.append("Crypto (BTC, ETH, SOL, BNB, XAUTUSD & majors)")

    kept = sorted(kept_map.items())
    if not a.no_write:
        d = os.path.dirname(a.out)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as fh:
            for sym, name in kept:
                fh.write("%s|%s\n" % (sym, name))
    if a.json:
        print(json.dumps({"market": mkt, "count": len(kept), "sources": sources, "notes": notes,
                          "out": None if a.no_write else a.out, "seconds": round(time.time() - t0, 1)}, indent=2))
    else:
        print("Universe (%s): %s symbols from %s." % (mkt, "{:,}".format(len(kept)), ", ".join(sources)))
        for n in notes:
            print("Note: " + n)
        if not a.no_write:
            print("Wrote %s (one SYMBOL|Name a line)." % a.out)
    return 0 if kept else 1


def cmd_daily(a):
    t0 = time.time()
    mkt = (a.market or "auto").lower()
    offline_syms = None
    if a.offline:
        data, failed = load_offline(a.offline)
        offline_syms = sorted(set(data) | set(failed))
    symbols = read_symbols(a, offline_syms)
    clock_mkt = "india" if mkt == "auto" else infer_market("", mkt)
    if mkt == "auto" and symbols:
        mkts = {infer_market(s, "auto") for s in symbols}
        if mkts == {"crypto"}:
            clock_mkt = "crypto"
        elif mkts == {"us"}:
            clock_mkt = "us"
    now = _call_parse_now(a.now, clock_mkt)
    if not a.offline:
        progress(a, "Fetching daily closes for %s symbols (%d spark requests)..."
                 % ("{:,}".format(len(symbols)), (len(symbols) + SPARK_MAX - 1) // SPARK_MAX))
        data, failed = fetch_spark(symbols, "3mo", "1d", a.pause, a)
    hits, counts, last_date = scan_daily(data, symbols, now, a.min_price, a.min_volume, mkt)
    nfailed = len(symbols) - counts["fetched"]
    as_of = ("%s close" % last_date.isoformat()) if last_date else None
    doc = {"created_by": "trader-scanner", "created_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "mode": "daily",
           "market": mkt, "as_of": as_of, "universe": len(symbols), "scanned": counts["scanned"], "failed": nfailed,
           "source": "yahoo", "filters": {"min_price": a.min_price, "min_volume": a.min_volume},
           "note": NOTE, "hits": hits}
    if a.offline:
        doc["offline"] = os.path.basename(a.offline.rstrip("/"))
    if not a.no_write:
        write_json(a.out, doc)
    if a.json:
        print(json.dumps(dict(doc, counts=counts, seconds=round(time.time() - t0, 1)), indent=2))
        return 0 if hits else 1
    local = to_market_time(now, clock_mkt)
    tzn = tz_label(clock_mkt)
    print("Daily scan, %s %s, closes through %s (Yahoo spark, daily closes only)." % (
        local.strftime("%a %Y-%m-%d %H:%M"), tzn, last_date.isoformat() if last_date else "nothing"))
    cur_def = "USD" if clock_mkt in ("crypto", "us") else "INR"
    print("Fetched %s of %s charts%s. %s passed the liquidity filter (%s+ and %s+ volume)%s; "
          "%s scanned." % ("{:,}".format(counts["fetched"]), "{:,}".format(len(symbols)),
                           (" (%s failed or had no data)" % "{:,}".format(nfailed)) if nfailed else "",
                           "{:,}".format(counts["fetched"] - counts["illiquid"]),
                           money(a.min_price, cur_def), "{:,}".format(a.min_volume),
                           (", %d had under %d days" % (counts["short"], MIN_DAILY_BARS)) if counts["short"] else "",
                           "{:,}".format(counts["scanned"])))
    if hits:
        per = [(k, sum(1 for h in hits if k in h["setups"])) for k, _ in SETUPS]
        print("%d chart%s matched a setup: %s." % (len(hits), "" if len(hits) == 1 else "s",
                                                  ", ".join("%d %s" % (n, LABEL[k]) for k, n in per if n)))
        print("Most traded first (price x volume):")
    else:
        print("No setups.")
    for h in hits[:a.show]:
        print("  %-14s %12s  RSI %5.1f  %s" % (h["symbol"], money(h["price"], h.get("currency", cur_def)),
                                               h["rsi"], ", ".join(LABEL[t] for t in h["setups"])))
    if len(hits) > a.show:
        print("  ... and %d more in the watchlist (--show N for more)." % (len(hits) - a.show))
    if not a.no_write:
        print("Wrote %s (mode daily, %d hit%s)." % (a.out, len(hits), "" if len(hits) == 1 else "s"))
    print(NOTE + " Next: pick one chart, then /trader-news TICKER.")
    return 0 if hits else 1


def _n(x):
    x = float(x)
    return str(int(x)) if x == int(x) else "%.2f" % x


def cmd_orb(a):
    t0 = time.time()
    cfg = read_config(a.config)
    mkt_arg = (a.market or "auto").lower()
    at = parse_hhmm(a.at) if a.at else None
    data = failed = None
    explicit_day = None
    offline_syms = None
    if a.offline:
        data, failed = load_offline(a.offline)
        offline_syms = sorted(set(data) | set(failed))
    symbols = read_symbols(a, offline_syms)
    if mkt_arg == "auto":
        mkts = {infer_market(s, "auto") for s in symbols}
        if mkts == {"crypto"}:
            mkt = "crypto"
        elif mkts == {"us"}:
            mkt = "us"
        elif mkts == {"india"}:
            mkt = "india"
        else:
            mkt = infer_market("", cfg.get("market") or "india")
            if len(mkts) > 1:
                symbols = [s for s in symbols if infer_market(s, "auto") == mkt] or symbols
    else:
        mkt = infer_market("", mkt_arg)
    now = _call_parse_now(a.now, mkt)
    default_until = "23:55" if mkt == "crypto" else ("15:30" if mkt == "us" else "15:00")
    until = parse_hhmm(a.until or cfg.get("no_entries_after") or default_until, "--until")
    if a.offline and not a.now:
        days = [ts_to_market(s["t"][-1], mkt).date() for s in data.values() if s["t"]]
        if days:
            explicit_day = max(days)
            if at is None:
                raise ScanError("offline replay: give --at HH:MM or --now \"YYYY-MM-DD HH:MM\"")
    day, cutoff = orb_window(now, at, a.or_minutes, until, explicit_day, mkt)
    confirm = None
    if not a.offline:
        today = to_market_time(parse_now(None, mkt), mkt).date()
        if (today - day).days > 6:
            raise ScanError("Yahoo's free 5-minute history is short: replay %s with --offline" % day.isoformat())
        rng = "1d" if day == today else "5d"
        progress(a, "Stage 1: 5-minute closes for %s symbols (%d spark requests)..."
                 % ("{:,}".format(len(symbols)), (len(symbols) + SPARK_MAX - 1) // SPARK_MAX))
        data, failed = fetch_spark(symbols, rng, "%dm" % BAR_MIN, a.pause, a)
        done = []

        def confirm(sym):
            if sym in data and data[sym].get("h") and infer_market(sym) == "crypto":
                return data[sym]
            if a.pause:
                SLEEP(a.pause)
            done.append(sym)
            if len(done) % 50 == 0:
                progress(a, "  stage 2: %d v8 charts so far" % len(done))
            return parse_chart(yahoo_get(chart_path(sym, rng, "%dm" % BAR_MIN)), sym)
    hits, counts, failed2 = scan_orb(data, symbols, day, cutoff, a.or_minutes, a.min_price, a.min_volume, confirm,
                                     a.max_confirm, mkt)
    failed = dict(failed or {})
    failed.update(failed2)
    nfailed = len([s for s in symbols if s in failed])
    tzn = tz_label(mkt)
    as_of = "%s %s %s" % (day.isoformat(), cutoff.strftime("%H:%M"), tzn)
    doc = {"created_by": "trader-scanner", "created_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "mode": "orb",
           "market": mkt, "as_of": as_of, "universe": len(symbols), "scanned": counts["scanned"], "failed": nfailed,
           "unconfirmed": counts["unconfirmed"], "source": "yahoo", "or_minutes": a.or_minutes,
           "interval": "%dm" % BAR_MIN,
           "filters": {"min_price": a.min_price, "min_volume": a.min_volume}, "note": NOTE, "hits": hits}
    if a.offline:
        doc["offline"] = os.path.basename(a.offline.rstrip("/"))
    if not a.no_write:
        write_json(a.out, doc)
    if a.json:
        print(json.dumps(dict(doc, counts=counts, seconds=round(time.time() - t0, 1)), indent=2))
        return 0 if hits else 1
    open_s = market_open_time(mkt).strftime("%H:%M").lstrip("0") if mkt != "crypto" else "0:00"
    print("Opening-range breakout scan (%s), %s %s %s: %d-minute range (%s to %s), 5-minute bars, Yahoo."
          % (mkt.upper(), day_label(day), clock_label(cutoff), tzn, a.or_minutes, open_s,
             clock_label(slot(day, a.or_minutes // BAR_MIN, mkt))))
    print("Fetched %s of %s charts%s; %s usable%s; %s candidates, %s confirmed with real highs and lows."
          % ("{:,}".format(counts["fetched"]), "{:,}".format(len(symbols)),
             (" (%s failed or had no data)" % "{:,}".format(nfailed)) if nfailed else "",
             "{:,}".format(counts["scanned"]),
             (" (%s under the price / volume floor)" % "{:,}".format(counts["illiquid"])) if counts["illiquid"] else "",
             "{:,}".format(counts["candidates"]), "{:,}".format(counts["confirmed"])))
    if counts["unconfirmed"]:
        print("PARTIAL: %s more candidates were not checked (only the %s most traded are; --max-confirm 0 "
              "checks all)." % ("{:,}".format(counts["unconfirmed"]), "{:,}".format(a.max_confirm)))
    if hits:
        print("%d of %s charts closed above their opening-range high by %s:"
              % (len(hits), ("the %s checked" % "{:,}".format(counts["confirmed"])) if counts["unconfirmed"]
                 else "{:,}".format(counts["scanned"]), clock_label(cutoff)))
        for h in hits[:a.show]:
            print("  %8s  %-14s %12s  range %s to %s  %+.2f%% over" % (
                h["at"], h["symbol"], money(h["price"], h.get("currency", "INR")),
                _p(h["or_low"]), _p(h["or_high"]), h["pct_over"]))
        if len(hits) > a.show:
            print("  ... and %d more in the watchlist (--show N for more)." % (len(hits) - a.show))
    else:
        print("No chart closed above its opening-range high by %s." % clock_label(cutoff))
    if not a.no_write:
        print("Wrote %s (mode orb, %d hit%s)." % (a.out, len(hits), "" if len(hits) == 1 else "s"))
    print(NOTE + " Next: pick one chart, then /trader-news TICKER and /trader-entry TICKER.")
    return 0 if hits else 1


def _p(x):
    return "{:,.4f}".format(x) if (0 < abs(x) < 1) else "{:,.2f}".format(x)


def main(argv=None):
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "options":
        import importlib.util
        opt_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "options.py")
        if not os.path.exists(opt_path):
            print("scan.py: options.py not found in %s" % os.path.dirname(opt_path), file=sys.stderr)
            return 1
        spec = importlib.util.spec_from_file_location("trader_scan_options", opt_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.main(raw_argv[1:])

    ap = argparse.ArgumentParser(description="Chart Scanner & Option Chain (trader-scanner): US, India (NSE/BSE all stocks) & Crypto.")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("universe", help="build symbol list (US + all NSE/BSE Indian equities + Crypto) -> trader/universe.txt")
    p.add_argument("--market", default="all",
                   choices=["all", "india", "nse", "bse", "nifty50", "sensex", "crypto", "us"],
                   help="which market universe to build (default: all = US + India NSE/BSE + Crypto)")
    p.add_argument("--out", default=DEFAULT_UNIVERSE)
    p.add_argument("--offline", metavar="DIR", help="folder with EQUITY_L.csv (india) or nasdaqlisted.txt (us)")
    p.add_argument("--no-write", action="store_true")
    p.add_argument("--pause", type=float, default=PAUSE)
    p.add_argument("--json", action="store_true")

    def common(p, min_price, min_volume):
        g = p.add_mutually_exclusive_group()
        g.add_argument("--symbols", help="comma-separated tickers (e.g. RELIANCE.NS,TCS.NS,BTC-USD,SOL-USD)")
        g.add_argument("--watchlist", metavar="FILE", help="a watchlist.json (hits) or a text file of tickers")
        p.add_argument("--universe", help="symbol list, one SYMBOL|Name a line (default %s)" % DEFAULT_UNIVERSE)
        p.add_argument("--market", default="auto", choices=["auto", "india", "nse", "bse", "crypto", "us"])
        p.add_argument("--limit", type=int, help="scan only the first N symbols")
        p.add_argument("--min-price", type=float, default=min_price)
        p.add_argument("--min-volume", type=int, default=min_volume)
        p.add_argument("--offline", metavar="PATH", help="fixture folder or file instead of the network")
        p.add_argument("--now", help='pretend it is this market time ("2026-10-19 09:45" IST, or ...Z)')
        p.add_argument("--out", default="trader/watchlist.json")
        p.add_argument("--no-write", action="store_true")
        p.add_argument("--pause", type=float, default=PAUSE, help="seconds between requests (%.1f)" % PAUSE)
        p.add_argument("--show", type=int, default=50, help="hits to print (all are written)")
        p.add_argument("--quiet", action="store_true")
        p.add_argument("--json", action="store_true")

    p = sub.add_parser("daily", help="setups from daily closes (India & Crypto)")
    common(p, 20.0, 100000)
    p = sub.add_parser("orb", help="opening-range breakouts so far today")
    common(p, 20.0, 0)
    p.add_argument("--or-minutes", type=int, default=15)
    p.add_argument("--max-confirm", type=int, default=MAX_CONFIRM,
                   help="v8 charts to fetch in stage 2, most traded first (%d; 0 = all)" % MAX_CONFIRM)
    p.add_argument("--at", help="cut the clock at this market time, HH:MM")
    p.add_argument("--until", help="no new entries after HH:MM (default: config no_entries_after)")
    p.add_argument("--config", default="trader/config.json")
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 1
    try:
        return {"universe": cmd_universe, "daily": cmd_daily, "orb": cmd_orb}[a.cmd](a)
    except ScanError as e:
        print("scan.py: %s" % e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("scan.py: stopped", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
