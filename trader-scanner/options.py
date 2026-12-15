#!/usr/bin/env python3
"""Option chain reader and analyzer for trader-scanner:
- India NSE Indices (NIFTY, BANKNIFTY, FINNIFTY, MIDCPNIFTY) & F&O Stocks
- Crypto Options via Delta Exchange public /v2/tickers (BTC, ETH, SOL)
- US Options via CBOE delayed quotes JSON (SPY, SPX, QQQ, TSLA, AAPL...)

Standard library only (Python 3.8+). Reads public data; never places orders.
"""

import argparse
import datetime
import gzip
import http.cookiejar
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

NSE_CHAIN_PAGE = "https://www.nseindia.com/option-chain"
NSE_V3_URL = "https://www.nseindia.com/api/option-chain-v3?type=%s&symbol=%s"
NSE_IDX_URL = "https://www.nseindia.com/api/option-chain-indices?symbol=%s"
NSE_EQ_URL = "https://www.nseindia.com/api/option-chain-equities?symbol=%s"

DELTA_HOSTS = ("https://api.india.delta.exchange", "https://api.delta.exchange")
DELTA_TICKERS_PATH = "/v2/tickers?contract_types=call_options,put_options&underlying_asset_symbols=%s"

CBOE_URL = "https://cdn.cboe.com/api/global/delayed_quotes/options/%s.json"
CBOE_INDEX_SYMS = {"SPX", "SPXW", "VIX", "NDX", "RUT", "DJX", "OEX", "XSP"}
YAHOO_OPT_URL = "https://query2.finance.yahoo.com/v7/finance/options/%s?crumb=%s"
YAHOO_COOKIE_URL = "https://fc.yahoo.com"
YAHOO_CRUMB_URL = "https://query1.finance.yahoo.com/v1/test/getcrumb"

NSE_INDICES = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50"}
CRYPTO_ASSETS = {"BTC", "ETH", "SOL", "BNB", "XRP", "DOGE", "ADA", "AVAX", "LINK", "SUI", "MATIC"}
INDIA_KNOWN_BASES = {
    "RELIANCE", "TCS", "HDFCBANK", "ICICIBANK", "BHARTIARTL", "INFY", "SBIN", "ITC",
    "LT", "HINDUNILVR", "KOTAKBANK", "AXISBANK", "BAJFINANCE", "MARUTI", "SUNPHARMA",
    "TITAN", "TATAMOTORS", "TATASTEEL", "NTPC", "ONGC", "POWERGRID", "WIPRO", "HCLTECH",
    "ASIANPAINT", "ADANIENT", "ADANIPORTS", "COALINDIA", "JSWSTEEL", "ULTRACEMCO",
    "NESTLEIND", "BAJAJFINSV", "BAJAJ-AUTO", "TECHM", "DRREDDY", "CIPLA", "GRASIM",
    "HINDALCO", "INDUSINDBK", "EICHERMOT", "HEROMOTOCO", "BRITANNIA", "DIVISLAB",
    "APOLLOHOSP", "BPCL", "IOC", "ZOMATO", "ETERNAL", "TRENT", "BEL", "SHRIRAMFIN",
    "TATACONSUM", "SBILIFE", "HDFCLIFE",
}

MONTHS = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
          "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}


class OptionError(Exception):
    pass


def _f(v):
    if v in (None, "", "-", "NA"):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _i(v):
    f = _f(v)
    return int(round(f)) if f is not None else 0


def infer_market(sym, explicit="auto"):
    if explicit and explicit != "auto":
        m = str(explicit).lower()
        if m in ("nse", "bse", "india"):
            return "india"
        if m in ("crypto", "us"):
            return m
    s = str(sym or "").strip().upper()
    base = s.split("-")[0].split(".")[0].lstrip("^")
    if s.endswith(("-USD", "-INR", "-USDT", "-EUR")) or base in CRYPTO_ASSETS or s in ("SOLANA", "BITCOIN", "ETHEREUM"):
        return "crypto"
    if s in NSE_INDICES or s in ("^NSEI", "^NSEBANK", "^BSESN", "NIFTY50", "NIFTY_50"):
        return "india"
    if s.endswith((".NS", ".BO")) or base in INDIA_KNOWN_BASES:
        return "india"
    return "us"


