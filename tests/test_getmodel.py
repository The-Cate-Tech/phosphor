# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from phosphor import getmodel

BLOB = bytes(range(256)) * 4096  # 1 MiB


class Handler(BaseHTTPRequestHandler):
    hits: list = []
    fail = False

    def log_message(self, *a):
        pass

    # A Hugging Face that publishes no checksum for the file, said the way it says it:
    # the link answers without an X-Linked-Etag, and the API lists nothing for it. (Up to
    # 0.20.0 this stand-in answered both with an error, 501, and Phosphor read an error as
    # "none published", which is how a "too many requests" went unnoticed.)
    def do_HEAD(self):
        Handler.hits.append(("HEAD " + self.path, None))
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        Handler.hits.append(("POST " + self.path, None))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"[]")

    def do_GET(self):
        Handler.hits.append((self.path, self.headers.get("Range")))
        if Handler.fail:
            self.send_response(404)
            self.end_headers()
            return
        rng = self.headers.get("Range")
        if rng:
            start = int(rng.split("=")[1].split("-")[0])
            if start >= len(BLOB):
                self.send_response(416)
                self.end_headers()
                return
            body = BLOB[start:]
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{len(BLOB) - 1}/{len(BLOB)}")
        else:
            body = BLOB
            self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def server(monkeypatch):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(getmodel, "HF", f"http://127.0.0.1:{srv.server_address[1]}")
    Handler.hits, Handler.fail = [], False
    yield srv
    srv.shutdown()


def test_download_fresh_and_progress(server, tmp_path):
    s = getmodel.STARTERS[0]
    seen = []
    path = getmodel.download(s, tmp_path / "models", lambda d, t: seen.append((d, t)))
    assert path.read_bytes() == BLOB and path.name == s.filename
    assert not (tmp_path / "models" / (s.filename + ".part")).exists()
    assert seen[-1] == (len(BLOB), len(BLOB))
    fetched = [h for h in Handler.hits if not h[0].startswith(("HEAD ", "POST "))]
    assert fetched[0] == (f"/{s.repo}/resolve/main/{s.filename}", None)


def test_download_resumes_a_partial_file(server, tmp_path):
    s = getmodel.STARTERS[0]
    folder = tmp_path / "m"
    folder.mkdir()
    (folder / (s.filename + ".part")).write_bytes(BLOB[:300_000])
    path = getmodel.download(s, folder)
    assert path.read_bytes() == BLOB
    assert Handler.hits[-1][1] == "bytes=300000-"
    # a part that is already complete: the server answers 416 and the part is kept
    (folder / (s.filename + ".part")).write_bytes(BLOB)
    path.unlink()
    assert getmodel.download(s, folder).read_bytes() == BLOB


def test_download_errors_are_readable(server, tmp_path):
    Handler.fail = True
    with pytest.raises(OSError, match="HTTP 404"):
        getmodel.download(getmodel.STARTERS[1], tmp_path)


def test_starter_choice_suits_the_machine():
    assert getmodel.pick_for(8, 0).key == "qwen3-0.6b"      # 8 GB RAM, no card
    assert getmodel.pick_for(32, 8.0).key == "qwen3-1.7b"   # 8 GB card
    assert getmodel.pick_for(32, 0.5).key == "qwen3-1.7b"   # iGPU, 32 GB shared RAM
    assert getmodel.by_key("AVALON-2B").repo == "nuroai/Avalon-2B-GGUF"
    assert getmodel.by_key("nope") is None
    assert all(s.license == "Apache-2.0" for s in getmodel.STARTERS)
    assert getmodel.describe(getmodel.STARTERS[0]).count(". The smallest") == 1


# ------------------------------------------------------------------ checked downloads

import hashlib  # noqa: E402

from phosphor import catalog, sums  # noqa: E402


class HFHandler(Handler):
    """Hugging Face's way: HEAD on the download link answers 302 with X-Linked-Etag."""
    etag = hashlib.sha256(BLOB).hexdigest()

    def do_HEAD(self):
        Handler.hits.append(("HEAD " + self.path, None))
        self.send_response(302)
        self.send_header("Location", "/cdn/blob")
        self.send_header("X-Linked-Etag", f'"{HFHandler.etag}"')
        self.send_header("X-Linked-Size", str(len(BLOB)))
        self.end_headers()


