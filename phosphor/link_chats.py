# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Phosphor Link's chats: conversations kept on this computer, answered from the phone.

The phone app is a chat app; this computer is its server. Every chat lives here, in
Phosphor's data folder (link/chats/<id>.json, readable by you only), so the phone holds
nothing but the token, and wiping or losing the phone loses no conversation.

A message sent from the phone is answered by turn.run, the same loop the desktop uses:
the same tools (web search through your SearXNG or DuckDuckGo, Wikipedia, read a page,
pictures through CH6), the same lookup budget, the same retry when thinking runs out of
room. What comes out is streamed to the phone as it happens (see `Events`), and the
finished answer is saved even when the phone loses its connection halfway.

No Qt in here: the window gives a `TurnHost` (what to answer with) and the server in
link.py streams the events.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import statefile
from . import story
from . import turn as turns
from .config import DATA_DIR
from .reader import approx_tokens

LEVELS = ("off", "low", "medium", "high")  # what the phone offers; "off" is effort "none"
_ID = re.compile(r"^[0-9a-f]{16}$")
_MEDIA = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.(png|jpg|jpeg|webp|gif|mp4|webm)$")
RESULT_KEEP = 1500  # characters of each tool result kept in the chat (for the phone)


def _root() -> Path:
    return DATA_DIR / "link"