def clean_symbol(sym, market):
    s = str(sym or "").strip().upper()
    if s in ("^NSEI", "NIFTY50", "NIFTY_50"):
        return "NIFTY"
    if s in ("^NSEBANK", "NIFTYBANK"):
        return "BANKNIFTY"
    if s in ("SOLANA",):
        return "SOL"
    if market == "india":
        for sfx in (".NS", ".BO"):
            if s.endswith(sfx):
                s = s[:-len(sfx)]
        return s.lstrip("^")
    if market == "crypto":
        for sfx in ("-USD", "-USDT", "-INR", "-EUR"):
            if s.endswith(sfx):
                return s[:-len(sfx)]
        return s
    return s.lstrip("^")


def _norm_expiry(text):
    """Best-effort date normalization -> YYYY-MM-DD for matching/sorting."""
    s = str(text or "").strip()
    if not s:
        return ""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
    if m:
        return s
    m = re.match(r"^(\d{1,2})-([A-Za-z]{3})-(\d{4})$", s)
    if m:
        mon = MONTHS.get(m.group(2).upper())
        if mon:
            return "%04d-%02d-%02d" % (int(m.group(3)), mon, int(m.group(1)))
    m = re.match(r"^(\d{2})(\d{2})(\d{2})$", s)
    if m:
        yy, mm, dd = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mm <= 12 and 1 <= dd <= 31:
            return "%04d-%02d-%02d" % (2000 + yy, mm, dd)
    return s


def _delta_expiry(code):
    """DDMMYY (e.g. '271226') -> '2026-12-27'."""
    m = re.match(r"^(\d{2})(\d{2})(\d{2})$", str(code or ""))
    if not m:
        return str(code or "")
    dd, mm, yy = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if 1 <= mm <= 12 and 1 <= dd <= 31:
        return "%04d-%02d-%02d" % (2000 + yy, mm, dd)
    return str(code)


def _read_offline(path):
    if not os.path.isfile(path):
        raise OptionError("no offline file at %s" % path)
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as fh:
        return json.loads(fh.read())


