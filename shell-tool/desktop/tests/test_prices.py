"""test_prices.py - the price arithmetic on made-up prices with known answers. Offline.

    python -I test_prices.py
"""
import datetime as dt
import json
import os
import sys
import unittest

SHELL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SHELL)
import prices as P      # noqa: E402

START = dt.date(2025, 1, 1)


def rows(closes, spread=0.0):
    """One row a day, also on weekends: the dates are then easy to check."""
    return [(START + dt.timedelta(i), c, c * (1 + spread), c * (1 - spread), c, 100) for i, c in enumerate(closes)]


def path(*points, days=40):
    """Straight moves between the points, `days` days each."""
    out = [points[0]]
    for a, b in zip(points, points[1:]):
        out += [a + (b - a) * k / days for k in range(1, days + 1)]
    return out


def hist(closes, symbol="X.NS"):
    return {"symbol": symbol, "name": "X Ltd", "currency": "INR", "exchange": "NSE", "rows": rows(closes)}


class Arithmetic(unittest.TestCase):
    def test_turning_points(self):
        t = P.turns(rows(path(1400, 1470, 1150, 1400, 1246)), 8)
        self.assertEqual([(round(p), k) for _, p, k in t], [(1400, "start"), (1470, "high"), (1150, "low"), (1400, "high"), (1246, "now")])
        self.assertEqual([d for d, _, _ in t], [START + dt.timedelta(40 * i) for i in range(5)])
        s = P.story(t)                                                # the case the model got wrong by eye
        self.assertTrue(s.endswith("then rose 21.7% from 1,150.0 (22 Mar 2025) to 1,400.0 (1 May 2025); then fell 11.0% from 1,400.0 (1 May 2025) to 1,246.0 (10 Jun 2025)"), s)
        self.assertEqual([k for *_, k in P.turns(rows(path(100, 102, 100, 103)), 8)], ["start", "now"])
        self.assertEqual([k for *_, k in P.turns(rows(path(100, 200)), 8)][-1], "now")
        self.assertEqual([k for *_, k in P.turns(rows(path(200, 100)), 8)][-1], "now")
        self.assertEqual([(round(p), k) for _, p, k in P.turns(rows(path(100, 150, 120, 180, 170)), 10)], [(100, "low"), (150, "high"), (120, "low"), (180, "high"), (170, "now")])

    def test_turns_alternate_whatever_comes(self):
        import random
        r = random.Random(7)
        for _ in range(200):
            c = [100.0]
            for _ in range(r.randint(3, 300)):
                c.append(max(1.0, c[-1] * (1 + r.gauss(0, 0.02))))
            t = P.turns(rows(c, 0.004), 6)
            self.assertEqual((t[0][0], t[-1][0], t[-1][2]), (t[0][0], START + dt.timedelta(len(c) - 1), "now"))
            self.assertEqual([d for d, *_ in t], sorted(d for d, *_ in t))
            k = [x for *_, x in t if x in ("high", "low")]
            self.assertFalse(any(a == b for a, b in zip(k, k[1:])), k)

    def test_returns_and_averages(self):
        c = [100.0] * 364 + [110.0]                                   # 1 Jan 2025 ... 31 Dec 2025
        f = P.facts(hist(c), "1y")
        self.assertEqual({k: round(v, 6) for k, v in f["changes"].items()}, {"1 week": 10.0, "1 month": 10.0, "3 months": 10.0, "6 months": 10.0})      # no price at the end of 2024: no "this year"
        self.assertAlmostEqual(f["averages"][50], (49 * 100 + 110) / 50)
        self.assertIsNone(P.average(rows([1, 2]), 5))
        self.assertEqual(P.back(dt.date(2026, 3, 31), 1), dt.date(2026, 2, 28))
        self.assertEqual(P.back(dt.date(2024, 3, 31), 1), dt.date(2024, 2, 29))
        self.assertEqual(P.back(dt.date(2026, 1, 15), 12), dt.date(2025, 1, 15))

    def test_periods(self):
        last = dt.date(2026, 12, 18)
        for p, want in (("9m", (2026, 3, 18)), ("9 months", (2026, 3, 18)), ("9mo", (2026, 3, 18)), ("last 9 months", (2026, 3, 18)), ("1Y", (2025, 12, 18)), ("2 years", (2024, 12, 18)), ("6 weeks", (2026, 11, 6)),
                        ("90d", (2026, 9, 19)), ("ytd", (2026, 1, 1)), ("", (2025, 12, 18)), (None, (2025, 12, 18)), ("month", (2026, 11, 18)), ("10y", (2016, 12, 18))):
            self.assertEqual(P.start_of(p, last), dt.date(*want), p)
        for p in ("soon", "0m", "99y", "9 m 3 d", "-3m", "max"):
            self.assertIsNone(P.start_of(p, last), p)
        self.assertTrue(P.tool({"symbols": ["NSE:X"], "period": "soon"})[1])           # said, instead of quietly another period

    def test_rsi(self):
        # the worked example most textbooks use (14 days): 70.46, then 66.25
        c = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28, 46.00]
        self.assertAlmostEqual(P.rsi(rows(c[:15])), 70.46, delta=0.15)
        self.assertAlmostEqual(P.rsi(rows(c)), 66.25, delta=0.15)
        self.assertEqual((P.rsi(rows(range(1, 40))), P.rsi(rows([5] * 40)), P.rsi(rows([1, 2]))), (100.0, 50.0, None))

    def test_largest_fall(self):
        p, a, b = P.fall(rows(path(100, 200, 120, 300, 240, days=10)))
        self.assertEqual((round(p), a, b), (-40, START + dt.timedelta(10), START + dt.timedelta(20)))
        self.assertEqual(P.fall(rows(range(1, 30)))[0], 0.0)

    def test_trend_rules(self):
        for c, want in ((path(100, 300, days=300), "averages point up"), (path(300, 100, days=300), "averages point down"), (path(300, 100, days=250) + [230] * 12, "recovering"), (path(100, 300, days=250) + [170] * 12, "weakening"),
                        ([100] * 20, "too few days")):
            self.assertTrue(P.trend(rows(c)).startswith(want), (want, P.trend(rows(c))))
        self.assertIn("yet -", P.trend(rows(path(400, 100, days=160) + path(100, 220, days=230)[1:])))           # up by its averages, down on the year
        self.assertIn("is falling", P.trend(rows(path(300, 100, days=300))))