@pytest.fixture
def hf(monkeypatch):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), HFHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(getmodel, "HF", f"http://127.0.0.1:{srv.server_address[1]}")
    Handler.hits, Handler.fail = [], False
    HFHandler.etag = hashlib.sha256(BLOB).hexdigest()
    yield srv
    srv.shutdown()


def test_a_download_is_checked_against_hugging_face_and_recorded(hf, tmp_path):
    e = catalog.by_key("qwen3.5-2b")
    report = {}
    path = getmodel.download(e, tmp_path, report=report)
    assert report == {"sha256": HFHandler.etag, "verified": True}
    assert sums.read_sums(tmp_path) == {e.filename: HFHandler.etag}
    assert sums.source_of(HFHandler.etag)["repo"] == e.repo
    assert path.read_bytes() == BLOB


def test_a_resumed_download_is_checked_whole(hf, tmp_path):
    e = catalog.by_key("qwen3.5-4b")
    (tmp_path / (e.filename + ".part")).write_bytes(BLOB[:500_000])
    report = {}
    getmodel.download(e, tmp_path, report=report)
    assert report["verified"] and Handler.hits[-1][1] == "bytes=500000-"


def test_a_damaged_download_is_deleted_not_kept(hf, tmp_path):
    HFHandler.etag = "0" * 64
    e = catalog.by_key("qwen3.5-2b")
    with pytest.raises(OSError, match="arrived damaged"):
        getmodel.download(e, tmp_path)
    assert not list(tmp_path.glob("*.gguf*"))  # neither the file nor a part to resume
    assert sums.read_sums(tmp_path) == {}


def test_no_published_checksum_still_downloads_and_says_so(server, tmp_path):
    report = {}
    getmodel.download(getmodel.STARTERS[0], tmp_path, report=report)
    assert report["verified"] is False and len(report["sha256"]) == 64


def test_a_download_can_be_stopped_and_resumed(hf, tmp_path):
    import threading as th
    stop = th.Event()
    stop.set()
    e = catalog.by_key("qwen3.5-2b")
    with pytest.raises(OSError, match="stopped"):
        getmodel.download(e, tmp_path, cancel=stop)
    assert (tmp_path / (e.filename + ".part")).exists()
    assert getmodel.download(e, tmp_path).read_bytes() == BLOB


def test_get_finds_catalog_models_too():
    assert getmodel.by_key("gpt-oss-20b").repo == "ggml-org/gpt-oss-20b-GGUF"
    assert getmodel.by_key("Qwen3.5-9B-Q4_K_M.gguf").key == "qwen3.5-9b"


def test_a_checksum_that_cant_be_fetched_is_asked_for_again(hf, tmp_path, monkeypatch):
    """0.19.3: a failed lookup used to be reported as 'none published' and the file used."""
    real, calls = sums.remote_sha256, []

    def flaky(*a, **k):
        calls.append(a)
        if len(calls) == 1:
            raise OSError("timed out")
        return real(*a, **k)
    monkeypatch.setattr(sums, "remote_sha256", flaky)
    report = {}
    getmodel.download(catalog.by_key("qwen3.5-2b"), tmp_path, report=report)
    assert report["verified"] and len(calls) == 2


def test_a_file_that_couldnt_be_checked_isnt_used_but_is_kept(hf, tmp_path, monkeypatch):
    e = catalog.by_key("qwen3.5-2b")

    def down(*a, **k):
        raise OSError("timed out")
    with monkeypatch.context() as m:
        m.setattr(sums, "remote_sha256", down)
        with pytest.raises(OSError, match="couldn't be fetched"):
            getmodel.download(e, tmp_path)
    assert not (tmp_path / e.filename).exists()
    assert (tmp_path / (e.filename + ".part")).read_bytes() == BLOB
    report = {}  # trying again only has to check it
    getmodel.download(e, tmp_path, report=report)
    assert report["verified"] and (tmp_path / e.filename).read_bytes() == BLOB


class BusyHF(HFHandler):
    """Hugging Face refusing the checksum question (its own trouble, or too many requests)
    while the download still works: its files come from another service."""
    code = 429
    busy = True

    def do_HEAD(self):
        if not BusyHF.busy:
            return super().do_HEAD()
        Handler.hits.append(("HEAD " + self.path, None))
        self.send_response(BusyHF.code)
        self.end_headers()

    def do_POST(self):
        if not BusyHF.busy:
            return super().do_POST()
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(BusyHF.code)
        self.end_headers()


