# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Recorded exchanges as plain text: for /raw on the CRT and /copy raw to paste
into a bug report or a chat.

A trace holds what Phosphor really sent (system prompt, history, sampling, stop
list, tools), every piece the server streamed back exactly as it arrived (thinking,
answer text, tool calls, stray tags), and notes on what Phosphor did about it:
the turn guard, thinking that leaked, retries, ignored transcripts.
Traces live in memory only and are gone when Phosphor closes.
"""

from __future__ import annotations

import json

SEP = "│"  # between streamed pieces
NL = "⏎"  # a line break inside a piece

STANDARD = {"model", "messages", "stream", "max_tokens", "temperature", "top_p", "stop",
            "tools", "reasoning_effort", "chat_template_kwargs"}


def token_text(pieces: list, kinds: tuple = ("content",)) -> str:
    return SEP.join(t.replace("\n", NL) for k, t in pieces if k in kinds)


def _message_text(m: dict, max_msg: int) -> str:
    content = m.get("content") or ""
    if m.get("tool_calls"):
        calls = ", ".join(f"{c['function']['name']} {c['function']['arguments']}"
                          for c in m["tool_calls"] if isinstance(c, dict) and "function" in c)
        content = (content + "\n" if content else "") + f"[asks for tools: {calls}]"
    if len(content) > max_msg:
        content = content[:max_msg] + f" [... {len(content) - max_msg:,} more characters]"
    return content


def format_trace(t: dict, version: str, tokens: bool = True, max_msg: int = 3000) -> str:
    out = [f"=== Phosphor {version} by Cate-Tech · {t.get('time', '?')}"]
    if t.get("ignored"):
        out += [f"heard: {t.get('input', '')!r}", f"ignored: {(t.get('notes') or [''])[0]}"]
        return "\n".join(out)
    out.append(f"model: {t.get('model') or '(the server picks)'} · profile: "
               f"{t.get('profile', '?')} · persona: {t.get('persona', '?')}")
    out.append(f"you ({'spoken, as Whisper heard it' if t.get('heard') else 'typed'}): "
               f"{t.get('input', '')}")
    if t.get("files"):
        out.append("files attached: " + ", ".join(t["files"]))
    for i, r in enumerate(t.get("rounds", []), 1):
        req = r.get("request") or {}
        out += ["", f"--- request {i} -> {r.get('url', '?')}"]
        params = [f"temperature {req.get('temperature')}", f"max_tokens {req.get('max_tokens')}"]
        if "top_p" in req:
            params.append(f"top_p {req['top_p']}")
        params.append(f"stop: {len(req['stop'])} strings" if req.get("stop") else "stop: none")
        tools = [tl.get("function", {}).get("name", "?") for tl in req.get("tools") or []]
        params.append("tools: " + (", ".join(tools) if tools else "none"))
        params.append(f"reasoning_effort {req['reasoning_effort']}" if "reasoning_effort" in req
                      else "reasoning: not sent")
        params += [f"{k} {json.dumps(v)}" for k, v in req.items() if k not in STANDARD]
        out.append(" · ".join(params))
        msgs = req.get("messages", [])
        if msgs and msgs[0].get("role") != "system":
            out.append("(no system prompt)")
        for m in msgs:
            name = f" {m['name']}" if m.get("name") else ""
            out += [f"[{m.get('role')}{name}]", _message_text(m, max_msg)]
        if r.get("error"):
            out.append(f"--- the server answered with an error: {r['error']}")
            continue
        pieces = r.get("pieces", [])
        finish = r.get("finish_reason") or ("-" if r.get("closed_early") else "?")
        stats = [f"finish: {finish}", f"{len(pieces)} pieces"]
        if r.get("tok_s"):
            stats.append(f"{r['tok_s']:.1f} tok/s")
        if r.get("first_token_s") is not None:
            stats.append(f"first token {r['first_token_s']:.2f} s")
        if r.get("closed_early"):
            stats.append("Phosphor closed the stream early")
        out.append(f"--- reply {i} · " + " · ".join(stats))
        reasoning = "".join(x for k, x in pieces if k == "reasoning")
        content = "".join(x for k, x in pieces if k == "content")
        calls = [x for k, x in pieces if k == "tool_call"]
        if reasoning:
            out += ["reasoning_content (the server sent the thinking separately):", reasoning]
        out += ["content, exactly as streamed:", content if content else "(none)"]
        if calls:
            out += ["tool call pieces:"] + calls
        if tokens and (content or reasoning):
            out += [f"tokens ({SEP} between streamed pieces, {NL} = line break):",
                    token_text(pieces, ("reasoning", "content"))]
    if t.get("notes"):
        out += ["", "--- what Phosphor did"] + [f"- {n}" for n in t["notes"]]
    out += ["", "--- answer kept in the conversation",
            t["answer"] if t.get("answer") else "(none)"]
    return "\n".join(out)


def last_pieces(t: dict) -> list:
    """The streamed pieces of the last reply that had any text."""
    for r in reversed(t.get("rounds", [])):
        pieces = [p for p in r.get("pieces", []) if p[0] in ("content", "reasoning")]
        if pieces:
            return pieces
    return []
