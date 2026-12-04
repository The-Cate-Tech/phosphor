# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.16: web search on a SearXNG of your own, on this computer only."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from phosphor import tools


@pytest.fixture
def searx(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "_search_path", lambda: tmp_path / "search.json")
    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):  # noqa: N802
            seen.append(self.path)
            if "format=json" not in self.path:
                self.send_response(403)
                self.end_headers()
                return
            if "q=nothing" in self.path:
                body = {"results": []}
            else:
                body = {"results": [
                    {"title": "Grand Theft Auto VI", "url": "https://example.org/gta6",
                     "content": "Rockstar's next game"},
                    {"title": "No link here"}]}
            raw = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}", seen
    srv.shutdown()


def test_searxng_results_are_read_from_its_json(searx):
    url, seen = searx
    got = tools.searxng_search("gta 6 pc release", url=url)
    assert [(r.title, r.url) for r in got] == [("Grand Theft Auto VI",
                                                "https://example.org/gta6")]
    assert "format=json" in seen[-1] and "q=gta+6+pc+release" in seen[-1]


def test_only_this_computer_is_ever_asked(searx):
    with pytest.raises(tools.ToolError, match="this computer"):
        tools.set_search_engine("searxng", "https://searx.example.org")
    with pytest.raises(tools.ToolError, match="this computer"):
        tools.searxng_search("x", url="http://192.168.1.5:8888")
    assert not tools.searxng_answers("http://10.0.0.2:8888")


def test_the_choice_decides_where_searches_go(searx, monkeypatch):
    url, seen = searx
    asked = []
    monkeypatch.setattr(tools, "ddg_search", lambda q, **k: asked.append(q) or [])
    assert tools.search_engine() == ("duckduckgo", "")
    tools.search("first")
    assert asked == ["first"] and not seen
    tools.set_search_engine("searxng", url)
    assert tools.search_engine() == ("searxng", url)
    assert tools.web_search("gta 6").startswith("[1] Grand Theft Auto VI")
    assert asked == ["first"]  # DuckDuckGo wasn't asked
    assert tools.search("nothing") == []
    assert tools.searxng_answers(url)


def test_a_stopped_searxng_is_an_error_not_a_quiet_switch_to_duckduckgo(searx, monkeypatch):
    asked = []
    monkeypatch.setattr(tools, "ddg_search", lambda q, **k: asked.append(q) or [])
    tools.set_search_engine("searxng", "http://127.0.0.1:9")
    with pytest.raises(tools.ToolError, match="isn't answering"):
        tools.search("anything", timeout=2)
    assert asked == []


def test_json_switched_off_says_how_to_switch_it_on(searx, monkeypatch):
    url, _ = searx
    monkeypatch.setattr(tools.urllib.parse, "urlencode",
                        lambda d: "q=x&format=html")
    with pytest.raises(tools.ToolError, match="formats: \\[html, json\\]"):
        tools.searxng_search("x", url=url)