@pytest.fixture
def busy_hf(monkeypatch):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), BusyHF)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(getmodel, "HF", f"http://127.0.0.1:{srv.server_address[1]}")
    Handler.hits, Handler.fail = [], False
    HFHandler.etag = hashlib.sha256(BLOB).hexdigest()
    BusyHF.code, BusyHF.busy = 429, True
    yield srv
    srv.shutdown()


@pytest.mark.parametrize("code, says", [
    (429, "too many requests from this address right now. Wait a few minutes"),
    (503, "HTTP 503: the fault is at its end. Try again later"),
    (500, "HTTP 500: the fault is at its end"),
    (408, "HTTP 408: the fault is at its end"),
])
def test_a_refused_checksum_question_is_not_a_missing_checksum(busy_hf, tmp_path, code, says):
    """0.21.0, found when Hugging Face answered 429 to this project's own tests. "Too many
    requests" and a server's own errors were read as "Hugging Face publishes no checksum":
    the model was then used unchecked, and the person was told it had none. 0.19.3 had
    closed this for a connection that fails, not for an answer that says "not now"."""
    BusyHF.code = code
    e = catalog.by_key("qwen3.5-2b")
    with pytest.raises(OSError) as failed:
        getmodel.download(e, tmp_path, report={})
    said = str(failed.value)
    assert "its checksum couldn't be fetched from Hugging Face" in said and says in said
    assert "publishes no checksum" not in said
    assert not (tmp_path / e.filename).exists()  # not used
    assert sums.read_sums(tmp_path) == {}  # and not written down as a model of yours
    assert (tmp_path / (e.filename + ".part")).read_bytes() == BLOB  # but kept
    BusyHF.busy = False  # a few minutes later
    gets = sum(1 for path, _ in Handler.hits if not path.startswith(("HEAD", "POST")))
    report = {}
    getmodel.download(e, tmp_path, report=report)
    assert report["verified"] and (tmp_path / e.filename).read_bytes() == BLOB
    # trying again only checks it: the megabytes aren't fetched a second time
    again = [rng for path, rng in Handler.hits if not path.startswith(("HEAD", "POST"))][gets:]
    assert again == [f"bytes={len(BLOB)}-"]


def test_a_voice_refused_the_same_way_is_told_the_true_reason(busy_hf, tmp_path):
    with pytest.raises(OSError) as failed:
        getmodel.download(getmodel.STARTERS[0], tmp_path, require=True)
    assert "couldn't be fetched" in str(failed.value) and "Wait a few minutes" in str(failed.value)
    assert "publishes no checksum" not in str(failed.value)


def test_a_refusal_that_ends_before_the_download_does_costs_nothing(busy_hf, tmp_path, monkeypatch):
    """Asked first: refused. Asked again when the file has arrived: answered. Checked."""
    real, asked = sums.remote_sha256, []

    def ask(*a, **k):
        asked.append(a)
        if len(asked) == 2:
            BusyHF.busy = False
        return real(*a, **k)
    monkeypatch.setattr(sums, "remote_sha256", ask)
    report = {}
    getmodel.download(catalog.by_key("qwen3.5-2b"), tmp_path, report=report)
    assert report["verified"] and len(asked) == 2


def test_which_answers_mean_ask_again_later():
    assert all(sums.cant_say(c) for c in (408, 425, 429, 500, 502, 503, 504, 599))
    assert not any(sums.cant_say(c) for c in (200, 206, 302, 400, 401, 403, 404, 416))


def test_a_download_refused_for_too_many_requests_says_so_and_what_to_do(server, tmp_path, monkeypatch):
    def refuse(self):
        self.send_response(429)
        self.end_headers()
    monkeypatch.setattr(Handler, "do_GET", refuse)
    with pytest.raises(OSError) as failed:
        getmodel.download(getmodel.STARTERS[0], tmp_path)
    said = str(failed.value)
    assert said.startswith("Hugging Face answered HTTP 429: too many requests from this address")
    assert getmodel.STARTERS[0].filename in said and "what has arrived is kept" in said


def test_voices_and_parts_need_a_published_checksum(server, tmp_path):
    with pytest.raises(OSError, match="publishes no checksum"):
        getmodel.download(getmodel.STARTERS[0], tmp_path, require=True)
    assert not (tmp_path / getmodel.STARTERS[0].filename).exists()
