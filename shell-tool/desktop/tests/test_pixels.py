"""test_pixels.py - Windows' picture helper (tiles, OCR, finding a word) and how sight.py uses it: which pictures get tiles, and when the
OCR cross-check of numbers speaks up. No model is asked.

    python -I test_pixels.py
"""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [SHELL, os.path.join(SHELL, "pylib")]
from desktop import pixels as P     # noqa: E402
from desktop import sight as S      # noqa: E402

LINES = ["Invoice 48213 total 1290.50", "Paid on 18 December, ref 77341", "Balance due 0.00, order 55102", "Items 12, shipping 145.00, tax 232.29"]


def picture(w, h, size=18):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "p.png")
    draw = "".join(f"$g.DrawString('{t}', $f, [Drawing.Brushes]::Black, 20, {20 + i * (size * 3)}); " for i, t in enumerate(LINES))
    subprocess.run(["powershell", "-NoProfile", "-Command", f"Add-Type -AssemblyName System.Drawing; $b = New-Object Drawing.Bitmap {w},{h}; "
                    f"$g = [Drawing.Graphics]::FromImage($b); $g.Clear([Drawing.Color]::White); $f = New-Object Drawing.Font 'Segoe UI',{size}; {draw}$b.Save('{p}')"], check=True)
    with open(p, "rb") as f:
        return f.read()


class Pixels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.small, cls.big = picture(900, 300), picture(2560, 1440)

    @classmethod
    def tearDownClass(cls):
        if P._proc:
            P._proc.kill()

    def test_size_and_tiles(self):
        self.assertEqual(P.size(self.big), (2560, 1440))
        tiles = P.tiles(self.big, 2, 2)
        self.assertEqual(len(tiles), 4)
        for png, x, y, w, h in tiles:
            self.assertEqual(P.size(png), (w, h))
            self.assertLessEqual(x + w, 2560)
            self.assertLessEqual(y + h, 1440)
        self.assertEqual({(x > 0, y > 0) for _, x, y, _, _ in tiles}, {(False, False), (True, False), (False, True), (True, True)})
        with self.assertRaises(P.PixelsError):
            P.size(b"not a picture")

    def test_ocr_and_find(self):
        r = P.ocr(self.small)
        self.assertIn("48213", r["text"])
        self.assertLess(r["ms"], 3000)
        hits = P.find(self.small, "77341")
        self.assertEqual(len(hits), 1)
        fx, fy = hits[0]
        self.assertTrue(0 < fx < 1 and 0.2 < fy < 0.6, hits)
        self.assertEqual(P.find(self.small, "nowhere-to-be-seen"), [])

    def test_which_pictures_get_tiles(self):
        self.assertEqual(S.grid(self.small), 1)
        self.assertEqual(S.grid(self.big), 2)                      # 3.7 megapixels: 2 by 2

    def test_the_number_check_only_speaks_when_it_can_tell(self):
        right = "Invoice 48213 total 1290.50; ref 77341; order 55102; shipping 145.00 tax 232.29"
        self.assertEqual(S.unconfirmed(self.small, right), [])
        self.assertEqual(S.unconfirmed(self.small, right.replace("77341", "77841")), ["77841"])
        self.assertEqual(S.unconfirmed(self.small, "no numbers here"), [])
        blank = picture(400, 200, size=1)                             # OCR reads next to nothing: no opinion
        self.assertEqual(S.unconfirmed(blank, "order 55102 and 77841"), [])

    def test_a_quoted_label_found_by_ocr_needs_no_model(self):
        r = S.locate(self.small, 'the reference "77341"', lambda x, y: b"close-up")
        self.assertIsNotNone(r)
        self.assertEqual(r[2], b"close-up")


if __name__ == "__main__":
    unittest.main(verbosity=1)
