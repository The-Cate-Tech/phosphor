# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.18.15, from a real report with Gemma 4 on llama-server:
- its chat template raised "Unexpected reasoning effort" when Phosphor sent
  reasoning_effort "none" (HTTP 500, no answer at all);
- a broken model file wrote out its control tokens (<unused22><|tool_call>…) and the
  voice read them aloud."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from phosphor.llm import StrataClient
from phosphor.textproc import BROKEN_REPLY, clean_for_speech, looks_broken
from test_core import FakeSTT, FakeTTS, _engine, _wait

GARBAGE = ("<unused22><unused39><unused10><unused15><|tool_call><unused4><unused31>"
           "<tool_call|>[multimodal]<unused2><unused22><unused45><unused16>")


def _server(refuse_effort=True, answer="Hello there."):
    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            body = json.dumps({"data": [{"id": "gemma"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(req)
            if refuse_effort and "reasoning_effort" in req:
                msg = (b'{"error":{"code":500,"message":"While executing CallExpression ... '
                       b'Error: Jinja Exception: Unexpected reasoning effort"}}')
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(msg)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for i in range(0, len(answer), 8):
                chunk = {"choices": [{"delta": {"content": answer[i:i + 8]}}]}
                self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
            self.wfile.write(b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n')
            self.wfile.write(b"data: [DONE]\n\n")

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, seen, f"http://127.0.0.1:{srv.server_address[1]}"


def _answer(client, effort):
    return "".join(str(p) for k, p in client.stream_chat(
        [{"role": "user", "content": "hi"}], reasoning_effort=effort) if k == "answer")


def test_none_is_never_sent_to_a_template():
    srv, seen, url = _server()
    try:
        c = StrataClient(url, "gemma")
        c.think_switch = "template"
        assert _answer(c, "none") == "Hello there."
        assert "reasoning_effort" not in seen[-1]
        assert seen[-1]["chat_template_kwargs"] == {"enable_thinking": False}
        assert len(seen) == 1  # asked once: nothing refused
    finally:
        srv.shutdown()


def test_a_template_that_refuses_an_effort_is_asked_again_without_it_and_remembered():
    srv, seen, url = _server()
    try:
        c = StrataClient(url, "gemma")
        c.think_switch = "template"
        assert _answer(c, "high") == "Hello there."
        assert "reasoning_effort" in seen[0] and "reasoning_effort" not in seen[1]
        assert c.effort_ok is False
        assert _answer(c, "low") == "Hello there."
        assert len(seen) == 3 and "reasoning_effort" not in seen[2]  # not tried again
        assert c.clone().effort_ok is False
    finally:
        srv.shutdown()


def test_a_template_that_takes_it_still_gets_it():
    srv, seen, url = _server(refuse_effort=False)
    try:
        c = StrataClient(url, "gpt-oss")
        c.think_switch = "template"
        _answer(c, "medium")
        assert seen[-1]["reasoning_effort"] == "medium" and c.effort_ok
    finally:
        srv.shutdown()


def test_control_tokens_are_never_spoken_and_gibberish_is_recognised():
    assert "unused" not in clean_for_speech("Hello <unused22> there <|tool_call>.")
    assert looks_broken(GARBAGE)
    assert not looks_broken("Arsenic trioxide is used to treat a leukaemia (APL). " * 2)
    assert not looks_broken("<|im_end|> short")  # too short to tell
    assert not looks_broken("A long, ordinary answer that happens to mention <think> once "
                            "while explaining how reasoning models write their thoughts.")


def test_a_reply_of_control_tokens_is_stopped_and_explained():
    srv, seen, url = _server(refuse_effort=False, answer=GARBAGE * 4)
    eng, _states, events = _engine(url, FakeSTT(), FakeTTS())
    infos = []
    eng.cb.info = infos.append
    try:
        eng.send_text("how is arsenic made?")
        assert _wait(lambda: any(k == "done" for k, _ in events))
        assert any(BROKEN_REPLY in str(p) for p in infos), infos
        shown = "".join(str(p) for k, p in events if k == "answer")
        assert len(shown) < len(GARBAGE) * 2  # stopped early, not all four rounds of it
    finally:
        eng.shutdown()
        srv.shutdown()
