# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Stand-ins for DuckDuckGo, Wikipedia and vatican.va, served from localhost."""

from __future__ import annotations

import json
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT_HOLDER = {}

DDG_HTML = """<html><body>
<div class="result results_links results_links_deep web-result">
 <div class="links_main links_deep result__body">
  <h2 class="result__title">
   <a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg={u1}&amp;rut=abc">Laudato si&#x27; (24 May 2015) | Francis</a>
  </h2>
  <a class="result__snippet" href="//duckduckgo.com/l/?uddg={u1}">Encyclical letter <b>Laudato si'</b> of the Holy Father Francis on care for our common home.</a>
 </div>
</div>
<div class="result results_links result--ad">
  <a class="result__a" href="https://duckduckgo.com/y.js?ad_provider=x">Buy stuff</a>
</div>
<div class="result results_links">
  <a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg={u2}&amp;rut=def">Laudato Si - Spanish</a>
  <a class="result__snippet" href="#">Carta encíclica</a>
</div>
<div class="result results_links">
  <a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg={u3}">Care for creation - news</a>
  <a class="result__snippet" href="#">Some news site.</a>
</div>
</body></html>"""

DDG_LITE = """<html><body><table>
<tr><td>1.&nbsp;</td><td><a rel="nofollow" href="https://example.org/a" class='result-link'>Example A</a></td></tr>
<tr><td>&nbsp;</td><td class='result-snippet'>Snippet for <b>A</b>.</td></tr>
<tr><td>2.&nbsp;</td><td><a rel="nofollow" href="https://example.org/b" class='result-link'>Example B</a></td></tr>
<tr><td>&nbsp;</td><td class='result-snippet'>Snippet for B.</td></tr>
</table></body></html>"""

VATICAN_DOC = """<html><head><meta http-equiv="Content-Type" content="text/html; charset=windows-1252">
<title>Laudato si' (24 May 2015)</title></head><body>
<script>var tracking = 1;</script><nav>Home | Archive</nav>
<p>ENCYCLICAL LETTER LAUDATO SI\x92 OF THE HOLY FATHER FRANCIS ON CARE FOR OUR COMMON HOME</p>
<p>1. \x93LAUDATO SI\x92, mi\x92 Signore\x94 \x96 \x93Praise be to you, my Lord\x94. In the words of this beautiful canticle, Saint Francis of Assisi reminds us that our common home is like a sister.</p>
<p>2. This sister now cries out to us because of the harm we have inflicted on her by our irresponsible use and abuse of the goods with which God has endowed her.</p>
<p>139. When we speak of the environment, we mean a relationship existing between nature and the society which lives in it. Nature cannot be regarded as something separate from ourselves; care for creation is integral.</p>
<footer>Copyright Dicastero per la Comunicazione</footer>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    hits: list = []

    def log_message(self, *a):
        pass

    def _send(self, body, ctype="text/html; charset=utf-8", code=200):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        form = urllib.parse.parse_qs(self.rfile.read(length).decode())
        type(self).hits.append((self.path, form.get("q", [""])[0]))
        base = f"http://127.0.0.1:{PORT_HOLDER['port']}"
        if self.path.startswith("/ddg/html"):
            if "blocked" in form.get("q", [""])[0]:
                return self._send("<html>anomaly detected</html>", code=202)
            u1 = urllib.parse.quote(f"{base}/vatican/content/francesco/en/encyclicals/"
                                    "documents/papa-francesco_20150524_enciclica-laudato-si.html",
                                    safe="")
            u2 = urllib.parse.quote(f"{base}/vatican/content/francesco/es/encyclicals/x.html",
                                    safe="")
            u3 = urllib.parse.quote("https://news.example.com/care", safe="")
            return self._send(DDG_HTML.format(u1=u1, u2=u2, u3=u3))
        if self.path.startswith("/ddg/lite"):
            if "blocked" in form.get("q", [""])[0]:
                return self._send("<html>anomaly detected</html>", code=202)
            return self._send(DDG_LITE)
        self._send("not found", code=404)

    def do_GET(self):
        parts = urllib.parse.urlsplit(self.path)
        q = urllib.parse.parse_qs(parts.query)
        type(self).hits.append((parts.path, q))
        if parts.path == "/wiki/api.php":
            if q.get("list") == ["search"]:
                return self._send(json.dumps({"query": {"search": [
                    {"title": "Mixture of experts"}, {"title": "Ensemble learning"}]}}),
                    "application/json")
            return self._send(json.dumps({"query": {"pages": {"123": {
                "title": "Mixture of experts",
                "extract": "Mixture of experts (MoE) is a machine learning technique where "
                           "multiple expert networks divide a problem space."}}}}),
                "application/json")
        if parts.path.startswith("/vatican/"):
            # served in windows-1252, declared only in a <meta> tag, like old vatican.va pages
            return self._send(VATICAN_DOC.encode("latin-1"), "text/html")
        if parts.path == "/redirect-home":
            self.send_response(302)
            self.send_header("Location", "http://192.168.1.1/admin")
            self.end_headers()
            return
        self._send("not found", code=404)


def serve():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    PORT_HOLDER["port"] = srv.server_address[1]
    Handler.hits = []
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"
