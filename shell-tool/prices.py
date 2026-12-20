"""prices.py - daily prices of stocks, funds and indices, and what they show, worked out here and not by the model.

A model describes a chart from its looks, and gets trends and levels wrong. So the tool price_data gives it finished facts: returns, highs
and lows with their dates, the moves between turning points, averages, RSI, swings, drawdown, and one sentence for the trend that follows
from fixed rules. It only describes the past; it says nothing about what to buy or sell.

Source: Yahoo Finance's public chart data (unofficial, no key, for personal use). For NSE shares the last close is compared with the
exchange's own daily file. Prices are adjusted for splits, not for dividends.
"""
import csv
import datetime as dt
import io
import json
import math
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

CHART = "https://query1.finance.yahoo.com/v8/finance/chart/"
SEARCH = "https://query1.finance.yahoo.com/v1/finance/search?newsCount=0&quotesCount=10&q="
NSE_FILE = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{:%d%m%Y}.csv"
UA = {"User-Agent": "alter/1.0"}
PERIODS = ("1m", "3m", "6m", "9m", "1y", "2y", "5y")                 # what the model is offered; start_of() knows more
MAX_SYMBOLS = 20
NAMES = {"nifty": "^NSEI", "nifty 50": "^NSEI", "nifty50": "^NSEI", "sensex": "^BSESN", "bank nifty": "^NSEBANK", "banknifty": "^NSEBANK", "nasdaq": "^IXIC", "nasdaq 100": "^NDX", "s&p 500": "^GSPC", "s&p": "^GSPC",
         "sp500": "^GSPC", "dow": "^DJI", "dow jones": "^DJI", "gold": "GC=F", "silver": "SI=F", "crude": "CL=F", "crude oil": "CL=F", "bitcoin": "BTC-USD", "ethereum": "ETH-USD", "usd inr": "INR=X", "usdinr": "INR=X"}
_cache, _lock = {}, threading.Lock()


class PriceError(Exception):
    pass


def get(url, limit=12 << 20):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
            return r.read(limit)
    except urllib.error.HTTPError as e:
        raise PriceError("not found" if e.code == 404 else f"{urllib.parse.urlsplit(url).hostname} answered HTTP {e.code}")
    except OSError as e:
        raise PriceError(f"{urllib.parse.urlsplit(url).hostname} could not be reached ({e})")


def cached(key, secs, make):
    with _lock:
        hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < secs:
        return hit[1]
    v = make()
    with _lock:
        _cache[key] = (time.monotonic(), v)
        while len(_cache) > 80:
            _cache.pop(next(iter(_cache)))
    return v


# ------------------------------------------------------------------ which one is meant
def resolve(text):
    """-> (symbol, other candidates). NSE:X, BSE:X and full symbols are taken as they are; a name is looked up, Indian listings first."""
    t = " ".join(str(text or "").split())
    if not t or len(t) > 60:
        raise PriceError("give a name or symbol")
    m = re.fullmatch(r"(NSE|BSE)\s*:\s*([A-Za-z0-9&-]{1,20})", t, re.I)
    if m:
        return m[2].upper() + (".NS" if m[1].upper() == "NSE" else ".BO"), []
    if t.lower() in NAMES:
        return NAMES[t.lower()], []
    if re.fullmatch(r"\^[A-Za-z0-9.]{1,12}|[A-Za-z0-9&-]{1,20}\.[A-Za-z]{1,3}|[A-Z0-9]{2,10}=[FX]|[A-Z0-9]{2,10}-USD", t):
        return t.upper(), []
    rows = cached(("find", t.lower()), 86400, lambda: json.loads(get(SEARCH + urllib.parse.quote(t)))).get("quotes") or []
    rows = [r for r in rows if r.get("symbol") and r.get("quoteType") in ("EQUITY", "ETF", "INDEX", "MUTUALFUND", "CRYPTOCURRENCY", "CURRENCY", "FUTURE")]
    if not rows:
        raise PriceError(f"nothing found for \"{t}\"")
    place = {"NSI": 0, "BSE": 2}
    best = min(range(len(rows)), key=lambda i: (place.get(rows[i].get("exchange"), 1), i))
    # an Indian listing only goes first when it is the same company as the best hit: "apple" is not some small Apple in Mumbai
    same = lambda a, b: first_word(a) == first_word(b)      # noqa: E731
    if best and not same(rows[best], rows[0]) and rows[0]["symbol"].split(".")[0] != rows[best]["symbol"].split(".")[0]:
        best = 0
    return rows[best]["symbol"], [f"{r['symbol']} ({r.get('longname') or r.get('shortname') or ''}, {r.get('exchDisp') or r.get('exchange')})" for i, r in enumerate(rows) if i != best][:4]


