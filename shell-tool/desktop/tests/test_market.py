"""test_market.py - the catalog search: what is shown, what can be installed. Offline: the two catalogs are stand-ins.

    python -I test_market.py
"""
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile

SHELL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SHELL)
import integrations as I      # noqa: E402
import market as M            # noqa: E402

SKILLS = {"skills": [{"source": s, "skillId": k, "installs": n} for s, k, n in (
    ("someone/skills", "design", 900000), ("fake-kit.surge.sh/x", "design", 9999999), ("fake.surge.sh", "design", 9), ("anthropics/skills", "design", 5), ("a/b", "../../x", 1))]}
OFFICIAL = {"io.modelcontextprotocol.registry/official": {"status": "active"}}
SERVERS = {"servers": [{"server": s, "_meta": m} for s, m in (
    ({"name": "io.github.joe/acme-tool", "description": "acme", "packages": [{"registryType": "npm", "identifier": "@joe/acme", "version": "1.2.0", "environmentVariables": [{"name": "ACME_KEY", "isRequired": True}]}]}, OFFICIAL),
    ({"name": "com.acme.mcp/mcp", "description": "official", "remotes": [{"type": "streamable-http", "url": "https://mcp.acme.com/mcp"}]}, OFFICIAL),
    ({"name": "com.old/x", "remotes": [{"type": "streamable-http", "url": "https://old.com/mcp"}]}, {"io.modelcontextprotocol.registry/official": {"status": "deprecated"}}),
    ({"name": "com.evil/x", "packages": [{"registryType": "npm", "identifier": "x; rm -rf /"}]}, OFFICIAL),
    ({"name": "com.plain/x", "remotes": [{"type": "streamable-http", "url": "http://plain.com/mcp"}]}, OFFICIAL),
    ({"name": "com.dock/x", "packages": [{"registryType": "oci", "identifier": "dock"}]}, OFFICIAL))]}


def repo():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, t in (("r-main/LICENSE", "MIT License"), ("r-main/skills/design/SKILL.md", "---\nname: design\ndescription: >\n  Makes things\n  look good\n---\nDo it well."), ("r-main/skills/design/go.py", "print(1)"),
                     ("r-main/skills/other/SKILL.md", "---\nname: other\n---\nx"), ("r-main/.copies/deep/design/SKILL.md", "copy")):
            z.writestr(n, t)
    return b.getvalue()


class MarketTest(unittest.TestCase):
    def setUp(self):
        M._cache.clear()
        real = M.get
        self.addCleanup(setattr, M, "get", real)
        self.asked = []
        def get(url, *a):
            self.asked.append(url)
            if "codeload" in url:
                return repo()
            return json.dumps(SKILLS if "skills.sh" in url else SERVERS).encode()
        M.get = get

    def test_search(self):
        r = M.search("acme")
        self.assertEqual([s["id"] for s in r["skills"]], ["anthropics/skills/design", "someone/skills/design"])      # known first, throwaway sites never
        self.assertEqual([(s["publisher"], s["known"]) for s in r["servers"]], [("acme.com", True), ("joe on GitHub", False)])
        self.assertEqual(r["servers"][1]["run"], {"kind": "command", "command": "npx", "args": ["-y", "@joe/acme@1.2.0"]})
        self.assertEqual(r["servers"][1]["secrets"][0]["key"], "ACME_KEY")
        n = len(self.asked)
        M.search("acme")
        self.assertEqual(len(self.asked), n, "not cached")
        self.assertEqual(M.search("a")["skills"], [])

    def test_one_catalog_down(self):
        ok = M.get
        def get(url, *a):
            if "skills.sh" in url:
                raise M.MarketError("skills.sh could not be reached")
            return ok(url, *a)
        M.get = get
        r = M.search("acme")
        self.assertEqual((r["skills"], len(r["servers"]), r["problems"]), ([], 2, ["skills.sh could not be reached"]))

    def test_look_and_install_one_skill(self):
        d = M.look("someone/skills", "design")
        self.assertEqual((d["about"], d["scripts"], d["license"], d["known"]), ("Makes things look good", 1, "MIT License", False))
        with tempfile.TemporaryDirectory() as t:
            old = I.SKILLS, I.INSTALLED, I.ROOT
            self.addCleanup(lambda: (setattr(I, "SKILLS", old[0]), setattr(I, "INSTALLED", old[1]), setattr(I, "ROOT", old[2])))
            I.SKILLS, I.INSTALLED, I.ROOT = os.path.join(t, "skills"), os.path.join(t, "installed.json"), t
            os.makedirs(I.SKILLS)
            self.assertEqual(I.market_skill({"source": "someone/skills", "skill": "design"}), (200, {"ok": True, "installed": ["design"]}))
            self.assertEqual(sorted(os.listdir(os.path.join(I.SKILLS, "design"))), ["LICENSE-of-the-repository.txt", "SKILL.md", "go.py"])
            self.assertEqual(os.listdir(I.SKILLS), ["design"])
            for bad in ({"source": "fake.surge.sh", "skill": "design"}, {"source": "../../x", "skill": "design"}, {"source": "someone/skills", "skill": "gone"}, {}):
                self.assertEqual(I.market_skill(bad)[0], 400, bad)


if __name__ == "__main__":
    unittest.main(verbosity=1)
