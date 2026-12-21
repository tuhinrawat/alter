"""test_editcheck.py - the checks after a change: a broken Python, JavaScript, JSON, TOML or PowerShell file is caught with its line; a good
one passes; the tests that cover a file are named with the command that runs them (and are not run).

    python -I test_editcheck.py
"""
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [SHELL, os.path.join(SHELL, "pylib")]
import editcheck as E               # noqa: E402


class Checks(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = os.path.realpath(t.name)

    def put(self, rel, text):
        p = os.path.join(self.root, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def check(self, rel, text):
        return E.after_edit(self.root, self.put(rel, text), rel)

    def test_python(self):
        self.assertIn("Python syntax: OK", self.check("shop/cart.py", "def total(x):\n    return x\n"))
        bad = self.check("shop/cart.py", "def total(x):\n    return (x\n\ndef other():\n    pass\n")
        self.assertIn("CHECK FAILED - Python syntax", bad)
        self.assertRegex(bad, r"line \d+")

    @unittest.skipUnless(shutil.which("node"), "Node is not installed")
    def test_javascript(self):
        self.assertIn("JavaScript syntax: OK", self.check("web/app.js", "function a(x) { return x + 1; }\n"))
        bad = self.check("web/app.js", "function a(x) { return x + ; }\n")
        self.assertIn("CHECK FAILED - JavaScript syntax", bad)
        self.assertIn("app.js", bad)
        self.assertNotIn(self.root, bad)                                   # no full paths in what Qwen reads

    def test_json_toml_powershell(self):
        self.assertIn("JSON: OK", self.check("cfg/a.json", '{"a": 1}'))
        self.assertIn("CHECK FAILED - JSON", self.check("cfg/a.json", '{"a": 1,}'))
        self.assertIn("TOML: OK", self.check("pyproject.toml", 'name = "x"\n'))
        self.assertIn("CHECK FAILED - TOML", self.check("pyproject.toml", 'name = \n'))
        self.assertIn("PowerShell syntax: OK", self.check("tools/a.ps1", "Get-ChildItem | Select-Object -First 1\n"))
        self.assertIn("CHECK FAILED - PowerShell syntax", self.check("tools/a.ps1", "if ($x { 'y' }\n"))

    def test_other_files_get_no_check(self):
        self.assertEqual(self.check("notes.md", "# hi\n"), "")

    def test_tests_are_named_with_their_command_not_run(self):
        self.put("tests/test_cart.py", "import cart\n\nassert False, 'this would fail if it ran'\n")
        self.put("tests/test_other.py", "import report\n")
        r = self.check("shop/cart.py", "def total(x):\n    return x\n")
        self.assertIn("Tests that use this file: tests/test_cart.py. Run them before you finish: python -m unittest tests/test_cart.py", r)
        self.assertNotIn("test_other", r)
        self.put("pytest.ini", "[pytest]\n")
        self.assertIn("python -m pytest -q tests/test_cart.py", self.check("shop/cart.py", "def total(x):\n    return x\n"))
        self.assertIn("Tests that use this file: tests/test_cart.py", self.check("tests/test_cart.py", "import cart\n"))     # a test itself
        self.put("package.json", "{}")
        self.put("web/__tests__/basket.test.js", "require('../basket')\n")
        self.assertIn("npm test -- web/__tests__/basket.test.js", self.check("web/basket.js", "module.exports = 1;\n"))

    def test_a_check_never_breaks_the_edit(self):
        self.assertIn("could not run", E.after_edit(self.root, os.path.join(self.root, "missing.py"), None))


if __name__ == "__main__":
    unittest.main(verbosity=1)