def _http_json(url, headers=None, timeout=20):
    hdrs = {"User-Agent": BROWSER_UA, "Accept": "application/json,*/*"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def fetch_nse_json(symbol, expiry=None):
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    hdrs = {
        "User-Agent": BROWSER_UA,
        "Accept": "application/json,text/html,application/xhtml+xml,*/*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": NSE_CHAIN_PAGE,
    }
    try:
        with opener.open(urllib.request.Request(NSE_CHAIN_PAGE, headers=hdrs), timeout=20) as r0:
            r0.read()
    except (urllib.error.HTTPError, urllib.error.URLError, OSError):
        pass
    kind = "Indices" if symbol in NSE_INDICES else "Equity"
    urls = [NSE_V3_URL % (kind, urllib.parse.quote(symbol))]
    if expiry:
        urls[0] += "&expiry=" + urllib.parse.quote(expiry)
    urls.append((NSE_IDX_URL if kind == "Indices" else NSE_EQ_URL) % urllib.parse.quote(symbol))
    last_err = None
    for url in urls:
        try:
            with opener.open(urllib.request.Request(url, headers=hdrs), timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
                if data and isinstance(data, dict) and (data.get("records") or data.get("filtered")):
                    return data
        except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as e:
            last_err = e
    raise OptionError("NSE option chain unavailable for %s (%s). Save JSON manually and pass --offline FILE." % (symbol, last_err))


def fetch_delta_json(asset):
    last_err = None
    for host in DELTA_HOSTS:
        url = host + (DELTA_TICKERS_PATH % urllib.parse.quote(asset))
        try:
            return _http_json(url)
        except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as e:
            last_err = e
    raise OptionError("Delta Exchange option chain unavailable for %s (%s)" % (asset, last_err))


def fetch_yahoo_options_json(symbol, expiry=None):
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    hdrs = {"User-Agent": BROWSER_UA, "Accept": "application/json,*/*"}
    try:
        with opener.open(urllib.request.Request(YAHOO_COOKIE_URL, headers=hdrs), timeout=10) as r0:
            r0.read()
    except (urllib.error.HTTPError, urllib.error.URLError, OSError):
        pass
    try:
        with opener.open(urllib.request.Request(YAHOO_CRUMB_URL, headers=hdrs), timeout=10) as rc:
            crumb = rc.read().decode("utf-8", "replace").strip()
        if not crumb:
            raise OptionError("Yahoo returned empty crumb")
        url = YAHOO_OPT_URL % (urllib.parse.quote(symbol), urllib.parse.quote(crumb))
        with opener.open(urllib.request.Request(url, headers=hdrs), timeout=15) as ro:
            doc = json.loads(ro.read().decode("utf-8", "replace"))
        if expiry:
            res = ((doc.get("optionChain") or {}).get("result") or [{}])[0] or {}
            exps = res.get("expirationDates") or []
            want_iso = _norm_expiry(expiry)
            match_ts = None
            for ts in exps:
                iso = datetime.datetime.fromtimestamp(int(ts), datetime.timezone.utc).strftime("%Y-%m-%d")
                if iso == want_iso or str(ts) == str(expiry):
                    match_ts = int(ts)
                    break
            if match_ts is not None:
                with opener.open(urllib.request.Request(url + ("&date=%d" % match_ts), headers=hdrs), timeout=15) as r2:
                    doc = json.loads(r2.read().decode("utf-8", "replace"))
        return doc
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as e:
        raise OptionError("Yahoo options unavailable for %s (%s)" % (symbol, e))


def fetch_cboe_json(symbol, expiry=None):
    cands = [("_" + symbol) if symbol in CBOE_INDEX_SYMS else symbol,
             symbol if symbol in CBOE_INDEX_SYMS else ("_" + symbol)]
    last_err = None
    for c in cands:
        try:
            return _http_json(CBOE_URL % urllib.parse.quote(c))
        except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as e:
            last_err = e
    try:
        return fetch_yahoo_options_json(symbol, expiry=expiry)
    except OptionError as ye:
        raise OptionError("US option chain unavailable for %s (CBOE: %s; Yahoo: %s)" % (symbol, last_err, ye))


# ---------------------------------------------------------------- parsers

def _pick_expiry(expiries, want):
    if not expiries:
        return ""
    if not want:
        return expiries[0]
    w_iso = _norm_expiry(want)
    for e in expiries:
        if e == want or _norm_expiry(e) == w_iso:
            return e
    raise OptionError("expiry %r not found; available: %s" % (want, ", ".join(expiries[:6])))


def parse_nse_option_chain(doc, symbol, expiry=None):
    records = doc.get("records") or doc.get("filtered") or {}
    raw_rows = records.get("data") or ((doc.get("filtered") or {}).get("data")) or []
    expiries = list(records.get("expiryDates") or [])
    if not expiries:
        seen_exp = []
        for r in raw_rows:
            ed = r.get("expiryDate") or r.get("expiryDates")
            if ed and ed not in seen_exp:
                seen_exp.append(ed)
        expiries = seen_exp
    chosen = _pick_expiry(expiries, expiry)
    chosen_iso = _norm_expiry(chosen)

    spot = _f(records.get("underlyingValue"))
    by_strike = {}
    for row in raw_rows:
        r_exp = row.get("expiryDate") or chosen
        if chosen and r_exp and r_exp != chosen and _norm_expiry(r_exp) != chosen_iso:
            continue
        k = _f(row.get("strikePrice"))
        if k is None:
            continue
        entry = by_strike.setdefault(k, {"strike": k, "ce": None, "pe": None})
        for side_key, leg_key in (("CE", "ce"), ("ce", "ce"), ("PE", "pe"), ("pe", "pe")):
            leg = row.get(side_key)
            if not isinstance(leg, dict):
                continue
            if spot is None:
                spot = _f(leg.get("underlyingValue"))
            entry[leg_key] = {
                "oi": _i(leg.get("openInterest")),
                "chg_oi": _i(leg.get("changeinOpenInterest")),
                "volume": _i(leg.get("totalTradedVolume")),
                "iv": _f(leg.get("impliedVolatility")),
                "ltp": _f(leg.get("lastPrice")),
                "bid": _f(leg.get("bidprice") or leg.get("buyPrice1")),
                "ask": _f(leg.get("askPrice") or leg.get("sellPrice1")),
            }
    return {
        "symbol": symbol,
        "market": "india",
        "currency": "INR",
        "source": "NSE India",
        "spot": spot,
        "expiry": chosen or chosen_iso,
        "expiry_iso": chosen_iso,
        "expiries": expiries,
        "rows": [by_strike[k] for k in sorted(by_strike)],
    }


def parse_delta_option_chain(doc, symbol, expiry=None):
    items = doc.get("result") if isinstance(doc, dict) else doc
    parsed = []
    spot = None
    for it in (items or []):
        ct = str(it.get("contract_type") or "").lower()
        if ct not in ("call_options", "put_options"):
            continue
        k = _f(it.get("strike_price"))
        if k is None:
            continue
        if spot is None:
            spot = _f(it.get("spot_price"))
        tsym = str(it.get("symbol") or "")
        m = re.match(r"^[CP]-[A-Z0-9]+-\d+(?:\.\d+)?-(\d{6})$", tsym)
        exp_iso = _delta_expiry(m.group(1)) if m else _norm_expiry(it.get("expiry_date") or "")
        quotes = it.get("quotes") or {}
        greeks = it.get("greeks") or {}
        parsed.append({
            "side": "ce" if ct == "call_options" else "pe",
            "strike": k,
            "expiry": exp_iso,
            "leg": {
                "oi": _f(it.get("open_interest")) or 0.0,
                "chg_oi": None,
                "volume": _f(it.get("volume")) or 0.0,
                "iv": _f(it.get("implied_volatility") or quotes.get("mark_iv")),
                "ltp": _f(it.get("mark_price") or it.get("last_traded_price") or it.get("close")),
                "bid": _f(quotes.get("best_bid")),
                "ask": _f(quotes.get("best_ask")),
                "delta": _f(greeks.get("delta")),
            },
        })
    expiries = sorted({p["expiry"] for p in parsed if p["expiry"]})
    chosen = _pick_expiry(expiries, expiry)
    by_strike = {}
    for p in parsed:
        if chosen and p["expiry"] and p["expiry"] != chosen:
            continue
        entry = by_strike.setdefault(p["strike"], {"strike": p["strike"], "ce": None, "pe": None})
        entry[p["side"]] = p["leg"]
    return {
        "symbol": symbol,
        "market": "crypto",
        "currency": "USD",
        "source": "Delta Exchange",
        "spot": spot,
        "expiry": chosen,
        "expiry_iso": chosen,
        "expiries": expiries,
        "rows": [by_strike[k] for k in sorted(by_strike)],
    }


def parse_cboe_option_chain(doc, symbol, expiry=None):
    data = doc.get("data") or {}
    spot = _f(data.get("current_price"))
    parsed = []
    for it in (data.get("options") or []):
        opt = str(it.get("option") or "").strip().upper()
        m = re.match(r"^[A-Z^_]+?(\d{6})([CP])(\d{8})$", opt)
        if not m:
            continue
        exp_iso = _norm_expiry(m.group(1))
        side = "ce" if m.group(2) == "C" else "pe"
        k = int(m.group(3)) / 1000.0
        iv_raw = _f(it.get("iv"))
        iv_pct = (iv_raw * 100.0) if (iv_raw is not None and iv_raw <= 3.0) else iv_raw
        parsed.append({
            "side": side,
            "strike": k,
            "expiry": exp_iso,
            "leg": {
                "oi": _i(it.get("open_interest")),
                "chg_oi": None,
                "volume": _i(it.get("volume")),
                "iv": iv_pct,
                "ltp": _f(it.get("last_trade_price") or it.get("theoretical_price")),
                "bid": _f(it.get("bid")),
                "ask": _f(it.get("ask")),
                "delta": _f(it.get("delta")),
            },
        })
    expiries = sorted({p["expiry"] for p in parsed if p["expiry"]})
    chosen = _pick_expiry(expiries, expiry)
    by_strike = {}
    for p in parsed:
        if chosen and p["expiry"] != chosen:
            continue
        entry = by_strike.setdefault(p["strike"], {"strike": p["strike"], "ce": None, "pe": None})
        entry[p["side"]] = p["leg"]
    return {
        "symbol": symbol,
        "market": "us",
        "currency": "USD",
        "source": "CBOE Delayed Quotes",
        "spot": spot,
        "expiry": chosen,
        "expiry_iso": chosen,
        "expiries": expiries,
        "rows": [by_strike[k] for k in sorted(by_strike)],
    }


def parse_yahoo_option_chain(doc, symbol, expiry=None):
    res_list = ((doc.get("optionChain") or {}).get("result") or [])
    if not res_list:
        err = ((doc.get("optionChain") or {}).get("error") or {})
        raise OptionError("Yahoo options empty for %s: %s" % (symbol, err.get("description") or "no result"))
    res = res_list[0] or {}
    quote = res.get("quote") or {}
    spot = _f(quote.get("regularMarketPrice") or quote.get("postMarketPrice") or quote.get("preMarketPrice"))
    exp_ts_list = [int(t) for t in (res.get("expirationDates") or []) if t is not None]
    expiries = [datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%d") for t in exp_ts_list]
    opt_blocks = res.get("options") or []
    block_exps = [
        datetime.datetime.fromtimestamp(int(b.get("expirationDate")), datetime.timezone.utc).strftime("%Y-%m-%d")
        for b in opt_blocks if b.get("expirationDate") is not None
    ]
    if not expiries:
        expiries = block_exps
    chosen = _pick_expiry(expiries, expiry)
    chosen_block = None
    for b in opt_blocks:
        ts = b.get("expirationDate")
        if ts is None:
            continue
        b_iso = datetime.datetime.fromtimestamp(int(ts), datetime.timezone.utc).strftime("%Y-%m-%d")
        if not chosen or b_iso == _norm_expiry(chosen):
            chosen_block = b
            break
    if chosen_block is None and opt_blocks:
        chosen_block = opt_blocks[0]
        ts = chosen_block.get("expirationDate")
        if ts is not None:
            chosen = datetime.datetime.fromtimestamp(int(ts), datetime.timezone.utc).strftime("%Y-%m-%d")
    by_strike = {}
    for side_key, leg_key in (("calls", "ce"), ("puts", "pe")):
        for it in (chosen_block or {}).get(side_key) or []:
            k = _f(it.get("strike"))
            if k is None:
                continue
            iv_raw = _f(it.get("impliedVolatility"))
            iv_pct = (iv_raw * 100.0) if (iv_raw is not None and iv_raw <= 3.0) else iv_raw
            entry = by_strike.setdefault(k, {"strike": k, "ce": None, "pe": None})
            entry[leg_key] = {
                "oi": _i(it.get("openInterest")),
                "chg_oi": None,
                "volume": _i(it.get("volume")),
                "iv": iv_pct,
                "ltp": _f(it.get("lastPrice")),
                "bid": _f(it.get("bid")),
                "ask": _f(it.get("ask")),
            }
    return {
        "symbol": symbol,
        "market": "us",
        "currency": "USD",
        "source": "Yahoo Options",
        "spot": spot,
        "expiry": chosen,
        "expiry_iso": _norm_expiry(chosen),
        "expiries": expiries,
        "rows": [by_strike[k] for k in sorted(by_strike)],
    }


# ---------------------------------------------------------------- analytics

def analyze_chain(chain, num_strikes=10):
    rows = chain["rows"]
    if not rows:
        raise OptionError("no option strikes found for %s (%s)" % (chain["symbol"], chain.get("expiry") or "default"))
    spot = chain.get("spot")
    strikes = [r["strike"] for r in rows]
    atm_idx = min(range(len(strikes)), key=lambda i: abs(strikes[i] - spot)) if spot else (len(strikes) // 2)
    atm = strikes[atm_idx]

    ce_oi = sum((r["ce"]["oi"] or 0) for r in rows if r["ce"])
    pe_oi = sum((r["pe"]["oi"] or 0) for r in rows if r["pe"])
    ce_vol = sum((r["ce"]["volume"] or 0) for r in rows if r["ce"])
    pe_vol = sum((r["pe"]["volume"] or 0) for r in rows if r["pe"])

    pcr_oi = round(pe_oi / float(ce_oi), 2) if ce_oi > 0 else None
    pcr_vol = round(pe_vol / float(ce_vol), 2) if ce_vol > 0 else None

    max_pain = None
    if ce_oi > 0 or pe_oi > 0:
        best_payout = None
        for settle in strikes:
            payout = 0.0
            for r in rows:
                k = r["strike"]
                if r["ce"] and settle > k:
                    payout += (settle - k) * (r["ce"]["oi"] or 0)
                if r["pe"] and settle < k:
                    payout += (k - settle) * (r["pe"]["oi"] or 0)
            if best_payout is None or payout < best_payout:
                best_payout = payout
                max_pain = settle

    top_calls = sorted(
        [{"strike": r["strike"], "oi": r["ce"]["oi"]} for r in rows if r["ce"] and (r["ce"]["oi"] or 0) > 0],
        key=lambda x: -x["oi"],
    )[:3]
    top_puts = sorted(
        [{"strike": r["strike"], "oi": r["pe"]["oi"]} for r in rows if r["pe"] and (r["pe"]["oi"] or 0) > 0],
        key=lambda x: -x["oi"],
    )[:3]

    lo = max(0, atm_idx - max(1, num_strikes))
    hi = min(len(rows), atm_idx + max(1, num_strikes) + 1)
    window = rows[lo:hi]

    return dict(chain, atm=atm, ce_oi=ce_oi, pe_oi=pe_oi, ce_vol=ce_vol, pe_vol=pe_vol,
                pcr_oi=pcr_oi, pcr_vol=pcr_vol, max_pain=max_pain,
                resistance=top_calls, support=top_puts, window=window)


def _fmt_k(x):
    return str(int(x)) if float(x) == int(x) else ("%.2f" % x)


def _fmt_oi(x):
    if x is None:
        return "-"
    if float(x) >= 1000:
        return "{:,.0f}".format(float(x))
    return str(int(x)) if float(x) == int(x) else ("%.2f" % float(x))


def _fmt_px(x):
    if x is None:
        return "-"
    return ("%.4f" % x) if (0 < abs(x) < 1) else ("%.2f" % x)


def _fmt_iv(x):
    return ("%.1f%%" % x) if x is not None else "-"


def render_chain(res):
    cs = "\u20b9" if res["currency"] == "INR" else "$"
    spot_s = ("%s%s" % (cs, _fmt_px(res["spot"]))) if res["spot"] is not None else "n/a"
    out = [
        "Option Chain: %s (%s, %s)  Expiry: %s" % (res["symbol"], res["market"].upper(), res["source"], res["expiry"] or "nearest"),
        "  Spot: %s  |  ATM: %s  |  Max Pain: %s  |  PCR(OI): %s  |  PCR(Vol): %s" % (
            spot_s, _fmt_k(res["atm"]), _fmt_k(res["max_pain"]) if res["max_pain"] is not None else "-",
            ("%.2f" % res["pcr_oi"]) if res["pcr_oi"] is not None else "-",
            ("%.2f" % res["pcr_vol"]) if res["pcr_vol"] is not None else "-",
        ),
        "  Total CE OI: %s  |  Total PE OI: %s" % (_fmt_oi(res["ce_oi"]), _fmt_oi(res["pe_oi"])),
    ]
    if res["resistance"]:
        out.append("  Call Resistance (top OI): " + ", ".join("%s (%s)" % (_fmt_k(x["strike"]), _fmt_oi(x["oi"])) for x in res["resistance"]))
    if res["support"]:
        out.append("  Put Support (top OI):     " + ", ".join("%s (%s)" % (_fmt_k(x["strike"]), _fmt_oi(x["oi"])) for x in res["support"]))
    if len(res.get("expiries") or []) > 1:
        out.append("  Expiries: " + ", ".join(res["expiries"][:6]))
    out.append("")
    out.append("  %9s %7s %6s %8s | %9s | %-8s %-6s %-7s %-9s" % (
        "CE OI", "CE Vol", "CE IV", "CE LTP", "STRIKE", "PE LTP", "PE IV", "PE Vol", "PE OI"))
    out.append("  " + "-" * 79)
    for r in res["window"]:
        ce = r.get("ce") or {}
        pe = r.get("pe") or {}
        mark = "*" if r["strike"] == res["atm"] else " "
        out.append("  %9s %7s %6s %8s |%s%8s | %-8s %-6s %-7s %-9s" % (
            _fmt_oi(ce.get("oi")), _fmt_oi(ce.get("volume")), _fmt_iv(ce.get("iv")), _fmt_px(ce.get("ltp")),
            mark, _fmt_k(r["strike"]),
            _fmt_px(pe.get("ltp")), _fmt_iv(pe.get("iv")), _fmt_oi(pe.get("volume")), _fmt_oi(pe.get("oi")),
        ))
    out.append("")
    out.append("Education and tooling, not financial advice. Free/delayed option data; verify live quotes on your broker.")
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Option chain analyzer (India NSE, Crypto Delta Exchange, US CBOE).")
    ap.add_argument("symbol", help="underlying ticker (NIFTY, BANKNIFTY, RELIANCE.NS, BTC-USD, SPY, SPX, TSLA)")
    ap.add_argument("--market", default="auto", choices=["auto", "india", "nse", "crypto", "us"])
    ap.add_argument("--expiry", help="expiry date (e.g. 2026-12-31 or 31-Dec-2026)")
    ap.add_argument("--strikes", type=int, default=8, help="strikes above and below ATM to show (default 8)")
    ap.add_argument("--offline", metavar="FILE", help="read saved option chain JSON instead of network")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        mkt = infer_market(a.symbol, a.market)
        sym = clean_symbol(a.symbol, mkt)
        if a.offline:
            raw = _read_offline(a.offline)
        elif mkt == "india":
            raw = fetch_nse_json(sym, a.expiry)
        elif mkt == "crypto":
            raw = fetch_delta_json(sym)
        else:
            raw = fetch_cboe_json(sym, expiry=a.expiry)

        if isinstance(raw, dict) and "optionChain" in raw:
            chain = parse_yahoo_option_chain(raw, sym, a.expiry)
        elif isinstance(raw, dict) and ("records" in raw or "filtered" in raw):
            chain = parse_nse_option_chain(raw, sym, a.expiry)
        elif isinstance(raw, dict) and "data" in raw and isinstance(raw["data"], dict) and "options" in raw["data"]:
            chain = parse_cboe_option_chain(raw, sym, a.expiry)
        elif isinstance(raw, dict) and "result" in raw:
            chain = parse_delta_option_chain(raw, sym, a.expiry)
        elif mkt == "india":
            chain = parse_nse_option_chain(raw, sym, a.expiry)
        elif mkt == "crypto":
            chain = parse_delta_option_chain(raw, sym, a.expiry)
        else:
            chain = parse_cboe_option_chain(raw, sym, a.expiry)

        analyzed = analyze_chain(chain, num_strikes=a.strikes)
        if a.json:
            print(json.dumps(analyzed, indent=2))
        else:
            sys.stdout.write(render_chain(analyzed))
        return 0
    except OptionError as e:
        print("options.py: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