class Tool(unittest.TestCase):
    def setUp(self):
        P._cache.clear()
        self.asked = []
        real = P.get
        self.addCleanup(setattr, P, "get", real)
        P.get = self.get

    def get(self, url, *_):
        self.asked.append(url)
        if "finance/search" in url:
            ind, us = {"exchange": "NSI", "symbol": "INFY.NS", "longname": "Infosys Limited", "quoteType": "EQUITY"}, {"exchange": "NYQ", "symbol": "INFY", "longname": "Infosys Limited", "quoteType": "EQUITY"}
            apple = {"exchange": "NMS", "symbol": "AAPL", "longname": "Apple Inc.", "quoteType": "EQUITY"}
            return json.dumps({"quotes": [] if "zzz" in url else [apple, {**ind, "symbol": "APOLLO.NS", "longname": "Apollo Tyres"}] if "apple" in url.lower() else [us, ind]}).encode()
        if "nsearchives" in url:
            return b"SYMBOL, SERIES, DATE1, CLOSE_PRICE\nX, EQ, d, 110.00\nY, EQ, d, 1.00\n"
        if "BAD" in url:
            raise P.PriceError("not found")
        sym = url.split("/chart/")[1].split("?")[0]
        c = [100.0] * 250 + [None, 110.0]
        return json.dumps({"chart": {"result": [{"meta": {"symbol": sym, "currency": "INR", "gmtoffset": 19800, "longName": "X Ltd", "fullExchangeName": "NSE"}, "timestamp": [1735702200 + 86400 * i for i in range(252)],
                                                 "indicators": {"quote": [{k: c for k in ("open", "high", "low", "close")} | {"volume": [5] * 252}]}}]}}).encode()

    def test_one_symbol(self):
        text, failed = P.tool({"symbols": ["NSE:X"], "period": "6m"})
        self.assertFalse(failed, text)
        self.assertIn("LAST CLOSE 110.0 on 9 Sep 2025, +10.0% on the day", text)
        self.assertIn("confirmed by NSE's own daily file", text)
        self.assertIn("Do not tell the person to buy or sell", text)
        P._cache.clear()
        self.assertIn("NSE's own daily file says 1", P.tool({"symbols": ["NSE:Y"]})[0])

    def test_who_is_meant(self):
        self.assertEqual([P.resolve(x)[0] for x in ("NSE:reliance", "BSE: TCS", "RELIANCE.NS", "nifty 50", "Infosys", "apple", "BTC-USD")], ["RELIANCE.NS", "TCS.BO", "RELIANCE.NS", "^NSEI", "INFY.NS", "AAPL", "BTC-USD"])
        for bad in ("zzz", "", "x" * 80):
            with self.assertRaises(P.PriceError):
                P.resolve(bad)

    def test_a_comparison_has_the_closes_for_a_chart(self):
        self.assertEqual(P.closes([(dt.date(2026, 1, 1) + dt.timedelta(i), 0, 0, 0, 10 + i, 0) for i in range(4)], 2), "CLOSES for a chart: 2026-01-02 11.00, 2026-01-04 13.00")

    def test_several_and_bad_ones(self):
        text, failed = P.tool({"symbols": ["NSE:X", "NSE:BAD", "NSE:X"]})
        self.assertFalse(failed)
        self.assertEqual((text.count("X.NS |"), "NSE:BAD: not found" in text), (1, True))
        for bad in ({}, {"symbols": []}, {"symbols": [1]}, {"symbols": ["NSE:BAD"]}, {"symbols": [f"NSE:A{i}" for i in range(30)]}):
            self.assertTrue(P.tool(bad)[1], bad)


if __name__ == "__main__":
    unittest.main(verbosity=1)
