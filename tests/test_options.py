import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from _load import load

options = load("trader-scanner", "options")
scan = load("trader-scanner", "scan")


def run_opt(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = options.main(argv)
    return code, out.getvalue(), err.getvalue()


class OptionChains(unittest.TestCase):
    def test_market_inference(self):
        self.assertEqual(options.infer_market("NIFTY"), "india")
        self.assertEqual(options.infer_market("BANKNIFTY"), "india")
        self.assertEqual(options.infer_market("RELIANCE.NS"), "india")
        self.assertEqual(options.infer_market("BTC-USD"), "crypto")
        self.assertEqual(options.infer_market("SOL"), "crypto")
        self.assertEqual(options.infer_market("SPY"), "us")
        self.assertEqual(options.infer_market("TSLA"), "us")

    def test_nse_india_option_chain_pcr_and_max_pain(self):
        nse_doc = {
            "records": {
                "underlyingValue": 24510.0,
                "expiryDates": ["24-Dec-2026", "31-Dec-2026"],
                "data": [
                    {
                        "strikePrice": 24400, "expiryDate": "24-Dec-2026",
                        "CE": {"openInterest": 1000, "changeinOpenInterest": 100, "totalTradedVolume": 5000, "impliedVolatility": 13.2, "lastPrice": 210.5},
                        "PE": {"openInterest": 8000, "changeinOpenInterest": 900, "totalTradedVolume": 12000, "impliedVolatility": 14.1, "lastPrice": 75.0},
                    },
                    {
                        "strikePrice": 24500, "expiryDate": "24-Dec-2026",
                        "CE": {"openInterest": 4000, "changeinOpenInterest": 500, "totalTradedVolume": 15000, "impliedVolatility": 12.8, "lastPrice": 145.0},
                        "PE": {"openInterest": 6000, "changeinOpenInterest": 700, "totalTradedVolume": 18000, "impliedVolatility": 13.5, "lastPrice": 128.0},
                    },
                    {
                        "strikePrice": 24600, "expiryDate": "24-Dec-2026",
                        "CE": {"openInterest": 9000, "changeinOpenInterest": 1500, "totalTradedVolume": 20000, "impliedVolatility": 12.1, "lastPrice": 90.0},
                        "PE": {"openInterest": 1000, "changeinOpenInterest": -50, "totalTradedVolume": 5000, "impliedVolatility": 14.0, "lastPrice": 205.0},
                    },
                    {
                        "strikePrice": 24500, "expiryDate": "31-Dec-2026",
                        "CE": {"openInterest": 500, "changeinOpenInterest": 10, "totalTradedVolume": 200, "impliedVolatility": 13.0, "lastPrice": 195.0},
                        "PE": {"openInterest": 500, "changeinOpenInterest": 10, "totalTradedVolume": 200, "impliedVolatility": 13.5, "lastPrice": 170.0},
                    },
                ],
            }
        }
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "nifty.json")
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(nse_doc, fh)
            code, out, err = run_opt(["NIFTY", "--offline", p, "--json"])
            self.assertEqual(code, 0, err)
            res = json.loads(out)
            self.assertEqual((res["symbol"], res["market"], res["currency"], res["atm"]), ("NIFTY", "india", "INR", 24500.0))
            self.assertEqual((res["ce_oi"], res["pe_oi"], res["pcr_oi"]), (14000, 15000, 1.07))
            self.assertEqual(res["max_pain"], 24500.0)
            self.assertEqual(res["resistance"][0]["strike"], 24600.0)
            self.assertEqual(res["support"][0]["strike"], 24400.0)

            # Text output & scan.py options alias
            code, text, err = run_opt(["NIFTY", "--offline", p])
            self.assertEqual(code, 0, err)
            self.assertIn("not financial advice", text)
            self.assertIn("Max Pain: 24500", text)
            buf = io.StringIO()
            with redirect_stdout(buf):
                code2 = scan.main(["options", "NIFTY", "--offline", p, "--expiry", "2026-12-31", "--json"])
            self.assertEqual(code2, 0)
            self.assertEqual(json.loads(buf.getvalue())["expiry"], "31-Dec-2026")

    def test_delta_exchange_crypto_option_chain(self):
        delta_doc = {
            "success": True,
            "result": [
                {"symbol": "C-BTC-95000-271226", "contract_type": "call_options", "strike_price": "95000",
                 "spot_price": "96200", "mark_price": "2400", "volume": 120, "open_interest": "300",
                 "implied_volatility": "55.0"},
                {"symbol": "P-BTC-95000-271226", "contract_type": "put_options", "strike_price": "95000",
                 "spot_price": "96200", "mark_price": "1100", "volume": 240, "open_interest": "600",
                 "implied_volatility": "58.2"},
                {"symbol": "C-BTC-98000-271226", "contract_type": "call_options", "strike_price": "98000",
                 "spot_price": "96200", "mark_price": "900", "volume": 180, "open_interest": "500",
                 "implied_volatility": "54.0"},
            ],
        }
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "btc.json")
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(delta_doc, fh)
            code, out, err = run_opt(["BTC-USD", "--offline", p, "--json"])
            self.assertEqual(code, 0, err)
            res = json.loads(out)
            self.assertEqual((res["symbol"], res["market"], res["currency"], res["expiry"]),
                             ("BTC", "crypto", "USD", "2026-12-27"))
            self.assertEqual((res["ce_oi"], res["pe_oi"], res["pcr_oi"]), (800.0, 600.0, 0.75))

    def test_cboe_us_option_chain(self):
        cboe_doc = {
            "timestamp": "2026-10-19 10:15:00",
            "data": {
                "current_price": 581.2,
                "options": [
                    {"option": "SPY261023C00580000", "bid": 4.2, "ask": 4.4, "last_trade_price": 4.3,
                     "volume": 1200, "open_interest": 5000, "iv": 0.165},
                    {"option": "SPY261023P00580000", "bid": 2.9, "ask": 3.1, "last_trade_price": 3.0,
                     "volume": 1800, "open_interest": 7500, "iv": 0.172},
                ],
            },
        }
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "spy.json")
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(cboe_doc, fh)
            code, out, err = run_opt(["SPY", "--offline", p, "--json"])
            self.assertEqual(code, 0, err)
            res = json.loads(out)
            self.assertEqual((res["symbol"], res["market"], res["currency"], res["expiry"], res["atm"]),
                             ("SPY", "us", "USD", "2026-10-23", 580.0))
            self.assertEqual((res["ce_oi"], res["pe_oi"], res["pcr_oi"]), (5000, 7500, 1.5))

    def test_yahoo_us_option_chain_fallback(self):
        exp_ts = 1797292800
        y_doc = {
            "optionChain": {
                "result": [{
                    "underlyingSymbol": "SPY",
                    "expirationDates": [exp_ts],
                    "quote": {"regularMarketPrice": 581.2},
                    "options": [{
                        "expirationDate": exp_ts,
                        "calls": [{"strike": 580.0, "lastPrice": 4.3, "bid": 4.2, "ask": 4.4,
                                   "volume": 1200, "openInterest": 4000, "impliedVolatility": 0.165}],
                        "puts": [{"strike": 580.0, "lastPrice": 3.0, "bid": 2.9, "ask": 3.1,
                                  "volume": 1500, "openInterest": 6000, "impliedVolatility": 0.175}],
                    }],
                }]
            }
        }
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "spy_y.json")
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(y_doc, fh)
            code, out, err = run_opt(["SPY", "--offline", p, "--json"])
            self.assertEqual(code, 0, err)
            res = json.loads(out)
            self.assertEqual((res["source"], res["market"], res["atm"]), ("Yahoo Options", "us", 580.0))
            self.assertEqual((res["ce_oi"], res["pe_oi"], res["pcr_oi"]), (4000, 6000, 1.5))


if __name__ == "__main__":
    unittest.main()
