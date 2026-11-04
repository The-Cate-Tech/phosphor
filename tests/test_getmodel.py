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
    assert Handler.hits[0] == (f"/{s.repo}/resolve/main/{s.filename}", None)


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
