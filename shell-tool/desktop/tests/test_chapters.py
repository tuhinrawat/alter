"""Chapter export, including a real Quarto smoke test when installed."""

import base64
import io
import json
import re
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import chapters  # noqa: E402


PNG = "iVBORw0KGgoAAAANSUhEUgAAAFAAAAAgCAIAAAAKUWg7AAAAQ0lEQVR4nO3PQQ0AIBDAMDQgkQ/+HSCDZNdkAta17xnV+n4ADAwMDAwMPCbgesD1gOsB1wOuB1wPuB5wPeB6wPWA6z1rMY55Xu8JXgAAAABJRU5ErkJggg=="
SOURCE = "flowchart LR\n    A[Read] --> B[Reply]"
MARKDOWN = f"""# Prompt reading

Prefill is the engine's reading step.

```mermaid
{SOURCE}
```

| Measure | Seconds |
|---|---:|
| Prefill | 13.04 |

$$
t = 13.04
$$

```python
print(13.04)
```
"""
REQUEST = {"title": "Prompt reading", "markdown": MARKDOWN,
           "figures": [{"source": SOURCE, "kind": "mermaid", "png": PNG, "caption": "Prompt flow"}]}


class Validation(unittest.TestCase):
    def test_requires_reply_and_known_format(self):
        for body in ([], {"format": "exe", "markdown": "hi"}, {"format": "pdf", "markdown": "  "}):
            with self.subTest(body=body), self.assertRaises(chapters.ExportError):
                chapters.export(body)

    def test_missing_quarto_is_actionable(self):
        with patch.object(chapters, "quarto_path", return_value=None):
            with self.assertRaisesRegex(chapters.ExportError, "Install Quarto") as error:
                chapters.export({**REQUEST, "format": "html"})
        self.assertEqual(error.exception.status, 503)

    def test_rejects_non_png(self):
        with self.assertRaisesRegex(chapters.ExportError, "PNG"):
            chapters.image_data(base64.b64encode(b"not an image").decode())


@unittest.skipUnless(chapters.quarto_path(), "Quarto is not installed")
class RealExports(unittest.TestCase):
    def test_one_reply_exports_preview_pdf_and_editable_word(self):
        html = chapters.export({**REQUEST, "format": "html"}).decode()
        self.assertEqual(html.count('<h1 class="title">'), 1)
        self.assertEqual(html.count("<h1"), 1)
        self.assertRegex(html, r"<figcaption[^>]*>Prompt flow</figcaption>")
        self.assertIn("data:image/png;", html)
        self.assertIn("<math", html)
        self.assertIn("<table>", html)
        self.assertIn("13.04", html)
        self.assertRegex(html, r'<code class="sourceCode python">')
        pdf = chapters.export({**REQUEST, "format": "pdf"})
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertIsNotNone(re.search(rb"/Subtype\s*/Image", pdf), "PDF export did not embed the figure")
        word = chapters.export({**REQUEST, "format": "docx"})
        with ZipFile(io.BytesIO(word)) as z:
            self.assertIsNone(z.testzip())
            content = z.read("word/document.xml")
            self.assertIn(b"<w:drawing>", content)
            self.assertIn(b"<m:oMath>", content)
            self.assertIn(b"Prompt flow", content)
            self.assertIn(b"13.04", content)

    def test_paginated_preview_contains_pages_from_the_pdf_layout(self):
        preview = json.loads(chapters.export({**REQUEST, "format": "preview"}))
        self.assertFalse(preview["limited"])
        self.assertEqual(len(preview["pages"]), 1)
        self.assertTrue(base64.b64decode(preview["pages"][0]).startswith(b"\x89PNG"))

    def test_plain_markdown_links_and_attachment_labels_survive(self):
        text = "![Cover description](cover.png)\n\n[Reference](https://example.org/reference)"
        html = chapters.export({"format": "html", "markdown": text}).decode()
        self.assertIn("Cover description", html)
        self.assertIn('href="https://example.org/reference"', html)
        self.assertNotIn("<img", html)

    def test_unsupplied_figure_keeps_the_original_source(self):
        html = chapters.export({**REQUEST, "format": "html", "figures": []}).decode()
        self.assertIn("flowchart LR", html)
        self.assertNotIn("<figure>", html)


if __name__ == "__main__":
    unittest.main()
