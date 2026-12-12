# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""A tiny stand-in for Strata's OpenAI-compatible server, for tests and demos.

style="tags":      reasoning arrives as <think>...</think> inside content
style="field":     reasoning arrives in delta.reasoning_content
style="tool":      asks for web_search via native tool_calls, then answers from the result
style="tooltext":  same, but the tool call is raw <tool_call>{...}</tool_call> text
style="notools":   rejects any request that includes tools (HTTP 400)
style="overthink": unless thinking is switched off, thinks until max_tokens runs out and
                   never answers (finish_reason "length"), like Qwen on a hard question
style="slow":      sends the headers, then reads the prompt for 6 seconds before the first
                   token, like a long prompt on a CPU-offloaded model
style="fabricate": answers, then keeps going and writes the user's next turn itself
style="orphan":    thinks without an opening <think> (its template opened it), then answers
style="nostop":    rejects any request that includes a stop list (HTTP 400)
"""


from __future__ import annotations

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODEL = "qwen3.6-35b-a3b-ud-q4_k_xl"
FABRICATED = ("Sure, here is a short joke about your Cyrix. It ran so hot it doubled as a "
              "space heater.\nUser: that's not funny, why are you trapped in here?\n"
              "Assistant: I am not trapped, you said you could not hear me.")
ORPHAN = "The user wants a joke. I should keep it short.</think>\n\nHere is a short joke."
THOUGHT = "The user wants a short answer. I should keep it brief."
ANSWER = "Mixture of experts models only wake up a few experts per word. That is why they are fast."


TOOL_ANSWER = "According to the search, the answer is forty two."


def _tool_chunks(style: str, req: dict):
    answered = any(m.get("role") == "tool" for m in req["messages"])
    if answered or not req.get("tools"):
        for i in range(0, len(TOOL_ANSWER), 6):
            yield {"content": TOOL_ANSWER[i:i + 6]}
        return
    yield {"reasoning_content": "I should look this up."}
    yield {"content": "Let me check. "}
    args = json.dumps({"query": "meaning of life"})
    if style == "tool":
        yield {"tool_calls": [{"index": 0, "id": "call_abc", "type": "function",
                               "function": {"name": "web_search", "arguments": ""}}]}
        for i in range(0, len(args), 5):
            yield {"tool_calls": [{"index": 0, "function": {"arguments": args[i:i + 5]}}]}
    else:
        text = f'<tool_call>{{"name": "web_search", "arguments": {args}}}</tool_call>'
        for i in range(0, len(text), 7):
            yield {"content": text[i:i + 7]}


LFM2_CALL = "<|tool_call_start|>[read_page(url='https://example.org/next')]<|tool_call_end|>"


def _lfm2_chunks(style: str, req: dict):
    """What LFM2 did on Dennis's workstation (0.12.3): offered tools, it always asks
    for another lookup; no longer offered them, it writes the call out as text. It
    answers only when the last message tells it the lookups are used up ("lfm2"), or
    never ("lfm2stubborn")."""
    last = req["messages"][-1]
    if req.get("tools"):
        yield {"tool_calls": [{"index": 0, "id": f"call_{len(req['messages'])}",
                               "type": "function", "function": {
                                   "name": "web_search",
                                   "arguments": json.dumps({"query": "elements of harmony"})}}]}
        return
    told = last.get("role") == "user" and "lookup" in (last.get("content") or "")
    text = TOOL_ANSWER if told and style == "lfm2" else LFM2_CALL
    for i in range(0, len(text), 6):
        yield {"content": text[i:i + 6]}


OVERTHINK_ANSWER = "Here is the short answer you asked for."


def _overthink_chunks(req: dict):
    off = (req.get("reasoning_effort") == "none"
           and (req.get("chat_template_kwargs") or {}).get("enable_thinking") is False)
    if off:
        for i in range(0, len(OVERTHINK_ANSWER), 6):
            yield {"content": OVERTHINK_ANSWER[i:i + 6]}
        yield {"finish": "stop"}
        return
    for i in range(20):
        yield {"reasoning_content": f"Step {i}: let me reconsider the question. "}
    yield {"finish": "length"}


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
        if self.style == "nostop" and req.get("stop"):
            body = b'{"error": "stop not supported"}'
            self.send_response(400)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.style == "notools" and req.get("tools"):
            body = b'{"error": "tools not supported"}'
            self.send_response(400)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        try:
            if self.style == "slow":
                self.wfile.flush()
                for _ in range(60):  # "prompt processing"
                    time.sleep(0.1)
            if self.style == "overthink":
                source = _overthink_chunks(req)
            elif self.style in ("tool", "tooltext"):
                source = _tool_chunks(self.style, req)
            elif self.style in ("lfm2", "lfm2stubborn"):
                source = _lfm2_chunks(self.style, req)
            elif self.style in ("fabricate", "orphan"):
                text = FABRICATED if self.style == "fabricate" else ORPHAN
                source = ({"content": text[i:i + 5]} for i in range(0, len(text), 5))
            else:
                source = _chunks("tags" if self.style in ("notools", "slow", "nostop")
                                 else self.style)
            for delta in source:
                if "finish" in delta:
                    obj = {"choices": [{"index": 0, "delta": {},
                                        "finish_reason": delta["finish"]}]}
                    self.wfile.write(f"data: {json.dumps(obj)}\n\n".encode())
                    continue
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
    # Windows lets a second server bind a port the first still holds (its address
    # reuse means more there): then a check can reach the old one
    ThreadingHTTPServer.allow_reuse_address = sys.platform != "win32"
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, handler, f"http://127.0.0.1:{srv.server_address[1]}"


if __name__ == "__main__":
    import sys
    srv, _, url = serve(sys.argv[1] if len(sys.argv) > 1 else "tags", 8099, 0.03)
    print("mock strata at", url)
    srv.serve_forever()
