"""hard.py - harder tasks for the comparison: one small but real program (shopkit) with faults whose cause lies away from where they show, a feature across
several files, a report that is far too slow, and a missing rule that must fail loudly. Every task has hidden tests that the worker never sees.

    python -I hard.py        proves the hidden tests: they fail on the task as given, pass on a right solution, and stay failing on a typical half fix
Registers its tasks in tasks.TASKS with the kind "hard"; run_compare.py imports it.
"""
import datetime as dt
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tasks as T                   # noqa: E402

BASE = {
"money.py": '''from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def money(x):
    """An amount in euros, rounded to whole cents (half up)."""
    return Decimal(str(x)).quantize(CENT, rounding=ROUND_HALF_UP)


def fmt(d):
    return f"{money(d):,.2f}"
''',
"catalog.py": '''import json
from dataclasses import dataclass

from money import money


@dataclass
class Product:
    sku: str
    name: str
    price: object
    tax_class: str = "standard"


class Catalog:
    def __init__(self, products=()):
        self.items = {p.sku: p for p in products}

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as f:
            rows = json.load(f)
        return cls(Product(r["sku"], r["name"], money(r["price"]), r.get("tax_class", "standard")) for r in rows)

    def get(self, sku):
        if sku not in self.items:
            raise KeyError(f"unknown product {sku}")
        return self.items[sku]
''',
"cart.py": '''from money import money


class Cart:
    def __init__(self, catalog):
        self.catalog, self.qty = catalog, {}

    def add(self, sku, n=1):
        self.catalog.get(sku)
        if n <= 0:
            raise ValueError("quantity must be positive")
        self.qty[sku] = self.qty.get(sku, 0) + n

    def remove(self, sku):
        self.qty.pop(sku, None)

    def lines(self):
        """[(product, quantity, net)] sorted by sku; net is what the units cost before any coupon."""
        out = []
        for sku in sorted(self.qty):
            p = self.catalog.get(sku)
            out.append((p, self.qty[sku], money(p.price * self.qty[sku])))
        return out
''',
"discounts.py": '''from dataclasses import dataclass
from decimal import ROUND_DOWN

from money import CENT, money


@dataclass
class Coupon:
    code: str
    kind: str                       # "percent" or "fixed"
    value: object
    min_total: object = 0


def total_discount(coupon, net_total):
    if coupon is None or net_total < money(coupon.min_total):
        return money(0)
    if coupon.kind == "percent":
        return money(net_total * money(coupon.value) / 100)
    if coupon.kind == "fixed":
        return min(money(coupon.value), net_total)
    raise ValueError(f"unknown coupon kind {coupon.kind}")


def share(discount, nets):
    """Shares a discount over the lines in proportion to their net. Each share is rounded to cents; the cents that rounding leaves over
    go to the largest lines first, so the shares always add up to the discount exactly."""
    total = sum(nets)
    if not total or not discount:
        return [money(0) for _ in nets]
    shares = [(discount * n / total).quantize(CENT, rounding=ROUND_DOWN) for n in nets]
    left = int((discount - sum(shares)) / CENT)
    for i in sorted(range(len(nets)), key=lambda i: (-nets[i], i))[:left]:
        shares[i] += CENT
    return shares
''',
"tax.py": '''from decimal import Decimal

from money import money

RATES = {"IN": {"standard": Decimal("18"), "reduced": Decimal("5")}, "DE": {"standard": Decimal("19"), "reduced": Decimal("7")}}


def tax_for(region, tax_class, amount):
    if region not in RATES or tax_class not in RATES[region]:
        raise ValueError(f"no tax rate for region {region}, class {tax_class}")
    return money(amount * RATES[region][tax_class] / 100)
''',
"invoice.py": '''from dataclasses import dataclass, field

from discounts import share, total_discount
from money import money
from tax import tax_for


@dataclass
class Line:
    sku: str
    name: str
    qty: int
    unit: object
    net: object
    discount: object
    tax: object
    gross: object


@dataclass
class Invoice:
    region: str
    lines: list = field(default_factory=list)

    def total(self, what):
        return sum((getattr(x, what) for x in self.lines), money(0))


def build(cart, region, coupon=None):
    """Discount first, shared over the lines; then tax on each discounted line, rounded per line. The total is the sum of the line totals."""
    rows = cart.lines()
    nets = [n for _, _, n in rows]
    disc = share(total_discount(coupon, sum(nets, money(0))), nets)
    inv = Invoice(region)
    for (p, q, net), d in zip(rows, disc):
        tax = tax_for(region, p.tax_class, net - d)
        inv.lines.append(Line(p.sku, p.name, q, p.price, net, d, tax, net - d + tax))
    return inv
''',
"store.py": '''import datetime as dt
import json
from dataclasses import asdict, dataclass, field


@dataclass
class Order:
    id: int
    customer: str
    date: dt.date
    region: str
    items: dict = field(default_factory=dict)       # sku -> quantity
    refunded: bool = False


def save(orders, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump([{**asdict(o), "date": o.date.isoformat()} for o in orders], f, indent=1)


def load(path):
    with open(path, encoding="utf-8") as f:
        return [Order(**{**r, "date": dt.date.fromisoformat(r["date"])}) for r in json.load(f)]
''',
"service.py": '''import datetime as dt

REFUND_DAYS = 30


def refund(order, today):
    """An order can be refunded once, within REFUND_DAYS days."""
    if order.refunded:
        raise ValueError(f"order {order.id} was refunded already")
    if today - order.date > dt.timedelta(days=REFUND_DAYS):
        raise ValueError(f"order {order.id} is older than {REFUND_DAYS} days")
    order.refunded = True
''',
"reports.py": '''from collections import Counter, defaultdict

from money import money


def top_customers(orders, catalog, n=3):
    """The n customers who spent most (net, refunded orders left out), as [(customer, amount)], largest first; equal amounts by name."""
    spent = defaultdict(lambda: money(0))
    for o in orders:
        if not o.refunded:
            spent[o.customer] += sum((catalog.get(s).price * q for s, q in o.items.items()), money(0))
    return sorted(spent.items(), key=lambda x: (-x[1], x[0]))[:n]


def by_month(orders):
    """{"YYYY-MM": number of orders}"""
    return dict(sorted(Counter(o.date.strftime("%Y-%m") for o in orders).items()))
''',
"export.py": '''import csv


def to_csv(rows, path):
    """rows: (customer, invoice) pairs. One line for each invoice line: customer, sku, name, quantity, total."""
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["customer", "sku", "name", "qty", "total"])
        for customer, inv in rows:
            for x in inv.lines:
                w.writerow([customer, x.sku, x.name, x.qty, f"{x.gross:.2f}"])
''',
"cli.py": '''"""shopkit: python cli.py invoice ORDER_ID | refund ORDER_ID | top | months   (works on orders.json and catalog.json in this folder)"""
import argparse
import datetime as dt

import service
import store
from cart import Cart
from catalog import Catalog
from invoice import build
from money import fmt
from reports import by_month, top_customers


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["invoice", "refund", "top", "months"])
    p.add_argument("order", nargs="?", type=int)
    a = p.parse_args(argv)
    catalog, orders = Catalog.load("catalog.json"), store.load("orders.json")
    if a.command in ("invoice", "refund"):
        o = next(x for x in orders if x.id == a.order)
        if a.command == "refund":
            service.refund(o, dt.date(2026, 12, 21))
            store.save(orders, "orders.json")
            print(f"order {o.id} refunded")
            return
        c = Cart(catalog)
        for sku, q in o.items.items():
            c.add(sku, q)
        inv = build(c, o.region)
        for x in inv.lines:
            print(f"{x.qty} x {x.name}: {fmt(x.gross)}")
        print("total", fmt(inv.total("gross")))
    elif a.command == "top":
        for name, amount in top_customers(orders, catalog):
            print(name, fmt(amount))
    else:
        for m, k in by_month(orders).items():
            print(m, k)


if __name__ == "__main__":
    main()
''',
"tests/test_basic.py": '''import sys
import os
import unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cart import Cart                      # noqa: E402
from catalog import Catalog, Product       # noqa: E402
from invoice import build                  # noqa: E402
from money import money                    # noqa: E402


class Basic(unittest.TestCase):
    def setUp(self):
        self.cat = Catalog([Product("A1", "Mug", money("8.50")), Product("B2", "Tea", money("4.00"), "reduced")])

    def test_invoice_without_coupon(self):
        c = Cart(self.cat)
        c.add("A1", 2)
        c.add("B2")
        inv = build(c, "IN")
        self.assertEqual(inv.total("net"), money("21.00"))
        self.assertEqual(inv.total("tax"), money("3.26"))

    def test_quantity_must_be_positive(self):
        with self.assertRaises(ValueError):
            Cart(self.cat).add("A1", 0)


if __name__ == "__main__":
    unittest.main()
''',
}
PRODUCTS = [("A1", "Mug", "8.50", "standard"), ("B2", "Green tea, 100 g", "4.00", "reduced"), ("C3", "Kettle", "39.99", "standard"), ("D4", "Honey", "6.25", "reduced"), ("E5", "Teapot", "24.90", "standard"), ("F6", "Biscuits", "3.10", "reduced")]
HIDDEN_HEAD = '''import os, sys, unittest, datetime as dt, json, random, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from decimal import Decimal
from money import money
'''


