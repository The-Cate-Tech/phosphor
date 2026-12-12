# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.17.0: chats kept on the computer and answered from the phone, live, with Phosphor's
own tools and thinking levels: the phone app is a chat app, this computer its server."""

import sys
import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from phosphor import link, link_chats, llm, models
from phosphor.tools import Tool, Toolbox
from mock_strata import serve
from test_link import FakeHost, call
from test_commands import app, win  # noqa: F401  (the real window fixture)

TOKEN = "t" * 43
_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


class ChatHost(FakeHost):
    """The fake window, with a model server behind it and a stand-in search tool."""

    def __init__(self, url, cfg_tools=True, draw=None):
        super().__init__(url)
        self.url = url
        self.searched = []
        self.sent = []  # what each request to the model asked for
        self.draw = draw
        self.cfg_tools = cfg_tools
        self.online = True
        self.cant_draw = ""

    def picture_problem(self):
        return self.cant_draw if self.draw else "no picture engine here"

    def draw_picture(self, prompt):
        return self.draw(prompt)

    def turn_host(self):
        if not self.online:
            return None
        client = llm.StrataClient(self.url, "qwen")
        client.think_switch = "template"
        real = client.stream_chat

        def recording(messages, **kw):
            self.sent.append({"messages": [dict(m) for m in messages], **kw})
            return real(messages, **kw)
        client.stream_chat = recording
        box = Toolbox({"tools": {}}, remember=False)

        def search(query: str, limit: int = 0, timeout: float = 0) -> str:
            self.searched.append(query)
            return f"Result for {query}: forty two."
        box.all = {"web_search": Tool("web_search", "Search the web", {
            "type": "object", "properties": {"query": {"type": "string"}},
            "required": ["query"]}, search, "Searching the web.", label="Web search",
            group="web")}
        box.modes = {"web_search": "on" if self.cfg_tools else "off"}
        prof = models.Profile(name="Qwen-Test", source="folder", kind="llamacpp",
                              key="q.gguf", path="/x/q.gguf", reasoning=True)
        return link_chats.TurnHost(
            client=client, toolbox=box, settings={"max_tokens": 200, "temperature": 0.7,
                                                  "history_turns": 8},
            profile=prof, model="Qwen-Test", engine="llamacpp", draw=self.draw,
            system_prompt=lambda tools: "Be brief." + (" You have tools." if tools else ""))


@pytest.fixture
def chats(tmp_path, monkeypatch):
    monkeypatch.setattr(link_chats, "_root", lambda: tmp_path / "link")
    made = []

    def make(style="tool", **kw):
        srv, _, url = serve(style, delay=0.001)
        host = ChatHost(url, **kw)
        ls = link.LinkServer(host, "127.0.0.1", 0, TOKEN, allow_local=True).start()
        made.append((ls, srv))
        return ls, host
    yield make
    for ls, srv in made:
        ls.stop()
        srv.shutdown()


def j(ls, method, path, body=None):
    code, _, raw = call(ls, method, path, body)
    return code, json.loads(raw) if raw else None


def stream(ls, cid, text, thinking="medium", on_event=None, timeout=30):
    req = urllib.request.Request(ls.url + f"/v1/chats/{cid}/messages", method="POST",
                                 data=json.dumps({"text": text, "thinking": thinking}).encode(),
                                 headers={"Authorization": f"Bearer {TOKEN}",
                                          "Content-Type": "application/json"})
    events = []
    with _open(req, timeout=timeout) as r:
        assert r.headers.get("Content-Type") == "text/event-stream"
        for line in r:
            line = line.decode().strip()
            if line.startswith("data: "):
                ev = json.loads(line[6:])
                events.append(ev)
                if on_event:
                    on_event(ev)
    return events


def test_chats_are_kept_on_the_computer_and_listed_newest_first(chats):
    ls, _ = chats()
    code, a = j(ls, "POST", "/v1/chats", {})
    assert code == 201 and a["title"] == "New chat" and a["messages"] == []
    time.sleep(0.01)
    _, b = j(ls, "POST", "/v1/chats", {"title": "Garden plans"})
    _, listed = j(ls, "GET", "/v1/chats")
    assert [c["id"] for c in listed["data"]] == [b["id"], a["id"]]
    _, renamed = j(ls, "POST", f"/v1/chats/{a['id']}/rename", {"title": "  Cyrix   memories "})
    assert renamed["title"] == "Cyrix memories"
    assert j(ls, "DELETE", f"/v1/chats/{b['id']}")[0] == 200
    assert j(ls, "GET", f"/v1/chats/{b['id']}")[0] == 404
    # the files are yours only
    f = ls.chats.chats_dir / f"{a['id']}.json"
    if sys.platform != "win32":  # Windows keeps per-user files private by its own rules
        assert f.stat().st_mode & 0o777 == 0o600
    if sys.platform != "win32":  # Windows keeps per-user files private by its own rules
        assert ls.chats.chats_dir.stat().st_mode & 0o777 == 0o700


@pytest.mark.parametrize("bad", ["../../etc/passwd", "ABCDEF0123456789", "1234", "%2e%2e"])
def test_only_real_chat_ids_are_accepted(chats, bad):
    ls, _ = chats()
    assert call(ls, "GET", f"/v1/chats/{bad}")[0] == 404
    assert call(ls, "GET", f"/v1/media/{bad}/x.png")[0] == 404


def test_a_message_is_answered_live_with_the_tools_and_saved(chats):
    ls, host = chats("tool")
    _, chat = j(ls, "POST", "/v1/chats", {})
    events = stream(ls, chat["id"], "What is the meaning of life?\nAsk the web.")
    kinds = [e["type"] for e in events]
    assert kinds[0] == "start" and kinds[-1] == "done"
    assert "thought" in kinds and "tool" in kinds and "tool_done" in kinds
    assert kinds.index("tool") < kinds.index("tool_done")
    tool = next(e for e in events if e["type"] == "tool")
    assert tool["name"] == "web_search" and tool["args"] == {"query": "meaning of life"}
    assert tool["cue"] == "Searching the web."
    answer = "".join(e["text"] for e in events if e["type"] == "answer")
    assert "forty two" in answer
    assert host.searched == ["meaning of life"]  # the tool ran on the computer
    done = events[-1]["message"]
    assert done["content"].endswith("forty two.") and done["tools"][0]["ok"]
    assert "tool_msgs" not in done  # the model's raw exchange stays on the computer
    _, saved = j(ls, "GET", f"/v1/chats/{chat['id']}")
    assert saved["title"] == "What is the meaning of life?"  # from the first line
    assert [m["role"] for m in saved["messages"]] == ["user", "assistant"]
    assert saved["messages"][1]["tools"][0]["result"].startswith("Result for meaning")
    assert saved["model"] == "Qwen-Test" and not saved["answering"]
    # the next message carries the conversation, and the last answer's lookups
    stream(ls, chat["id"], "And what did you find?")
    sent = host.sent[-1]["messages"]
    assert sent[0] == {"role": "system", "content": "Be brief. You have tools."}
    assert any(m.get("role") == "tool" for m in sent)
    assert sent[-1] == {"role": "user", "content": "And what did you find?"}


@pytest.mark.parametrize("level,effort", [("off", "none"), ("low", "low"), ("high", "high")])
def test_the_thinking_level_reaches_the_model(chats, level, effort):
    ls, host = chats("field")
    _, chat = j(ls, "POST", "/v1/chats", {})
    events = stream(ls, chat["id"], "hello", thinking=level)
    assert host.sent[0]["reasoning_effort"] == effort
    assert events[-1]["message"]["thinking"] == level
    assert j(ls, "GET", f"/v1/chats/{chat['id']}")[1]["thinking"] == level


def test_what_llama_server_is_sent_for_each_level(monkeypatch):
    sent = []

    class Stop(Exception):
        pass

    def fake_urlopen(req, timeout=None):
        sent.append(json.loads(req.data))
        raise Stop
    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    c = llm.StrataClient("http://127.0.0.1:9", "m")
    c.think_switch = "template"
    for effort in ("low", "none"):
        with pytest.raises(Stop):
            list(c.stream_chat([{"role": "user", "content": "x"}], reasoning_effort=effort))
    assert sent[0]["reasoning_effort"] == "low"
    assert sent[0]["chat_template_kwargs"] == {"enable_thinking": True}
    # "none" isn't sent: Gemma 4's template raises on values it doesn't know (0.18.15)
    assert "reasoning_effort" not in sent[1]
    assert sent[1]["chat_template_kwargs"] == {"enable_thinking": False}
    # a copy of the client talks to the same server the same way, on its own connection
    d = c.clone()
    assert (d.base, d.model, d.think_switch) == (c.base, c.model, c.think_switch)
    assert d is not c and d._resp_lock is not c._resp_lock


def test_bad_requests_are_refused_plainly(chats):
    ls, host = chats()
    _, chat = j(ls, "POST", "/v1/chats", {})
    cid = chat["id"]
    assert call(ls, "POST", f"/v1/chats/{cid}/messages", {"text": "  "})[0] == 400
    assert call(ls, "POST", f"/v1/chats/{cid}/messages", {"text": "hi", "thinking": "max"})[0] == 400
    assert call(ls, "POST", f"/v1/chats/{cid}/messages", {"text": "x" * 70000})[0] == 413
    assert call(ls, "POST", "/v1/chats/0123456789abcdef/messages", {"text": "hi"})[0] == 404
    host.online = False
    code, _, raw = call(ls, "POST", f"/v1/chats/{cid}/messages", {"text": "hi"})
    assert code == 503 and b"no model is loaded" in raw
    host.online = True
    assert j(ls, "GET", f"/v1/chats/{cid}")[1]["messages"] == []  # nothing half-saved


def test_one_answer_at_a_time_and_stop_cuts_it_off(chats):
    ls, host = chats("slow")
    _, chat = j(ls, "POST", "/v1/chats", {})
    cid = chat["id"]
    got: dict = {}
    t = threading.Thread(target=lambda: got.setdefault("ev", stream(ls, cid, "slow one")))
    t.start()
    end = time.monotonic() + 5
    while time.monotonic() < end and j(ls, "GET", "/v1/link")[1]["answering"] != cid:
        time.sleep(0.05)
    assert j(ls, "GET", "/v1/link")[1]["answering"] == cid
    _, other = j(ls, "POST", "/v1/chats", {})
    code, _, raw = call(ls, "POST", f"/v1/chats/{other['id']}/messages", {"text": "me too"})
    assert code == 409 and b"already answering" in raw
    assert call(ls, "DELETE", f"/v1/chats/{cid}")[0] == 409  # not while it answers
    assert j(ls, "POST", f"/v1/chats/{cid}/stop")[1]["stopped"] is True
    t.join(15)
    assert not t.is_alive()
    done = got["ev"][-1]
    assert done["type"] == "done" and done["message"]["stopped"]
    assert j(ls, "GET", "/v1/link")[1]["answering"] is None
    saved = j(ls, "GET", f"/v1/chats/{cid}")[1]["messages"]
    assert saved[-1]["stopped"] and "Stopped" in saved[-1]["notes"][-1]


def test_the_answer_is_saved_when_the_phone_drops_off(chats):
    ls, host = chats("tool")
    _, chat = j(ls, "POST", "/v1/chats", {})
    cid = chat["id"]
    req = urllib.request.Request(ls.url + f"/v1/chats/{cid}/messages", method="POST",
                                 data=json.dumps({"text": "look it up"}).encode(),
                                 headers={"Authorization": f"Bearer {TOKEN}",
                                          "Content-Type": "application/json"})
    r = _open(req, timeout=10)
    r.readline()  # the first event, then the phone loses signal
    r.close()
    end = time.monotonic() + 10
    msgs = []
    while time.monotonic() < end:
        msgs = j(ls, "GET", f"/v1/chats/{cid}")[1]["messages"]
        if len(msgs) == 2:
            break
        time.sleep(0.1)
    assert len(msgs) == 2 and "forty two" in msgs[1]["content"]


def test_a_picture_from_ch6_comes_back_to_the_phone(chats, tmp_path):
    png = tmp_path / "lighthouse-storm.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 64)
    drawn = []

    def draw(prompt):
        drawn.append(prompt)
        return png
    ls, host = chats("tool", draw=draw)
    _, chat = j(ls, "POST", "/v1/chats", {})
    cid = chat["id"]
    # the model calls a tool, and that tool asks for a picture, the way the real
    # generate_image does: queued during the answer, drawn by CH6 when it ends
    orig = host.turn_host

    def with_picture():
        th = orig()
        box = th.toolbox
        search = box.all["web_search"].run

        def search_and_draw(*a, **k):
            box.local_pictures()("a lighthouse in a storm")
            return search(*a, **k)
        box.all["web_search"].run = search_and_draw
        return th
    host.turn_host = with_picture
    events = stream(ls, cid, "draw me a lighthouse")
    assert drawn == ["a lighthouse in a storm"]
    pic = next(e for e in events if e["type"] == "picture")
    assert pic["url"] == f"/v1/media/{cid}/lighthouse-storm.png"
    code, ctype, body = call(ls, "GET", pic["url"])
    assert code == 200 and ctype == "image/png" and body == png.read_bytes()
    saved = j(ls, "GET", f"/v1/chats/{cid}")[1]["messages"][-1]
    assert saved["pictures"][0]["name"] == "lighthouse-storm.png"
    # only pictures the chat was given are served
    assert call(ls, "GET", f"/v1/media/{cid}/..%2F..%2Fchats%2F{cid}.json")[0] == 404
    assert call(ls, "GET", f"/v1/media/{cid}/other.png")[0] == 404


def _picture_stream(ls, cid, prompt):
    req = urllib.request.Request(ls.url + f"/v1/chats/{cid}/picture", method="POST",
                                 data=json.dumps({"prompt": prompt}).encode(),
                                 headers={"Authorization": f"Bearer {TOKEN}"})
    with _open(req, timeout=30) as r:
        return [json.loads(x.decode()[6:]) for x in r if x.startswith(b"data: ")]


def test_the_phone_asks_for_a_picture_directly_without_a_chat_model(chats, tmp_path):
    """0.18.1: 🖼 in the app (or /image typed), drawn by CH6 even with the model unloaded."""
    png = tmp_path / "harbour.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 64)
    drawn = []
    ls, host = chats("tool", draw=lambda prompt: drawn.append(prompt) or png)
    host.online = False  # the chat model is unloaded: pictures still work
    cid = j(ls, "POST", "/v1/chats", {})[1]["id"]
    events = _picture_stream(ls, cid, "a harbour at dawn")
    assert drawn == ["a harbour at dawn"] and host.sent == []
    assert [e["type"] for e in events] == ["start", "tool", "picture", "tool_done", "done"]
    chat = j(ls, "GET", f"/v1/chats/{cid}")[1]
    assert chat["title"] == "a harbour at dawn"
    assert chat["messages"][-2]["content"] == "/image a harbour at dawn"
    assert chat["messages"][-1]["pictures"][0]["url"] == f"/v1/media/{cid}/harbour.png"
    # typed in the message box, as on the desktop
    stream(ls, cid, "/image a lighthouse")
    assert drawn[-1] == "a lighthouse" and host.sent == []
    # the picture request isn't sent to the model later as if it were a question...
    host.online = True
    stream(ls, cid, "hello")
    sent = [m["content"] for m in host.sent[-1]["messages"]]
    assert "hello" in sent and not any("/image" in c for c in sent)


def test_a_picture_the_computer_cant_draw_says_why_at_once(chats):
    ls, host = chats("tool", draw=lambda prompt: (_ for _ in ()).throw(RuntimeError("out of memory")))
    cid = j(ls, "POST", "/v1/chats", {})[1]["id"]
    host.cant_draw = "there is no picture model on the computer"
    code, body = j(ls, "POST", f"/v1/chats/{cid}/picture", {"prompt": "a cat"})
    assert code == 503 and "no picture model" in body["error"]["message"]
    assert j(ls, "POST", f"/v1/chats/{cid}/picture", {"prompt": ""})[0] in (400, 503)
    host.cant_draw = ""
    events = _picture_stream(ls, cid, "a cat")
    done = events[-1]["message"]
    assert done["error"] and "out of memory" in done["notes"][0]
    assert any(e["type"] == "tool_done" and not e["ok"] for e in events)


def test_link_says_what_the_app_can_offer(chats):
    ls, _ = chats()
    st = j(ls, "GET", "/v1/link")[1]
    assert st["api"] == 2 and st["answering"] is None
    prof = models.Profile(name="q", source="folder", kind="llamacpp", key="k", path="/x",
                          reasoning=True)
    t = link_chats.thinking_support("template", prof)
    assert t["can_turn_off"] and t["levels"]
    assert not link_chats.thinking_support("", prof)["can_turn_off"]
    assert link_chats.thinking_support("strata", None)["levels"]
    always = models.Profile(name="r1", source="folder", kind="llamacpp", key="k", path="/x",
                            thinks=True)
    a = link_chats.thinking_support("template", always)
    assert a["can_think"] and not a["can_turn_off"] and "always thinks" in a["note"]
    plain = models.Profile(name="p", source="folder", kind="llamacpp", key="k", path="/x")
    assert not link_chats.thinking_support("template", plain)["can_think"]


def test_titles_are_cut_at_a_word():
    assert link_chats.title_from("hello") == "hello"
    long = "Tell me everything about the Cyrix 686 and why it ran so hot back then please"
    t = link_chats.title_from(long)
    assert t.endswith("…") and len(t) <= 49 and not t[:-1].endswith(" ")
    assert link_chats.title_from("   \n  ") == "New chat"


def test_a_model_without_a_switch_is_never_asked_to_think(chats):
    ls, host = chats("field")
    orig = host.turn_host

    def plain():
        th = orig()
        th.profile.reasoning = False
        return th
    host.turn_host = plain
    _, chat = j(ls, "POST", "/v1/chats", {})
    stream(ls, chat["id"], "hi", thinking="high")
    assert host.sent[0]["reasoning_effort"] == "none"  # the desktop's rule



def test_the_window_answers_phone_chats_with_a_copy_of_its_model(app, win, monkeypatch):
    from phosphor.ui.linkhost import WindowHost
    h = WindowHost(win)
    if not win.server_online():
        pytest.skip("the window fixture has no model server")
    th = h.turn_host()
    assert th is not None and th.client is not win.engine.client
    assert th.client.base == win.engine.client.base
    assert th.toolbox is not win.engine.toolbox
    assert th.toolbox.modes == {**th.toolbox.modes, **win.engine.toolbox.modes}
    assert th.settings == dict(win.engine.settings) and th.settings is not win.engine.settings
    st = h.status()
    assert {"thinking", "tools", "pictures"} <= set(st)
    assert "Today's date is" in th.system_prompt(True)


def test_phone_chats_can_be_read_on_the_computer(app, win, tmp_path, monkeypatch):
    from test_commands import pump
    monkeypatch.setattr(link_chats, "_root", lambda: tmp_path / "link")
    store = link_chats.ChatStore()
    chat = store.create()
    chat["title"] = "Lighthouses"
    chat["messages"] = [{"role": "user", "content": "draw a lighthouse"},
                        {"role": "assistant", "content": "Here it is.",
                         "tools": [{"name": "web_search", "ok": True}],
                         "pictures": [{"name": "light.png"}], "notes": []}]
    store.save(chat)
    win._send_text("/chats")
    pump(app, lambda: False, timeout=0.3)
    text = win.term.toPlainText() if hasattr(win.term, "toPlainText") else ""
    shown = " ".join(b.text for b in win.simple.bubbles)
    assert "Lighthouses" in shown + text
    win._send_text("/chats 1")
    pump(app, lambda: False, timeout=0.3)
    shown = " ".join(" ".join(b.text.split()) for b in win.simple.bubbles)
    assert "draw a lighthouse" in shown and "Here it is." in shown and "light.png" in shown


def test_the_pairing_code_carries_the_tailscale_name(monkeypatch):
    import subprocess as sp
    monkeypatch.setattr(link.shutil, "which", lambda n: "/usr/bin/tailscale")
    monkeypatch.setattr(link.subprocess, "run", lambda *a, **k: sp.CompletedProcess(
        a, 0, stdout=json.dumps({"Self": {"DNSName": "workstation.tail1234.ts.net."}}),
        stderr=""))
    assert link.tailscale_dns_name() == "workstation.tail1234.ts.net"
    uri = link.pairing_uri("100.101.102.103", 8765, "x" * 43, "Phosphor",
                           link.tailscale_dns_name())
    assert "h=workstation.tail1234.ts.net" in uri
    base, tok, name = link.parse_pairing(uri)  # older readers still read it
    assert base == "http://100.101.102.103:8765" and tok == "x" * 43
    assert "h=" not in link.pairing_uri("100.1.2.3", 8765, "x" * 43)


# ------------------------------------------------------------------ characters (0.18.0)

@pytest.fixture
def cards(tmp_path, monkeypatch):
    from phosphor import story
    from test_story import ANA
    monkeypatch.setattr(story, "DATA_DIR", tmp_path / "data")
    story.save(ANA)
    return ANA


def test_the_phone_lists_characters_and_starts_a_chat_with_one(chats, cards):
    ls, host = chats("field")
    _, listed = j(ls, "GET", "/v1/characters")
    ana = listed["data"][0]
    assert ana["id"] == "ana-ruiz" and ana["mode"] == "roleplay" and ana["you_play"] == "Marcus Hale"
    assert call(ls, "POST", "/v1/chats", {"character": "nobody"})[0] == 404
    code, chat = j(ls, "POST", "/v1/chats", {"character": "ana-ruiz"})
    assert code == 201 and chat["title"] == "Ana Ruiz" and chat["character"]["name"] == "Ana Ruiz"
    assert chat["messages"][0]["content"] == cards.opening  # the opening line starts it
    assert j(ls, "GET", "/v1/chats")[1]["data"][0]["character"] == "Ana Ruiz"
    stream(ls, chat["id"], "I sit down. \"I just do the books.\"", thinking="off")
    sent = host.sent[-1]
    system = sent["messages"][0]["content"]
    assert system.startswith("This is a role-play. You are Ana Ruiz.")
    assert sent["temperature"] == 1.0  # the STORY task's sampling
    assert "\nMarcus Hale:" in sent["stop"]  # the model may not write the user's part
    assert sent["messages"][1] == {"role": "assistant", "content": cards.opening}


def test_a_chats_story_so_far_is_its_own(chats, cards, monkeypatch):
    from phosphor import story
    ls, host = chats("field")
    _, chat = j(ls, "POST", "/v1/chats", {"character": "ana-ruiz"})
    cid = chat["id"]
    stream(ls, cid, "The ledger's in the Buick.", thinking="off")
    asked = []
    monkeypatch.setattr(story, "remember", lambda client, card, history, settings, cancel=None:
                        asked.append((card.name, [m["content"] for m in history])) or
                        "Marcus gave up the Buick.")
    code, got = j(ls, "POST", f"/v1/chats/{cid}/remember", {})
    assert code == 200 and got["memory"] == "Marcus gave up the Buick."
    assert asked[0][0] == "Ana Ruiz" and "The ledger's in the Buick." in asked[0][1]
    assert j(ls, "GET", f"/v1/chats/{cid}")[1]["character"]["memory"] == "Marcus gave up the Buick."
    assert story.find("ana").memory == cards.memory  # the library's card is untouched
    stream(ls, cid, "What now?", thinking="off")
    assert "The story so far (keep to it): Marcus gave up the Buick." in host.sent[-1]["messages"][0]["content"]
    # a chat without a character has no story to remember
    _, plain = j(ls, "POST", "/v1/chats", {})
    assert call(ls, "POST", f"/v1/chats/{plain['id']}/remember", {})[0] == 400


def test_a_chat_exports_as_markdown_that_loads_back_on_the_computer(chats, cards):
    from phosphor import story
    ls, host = chats("field")
    _, chat = j(ls, "POST", "/v1/chats", {"character": "ana-ruiz"})
    stream(ls, chat["id"], "I won't talk.", thinking="off")
    code, ctype, body = call(ls, "GET", f"/v1/chats/{chat['id']}/export")
    assert code == 200 and ctype.startswith("text/markdown")
    card, transcript = story.parse(body.decode())
    assert card.name == "Ana Ruiz" and card.you_name == "Marcus Hale"
    assert transcript[0] == ("assistant", cards.opening)
    assert transcript[1] == ("user", "I won't talk.")
    _, plain = j(ls, "POST", "/v1/chats", {})
    stream(ls, plain["id"], "hello", thinking="off")
    code, _, body = call(ls, "GET", f"/v1/chats/{plain['id']}/export")
    assert code == 200 and b"**You:** hello" in body


# ------------------------------------------------------------------ short pairing code (0.18.0)

def _pair(ls, code):
    req = urllib.request.Request(ls.url + "/v1/pair", method="POST",
                                 data=json.dumps({"code": code}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with _open(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_a_short_code_pairs_once_without_the_long_token(chats, monkeypatch):
    monkeypatch.setattr(link, "tailscale_dns_name", lambda: "desktop.tail1234.ts.net")
    ls, _ = chats()
    code = ls.new_pair_code()
    assert len(code) == 9 and code[4] == "-"
    assert not set(code.replace("-", "")) & set("01IO")  # nothing that looks alike
    status, got = _pair(ls, code.lower().replace("-", " "))  # typed loosely: still fine
    assert status == 200 and got["token"] == TOKEN and got["dns"] == "desktop.tail1234.ts.net"
    assert got["port"] == ls.port and got["api"] == 2
    assert _pair(ls, code)[0] == 401  # once


def test_wrong_codes_cancel_it_and_count_toward_the_lockout(chats, monkeypatch):
    ls, _ = chats()
    code = ls.new_pair_code()
    for _ in range(link.PAIR_TRIES):
        status, got = _pair(ls, "AAAA-AAAA")
        assert status == 401 and "token" not in got
    assert _pair(ls, code)[0] == 401  # cancelled after five wrong tries
    for _ in range(link.LOCKOUT_TRIES - link.PAIR_TRIES):
        _pair(ls, "BBBB-BBBB")
    assert _pair(ls, "CCCC-CCCC")[0] == 429  # and the address is locked out


def test_a_short_code_expires(chats, monkeypatch):
    ls, _ = chats()
    code = ls.new_pair_code()
    ls._pair["until"] = time.monotonic() - 1
    assert _pair(ls, code)[0] == 401


def test_the_qr_is_dark_on_light_with_a_quiet_zone():
    """0.18.0: the code was drawn light on dark, which ZXing doesn't read. The blocks are
    now the light parts: the outside (quiet zone) is all blocks, the finder corners dark."""
    text = link.qr_text("phosphor+link://100.101.102.103:8765/?t=" + "x" * 43 + "&v=1")
    rows = text.split("\n")
    assert set(rows[0]) == {"█"} and set(rows[1]) == {"█"}  # four light rows on top
    assert all(r.startswith("████") and r.endswith("████") for r in rows)  # and the sides
    finder_row = rows[2]  # rows 4 and 5 of the code: the top of the finder square
    assert finder_row[4:11] == " ▄▄▄▄▄ "  # the finder: dark edge, light inside


def test_the_window_says_why_the_phone_cant_draw(app, win):
    from phosphor.ui.linkhost import WindowHost
    host = WindowHost(win)
    why = host.picture_problem()
    st = host.status()
    assert st["pictures"] is (why == "") and st["pictures_note"] == why
    if win.pictures.picture_models() == []:
        assert "no picture model" in why


def test_a_picture_model_is_chosen_from_the_phone_without_waiting(app, win, monkeypatch):
    """0.18.1: loading a text-to-image model from the phone hung for 15 minutes waiting
    for a chat model; now it is CH6's model at once, and listed as a picture model."""
    from phosphor.ui.linkhost import WindowHost
    pic = models.Profile(name="z-anime-base-q8_0", source="folder", kind="llamacpp",
                         key="z.gguf", path="/m/z-anime-base-q8_0.gguf", arch="lumina2")
    pic.not_chat = True
    host = WindowHost(win)
    monkeypatch.setattr(win.pictures, "picture_models", lambda: [pic])
    monkeypatch.setattr(host, "_profiles", lambda: [pic])
    chosen = []

    def open_model(path, arch, hint="", show=True):
        chosen.append((path, show))
        win.pictures.model, win.pictures.plan = __import__("pathlib").Path(path), object()
    monkeypatch.setattr(win.pictures, "open_model", open_model)
    monkeypatch.setattr(win.pictures, "model", None)
    monkeypatch.setattr(win.pictures, "plan", None)
    listed = host.models()
    assert listed[0]["kind"] == "picture" and listed[0]["loaded"] is False
    t0 = time.monotonic()
    assert host.load("z-anime-base-q8_0", timeout=5) == "z-anime-base-q8_0"
    assert time.monotonic() - t0 < 2 and chosen == [(pic.path, False)]
    assert host.models()[0]["loaded"] is True


