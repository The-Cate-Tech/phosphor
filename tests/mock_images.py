# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""A pretend image server that speaks ComfyUI, Automatic1111/Forge or the OpenAI images
API, enough for Phosphor's image tool. It returns a small striped PNG."""

from __future__ import annotations

import base64
import json
import struct
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


def png(w: int = 16, h: int = 16) -> bytes:
    rows = b""
    for y in range(h):
        rows += b"\0" + b"".join(bytes((255, 60, 30) if (x // 4 + y // 4) % 2 else (20, 80, 240))
                                 for x in range(w))

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (struct.pack(">I", len(body)) + kind + body
                + struct.pack(">I", zlib.crc32(kind + body) & 0xffffffff))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


class State:
    def __init__(self, kind: str, ckpts=("sd_xl_base_1.0.safetensors",), slow: float = 0.0,
                 fail: str = ""):
        self.kind = kind
        self.ckpts = list(ckpts)
        self.slow = slow
        self.fail = fail
        self.posts: list[tuple[str, dict]] = []
        self.interrupted = threading.Event()
        self.polls = 0


def serve(kind: str, **kw):
    state = State(kind, **kw)

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            u = urlsplit(self.path)
            if state.kind == "comfyui":
                if u.path == "/system_stats":
                    return self._send(200, {"system": {"os": "posix"}, "devices": []})
                if u.path == "/object_info/CheckpointLoaderSimple":
                    return self._send(200, {"CheckpointLoaderSimple": {"input": {
                        "required": {"ckpt_name": [state.ckpts]}}}})
                if u.path.startswith("/history/"):
                    pid = u.path.rsplit("/", 1)[-1]
                    state.polls += 1
                    if state.polls < 2:
                        return self._send(200, {})
                    if state.fail:
                        return self._send(200, {pid: {"outputs": {}, "status": {
                            "status_str": "error", "completed": False, "messages": [
                                ["execution_error", {"exception_message": state.fail}]]}}})
                    return self._send(200, {pid: {"outputs": {"9": {"images": [
                        {"filename": "phosphor_00001_.png", "subfolder": "", "type": "output"}]}},
                        "status": {"status_str": "success", "completed": True}}})
                if u.path == "/view":
                    q = parse_qs(u.query)
                    assert q["filename"] == ["phosphor_00001_.png"]
                    return self._send(200, png(), "image/png")
            if state.kind == "a1111":
                if u.path == "/sdapi/v1/sd-models":
                    return self._send(200, [{"title": "dreamshaper_8.safetensors"}])
                if u.path == "/sdapi/v1/options":
                    return self._send(200, {"sd_model_checkpoint": "dreamshaper_8.safetensors"})
            if state.kind == "openai" and u.path == "/v1/models":
                return self._send(200, {"data": []})
            self._send(404, {"error": "not found"})

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            u = urlsplit(self.path)
            state.posts.append((u.path, body))
            if u.path in ("/interrupt", "/sdapi/v1/interrupt"):
                state.interrupted.set()
                return self._send(200, {})
            if state.kind == "comfyui" and u.path == "/prompt":
                if state.fail == "bad-graph":
                    return self._send(400, {"error": {"message": "Prompt outputs failed validation"},
                                            "node_errors": {"4": {"errors": [
                                                {"message": "Value not in list",
                                                 "details": "ckpt_name: 'x' not in []"}]}}})
                return self._send(200, {"prompt_id": "abc123", "number": 1})
            if state.kind == "a1111" and u.path == "/sdapi/v1/txt2img":
                if state.slow:
                    state.interrupted.wait(state.slow)
                return self._send(200, {"images": [base64.b64encode(png()).decode()],
                                        "info": "{}"})
            if state.kind == "openai" and u.path == "/v1/images/generations":
                return self._send(200, {"data": [{"b64_json": base64.b64encode(png()).decode()}]})
            self._send(404, {"error": "not found"})

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, state, f"http://127.0.0.1:{srv.server_address[1]}"