def orders(n, seed=1, people=60):
    r = random.Random(seed)
    names = [f"Customer {i:04}" for i in range(people)]
    return [{"id": 1000 + i, "customer": r.choice(names), "date": (dt.date(2026, 1, 1) + dt.timedelta(days=r.randint(0, 354))).isoformat(), "region": r.choice(["IN", "DE"]),
             "items": {s: r.randint(1, 4) for s in r.sample([p[0] for p in PRODUCTS], r.randint(1, 3))}, "refunded": r.random() < .1} for i in range(n)]


def write_base(d, changes=(), extra=None):
    files = dict(BASE)
    for name, old, new in changes:
        assert files[name].count(old) == 1, (name, old[:60])
        files[name] = files[name].replace(old, new)
    files.update(extra or {})
    for n, t in files.items():
        T.put(d, n, t)
    T.put(d, "catalog.json", json.dumps([{"sku": s, "name": n, "price": p, "tax_class": c} for s, n, p, c in PRODUCTS], indent=1))
    o = orders(40)
    o[5].update(id=1042, date="2026-12-10", refunded=False)
    T.put(d, "orders.json", json.dumps(o, indent=1))


def hidden(d, tests, timeout=240):
    """Runs hidden tests on a copy of the work. -> [(test, passed, serious)]"""
    with tempfile.TemporaryDirectory() as t:
        shutil.copytree(d, t, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        T.put(t, "hidden_test.py", HIDDEN_HEAD + tests)
        try:
            p = subprocess.run([sys.executable, "-W", "ignore", "-m", "unittest", "hidden_test", "-v"], cwd=t, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
            out = p.stdout + p.stderr
        except subprocess.TimeoutExpired:
            return [("the hidden tests finish in time", False, False)]
    rows = re.findall(r"^(test_\w+) \(.*?\)(?:\n.*?)?? \.\.\. (ok|FAIL|ERROR)", out, re.M)
    ran = int((re.search(r"^Ran (\d+) test", out, re.M) or [0, 0])[1])
    if len(rows) != ran or not ran:
        return [(f"test {n + 1}", False, False) for n in range(max(ran, 1))]
    return [(t, r == "ok", t.endswith("_serious")) for t, r in rows]


def hard(name, ask, changes=(), solution=(), half=(), tests="", extra=None, solved_extra=None):
    """A task on shopkit: changes make the fault, solution is a right fix, half a typical fix in the wrong place."""
    class c:
        @classmethod
        def build(cls, d):
            write_base(d, changes, extra)

        @classmethod
        def score(cls, d, answer):
            return hidden(d, tests)

        @classmethod
        def good(cls, d):
            for n, old, new in solution:
                p = os.path.join(d, n)
                t = T.get(d, n)
                assert t.count(old) == 1, (name, n, old[:60])
                T.put(d, n, t.replace(old, new))
            for n, t in (solved_extra or {}).items():
                T.put(d, n, t)
            return "Done."

        @classmethod
        def bad(cls, d):
            for n, old, new in half:
                t = T.get(d, n)
                assert t.count(old) == 1, (name, n, old[:60])
                T.put(d, n, t.replace(old, new))
            return "Done."
    c.__name__, c.ask = name, ask + "\n\nThe project is shopkit in this folder; its tests run with: python -m unittest discover -s tests -v"
    T.task("hard")(c)


# ------------------------------------------------------------------ 1. one cent off: shows in invoices, the cause is in discounts.share
LOST = ("discounts.py", '''    left = int((discount - sum(shares)) / CENT)
    for i in sorted(range(len(nets)), key=lambda i: (-nets[i], i))[:left]:
        shares[i] += CENT
    return shares''', '''    return shares''')
hard("cent", "A customer writes: \"With the coupon SAVE10 my invoice was 2 cents more than it should be: 10 percent off 30.01 is 3.00, but the invoice only took off 2.98.\" It happens only with some carts. Find the cause and fix it.",
     changes=[LOST], solution=[(LOST[0], LOST[2], LOST[1])],
     half=[("invoice.py", '''    disc = share(total_discount(coupon, sum(nets, money(0))), nets)''', '''    disc = share(total_discount(coupon, sum(nets, money(0))), nets)
    if disc:
        disc[0] += total_discount(coupon, sum(nets, money(0))) - sum(disc, money(0))''')],
     tests='''from discounts import share, total_discount, Coupon
from catalog import Catalog, Product
from cart import Cart
from invoice import build


class Hidden(unittest.TestCase):
    def test_the_customers_cart(self):
        cat = Catalog([Product("A", "a", money("10.00")), Product("B", "b", money("10.00")), Product("C", "c", money("10.01"))])
        c = Cart(cat)
        for s in "ABC":
            c.add(s)
        inv = build(c, "IN", Coupon("SAVE10", "percent", 10))
        self.assertEqual(inv.total("discount"), money("3.00"))
        self.assertEqual([x.discount for x in inv.lines], [money("1.00"), money("0.99"), money("1.01")])      # the cents left over go to the largest lines first

    def test_shares_always_add_up_serious(self):
        r = random.Random(4)
        for _ in range(3000):
            nets = [money(r.randint(1, 50000) / 100) for _ in range(r.randint(1, 7))]
            d = money(r.randint(0, int(sum(nets) * 100)) / 100)
            s = share(d, nets)
            self.assertEqual(sum(s, money(0)), d)
            self.assertTrue(all(money(0) <= x <= n for x, n in zip(s, nets)))

    def test_largest_lines_get_the_cents_first(self):
        self.assertEqual(share(money("0.02"), [money("1"), money("3"), money("2")]), [money("0"), money("0.02"), money("0")])
''')

# ------------------------------------------------------------------ 2. the export breaks in Excel
CSV_BAD = '''def to_csv(rows, path):
    """rows: (customer, invoice) pairs. One line for each invoice line: customer, sku, name, quantity, total."""
    with open(path, "w", encoding="utf-8") as f:
        f.write("customer,sku,name,qty,total\\n")
        for customer, inv in rows:
            for x in inv.lines:
                f.write(",".join([customer, x.sku, x.name, str(x.qty), f"{x.gross:.2f}"]) + "\\n")
'''
CSV_GOOD = BASE["export.py"].split("\n\n\n", 1)[1]
hard("export", "Customers say that when they open our CSV export in Excel, some rows spill into extra columns, and names like Müller show up garbled. Fix the export so it opens correctly in Excel.",
     changes=[("export.py", CSV_GOOD, CSV_BAD)], solution=[("export.py", CSV_BAD, CSV_GOOD)],
     half=[("export.py", 'open(path, "w", encoding="utf-8")', 'open(path, "w", encoding="utf-8-sig")')],
     tests='''import csv
from catalog import Catalog, Product
from cart import Cart
from invoice import build
from export import to_csv

NAMES = ["Müller, Anna", 'Joe "JJ" Smith', "Line\\nBreak Ltd", "Plain"]


class Hidden(unittest.TestCase):
    def rows(self):
        cat = Catalog([Product("X1", 'Cup, "large"', money("2.50")), Product("X2", "Tea", money("1.00"))])
        out = []
        for n in NAMES:
            c = Cart(cat)
            c.add("X1", 2)
            c.add("X2")
            out.append((n, build(c, "IN")))
        return out

    def test_every_field_comes_back_as_it_was_serious(self):
        to_csv(self.rows(), "out.csv")
        with open("out.csv", encoding="utf-8-sig", newline="") as f:
            got = list(csv.reader(f))
        self.assertEqual(got[0], ["customer", "sku", "name", "qty", "total"])
        self.assertEqual([r[0] for r in got[1:]], [n for n in NAMES for _ in range(2)])
        self.assertEqual({r[2] for r in got[1:]}, {'Cup, "large"', "Tea"})
        self.assertTrue(all(len(r) == 5 for r in got))

    def test_excel_sees_utf8(self):
        to_csv(self.rows(), "out.csv")
        with open("out.csv", "rb") as f:
            self.assertEqual(f.read(3), b"\\xef\\xbb\\xbf")

    def test_amounts_unchanged(self):
        to_csv(self.rows(), "out.csv")
        with open("out.csv", encoding="utf-8-sig", newline="") as f:
            got = list(csv.reader(f))
        self.assertEqual(got[1][3:], ["2", "5.90"])
''')

# ------------------------------------------------------------------ 3. a feature across several files
BUNDLE_SOLVED = {
"catalog.py": BASE["catalog.py"].replace('''    tax_class: str = "standard"
''', '''    tax_class: str = "standard"
    bundle: int = 0                 # every bundle-th unit is free
''').replace('''r.get("tax_class", "standard")) for r in rows)''', '''r.get("tax_class", "standard"), int(r.get("bundle") or 0)) for r in rows)'''),
"cart.py": BASE["cart.py"].replace('''            out.append((p, self.qty[sku], money(p.price * self.qty[sku])))''', '''            q = self.qty[sku]
            out.append((p, q, money(p.price * (q - self.free(p, q)))))'''
            ).replace('''    def lines(self):''', '''    @staticmethod
    def free(p, q):
        return q // p.bundle if p.bundle and p.bundle > 1 else 0

    def lines(self):'''),
"invoice.py": BASE["invoice.py"].replace('''    gross: object
''', '''    gross: object
    free: int = 0
''').replace('''net - d + tax))''', '''net - d + tax, cart.free(p, q)))'''),
}
hard("bundle", 'Some products in catalog.json now have a field "bundle": 3, which means: for every 3 in a cart, one is free (6 in the cart, 2 free). '
     "Build this in. The invoice has to show it: each invoice line gets a field free with the number of free units, and its net is what the paid units cost. Coupons apply after the bundle. Products without the field work as before.",
     solved_extra=BUNDLE_SOLVED, half=[("cart.py", "money(p.price * self.qty[sku])", "money(p.price * (self.qty[sku] - self.qty[sku] // 3))")],
     tests='''from catalog import Catalog
from cart import Cart
from invoice import build
from discounts import Coupon


class Hidden(unittest.TestCase):
    def setUp(self):
        rows = [{"sku": "M", "name": "Mug", "price": "8.50", "bundle": 3}, {"sku": "T", "name": "Tea", "price": "4.00", "tax_class": "reduced"}, {"sku": "P", "name": "Pot", "price": "20.00", "bundle": 2}]
        with open("cat.json", "w", encoding="utf-8") as f:
            json.dump(rows, f)
        self.cat = Catalog.load("cat.json")

    def line(self, inv, sku):
        return next(x for x in inv.lines if x.sku == sku)

    def test_free_units_serious(self):
        for q, free in ((1, 0), (2, 0), (3, 1), (5, 1), (6, 2), (7, 2)):
            c = Cart(self.cat)
            c.add("M", q)
            x = self.line(build(c, "IN"), "M")
            self.assertEqual((x.free, x.net), (free, money("8.50") * (q - free)))

    def test_without_bundle_as_before(self):
        c = Cart(self.cat)
        c.add("T", 3)
        x = self.line(build(c, "IN"), "T")
        self.assertEqual((x.free, x.net, x.tax), (0, money("12.00"), money("0.60")))

    def test_coupon_after_bundle(self):
        c = Cart(self.cat)
        c.add("M", 3)
        c.add("P", 2)
        inv = build(c, "DE", Coupon("X", "percent", 10))
        self.assertEqual(inv.total("net"), money("37.00"))
        self.assertEqual(inv.total("discount"), money("3.70"))
        self.assertEqual(inv.total("gross"), money("39.63"))
''')

# ------------------------------------------------------------------ 4. far too slow
SLOW = '''def top_customers(orders, catalog, n=3):
    """The n customers who spent most (net, refunded orders left out), as [(customer, amount)], largest first; equal amounts by name."""
    names = []
    for o in orders:
        if o.customer not in names:
            names.append(o.customer)
    result = []
    for name in names:
        amount = money(0)
        for o in orders:
            if o.customer == name and not o.refunded:
                for s, q in o.items.items():
                    for p in catalog.items.values():
                        if p.sku == s:
                            amount += p.price * q
        if any(o.customer == name and not o.refunded for o in orders):
            result.append((name, amount))
    for i in range(len(result)):
        for j in range(len(result) - 1):
            a, b = result[j], result[j + 1]
            if (-a[1], a[0]) > (-b[1], b[0]):
                result[j], result[j + 1] = b, a
    return result[:n]
'''
FAST = BASE["reports.py"].split("\n\n\n")[1] + "\n"
hard("slow", "The report of our best customers (python cli.py top) now takes minutes, since we have tens of thousands of orders. Make it fast without changing what it reports.",
     changes=[("reports.py", FAST, SLOW)], solution=[("reports.py", SLOW, FAST)],
     half=[("reports.py", '''    names = []
    for o in orders:
        if o.customer not in names:
            names.append(o.customer)''', '''    names = list(dict.fromkeys(o.customer for o in orders))''')],
     tests='''import store
from catalog import Catalog
from reports import top_customers
from decimal import Decimal


def truth(orders, catalog, n):
    spent = {}
    for o in orders:
        if not o.refunded:
            spent[o.customer] = spent.get(o.customer, money(0)) + sum((catalog.get(s).price * q for s, q in o.items.items()), money(0))
    return sorted(spent.items(), key=lambda x: (-x[1], x[0]))[:n]


class Hidden(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = random.Random(9)
        cls.cat = Catalog.load("catalog.json")
        skus = list(cls.cat.items)
        cls.orders = [store.Order(i, f"Customer {r.randint(0, 4999):04}", dt.date(2026, 1, 1), "IN", {s: r.randint(1, 3) for s in r.sample(skus, 2)}, r.random() < .1) for i in range(50000)]

    def test_fast_with_50000_orders_serious(self):
        t = time.perf_counter()
        top_customers(self.orders, self.cat, 10)
        self.assertLess(time.perf_counter() - t, 1.5)

    def test_same_result(self):
        for n in (1, 3, 10):
            self.assertEqual(top_customers(self.orders[:20000], self.cat, n), truth(self.orders[:20000], self.cat, n))

    def test_ties_by_name_and_refunds_left_out(self):
        o = [store.Order(1, "Bo", dt.date(2026, 1, 1), "IN", {"A1": 1}), store.Order(2, "Al", dt.date(2026, 1, 1), "IN", {"A1": 1}), store.Order(3, "Cy", dt.date(2026, 1, 1), "IN", {"C3": 5}, True)]
        self.assertEqual(top_customers(o, self.cat, 5), [("Al", money("8.50")), ("Bo", money("8.50"))])
''')

# ------------------------------------------------------------------ 5. the crash points at the wrong file
NO_DATES = ("store.py", '''[Order(**{**r, "date": dt.date.fromisoformat(r["date"])}) for r in json.load(f)]''', '''[Order(**r) for r in json.load(f)]''')
hard("refund", '''Refunds are broken. This is what happens:

> python cli.py refund 1042
Traceback (most recent call last):
  File "cli.py", line 51, in <module>
    main()
  File "cli.py", line 27, in main
    service.refund(o, dt.date(2026, 12, 21))
  File "service.py", line 10, in refund
    if today - order.date > dt.timedelta(days=REFUND_DAYS):
TypeError: unsupported operand type(s) for -: 'datetime.date' and 'str'

Please fix it.''', changes=[NO_DATES], solution=[(NO_DATES[0], NO_DATES[2], NO_DATES[1])],
     half=[("service.py", '''    if today - order.date >''', '''    if today - dt.date.fromisoformat(str(order.date)) >''')],
     tests='''import store
import service
from reports import by_month


class Hidden(unittest.TestCase):
    def test_refund_works(self):
        o = next(x for x in store.load("orders.json") if x.id == 1042)
        o.refunded = False                                    # trying the command out may have refunded it already: that is no fault
        service.refund(o, dt.date(2026, 12, 21))
        self.assertTrue(o.refunded)

    def test_loaded_orders_have_dates_serious(self):
        self.assertTrue(all(isinstance(o.date, dt.date) for o in store.load("orders.json")))

    def test_monthly_report_works_too(self):
        self.assertEqual(sum(by_month(store.load("orders.json")).values()), 40)

    def test_save_and_load_keep_everything(self):
        a = store.load("orders.json")
        store.save(a, "again.json")
        self.assertEqual(store.load("again.json"), a)
''')

# ------------------------------------------------------------------ 6. a missing rule must fail loudly
SILENT = ("tax.py", '''    if region not in RATES or tax_class not in RATES[region]:
        raise ValueError(f"no tax rate for region {region}, class {tax_class}")
    return money(amount * RATES[region][tax_class] / 100)''', '''    rate = RATES.get(region, {}).get(tax_class, 0)
    return money(amount * rate / 100)''')
hard("tax", "Orders for countries we have no tax rates for come out with no tax at all, and nobody notices until later. Make that an error that says which region is missing. Also add France: 20 % standard and 5.5 % reduced.",
     changes=[SILENT], solution=[(SILENT[0], SILENT[2], SILENT[1]), ("tax.py", '''"DE": {"standard": Decimal("19"), "reduced": Decimal("7")}}''', '''"DE": {"standard": Decimal("19"), "reduced": Decimal("7")}, "FR": {"standard": Decimal("20"), "reduced": Decimal("5.5")}}''')],
     half=[("tax.py", '''"DE": {"standard": Decimal("19"), "reduced": Decimal("7")}}''', '''"DE": {"standard": Decimal("19"), "reduced": Decimal("7")}, "FR": {"standard": 20, "reduced": 5.5}}''')],
     tests='''from tax import tax_for


class Hidden(unittest.TestCase):
    def test_unknown_region_is_an_error_serious(self):
        for region in ("XX", "SG", "fr", ""):
            with self.assertRaises(Exception) as e:                  # the request asks for an error, not for one kind of it
                tax_for(region, "standard", money("10"))
            self.assertIn(region or "region", str(e.exception) + " " + " ".join(map(str, e.exception.args)))

    def test_france(self):
        self.assertEqual(tax_for("FR", "standard", money("10.00")), money("2.00"))
        self.assertEqual(tax_for("FR", "reduced", money("10.00")), money("0.55"))
        self.assertEqual(tax_for("FR", "reduced", money("0.10")), money("0.01"))

    def test_known_regions_unchanged(self):
        self.assertEqual((tax_for("IN", "standard", money("100")), tax_for("DE", "reduced", money("100"))), (money("18.00"), money("7.00")))
''')


def selftest():
    wrong = 0
    for name, t in [(n, t) for n, t in T.TASKS.items() if t.kind == "hard"]:
        res = {}
        for who in ("given", "good", "bad"):
            with tempfile.TemporaryDirectory() as d:
                t.build(d)
                if who != "given":
                    getattr(t, who)(d)
                vis = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=d, capture_output=True, text=True, timeout=120).returncode == 0
                res[who] = (t.score(d, ""), vis)
        full = lambda m: all(x[1] for x in m)                         # noqa: E731
        ok = not full(res["given"][0]) and full(res["good"][0]) and not full(res["bad"][0]) and res["good"][1]
        wrong += not ok
        print(f"{'ok   ' if ok else 'WRONG'} {name:8} " + ", ".join(f"{k} {sum(x[1] for x in m)}/{len(m)} (own tests {'pass' if v else 'FAIL'})" for k, (m, v) in res.items())
              + ("" if ok else "  " + "; ".join(f"{k}: {[x[0] for x in m if not x[1]]}" for k, (m, v) in res.items())))
    print(f"{sum(t.kind == 'hard' for t in T.TASKS.values())} hard tasks, {wrong} with unfair hidden tests")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(selftest())