def first_word(r):
    return re.split(r"\W+", (r.get("longname") or r.get("shortname") or r["symbol"]).lower())[0]


# ------------------------------------------------------------------ the prices
def history(symbol):
    """-> {symbol, name, currency, exchange, rows: [(date, open, high, low, close, volume)]}, oldest first, up to ten years."""
    def load():
        d = json.loads(get(f"{CHART}{urllib.parse.quote(symbol)}?range=10y&interval=1d"))["chart"]
        if d.get("error") or not d.get("result"):
            raise PriceError((d.get("error") or {}).get("description") or "no prices")
        r = d["result"][0]
        m, q, off = r["meta"], r["indicators"]["quote"][0], r["meta"].get("gmtoffset") or 0
        rows = {}
        for i, t in enumerate(r.get("timestamp") or []):
            o, h, lo, c = (q[k][i] for k in ("open", "high", "low", "close"))
            if None in (o, h, lo, c) or min(o, h, lo, c) <= 0:
                continue
            day = (dt.datetime(1970, 1, 1) + dt.timedelta(seconds=t + off)).date()
            rows[day] = (day, o, max(h, o, c), min(lo, o, c), c, q["volume"][i] or 0)          # one row a day: a live one replaces its older copy
        if len(rows) < 2:
            raise PriceError("no daily prices")
        return {"symbol": m["symbol"], "name": m.get("longName") or m.get("shortName") or m["symbol"], "currency": m.get("currency") or "", "exchange": m.get("fullExchangeName") or "", "rows": [rows[k] for k in sorted(rows)]}
    return cached(("history", symbol), 600, load)


def official_close(symbol, day):
    """The close in NSE's own file for that day, or None."""
    try:
        text = cached(("nse", day), 6 * 3600, lambda: get(NSE_FILE.format(day)).decode("utf-8", "replace"))
        for r in csv.DictReader(io.StringIO(text), skipinitialspace=True):
            if r.get("SYMBOL", "").strip() == symbol[:-3] and r.get("SERIES", "").strip() in ("EQ", "BE"):
                return float(r["CLOSE_PRICE"])
    except (PriceError, ValueError, KeyError, csv.Error):
        pass
    return None


