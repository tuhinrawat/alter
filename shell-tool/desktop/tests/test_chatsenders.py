"""test_chatsenders.py - who said what on a chat page: a group chat shaped like WhatsApp Web shows a sender's name only on the first message
of a run; Alter's browser must still give every message its own sender (from the site's tag), and the worker's view must put those first.

    python -I test_chatsenders.py
"""
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [SHELL, os.path.join(SHELL, "pylib")]
from desktop import browser as B    # noqa: E402
from desktop import web as W        # noqa: E402

# Asha writes three in a row, then Ben two, then Asha again; only the first of each run shows the name on the page
RUN = [("Asha", "Morning all"), ("Asha", "I booked the hall for Sunday"), ("Asha", "Bring snacks"), ("Ben", "I can't make Sunday"),
       ("Ben", "Saturday works for me"), ("Asha", "Fine, Saturday then")]
ROWS = "".join(
    f'<div class="row" data-id="m{i}">' + (f'<span class="author">{who}</span>' if i == 0 or RUN[i - 1][0] != who else "")
    + f'<div class="copyable-text" data-pre-plain-text="[10:{10 + i}, 20/12/2026] {who}: "><span>{text}</span></div><span class="time">10:{10 + i}</span></div>'
    for i, (who, text) in enumerate(RUN))
PAGE = f"""<!doctype html><title>Family group</title><style>#pane{{height:500px;overflow-y:auto}} .row{{padding:6px}}</style>
<div id="pane">{ROWS}<div class="row"><img alt="photo" src="data:image/gif;base64,R0lGODlhAQABAAAAACw="></div></div>"""


class Senders(unittest.TestCase):
    def test_every_message_keeps_its_own_sender(self):
        class Site(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(PAGE.encode())

            def log_message(self, *_):
                pass
        s = ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = B.Browser(local=[("127.0.0.1", s.server_address[1])], profile=t, headless=True)
            try:
                b.open(f"http://127.0.0.1:{s.server_address[1]}/")
                page = b.read()
            finally:
                b.close()
        said = page["said"]
        self.assertEqual(len(said), len(RUN), said)                              # the photo has no tag and is left out
        for line, (who, text) in zip(said, RUN):
            self.assertIn(f"] {who}: {text}", line)
            self.assertNotIn("10:1", line.split("] ", 1)[1].split(": ", 1)[1])   # the time printed in the bubble is not part of the words
        view = W.listing(page)
        self.assertLess(view.index("MESSAGES ON SCREEN"), view.index("LINES:"))
        self.assertIn("Ben: I can't make Sunday", view)
        self.assertIn("Asha: Bring snacks", view)                               # the third of Asha's run, which shows no name on the page
        self.assertIn("collect", W.SYSTEM)

    def test_a_page_without_tags_is_listed_as_before(self):
        self.assertEqual(W.listing({"url": "u", "title": "t", "lines": [], "more": 0, "said": []}).count("MESSAGES ON SCREEN"), 0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