def _write_private(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    statefile.write(path, data, private=True)


def title_from(text: str, limit: int = 48) -> str:
    """A chat's name from its first message: the first line, cut at a word."""
    line = " ".join((text or "").strip().split("\n", 1)[0].split())
    if len(line) <= limit:
        return line or "New chat"
    cut = line[:limit].rsplit(" ", 1)[0]
    return (cut or line[:limit]).rstrip(",.;:") + "…"


class ChatStore:
    """The chats on disk. Every method is safe from any thread."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or _root()
        self._lock = threading.RLock()

    @property
    def chats_dir(self) -> Path:
        return self.root / "chats"

    def media_dir(self, chat_id: str) -> Path:
        return self.root / "media" / chat_id

    def _path(self, chat_id: str) -> Path:
        if not _ID.match(chat_id or ""):
            raise KeyError(chat_id)
        return self.chats_dir / f"{chat_id}.json"

    # -- reading
    def get(self, chat_id: str) -> dict:
        with self._lock:
            chat = statefile.read_json(self._path(chat_id))
            if chat.get("id") != chat_id:  # missing, cut short, or not this chat
                raise KeyError(chat_id)
            # whatever happened to the file, a chat is a title and a list of messages
            msgs = chat.get("messages")
            chat["messages"] = [
                m if isinstance(m.get("content", ""), str) else {**m, "content": ""}
                for m in msgs if isinstance(m, dict) and isinstance(m.get("role"), str)] \
                if isinstance(msgs, list) else []
            chat["title"] = str(chat.get("title") or "New chat")
            if not isinstance(chat.get("character"), dict):
                chat.pop("character", None)
            return chat

    def list(self) -> list[dict]:
        """Newest first, without the messages."""
        out = []
        with self._lock:
            for p in self.chats_dir.glob("*.json"):
                c = statefile.read_json(p)
                if not isinstance(c.get("id"), str):
                    continue  # empty, cut short or not a chat: left alone, not listed
                msgs = c.get("messages")
                msgs = [m for m in msgs if isinstance(m, dict)] if isinstance(msgs, list) else []
                last = next((m["content"] for m in reversed(msgs)
                             if m.get("role") == "assistant"
                             and isinstance(m.get("content"), str) and m["content"]), "")
                who = c.get("character")
                out.append({"id": c["id"], "title": str(c.get("title") or "New chat"),
                            "created": c.get("created"), "updated": c.get("updated"),
                            "model": str(c.get("model") or ""), "messages": len(msgs),
                            "preview": " ".join(last.split())[:120],
                            "character": str(who.get("name") or "")
                            if isinstance(who, dict) else ""})
        out.sort(key=lambda c: c["updated"] if isinstance(c["updated"], int | float) else 0,
                 reverse=True)
        return out

    # -- writing
    def save(self, chat: dict) -> None:
        with self._lock:
            _write_private(self._path(chat["id"]), json.dumps(chat, indent=1))

    def create(self, title: str = "", card: "story.Card | None" = None) -> dict:
        now = time.time()
        chat = {"id": secrets.token_hex(8), "title": title.strip()[:120] or "New chat",
                "created": now, "updated": now, "model": "", "thinking": "medium",
                "messages": []}
        if card is not None:
            # a copy: this chat's story so far is its own, the library's card stays as is
            chat["character"] = card_dict(card)
            chat["thinking"] = "off"
            if not title.strip():
                chat["title"] = card.name
                chat["titled"] = True
            if card.opening.strip():
                chat["messages"].append({"role": "assistant", "content": card.opening.strip(),
                                         "time": now, "opening": True})
        self.save(chat)
        return chat

    def set_memory(self, chat_id: str, memory: str) -> dict:
        with self._lock:
            chat = self.get(chat_id)
            if not chat.get("character"):
                raise KeyError("no character")
            chat["character"]["memory"] = memory
            chat["updated"] = time.time()
            self.save(chat)
            return chat

    def rename(self, chat_id: str, title: str) -> dict:
        with self._lock:
            chat = self.get(chat_id)
            chat["title"] = " ".join(title.split())[:120] or chat["title"]
            chat["titled"] = True  # named by you: the first message no longer names it
            self.save(chat)
            return chat

    def delete(self, chat_id: str) -> None:
        with self._lock:
            path = self._path(chat_id)
            if not path.exists():
                raise KeyError(chat_id)
            path.unlink()
            shutil.rmtree(self.media_dir(chat_id), ignore_errors=True)

    def keep_media(self, chat_id: str, src: Path) -> str:
        """Copy a picture into the chat's own folder (only these are ever served) and
        return the name it is served under."""
        dest_dir = self.media_dir(chat_id)
        dest_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(dest_dir, 0o700)
        stem = re.sub(r"[^A-Za-z0-9._-]+", "-", src.stem).strip("-.")[:80] or "picture"
        name = f"{stem}{src.suffix.lower()}"
        n = 1
        while (dest_dir / name).exists():
            n += 1
            name = f"{stem}-{n}{src.suffix.lower()}"
        shutil.copyfile(src, dest_dir / name)
        os.chmod(dest_dir / name, 0o600)
        return name

    def media_path(self, chat_id: str, name: str) -> Path:
        """The file behind /v1/media/<chat>/<name>, or KeyError: only names this store
        gave out, in that chat's folder."""
        self._path(chat_id)  # checks the id
        if not _MEDIA.match(name or ""):
            raise KeyError(name)
        path = self.media_dir(chat_id) / name
        if not path.is_file():
            raise KeyError(name)
        return path


# ------------------------------------------------------------------ characters

def card_dict(card: "story.Card") -> dict:
    from dataclasses import asdict
    return asdict(card)


def card_of(chat: dict) -> "story.Card | None":
    raw = chat.get("character")
    if not isinstance(raw, dict):
        return None
    known = set(story.Card.__dataclass_fields__)
    return story.Card(**{k: str(v) for k, v in raw.items() if k in known})


def transcript_of(chat: dict) -> list[tuple[str, str]]:
    # "/image ..." asked of CH6 isn't part of the story (or of a transcript)
    return [(m["role"], m.get("content", "")) for m in chat.get("messages", [])
            if m.get("role") in ("user", "assistant") and (m.get("content") or "").strip()
            and not m.get("picture_request")]


def export_markdown(chat: dict) -> str:
    """A chat as one Markdown document: the handoff for a story (card, story so far,
    conversation: story.py, loads back on the computer), a plain transcript otherwise."""
    card = card_of(chat)
    if card is not None:
        return story.handoff(card, transcript_of(chat))
    out = [f"# {chat.get('title') or 'Chat'}", "",
           f"- Model: {chat.get('model') or 'unknown'}", ""]
    for role, text in transcript_of(chat):
        out += [f"**{'You' if role == 'user' else 'AI'}:** {text.strip()}", ""]
    return "\n".join(out).rstrip() + "\n"


# ------------------------------------------------------------------ answering

@dataclass
class TurnHost:
    """What a phone chat is answered with. Built by the window for each answer: a copy
    of the model connection (so stopping a phone answer never stops the desktop's), a
    toolbox of its own (so a picture asked for from the phone comes back to the phone)."""
    client: object
    toolbox: object
    settings: dict
    profile: object
    max_tool_rounds: int = 3
    model: str = ""
    engine: str = ""  # "llamacpp", "strata", "lmstudio"... for what thinking can do
    tools_enabled: bool = True
    _tools_supported: bool = True
    _stops_supported: bool = True
    _implicit_think: bool = False
    _guard_noted: bool = False
    guard_names: tuple = ()  # role-play: the name the user plays (story.py)
    # draw(prompt) -> Path of the finished picture, or raises; None: no picture engine
    draw: Callable | None = None
    system_prompt: Callable[[bool], str] = lambda with_tools: ""
    manual_help: bool = True  # questions about Phosphor get the manual's passages
    # the tools' instructions (with today's date) alone, for a character's chat
    tools_prompt: Callable[[], str] = lambda: ""


def thinking_support(think_switch: str, profile) -> dict:
    """What the thinking levels do for this model, said plainly for the phone."""
    switch = profile is None or bool(getattr(profile, "reasoning", True))  # has a switch
    if not switch:
        if getattr(profile, "thinks", False):
            return {"can_think": True, "can_turn_off": False, "levels": False,
                    "note": "This model always thinks first; it can't be switched off."}
        return {"can_think": False, "can_turn_off": False, "levels": False,
                "note": "This model doesn't think before answering."}
    if getattr(profile, "think_style", "") == "effort":
        return {"can_think": True, "can_turn_off": False, "levels": True,
                "note": "This model always thinks (gpt-oss style); Low, Medium and High set "
                        "how much."}
    if think_switch == "strata":
        return {"can_think": True, "can_turn_off": True, "levels": True,
                "note": "Off, Low, Medium and High are each sent to the engine."}
    if think_switch == "template":
        return {"can_think": True, "can_turn_off": True, "levels": True,
                "note": "Off always works. Low, Medium and High are passed to the model; "
                        "many models treat them alike."}
    return {"can_think": True, "can_turn_off": False, "levels": False,
            "note": "This engine decides on its own whether the model thinks."}


@dataclass
class Running:
    chat_id: str
    cancel: threading.Event = field(default_factory=threading.Event)
    client: object = None


def _effort(level: str) -> str:
    level = (level or "medium").lower()
    if level not in LEVELS:
        raise ValueError(f"thinking is one of {', '.join(LEVELS)}")
    return "none" if level == "off" else level


def history_messages(chat: dict, system: str, keep_turns: int) -> list[dict]:
    """What the model is sent: the system prompt, the last `keep_turns` exchanges as plain
    text, and the tool calls and results behind the most recent answer (so "read me what
    you found" still works, as on the desktop)."""
    msgs = [m for m in chat.get("messages", []) if m.get("role") in ("user", "assistant")
            and (m.get("content") or "").strip() and not m.get("picture_request")]
    msgs = msgs[-keep_turns * 2:] if keep_turns > 0 else msgs
    out = [{"role": "system", "content": system}] if system else []
    last_answer = next((m for m in reversed(msgs) if m["role"] == "assistant"), None)
    for m in msgs:
        if m is last_answer:
            out.extend(m.get("tool_msgs") or [])
        out.append({"role": m["role"], "content": m["content"]})
    return out


def answer(store: ChatStore, chat_id: str, text: str, level: str, host: TurnHost,
           emit: Callable[[dict], None], running: Running) -> dict:
    """Answer `text` in chat `chat_id`, streaming events through emit(event). Returns the
    saved assistant message (or raises KeyError for an unknown chat, ValueError for a bad
    level). The question is saved at once; the answer when it is done."""
    effort = _effort(level)
    chat = store.get(chat_id)
    card = card_of(chat)
    if card is not None:
        # the card's instructions instead of the personality, the STORY task's sampling,
        # and the guard against writing the user's character
        from .models import TASKS
        t = TASKS["story"]
        from .models import story_sampler
        host.settings.update(temperature=t["temperature"], top_p=t["top_p"],
                             max_tokens=t["max_tokens"], sampler=story_sampler(host.engine))
        host.guard_names = story.guard_names(card)
        base_prompt = story.system_prompt(card)

        def character_prompt(with_tools: bool) -> str:
            extra = host.tools_prompt() if with_tools else ""
            return base_prompt + ("\n\n" + extra if extra else "")
        host.system_prompt = character_prompt
    now = time.time()
    user_msg = {"role": "user", "content": text, "time": now}
    chat["messages"].append(user_msg)
    if not chat.get("titled") and sum(1 for m in chat["messages"] if m["role"] == "user") == 1:
        chat["title"] = title_from(text)
    chat["thinking"] = level
    chat["updated"] = now
    store.save(chat)

    msg = {"role": "assistant", "content": "", "thought": "", "tools": [], "pictures": [],
           "notes": [], "model": host.model, "thinking": level, "time": now}
    pictures_wanted: list[str] = []
    cancel = running.cancel

    def keep_picture(path: Path, caption: str = "") -> None:
        name = store.keep_media(chat_id, Path(path))
        pic = {"name": name, "url": f"/v1/media/{chat_id}/{name}", "caption": caption}
        msg["pictures"].append(pic)
        emit({"type": "picture", **pic})

    # pictures: CH6's engine (queued, drawn when the answer ends) or an image server
    # (drawn during the turn, handed back here at once)
    host.toolbox.local_pictures = (lambda: pictures_wanted.append) if host.draw else None
    host.toolbox.on_picture = lambda pic: keep_picture(
        pic.path, f"{pic.server.label}" + (f" · {pic.model}" if pic.model else ""))

    def on_thought(piece: str) -> None:
        msg["thought"] += piece
        emit({"type": "thought", "text": piece})

    def on_answer(piece: str) -> None:
        emit({"type": "answer", "text": piece})

    def on_leaked() -> None:
        msg["thought"] = ""
        emit({"type": "reset"})

    def on_tool_call(name: str, args: dict) -> None:
        msg["tools"].append({"name": name, "args": args, "result": None})
        emit({"type": "tool", "name": name, "args": args,
              "cue": host.toolbox.cue(name) or ""})

    def on_tool_result(name: str, result: str) -> None:
        step = next((t for t in reversed(msg["tools"]) if t["name"] == name
                     and t["result"] is None), None)
        ok = not result.startswith("Error:")
        if step is not None:
            step["result"] = result[:RESULT_KEEP]
            step["ok"] = ok
        emit({"type": "tool_done", "name": name, "ok": ok, "preview": result[:300]})

    def on_info(text_: str) -> None:
        msg["notes"].append(text_)
        emit({"type": "info", "text": text_})

    hooks = turns.Hooks(thought=on_thought, answer=on_answer, tool_call=on_tool_call,
                        tool_result=on_tool_result, info=on_info,
                        state=lambda st: emit({"type": "state", "state": st}),
                        leaked=on_leaked, current=lambda: not cancel.is_set())
    use_tools = host.tools_enabled and host._tools_supported and bool(host.toolbox.tools)
    keep = int(host.settings.get("history_turns", 8))
    if card is not None:
        keep = max(keep, 16)  # a story needs more of itself; the story so far keeps the rest
    from . import manual

    def system(tools: bool) -> str:  # a question about Phosphor gets the manual's passages
        return manual.with_manual(host.system_prompt(tools), text,
                                  host.manual_help and card is None)  # never in a story
    messages = history_messages(chat, system(use_tools), keep)  # ends with it
    # as on the desktop: a model without a thinking switch is sent none, and turn.run
    # still gives one that always thinks the room to do it
    if host.profile is not None and not getattr(host.profile, "reasoning", True):
        effort = "none"
    elif effort == "none" and getattr(host.profile, "think_style", "") == "effort":
        effort = "low"  # gpt-oss can't stop thinking; "off" means as little as it can
    thinks = effort != "none"
    started = time.monotonic()
    emit({"type": "start", "chat": chat_id, "model": host.model, "thinking": level})
    res = turns.run(host, messages, effort=effort, thinks=thinks, use_tools=use_tools,
                    rebuild=lambda tools: history_messages(chat, system(tools), keep),
                    hooks=hooks, cancel=cancel)

    # a model that calls generate_image twice for one request gets one picture, and a
    # runaway one at most three (each can take minutes on the card)
    for prompt in list(dict.fromkeys(p.strip() for p in pictures_wanted if p.strip()))[:3]:
        if cancel.is_set():
            break
        emit({"type": "tool", "name": "generate_image", "args": {"prompt": prompt},
              "cue": "Drawing the picture."})
        try:
            path = host.draw(prompt)
            keep_picture(path, Path(path).stem)
            emit({"type": "tool_done", "name": "generate_image", "ok": True, "preview": ""})
        except Exception as exc:
            on_info(f"The picture wasn't made: {exc}")
            emit({"type": "tool_done", "name": "generate_image", "ok": False,
                  "preview": str(exc)[:300]})

    msg["content"] = res.answer
    stats = dict(res.stats or {})
    stats["seconds"] = round(time.monotonic() - started, 2)
    stats["tool_rounds"] = res.rounds
    stats["ctx_tokens"] = sum(approx_tokens(m.get("content") or "") for m in res.messages) \
        + approx_tokens(res.answer)
    msg["stats"] = {k: v for k, v in stats.items() if isinstance(v, (int, float, str))}
    if res.tool_msgs:
        msg["tool_msgs"] = res.tool_msgs
    chat = store.get(chat_id)  # it may have been renamed meanwhile
    if res.interrupted:
        msg["stopped"] = True
        msg["notes"].append("Stopped before the answer finished.")
    if not res.answer and not msg["pictures"]:
        if not res.interrupted:
            msg["notes"].append("The model kept asking for more lookups instead of "
                                "answering." if res.wanted_more
                                else "No answer came back from the model.")
    if res.answer or msg["pictures"] or res.interrupted or msg["notes"]:
        msg["error"] = not res.answer and not msg["pictures"]
        chat["messages"].append(msg)
    chat["model"] = host.model or chat.get("model", "")
    chat["updated"] = time.time()
    store.save(chat)
    public = {k: v for k, v in msg.items() if k != "tool_msgs"}
    emit({"type": "done", "message": public})
    return public


IMAGE_COMMAND = re.compile(r"^/(?:image|draw|picture)\s+(.+)$", re.I | re.S)


def picture_prompt(text: str) -> str:
    """The prompt when a message is `/image ...` (as on the desktop), else ""."""
    m = IMAGE_COMMAND.match(text.strip())
    return m.group(1).strip() if m else ""


def picture(store: ChatStore, chat_id: str, prompt: str, draw: Callable,
            emit: Callable[[dict], None]) -> dict:
    """0.18.1: draw `prompt` with the computer's picture engine, straight away, without
    the chat model (it needn't be loaded). The request and the picture are kept in the
    chat like any other turn. Returns the saved message."""
    chat = store.get(chat_id)
    now = time.time()
    chat["messages"].append({"role": "user", "content": f"/image {prompt}", "time": now,
                             "picture_request": True})
    if not chat.get("titled") and sum(1 for m in chat["messages"] if m["role"] == "user") == 1:
        chat["title"] = title_from(prompt)
    chat["updated"] = now
    store.save(chat)
    msg = {"role": "assistant", "content": "", "thought": "", "tools": [], "pictures": [],
           "notes": [], "model": "", "thinking": "off", "time": now}
    emit({"type": "start", "chat": chat_id, "model": "", "thinking": "off"})
    emit({"type": "tool", "name": "generate_image", "args": {"prompt": prompt},
          "cue": "Drawing the picture on the computer."})
    msg["tools"].append({"name": "generate_image", "args": {"prompt": prompt}, "result": None})
    started = time.monotonic()
    try:
        path = Path(draw(prompt))
        name = store.keep_media(chat_id, path)
        pic = {"name": name, "url": f"/v1/media/{chat_id}/{name}", "caption": prompt[:120]}
        msg["pictures"].append(pic)
        emit({"type": "picture", **pic})
        msg["tools"][0].update(result="drawn", ok=True)
        emit({"type": "tool_done", "name": "generate_image", "ok": True, "preview": ""})
    except Exception as exc:
        why = str(exc) or type(exc).__name__
        msg["tools"][0].update(result=f"Error: {why}"[:RESULT_KEEP], ok=False)
        msg["notes"].append(f"The picture wasn't made: {why}")
        msg["error"] = True
        emit({"type": "tool_done", "name": "generate_image", "ok": False, "preview": why[:300]})
        emit({"type": "info", "text": msg["notes"][-1]})
    msg["stats"] = {"seconds": round(time.monotonic() - started, 2)}
    chat = store.get(chat_id)
    chat["messages"].append(msg)
    chat["updated"] = time.time()
    store.save(chat)
    emit({"type": "done", "message": msg})
    return msg


def public_chat(chat: dict) -> dict:
    """A chat as the phone gets it: the model's raw tool exchange left out."""
    out = dict(chat)
    out["messages"] = [{k: v for k, v in m.items() if k != "tool_msgs"}
                       for m in chat.get("messages", [])]
    return out