# ------------------------------------------------------------------ the arithmetic
def back(day, months):
    y, m = divmod(day.year * 12 + day.month - 1 - months, 12)
    return dt.date(y, m + 1, min(day.day, [31, 29 if y % 4 == 0 and (y % 100 or y % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m]))


def start_of(period, last):
    """The first day of a period such as "9m", "9 months", "2y", "6 weeks", "90d", "ytd"; None when it is not one."""
    t = str(period or "1y").strip().lower()
    if t in ("ytd", "this year", "year to date"):
        return dt.date(last.year, 1, 1)
    m = re.fullmatch(r"(?:last |past )?(\d{1,4}|a|one)?\s*-?(d|days?|w|wks?|weeks?|m|mo|mos|months?|y|yrs?|years?)", t)
    if not m:
        return None
    n, unit = int(m[1]) if (m[1] or "").isdigit() else 1, m[2][0]
    months = n if unit == "m" else n * 12 if unit == "y" else None
    if n < 1 or (months or 0) > 120 or (unit == "w" and n > 520) or (unit == "d" and n > 3650):
        return None
    return back(last, months) if months else last - dt.timedelta(n * (7 if unit == "w" else 1))


def close_on(rows, day):
    """The last close on or before a day."""
    return next((r[4] for r in reversed(rows) if r[0] <= day), None)


def average(rows, n, skip=0):
    part = rows[-n - skip:len(rows) - skip]
    return sum(r[4] for r in part) / n if len(part) == n else None


def rsi(rows, n=14):
    """Wilder's relative strength index of the closes."""
    d = [b[4] - a[4] for a, b in zip(rows, rows[1:])]
    if len(d) < n:
        return None
    up, down = sum(max(x, 0) for x in d[:n]) / n, sum(max(-x, 0) for x in d[:n]) / n
    for x in d[n:]:
        up, down = (up * (n - 1) + max(x, 0)) / n, (down * (n - 1) + max(-x, 0)) / n
    return 50.0 if up == down == 0 else 100.0 if down == 0 else 100 - 100 / (1 + up / down)


def wobble(rows):
    """How much the closes vary from day to day, as a yearly percentage."""
    d = [math.log(b[4] / a[4]) for a, b in zip(rows, rows[1:])]
    if len(d) < 10:
        return None
    m = sum(d) / len(d)
    return math.sqrt(sum((x - m) ** 2 for x in d) / (len(d) - 1)) * math.sqrt(252) * 100


def fall(rows):
    """The largest fall from a high to a later low: (percent, high's date, low's date)."""
    worst, top = (0.0, rows[0][0], rows[0][0]), rows[0]
    for r in rows:
        if r[2] >= top[2]:
            top = r
        elif (p := (r[3] / top[2] - 1) * 100) < worst[0]:
            worst = (p, top[0], r[0])
    return worst


def turns(rows, size):
    """The turning points: highs and lows with a move of at least size percent between them, ending with the last close.
    -> [(date, price, "high" | "low" | "start" | "now")]"""
    out, hi, lo, way = [], rows[0], rows[0], 0
    for r in rows:
        if way >= 0 and r[2] >= hi[2]:
            hi = r
        if way <= 0 and r[3] <= lo[3]:
            lo = r
        if way >= 0 and r[0] > hi[0] and r[3] <= hi[2] * (1 - size / 100):            # came down enough from the high
            out.append((hi[0], hi[2], "high"))
            way, lo = -1, r
        elif way <= 0 and r[0] > lo[0] and r[2] >= lo[3] * (1 + size / 100):          # came up enough from the low
            out.append((lo[0], lo[3], "low"))
            way, hi = 1, r
    if not out or out[0][0] > rows[0][0]:
        out.insert(0, (rows[0][0], rows[0][4], "start"))
    if len(out) > 1 and out[0][2] == "start" and abs(out[1][1] / out[0][1] - 1) * 100 < size / 3:          # it began at a turning point
        out.pop(0)
    if out[-1][0] < rows[-1][0] or out[-1][2] == "start":
        end = (hi[0], hi[2], "high") if way > 0 else (lo[0], lo[3], "low") if way < 0 else None      # the extreme of the move still under way
        if end and end[0] > out[-1][0] and end[0] < rows[-1][0] and abs(rows[-1][4] / end[1] - 1) * 100 >= size / 3:
            out.append(end)
        out.append((rows[-1][0], rows[-1][4], "now"))
    return out


def money(v):
    return f"{v:,.2f}".rstrip("0").rstrip(".") if v < 10 else f"{v:,.2f}" if v < 100 else f"{v:,.1f}"


def pct(v):
    return f"{v:+.1f}%"


def day(d):
    return f"{d.day} {d:%b %Y}"


def trend(rows):
    """One sentence by fixed rules: where the price stands to its 50- and 200-day averages, and which way these go."""
    c, a50, a200 = rows[-1][4], average(rows, 50), average(rows, 200)
    if a50 is None:
        return "too few days for a trend"
    way = (a50 / (average(rows, 50, 20) or a50) - 1) * 100
    short = "rising" if way > 1 else "falling" if way < -1 else "flat"
    if a200 is None:
        return f"{'above' if c > a50 else 'below'} its 50-day average, which is {short}"
    if c > a50 > a200:
        kind = "averages point up (price above the 50-day, 50-day above the 200-day)"
    elif c < a50 < a200:
        kind = "averages point down (price below the 50-day, 50-day below the 200-day)"
    elif c > a50 and c > a200:
        kind = "recovering: above both averages, but the 50-day is still under the 200-day"
    elif c < a50 and c < a200:
        kind = "weakening: below both averages, though the 50-day is still over the 200-day"
    else:
        kind = "no clear long-term trend: between its averages"
    year = close_on(rows, back(rows[-1][0], 12))
    year = (c / year - 1) * 100 if year else 0
    if ("point up" in kind and year < -5) or ("point down" in kind and year > 5):        # the averages see the last months, not the year
        kind += f", yet {pct(year)} over 1 year"
    return f"{kind}. Price {'above' if c > a50 else 'below'} the 50-day average ({pct((c / a50 - 1) * 100)}) and {'above' if c > a200 else 'below'} the 200-day ({pct((c / a200 - 1) * 100)}); the 50-day average is {short}"


def facts(h, period="1y"):
    """Everything about one history, for a period."""
    rows, last = h["rows"], h["rows"][-1]
    part = [r for r in rows if r[0] >= start_of(period, last[0])] or rows[-2:]
    if len(part) < 2:
        part = rows[-2:]
    changes = {}
    for name, since in (("1 week", last[0] - dt.timedelta(7)), ("1 month", back(last[0], 1)), ("3 months", back(last[0], 3)), ("6 months", back(last[0], 6)), ("this year", dt.date(last[0].year - 1, 12, 31)), ("1 year", back(last[0], 12)),
                        ("3 years", back(last[0], 36)), ("5 years", back(last[0], 60))):
        base = close_on(rows, since)
        if base:
            changes[name] = (last[4] / base - 1) * 100
    hi, lo = max(part, key=lambda r: r[2]), min(part, key=lambda r: r[3])
    year = [r for r in rows if r[0] > back(last[0], 12)]
    w = wobble(part)
    # a move counts as one when it is clearly more than the usual up and down of this share
    size = min(25.0, max(4.0, (w or 25) / math.sqrt(252) * 5 * (1.4 if len(part) > 300 else 1)))
    return {"last": last, "before": rows[-2], "changes": changes, "high": hi, "low": lo, "year": (max(r[2] for r in year), min(r[3] for r in year)), "averages": {n: average(rows, n) for n in (20, 50, 200)}, "rsi": rsi(rows[-400:]),
            "wobble": w, "fall": fall(part), "turns": turns(part, size), "size": size, "trend": trend(rows), "part": part, "change": (last[4] / part[0][4] - 1) * 100}


def story(t):
    """The moves between the turning points, in words; a long list keeps the latest ones."""
    moves = [f"{'rose' if b[1] > a[1] else 'fell'} {abs(b[1] / a[1] - 1) * 100:.1f}% from {money(a[1])} ({day(a[0])}) to {money(b[1])} ({day(b[0])})" for a, b in zip(t, t[1:])]
    return ("earlier moves left out; " if len(moves) > 8 else "") + "; then ".join(moves[-8:])


def report(h, period, note=""):
    """One instrument in full, as text for the model."""
    f = facts(h, period)
    last, d = f["last"], (f["last"][4] / f["before"][4] - 1) * 100
    cur = h["currency"]
    out = [f"{h['name']} ({h['symbol']}, {h['exchange']}), prices in {cur}",
           f"LAST CLOSE {money(last[4])} on {day(last[0])}, {pct(d)} on the day (open {money(last[1])}, high {money(last[2])}, low {money(last[3])}, volume {last[5]:,}){note}",
           f"PERIOD {day(f['part'][0][0])} to {day(last[0])}: {pct(f['change'])}. Highest {money(f['high'][2])} on {day(f['high'][0])}, lowest {money(f['low'][3])} on {day(f['low'][0])}. "
           f"Now {pct((last[4] / f['high'][2] - 1) * 100)} from that high, {pct((last[4] / f['low'][3] - 1) * 100)} from that low",
           "MOVES in the period, oldest first (turns of at least " + f"{f['size']:.0f}%): {story(f['turns'])}",
           f"TREND: {f['trend']}",
           "CHANGE over " + ", ".join(f"{k} {pct(v)}" for k, v in f["changes"].items()),
           f"52 WEEKS: high {money(f['year'][0])}, low {money(f['year'][1])}",
           "AVERAGES: " + ", ".join(f"{n}-day {money(v)}" for n, v in f["averages"].items() if v)
           + (f". RSI(14) {f['rsi']:.0f}" if f["rsi"] is not None else "") + (f". Yearly volatility {f['wobble']:.0f}%" if f["wobble"] else ""),
           f"LARGEST FALL in the period: {f['fall'][0]:.1f}%, {day(f['fall'][1])} to {day(f['fall'][2])}" if f["fall"][0] < 0 else "LARGEST FALL in the period: none"]
    out.append(closes(f["part"], 26))
    return "\n".join(out)


def closes(part, about):
    step = max(1, len(part) // about)
    return "CLOSES for a chart: " + ", ".join(f"{p[0].isoformat()} {p[4]:.2f}" for p in part[::-1][::step][::-1])


def line(h, period):
    """One instrument in a row, for comparing several."""
    f = facts(h, period)
    g = lambda k: pct(f["changes"][k]) if k in f["changes"] else "-"      # noqa: E731
    return (f"{h['symbol']} | {h['name'][:40]} | {h['currency']} {money(f['last'][4])} ({day(f['last'][0])}) | 1 month {g('1 month')} | this year {g('this year')} | 1 year {g('1 year')} | "
            f"from 52-week high {pct((f['last'][4] / f['year'][0] - 1) * 100)} | volatility {f['wobble'] or 0:.0f}% | RSI {f['rsi'] or 0:.0f} | {f['trend'].split('.')[0]} | latest move: {story(f['turns'][-2:])}\n"
            + closes(f["part"], 13))


def tool(args):
    """price_data(symbols, period). -> (text for the model, failed)"""
    want = args.get("symbols")
    want = [want] if isinstance(want, str) else want
    if not isinstance(want, list) or not want or not all(isinstance(x, str) for x in want):
        return "error: give symbols, a list of names or symbols", True
    want = list(dict.fromkeys(" ".join(x.split()) for x in want if x.strip()))
    if len(want) > MAX_SYMBOLS:
        return f"error: at most {MAX_SYMBOLS} at a time", True
    period = str(args.get("period") or "1y")
    if start_of(period, dt.date.today()) is None:
        return f"error: {period!r} is not a period; use for example 3m, 9m, 1y, 5y (up to 10y) or ytd", True

    def one(text):
        try:
            symbol, others = resolve(text)
            h, note = history(symbol), ""
            if symbol.endswith(".NS") and len(want) == 1:
                nse = official_close(symbol, h["rows"][-1][0])
                if nse is not None:
                    same = abs(nse - h["rows"][-1][4]) < max(0.06, nse * 0.0002)
                    note = ", confirmed by NSE's own daily file" if same else f". NOTE: NSE's own daily file says {money(nse)}"
            return (report(h, period, note) + (f"\nASKED FOR \"{text}\"; others with that name: {'; '.join(others)}" if others else "")) if len(want) == 1 else line(h, period), True
        except (PriceError, ValueError, KeyError, TypeError, IndexError) as e:
            return f"{text}: {e if isinstance(e, PriceError) else 'the prices came in a form Alter does not know'}", False
    with ThreadPoolExecutor(min(6, len(want))) as ex:
        got = list(ex.map(one, want))
    if not any(ok for _, ok in got):
        return "error: " + "; ".join(t for t, _ in got), True
    return ("PRICE FACTS, worked out by Alter from daily prices (Yahoo Finance, adjusted for splits, not for dividends; they can be late or have gaps). Use these figures and this trend as they are; do not judge by the look of a chart. "
            "They describe the past. Do not tell the person to buy or sell.\n\n" + "\n\n".join(t for t, _ in got)), False