def test_no_model_switch_under_a_running_answer(chats):
    """0.18.2: a load or unload from the phone while a chat was answering cut it off."""
    ls, host = chats("tool")
    ls.running = link_chats.Running("0123456789abcdef")
    try:
        code, body = j(ls, "POST", "/v1/models/load", {"model": "Tiny-B"})
        assert code == 409 and "being answered" in body["error"]["message"]
        assert j(ls, "POST", "/v1/models/unload")[0] == 409
    finally:
        ls.running = None


def test_gpt_oss_off_is_sent_as_low(chats):
    ls, host = chats("tool", cfg_tools=False)
    orig = host.turn_host

    def oss():
        th = orig()
        th.profile.think_style = "effort"
        return th
    host.turn_host = oss
    cid = j(ls, "POST", "/v1/chats", {})[1]["id"]
    stream(ls, cid, "hi", thinking="off")
    assert host.sent[-1]["reasoning_effort"] == "low"


def test_picture_requests_stay_out_of_exports():
    chat = {"title": "t", "messages": [
        {"role": "user", "content": "/image a cat", "picture_request": True},
        {"role": "assistant", "content": "", "pictures": [{"name": "c.png"}]},
        {"role": "user", "content": "hello"}, {"role": "assistant", "content": "hi"}]}
    assert link_chats.transcript_of(chat) == [("user", "hello"), ("assistant", "hi")]


def test_a_screenplay_chat_exports_as_fountain(chats, cards):
    ls, host = chats("tool")
    story = __import__("phosphor.story", fromlist=["x"])
    story.save(story.Card(name="Night Shift", mode="screenplay", world="Miami."))
    chat = j(ls, "POST", "/v1/chats", {"character": "night-shift"})[1]
    c = link_chats.ChatStore().get(chat["id"])
    c["messages"] += [{"role": "user", "content": "[open in the diner]"},
                      {"role": "assistant", "content": "INT. DINER - NIGHT\n\nLena\n(dry) Closed."}]
    link_chats.ChatStore().save(c)
    code, ctype, body = call(ls, "GET", f"/v1/chats/{chat['id']}/export?format=fountain")
    text = body.decode()
    assert code == 200 and "Title: Night Shift" in text and "LENA\n(dry)\nClosed." in text
    assert "open in the diner" not in text
    plain = j(ls, "POST", "/v1/chats", {})[1]
    assert call(ls, "GET", f"/v1/chats/{plain['id']}/export?format=fountain")[0] == 400
