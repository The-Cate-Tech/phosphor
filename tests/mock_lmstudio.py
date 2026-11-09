# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""A stand-in for LM Studio's server: its REST API (/api/v1/models, load, unload)
and the OpenAI-compatible endpoints Phosphor chats through.

The model list follows LM Studio's documented /api/v1/models shape.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LIBRARY = [
    {"type": "llm", "publisher": "cognitivecomputations", "key": "dolphin3.0-llama3.1-8b",
     "display_name": "Dolphin 3.0 Llama 3.1 8B", "architecture": "llama",
     "quantization": {"name": "Q4_K_M", "bits_per_weight": 4.8},
     "size_bytes": 4_920_000_000, "params_string": "8B", "loaded_instances": [],
     "max_context_length": 131072, "format": "gguf",
     "capabilities": {"vision": False, "trained_for_tool_use": True, "reasoning": False}},
    {"type": "llm", "publisher": "google", "key": "google/gemma-3-12b",
     "display_name": "Gemma 3 12B", "architecture": "gemma3",
     "quantization": {"name": "Q4_K_M", "bits_per_weight": 4.8},
     "size_bytes": 8_150_000_000, "params_string": "12B",
     "loaded_instances": [{"id": "google/gemma-3-12b",
                           "config": {"context_length": 4096}}],
     "max_context_length": 131072, "format": "gguf",
     "capabilities": {"vision": True, "trained_for_tool_use": False, "reasoning": False}},
    {"type": "embedding", "publisher": "nomic-ai", "key": "text-embedding-nomic-embed-text-v1.5",
     "display_name": "Nomic Embed", "size_bytes": 84_000_000, "loaded_instances": []},
]


class Handler(BaseHTTPRequestHandler):
    library: list = []
    calls: list = []
    api_key = ""
    v1 = True  # False: an older LM Studio that only has /api/v0

    def log_message(self, *a):
        pass

    def _send(self, code: int, obj) -> None:
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        if not self.api_key:
            return True
        if self.headers.get("Authorization") == f"Bearer {self.api_key}":
            return True
        self._send(401, {"error": "unauthorized"})
        return False

    def do_GET(self):
        type(self).calls.append(("GET", self.path, None))
        if not self._authorized():
            return
        if self.path == "/api/v1/models" and self.v1:
            self._send(200, {"models": self.library})
        elif self.path == "/api/v0/models":
            data = [{"id": m["key"], "object": "model", "type": m["type"],
                     "publisher": m["publisher"], "arch": m.get("architecture", ""),
                     "quantization": (m.get("quantization") or {}).get("name", ""),
                     "state": "loaded" if m["loaded_instances"] else "not-loaded",
                     "max_context_length": m.get("max_context_length", 0)}
                    for m in self.library]
            self._send(200, {"object": "list", "data": data})
        elif self.path == "/v1/models":
            self._send(200, {"object": "list", "data": [
                {"id": m["key"], "object": "model"} for m in self.library]})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        req = json.loads(self.rfile.read(length) or b"{}")
        type(self).calls.append(("POST", self.path, req))
        if not self._authorized():
            return
        if self.path == "/api/v1/models/load" and self.v1:
            for m in self.library:
                if m["key"] == req.get("model"):
                    m["loaded_instances"] = [{"id": m["key"],
                                              "config": {"context_length": 4096}}]
                    reply = {"type": "llm", "instance_id": m["key"],
                             "load_time_seconds": 3.2, "status": "loaded"}
                    if req.get("echo_load_config"):
                        reply["load_config"] = {"context_length": 4096}
                    self._send(200, reply)
                    return
            self._send(404, {"error": "no such model"})
        elif self.path == "/api/v1/models/unload" and self.v1:
            for m in self.library:
                m["loaded_instances"] = [i for i in m["loaded_instances"]
                                         if i["id"] != req.get("instance_id")]
            self._send(200, {"instance_id": req.get("instance_id")})
        elif self.path == "/v1/chat/completions":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for piece in ("Hello ", "from ", "LM ", "Studio."):
                obj = {"choices": [{"index": 0, "delta": {"content": piece}}]}
                self.wfile.write(f"data: {json.dumps(obj)}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")
        else:
            self._send(404, {"error": "not found"})


def serve(api_key: str = "", v1: bool = True):
    import copy
    handler = type("H", (Handler,), {"library": copy.deepcopy(LIBRARY), "calls": [],
                                     "api_key": api_key, "v1": v1})
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, handler, f"http://127.0.0.1:{srv.server_address[1]}"
