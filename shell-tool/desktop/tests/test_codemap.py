"""test_codemap.py - the code map: definitions with their lines in Python (exact), JavaScript/TypeScript, Go and C#; where a name is defined
and used; that a changed file is read again; and that a big project still fits (methods first, then one line a file).

    python -I test_codemap.py
"""
import os
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [SHELL, os.path.join(SHELL, "pylib")]
import codemap as C                 # noqa: E402

FILES = {
    "shop/cart.py": '''TAX = 18


class Cart:
    def __init__(self, items=None):
        self.items = items or []

    def total(self, coupon=None, *extra, rounding=True):
        return sum(i.price for i in self.items)


def build_invoice(cart, region):
    return {"total": cart.total(), "region": region}
''',
    "shop/report.py": "from cart import Cart, build_invoice\n\n\ndef monthly(carts):\n    return [build_invoice(c, 'IN') for c in carts]\n",
    "web/app.ts": '''export interface Order { id: number }
export class Store {
  constructor(private db: Db) {}
  async load(id: number): Promise<Order> {
    return this.db.get(id);
  }
}
export const fetchOrder = async (id: number) => new Store(db).load(id);
function helper(x) {
  // function notReal() {
  if (x) { return 1; }
}
''',
    "svc/main.go": "package main\n\ntype Server struct{}\n\nfunc (s *Server) Start(port int) error { return nil }\n\nfunc main() {\n}\n",
    "svc/Bill.cs": "public class Bill {\n    public decimal Total(decimal net) {\n        return net;\n    }\n}\n",
    "node_modules/skip/index.js": "function hidden() {}\n",
    "notes.md": "# not code\n",
}


class Map(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = os.path.realpath(t.name)
        for name, text in FILES.items():
            p = os.path.join(self.root, *name.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write(text)

    def test_definitions_with_lines(self):
        m = C.code_map(self.root)
        for want in ("shop/cart.py  (14 lines)", "class Cart  L4", "total(self, coupon, *extra, rounding)  L8", "build_invoice(cart, region)  L12",
                     "class Store  L2", "load(id: number)", "fetchOrder(id: number)  L8", "type Order  L1", "helper(x)  L9",
                     "type Server  L3", "Start(port int)  L5", "main()  L7", "class Bill  L1", "Total(decimal net)  L2"):
            self.assertIn(want, m)
        self.assertNotIn("hidden", m)                    # node_modules is skipped
        self.assertNotIn("notes.md", m)                  # not code
        self.assertNotIn("notReal", m)                   # in a comment
        self.assertNotIn("TAX", m)                       # constants only when one file is asked for
        self.assertIn("TAX  L1", C.code_map(self.root, "shop/cart.py"))

    def test_find_symbol(self):
        f = C.find_symbol(self.root, "build_invoice")
        self.assertIn("DEFINED (1):", f)
        self.assertIn("shop/cart.py:12  function build_invoice(cart, region)", f)
        self.assertIn("USED in 1 file(s), 2 line(s), 1 of them calls", f)
        self.assertIn("shop/report.py:5:", f)
        self.assertIn("DEFINED (1):", C.find_symbol(self.root, "Cart.total"))
        self.assertIn("may come from a library", C.find_symbol(self.root, "requests"))
        with self.assertRaises(Exception):
            C.find_symbol(self.root, "two words")

    def test_a_changed_file_is_read_again(self):
        C.code_map(self.root)
        p = os.path.join(self.root, "shop", "report.py")
        time.sleep(0.05)
        with open(p, "a", encoding="utf-8") as f:
            f.write("\n\ndef yearly(carts):\n    return monthly(carts)\n")
        self.assertIn("yearly(carts)  L8", C.code_map(self.root))

    def test_a_big_project_still_fits(self):
        for i in range(120):
            with open(os.path.join(self.root, f"mod{i:03}.py"), "w") as f:
                f.write("".join(f"class K{j}:\n    def m{j}(self):\n        pass\n\n\n" for j in range(12)))
        m = C.code_map(self.root, room=12000)
        self.assertLessEqual(len(m), 12400)
        self.assertIn("one line a file", m)
        self.assertIn("mod000.py (61 lines): K0, K1", m)
        self.assertIn("m3(self)  L", C.code_map(self.root, "mod007.py"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
