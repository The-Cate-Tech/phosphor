# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""A proxy set for the internet must never stand between Phosphor and its own model server
(0.21.0), and the web tools must never be turned against your own machines."""
import http.server
import socket
import threading

import pytest

from phosphor import llm, net, tools


@pytest.fixture
def local_server():
    """A model server stand-in on 127.0.0.1 that answers /v1/models and /health."""
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            body = b'{"data": [{"id": "tiny"}]}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


@pytest.fixture
def dead_proxy(monkeypatch):
    """The system is set up for a proxy, and nothing says 127.0.0.1 is exempt."""
    with socket.socket() as s:  # a port nothing listens on
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    for name in ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "all_proxy",
                 "ALL_PROXY"):
        monkeypatch.setenv(name, f"http://127.0.0.1:{port}")
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    # urllib reads the proxy settings once, the first time it opens anything, and keeps
    # them: start it afresh, as in a Phosphor that was started on such a system
    import urllib.request
    monkeypatch.setattr(urllib.request, "_opener", None)
    return port


def test_the_model_server_is_reached_whatever_proxy_is_set(local_server, dead_proxy):
    """With http_proxy set and no no_proxy, every request to the model server went to the
    proxy: the model never answered, and the proxy was handed what you typed."""
    import urllib.error
    import urllib.request
    with pytest.raises(urllib.error.URLError):  # what plain urlopen does: asks the proxy
        urllib.request.urlopen(local_server + "/v1/models", timeout=5)
    with net.urlopen(local_server + "/v1/models", timeout=5) as r:
        assert r.status == 200
    client = llm.StrataClient(local_server)
    assert client.list_models() == ["tiny"] and client.ping() == "tiny"


@pytest.mark.parametrize("host, yours", [
    ("127.0.0.1", True), ("localhost", True), ("::1", True), ("[::1]", True),
    ("192.168.1.20", True), ("10.0.0.5", True), ("172.16.3.4", True),
    ("100.101.102.103", True),            # a tailnet address: not "private" to Python
    ("fd7a:115c:a1e0::1", True),          # Tailscale's IPv6
    ("169.254.10.10", True), ("::ffff:127.0.0.1", True),
    ("desktop.tail1234.ts.net", True), ("nas", True), ("printer.local", True),
    ("router.home.arpa", True), ("Localhost.", True),
    ("8.8.8.8", False), ("api.example.com", False), ("huggingface.co", False),
    ("2606:4700:4700::1111", False), ("", False)])
def test_what_counts_as_yours(host, yours):
    assert net.is_yours(host) is yours


def test_public_addresses_still_use_the_systems_proxy(monkeypatch):
    seen = []
    monkeypatch.setattr(net.urllib.request, "urlopen",
                        lambda req, **kw: seen.append((req, kw)) or "public")
    monkeypatch.setattr(net._direct, "open", lambda req, **kw: seen.append("direct") or "x")
    assert net.urlopen("https://api.example.com/v1/models", timeout=3) == "public"
    assert seen == [("https://api.example.com/v1/models", {"timeout": 3})]
    assert net.urlopen("http://100.101.102.103:8765/v1/link") == "x"
    assert seen[-1] == "direct"


# ------------------------------------------------------------------ the web tools
@pytest.fixture
def no_private(monkeypatch):
    monkeypatch.setattr(tools, "ALLOW_PRIVATE", False)


def _answers(*ips):
    """A resolver that gives one address per call, in turn (the last one from then on)."""
    left = list(ips)

    def addresses(host, port):
        ip = left.pop(0) if len(left) > 1 else left[0]
        fam = socket.AF_INET6 if ":" in ip else socket.AF_INET
        return [(fam, socket.SOCK_STREAM, 6, "", (ip, port))]
    return addresses


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.1.2.3", "192.168.0.1", "172.20.1.1",
                                "100.101.102.103", "169.254.169.254", "0.0.0.0", "::1",
                                "fe80::1", "fd7a:115c:a1e0::5", "::ffff:10.0.0.1",
                                "224.0.0.251", "240.0.0.1"])
def test_names_that_point_at_your_own_machines_are_refused(monkeypatch, no_private, ip):
    """The home network, a VPN and the tailnet (100.64.0.0/10) too: a page the model reads
    must not be able to send it to your NAS or another PC's Phosphor."""
    monkeypatch.setattr(tools, "_addresses", _answers(ip))
    with pytest.raises(tools.ToolError, match="local or private"):
        tools.fetch("http://innocent.example/page")


def test_a_name_that_changes_its_answer_reaches_nothing(monkeypatch, no_private, local_server):
    """DNS rebinding: public when checked, 127.0.0.1 when connected to. The connection
    used to look the name up again, so the second answer was the one that counted."""
    port = int(local_server.rsplit(":", 1)[1])
    reached = []
    real_connect = socket.socket.connect

    def spy(self, address):
        reached.append(address[0])
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", spy)
    monkeypatch.setattr(tools, "_addresses", _answers("93.184.215.14", "127.0.0.1"))
    for name in ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(tools.ToolError, match="local or private"):
        tools.fetch(f"http://rebind.example:{port}/v1/models")
    assert "127.0.0.1" not in reached


def test_the_checked_address_is_the_one_connected_to(monkeypatch, local_server):
    """With private addresses allowed (as the tests' mock sites need), a fetch goes to the
    address the one lookup gave, not to a second lookup's."""
    port = int(local_server.rsplit(":", 1)[1])
    monkeypatch.setattr(tools, "ALLOW_PRIVATE", True)
    for name in ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY"):
        monkeypatch.delenv(name, raising=False)
    calls = []

    def addresses(host, p):
        calls.append(host)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", p))]

    monkeypatch.setattr(tools, "_addresses", addresses)
    final, text = tools.fetch(f"http://a-name-that-does-not-exist.example:{port}/v1/models")
    assert '"tiny"' in text and calls == ["a-name-that-does-not-exist.example"]
