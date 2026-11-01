"""A tiny stand-in for Strata's OpenAI-compatible server, for tests and demos.

style="tags":      reasoning arrives as <think>...</think> inside content
style="field":     reasoning arrives in delta.reasoning_content
"""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODEL = "qwen3.6-35b-a3b-ud-q4_k_xl"
THOUGHT = "The user wants a short answer. I should keep it brief."
ANSWER = "Mixture of experts models only wake up a few experts per word. That is why they are fast."


def _chunks(style: str):
    if style == "tags":
        text = f"<think>{THOUGHT}</think>{ANSWER}"
        # odd chunk sizes so tags get split across chunks
        for i in range(0, len(text), 5):
            yield {"content": text[i:i + 5]}
    else:
        for i in range(0, len(THOUGHT), 7):
            yield {"reasoning_content": THOUGHT[i:i + 7]}
        for i in range(0, len(ANSWER), 7):
            yield {"content": ANSWER[i:i + 7]}


class Handler(BaseHTTPRequestHandler):
    style = "tags"
    delay = 0.002
    requests: list = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/v1/models":
            body = json.dumps({"object": "list", "data": [{"id": MODEL}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        req = json.loads(self.rfile.read(length))
        type(self).requests.append(req)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        try:
            for delta in _chunks(self.style):
                obj = {"choices": [{"index": 0, "delta": delta}]}
                self.wfile.write(f"data: {json.dumps(obj)}\n\n".encode())
                self.wfile.flush()
                time.sleep(self.delay)
            self.wfile.write(b'data: {"choices": []}\n\n')
            self.wfile.write(b"data: [DONE]\n\n")
        except (BrokenPipeError, ConnectionResetError):
            pass


def serve(style: str = "tags", port: int = 0, delay: float = 0.002):
    handler = type("H", (Handler,), {"style": style, "delay": delay, "requests": []})
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, handler, f"http://127.0.0.1:{srv.server_address[1]}"


if __name__ == "__main__":
    import sys
    srv, _, url = serve(sys.argv[1] if len(sys.argv) > 1 else "tags", 8099, 0.03)
    print("mock strata at", url)
    srv.serve_forever()
