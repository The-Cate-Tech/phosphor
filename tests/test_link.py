# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Phosphor Link: Tailscale addresses only, a token, every endpoint the phone app uses,
and another Phosphor used as a remote engine."""

import sys
import io
import json
import threading
import urllib.error
import urllib.request
import wave

import numpy as np
import pytest

from phosphor import link, models, remote
from mock_strata import serve


class FakeHost(link.Host):
    name = "Workstation"

    def __init__(self, chat_url=""):
        self.chat_url = chat_url
        self.loaded = "Tiny-A"
        self.notes = []
        self.heard = None

    def status(self):
        return {"model": {"id": self.loaded, "ready": True}, "voice": {"transcribe": True}}

    def models(self):
        return [{"id": "Tiny-A", "object": "model", "loaded": self.loaded == "Tiny-A",
                 "runs": True, "engine": "llamacpp"},
                {"id": "Tiny-B", "object": "model", "loaded": self.loaded == "Tiny-B",
                 "runs": True, "engine": "llamacpp"},
                {"id": "Broken", "object": "model", "runs": False, "engine": "llamacpp"}]

    def load(self, model_id, timeout):
        if model_id not in ("Tiny-A", "Tiny-B"):
            raise link.LinkError(404, f"no model called {model_id!r}")
        self.loaded = model_id
        return model_id

    def unload(self):
        if not self.loaded:
            raise link.LinkError(409, "nothing to unload")
        name, self.loaded = self.loaded, ""
        return name

    def chat_target(self):
        return self.chat_url, self.loaded, ""

    def transcribe(self, samples):
        self.heard = samples
        return f"heard {len(samples)} samples"

    def speak(self, text):
        return b"\x00\x01" * 1600, 16000

    def bench(self, mode):
        return {"model": self.loaded, "tok_s": 91.5, "mode": mode}

    def last_bench(self):
        return {"model": self.loaded, "tok_s": 91.5}

    def card_png(self):
        return b"\x89PNG\r\n\x1a\nfake"

    def note(self, text):
        self.notes.append(text)


@pytest.fixture
def server(tmp_path):
    srv, _, url = serve("tags", delay=0.001)
    host = FakeHost(url)
    ls = link.LinkServer(host, "127.0.0.1", 0, "t" * 43, allow_local=True).start()
    yield ls, host
    ls.stop()
    srv.shutdown()


def call(ls, method, path, body=None, token="t" * 43, raw=None, ctype="application/json"):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(ls.url + path, data=data, method=method, headers={
        "Content-Type": ctype, **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=10) as r:
            return r.status, r.headers.get("Content-Type"), r.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Content-Type"), exc.read()


def test_only_tailscale_addresses_and_only_with_the_token(server):
    ls, host = server
    assert link.in_tailnet("100.101.102.103") and link.in_tailnet("fd7a:115c:a1e0::1")
    assert not link.in_tailnet("192.168.1.20") and not link.in_tailnet("100.63.0.1")
    assert not link.in_tailnet("127.0.0.1") and link.in_tailnet("::ffff:100.64.0.9")
    strict = link.LinkServer(host, "127.0.0.1", 0, "x" * 43)  # not started: just the rule
    assert not strict.allowed_peer("127.0.0.1") and not strict.allowed_peer("10.0.0.2")
    strict.httpd.server_close()
    code, _, _ = call(ls, "GET", "/v1/link", token=None)
    assert code == 401 and any("wrong or missing token" in n for n in host.notes)
    code, _, _ = call(ls, "GET", "/v1/link", token="nope")
    assert code == 401
    code, _, body = call(ls, "GET", "/v1/link")
    j = json.loads(body)
    assert code == 200 and j["app"] == "phosphor" and j["name"] == "Workstation"


def test_ten_wrong_tokens_lock_the_address_out(server):
    ls, _ = server
    for _ in range(link.LOCKOUT_TRIES):
        assert call(ls, "GET", "/v1/link", token="wrong")[0] == 401
    assert call(ls, "GET", "/v1/link")[0] == 429  # even the right one, for a while


def test_models_load_and_chat_streaming_and_not(server):
    ls, host = server
    code, _, body = call(ls, "GET", "/v1/models")
    ids = [m["id"] for m in json.loads(body)["data"]]
    assert code == 200 and ids == ["Tiny-A", "Tiny-B", "Broken"]
    code, _, body = call(ls, "POST", "/v1/models/load", {"model": "Tiny-B"})
    assert code == 200 and json.loads(body) == {"ok": True, "model": "Tiny-B"}
    assert call(ls, "POST", "/v1/models/load", {"model": "Nope"})[0] == 404
    msgs = [{"role": "user", "content": "hi"}]
    code, ctype, body = call(ls, "POST", "/v1/chat/completions", {"messages": msgs})
    assert code == 200 and body  # passed through as the model server sent it
    code, ctype, body = call(ls, "POST", "/v1/chat/completions",
                             {"messages": msgs, "stream": True, "model": "ignored"})
    assert code == 200 and "text/event-stream" in ctype and b"data: [DONE]" in body


def test_voice_both_ways(server):
    ls, host = server
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(np.zeros(8000, dtype=np.int16).tobytes())
    code, _, body = call(ls, "POST", "/v1/audio/transcriptions", raw=buf.getvalue(),
                         ctype="audio/wav")
    assert code == 200 and json.loads(body) == {"text": "heard 8000 samples"}
    boundary = "XyZ"
    form = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\nwhisper-1\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
            f"filename=\"note.wav\"\r\nContent-Type: audio/wav\r\n\r\n").encode() \
        + buf.getvalue() + f"\r\n--{boundary}--\r\n".encode()
    code, _, body = call(ls, "POST", "/v1/audio/transcriptions", raw=form,
                         ctype=f"multipart/form-data; boundary={boundary}")
    assert code == 200 and json.loads(body)["text"] == "heard 8000 samples"
    code, ctype, body = call(ls, "POST", "/v1/audio/speech", {"input": "Hello there."})
    assert code == 200 and ctype == "audio/wav" and body[:4] == b"RIFF"
    assert call(ls, "POST", "/v1/audio/speech", {"input": ""})[0] == 400
    assert call(ls, "POST", "/v1/audio/transcriptions", raw=b"not audio at all",
                ctype="audio/ogg")[0] == 415


def test_bench_and_card(server):
    ls, _ = server
    code, _, body = call(ls, "POST", "/v1/bench", {"mode": "quick"})
    assert code == 200 and json.loads(body)["tok_s"] == 91.5
    assert call(ls, "POST", "/v1/bench", {"mode": "forever"})[0] == 400
    code, ctype, body = call(ls, "GET", "/v1/bench/card.png")
    assert code == 200 and ctype == "image/png" and body.startswith(b"\x89PNG")
    assert call(ls, "GET", "/v1/nothing")[0] == 404


def test_pairing_code_round_trip_and_qr(tmp_path):
    uri = link.pairing_uri("100.101.102.103", 8765, "k" * 43, "Workstation")
    assert uri.startswith("phosphor+link://100.101.102.103:8765/?t=")
    assert link.parse_pairing(uri) == ("http://100.101.102.103:8765", "k" * 43, "Workstation")
    with pytest.raises(ValueError):
        link.parse_pairing("https://example.com/?t=" + "k" * 43)
    qr = link.qr_text(uri)
    assert len(qr.splitlines()) > 10 and set(qr) <= set(" ▀▄█\n")
    png = link.qr_png(uri, tmp_path / "pair.png")
    assert png.read_bytes()[:4] == b"\x89PNG"


def test_token_file_is_private(tmp_path, monkeypatch):
    monkeypatch.setattr(link, "_state_path", lambda: tmp_path / "link.json")
    tok = link.token()
    assert len(tok) >= 40 and link.token() == tok
    if sys.platform != "win32":  # Windows keeps per-user files private by its own rules
        assert (tmp_path / "link.json").stat().st_mode & 0o777 == 0o600
    assert link.token(new=True) != tok


def test_no_tailscale_no_link(monkeypatch):
    monkeypatch.setattr(link, "tailscale_ip", lambda: None)
    with pytest.raises(link.LinkError, match="Tailscale isn't up"):
        link.start(FakeHost())


def test_another_phosphor_as_a_remote_engine(server, tmp_path, monkeypatch):
    ls, host = server
    monkeypatch.setattr(remote, "_path", lambda: tmp_path / "remotes.json")
    code = link.pairing_uri("127.0.0.1", ls.port, ls.token, "Workstation")
    got = remote.add(code)
    assert got == {"name": "Workstation", "url": f"http://127.0.0.1:{ls.port}", "models": 3,
                   "version": got["version"]}
    if sys.platform != "win32":  # Windows keeps per-user files private by its own rules
        assert (tmp_path / "remotes.json").stat().st_mode & 0o777 == 0o600
    profs = remote.profiles()
    assert [p.name for p in profs] == ["Tiny-A @ Workstation", "Tiny-B @ Workstation"]  # Broken left out
    p = profs[1]
    assert models.engine_of(p) == "remote" and p.kind == "link"
    said = []
    assert models.prepare(p, said.append) == "Tiny-B" and host.loaded == "Tiny-B"
    from phosphor.llm import StrataClient
    client = StrataClient(p.url, "Tiny-B", api_key=p.api_key)
    text = "".join(x for k, x in client.stream_chat([{"role": "user", "content": "hi"}],
                                                    max_tokens=20) if k == "answer")
    assert text  # the reply came from the remote's model, through its link
    with pytest.raises(link.LinkError):
        remote.add(link.pairing_uri("127.0.0.1", ls.port, "w" * 43, "Workstation"))
    assert remote.remove("Workstation") == "Workstation" and remote.load() == []


# ------------------------------------------------------------------ in the window

from test_pages import app, pump, printed, win  # noqa: E402,F401


def test_link_in_the_window(app, win, monkeypatch, tmp_path):
    monkeypatch.setattr(link, "_state_path", lambda: tmp_path / "link.json")
    real_start = link.start
    monkeypatch.setattr(link, "start", lambda host, port=0, **kw: real_start(
        host, port=0, bind="127.0.0.1", allow_local=True))
    win._send_text("/link")
    assert "## PHOSPHOR LINK" in printed(win)
    win._send_text("/link on")
    try:
        srv = win.link_server
        assert srv is not None and win.link_label.text() == f"LINK: 127.0.0.1:{srv.port}"
        text = printed(win)
        assert "## PAIR A DEVICE" in text and "phosphor+link://127.0.0.1:" in text
        assert link.load_state()["enabled"] is True
        win._last_bench = {"model": "Tiny", "mode": "quick", "tok_s": 50.0,
                           "runs": [{"gen_tok_s": 50.0, "first_token_s": 0.3,
                                     "gen_tokens": 300, "seconds": 6.0}]}
        got = {}

        def ask(path, key):
            got[key] = call(srv, "GET", path, token=srv.token)
        for path, key in (("/v1/link", "status"), ("/v1/models", "models"),
                          ("/v1/bench/card.png", "card")):
            t = threading.Thread(target=ask, args=(path, key))
            t.start()
            assert pump(app, lambda: not t.is_alive(), 20)
        assert got["status"][0] == 200 and json.loads(got["status"][2])["app"] == "phosphor"
        assert got["models"][0] == 200 and "data" in json.loads(got["models"][2])
        assert got["card"][0] == 200 and got["card"][2][:4] == b"\x89PNG"
    finally:
        win._send_text("/link off")
    assert win.link_server is None and win.link_label.text() == ""
    assert link.load_state()["enabled"] is False


def test_a_remote_model_restored_after_a_restart_gets_its_token_back(server, tmp_path,
                                                                     monkeypatch):
    ls, host = server
    monkeypatch.setattr(remote, "_path", lambda: tmp_path / "remotes.json")
    remote.add(link.pairing_uri("127.0.0.1", ls.port, ls.token, "Workstation"))
    p = remote.profiles()[0]
    saved = models.Profile(**{**p.to_dict(), "api_key": ""})  # what models.json keeps
    assert models.prepare(saved, lambda m: None) == "Tiny-A" and saved.api_key == ls.token


def test_a_bad_content_length_is_refused(server):
    ls, _ = server
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", ls.port, timeout=5)
    c.putrequest("POST", "/v1/audio/speech")
    c.putheader("Authorization", "Bearer " + "t" * 43)
    c.putheader("Content-Length", "-5")
    c.endheaders()
    assert c.getresponse().status == 400


def test_the_qr_is_the_same_code_with_either_library(tmp_path, monkeypatch):
    """Fedora ships python-qrcode, not segno (0.21.0): the pairing code must come out the
    same, and the PNG is written without an imaging library."""
    import struct
    import sys
    import zlib
    pytest.importorskip("qrcode")
    uri = link.pairing_uri("100.101.102.103", 8765, "k" * 43, "Workstation",
                           "desktop.tail1234.ts.net")
    with_segno = link.qr_modules(uri)
    monkeypatch.setitem(sys.modules, "segno", None)  # as on a system without segno
    with_qrcode = link.qr_modules(uri)
    assert len(with_qrcode) == len(with_segno) and len(with_qrcode[0]) == len(with_segno[0])
    # same size and error correction; the two may pick a different mask, so compare what a
    # scanner relies on: the three finder squares and the quiet zone
    for m in (with_segno, with_qrcode):
        n = len(m)
        assert not any(m[0]) and not any(row[0] for row in m) and not any(m[3])
        for top, left in ((4, 4), (4, n - 11), (n - 11, 4)):
            assert all(m[top][left + i] and m[top + 6][left + i] for i in range(7))
            assert all(m[top + i][left] and m[top + i][left + 6] for i in range(7))
            assert all(m[top + 2 + i][left + 2 + j] for i in range(3) for j in range(3))
            assert not any(m[top + 1][left + 1 + i] for i in range(5))
    text = link.qr_text(uri)
    assert set(text) <= set(" ▀▄█\n") and len(text.splitlines()) > 10
    png = link.qr_png(uri, tmp_path / "pair.png", scale=4).read_bytes()
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    width, height, depth, colour = struct.unpack(">IIBB", png[16:26])
    assert width == height == (len(with_qrcode) - 2) * 4 and (depth, colour) == (8, 0)
    size = struct.unpack(">I", png[33:37])[0]
    pixels = zlib.decompress(png[41:41 + size])
    assert len(pixels) == height * (width + 1) and set(pixels) <= {0, 255}
    monkeypatch.setitem(sys.modules, "qrcode", None)  # neither: the caller is told
    with pytest.raises(ImportError):
        link.qr_text(uri)
