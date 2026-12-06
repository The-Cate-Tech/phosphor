#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Plays the phone against a real model: Phosphor Link's chats, end to end.

Start any llama-server with a small chat model that can call tools (Qwen3 1.7B is enough):
    llama-server -m Qwen3-1.7B-Q4_K_M.gguf --jinja --port 18080 -c 8192
then:
    python3 scripts/link-e2e.py [http://127.0.0.1:18080]
or, to leave the server running for the Android app's own client test
(RealServerTest.kt in github.com/The-Cate-Tech/phosphor-link), which prints its pairing code:
    python3 scripts/link-e2e.py --serve [http://127.0.0.1:18080]

It starts Phosphor's real Link server on 127.0.0.1 (tests only: normally Tailscale), with
the real toolbox (Wikipedia only, over the network) and the real answer loop, and asks:
a question that needs a lookup with thinking off, a follow-up with thinking low, and a
long one with thinking high that it stops from the "phone". Its chats go in a temporary
folder. docs/TESTING.md has the run this was first used for.
"""
import copy, json, sys, tempfile, threading, time, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from phosphor import config, link, link_chats, llm, models, engine as engine_mod
from phosphor.tools import Toolbox

_tmp = Path(tempfile.mkdtemp(prefix="phosphor-link-e2e-"))
link_chats._root = lambda: _tmp / "link"
cfg = copy.deepcopy(config.DEFAULTS)
SERVE = "--serve" in sys.argv
args = [a for a in sys.argv[1:] if a != "--serve"]
URL = args[0] if args else "http://127.0.0.1:18080"

class RealHost(link.Host):
    name = "E2E"
    def status(self):
        return {"model": {"id": "Qwen3-1.7B", "ready": True},
                "thinking": link_chats.thinking_support("template", PROF)}
    def models(self): return []
    def note(self, text): print("   [computer]", text)
    def turn_host(self):
        client = llm.StrataClient(URL, "Qwen3-1.7B")
        client.think_switch = "template"
        box = Toolbox(cfg, remember=False)
        box.modes = {n: ("on" if n == "wikipedia" else "off") for n in box.all}
        settings = dict(cfg["strata"]); settings["max_tokens"] = 400
        def sp(with_tools):
            parts = ["You are a helpful assistant. Keep answers short.", engine_mod.date_prompt()]
            if with_tools: parts.append(engine_mod.tool_prompt(box.tools))
            return " ".join(parts)
        return link_chats.TurnHost(client=client, toolbox=box, settings=settings, profile=PROF,
                                   max_tool_rounds=2, model="Qwen3-1.7B", engine="llamacpp",
                                   system_prompt=sp)

PROF = models.Profile(name="Qwen3-1.7B", source="folder", kind="llamacpp", key="q", path="/q",
                      reasoning=True, thinks=True)
TOKEN = "e" * 43
ls = link.LinkServer(RealHost(), "127.0.0.1", 0, TOKEN, allow_local=True).start()
if SERVE:
    print(link.pairing_uri("127.0.0.1", ls.port, TOKEN, "E2E"), flush=True)
    threading.Event().wait()
op = urllib.request.build_opener(urllib.request.ProxyHandler({})).open

def req(method, path, body=None):
    r = urllib.request.Request(ls.url + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
    with op(r, timeout=30) as resp:
        return json.loads(resp.read())

def ask(cid, text, thinking, stop_after=None):
    r = urllib.request.Request(ls.url + f"/v1/chats/{cid}/messages", method="POST",
        data=json.dumps({"text": text, "thinking": thinking}).encode(),
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
    t0 = time.monotonic(); first = {}; counts = {}; events = []
    with op(r, timeout=600) as resp:
        for line in resp:
            line = line.decode().strip()
            if not line.startswith("data: "): continue
            ev = json.loads(line[6:]); events.append(ev)
            k = ev["type"]; counts[k] = counts.get(k, 0) + 1
            first.setdefault(k, round(time.monotonic() - t0, 1))
            if k in ("tool", "tool_done", "info", "error", "picture", "reset"):
                print(f"   +{first[k] if counts[k]==1 else round(time.monotonic()-t0,1)}s {k}: "
                      + json.dumps({x: ev[x] for x in ev if x != 'type'})[:200])
            if stop_after and k == stop_after and counts[k] == 3:
                threading.Thread(target=lambda: print("   stop ->", req("POST", f"/v1/chats/{cid}/stop", {}))).start()
    done = events[-1]
    print(f"   events: {counts}")
    print(f"   first: {first}")
    m = done.get("message", {})
    print(f"   answer ({len(m.get('content',''))} chars): {m.get('content','')[:300]!r}")
    print(f"   thought: {len(m.get('thought',''))} chars; stopped={m.get('stopped')}; notes={m.get('notes')}")
    print(f"   stats: {m.get('stats')}")
    return events

print("== /v1/link:", json.dumps(req("GET", "/v1/link"))[:300])
chat = req("POST", "/v1/chats", {})
cid = chat["id"]
print("\n== 1. thinking OFF, a question that needs a lookup (Wikipedia)")
ask(cid, "Look it up on Wikipedia: in what year was the Cyrix 6x86 processor released?", "off")
print("\n== 2. thinking LOW, a follow-up that uses the conversation")
ask(cid, "Which company made it? One sentence.", "low")
print("\n== 3. thinking HIGH, stopped from the phone after a few thought pieces")
ask(cid, "Explain in detail how a CPU pipeline works.", "high", stop_after="thought")
print("\n== saved chat")
c = req("GET", f"/v1/chats/{cid}")
print("   title:", c["title"], "| messages:", [(m["role"], len(m.get("content",""))) for m in c["messages"]])
print("   list:", req("GET", "/v1/chats")["data"][0])
ls.stop()
