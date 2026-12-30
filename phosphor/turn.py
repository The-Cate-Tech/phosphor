# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""One answer from the model: the rounds of streaming, tool calls and retries.

Shared by the desktop's voice engine (engine.VoiceEngine._respond) and Phosphor Link's
chats (link_chats.py), so a question asked from the phone is answered exactly the way
the same question typed on the computer is: the same tools, the same lookup budget, the
same retry when thinking used up every token, the same turn guard.

What differs between the two is only what happens around the answer (speaking it,
showing it on the panel, streaming it to the phone), and that is passed in as `Hooks`.

`host` is the engine-like object that holds the model connection and what has been
learned about the server on earlier turns: client, toolbox, settings, profile,
max_tool_rounds, and the flags _tools_supported, _stops_supported, _implicit_think and
_guard_noted. The desktop passes its VoiceEngine; Link passes the same engine, so a
server that refused tools for one refuses them for both.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Callable

from .llm import StopUnsupported, ToolsUnsupported
from .textproc import BROKEN_REPLY, TURN_STOPS, TurnGuard, looks_broken

THINKING, SEARCHING = "thinking", "searching"

# Sent (and not kept in the conversation) when the lookups for a question are used up.
ANSWER_NOW = ("That was the last lookup allowed for this question. Do not call any more "
              "tools. Answer my question now, in plain words, from the results above. If "
              "they don't settle it, say what you found and what is still unknown.")
ANSWER_NOW_AGAIN = ("No more lookups are possible, and a tool call will not be run. Write "
                    "your answer to my question now as ordinary text, using the results "
                    "you already have.")
# extra room for reasoning on top of the answer budget (strata.max_tokens)
THINK_BUDGET = {"none": 0, "low": 1500, "medium": 3000, "high": 4500}
EFFORTS = ("none", "low", "medium", "high")


def _nothing(*_a, **_k) -> None:
    return None


@dataclass
class Hooks:
    """What the caller does as the answer comes in. Every hook is optional."""
    thought: Callable[[str], None] = _nothing  # a piece of the model's thinking
    answer: Callable[[str], None] = _nothing  # a piece of the answer
    tool_call: Callable[[str, dict], None] = _nothing  # name, arguments
    tool_result: Callable[[str, str], None] = _nothing  # name, result text
    info: Callable[[str], None] = _nothing  # a plain-words note for the person
    state: Callable[[str], None] = _nothing  # THINKING or SEARCHING
    before_tools: Callable[[], None] = _nothing  # the answer so far is final (speak it)
    leaked: Callable[[], None] = _nothing  # what came so far was thinking, not answer
    current: Callable[[], bool] = lambda: True  # False: interrupted, stop now


@dataclass
class Result:
    answer: str = ""
    stats: dict = field(default_factory=dict)
    tool_msgs: list = field(default_factory=list)  # the calls and results, in order
    messages: list = field(default_factory=list)  # everything sent, for the context size
    rounds: int = 0
    wanted_more: bool = False  # it kept asking for lookups instead of answering
    interrupted: bool = False


def run(host, messages: list[dict], *, effort: str, thinks: bool, use_tools: bool,
        rebuild: Callable[[bool], list[dict]], hooks: Hooks, cancel=None,
        note: Callable[[str], None] = _nothing, trace_rounds: list | None = None) -> Result:
    """Stream the answer to `messages` (system prompt and history included), running the
    tools it asks for. `rebuild(with_tools)` gives the messages again, for when the server
    turns out to refuse tools. `effort` is none/low/medium/high; `thinks` is whether the
    model is meant to think at all (a model that can't be told not to still gets room)."""
    s = host.settings
    prof = host.profile
    guarded = prof is not None and prof.kind != "strata"
    out = Result(messages=messages)
    begin = getattr(host.toolbox, "begin_turn", None)
    if begin is not None:  # a new turn: an app the user said no to may be asked again
        begin()
    answer_parts: list[str] = []
    round_text: list[str] = []
    stats: dict = {}
    retried = False

    def say(piece: str) -> None:
        round_text.append(piece)
        answer_parts.append(piece)
        hooks.answer(piece)

    # Lookups have a budget (max_rounds). A round in which every lookup failed (a site
    # refused, a search was rate-limited) doesn't spend it, up to as many again. When it
    # is spent the model is told so and must answer: a model that is simply no longer
    # offered tools often writes its next tool call out as text instead.
    round_no = spent = 0
    pressed = 0  # times it was told to answer and asked for a lookup anyway
    while True:
        last = spent >= host.max_tool_rounds or round_no >= 2 * host.max_tool_rounds
        offer = use_tools and not last
        send = messages
        if last and round_no:
            send = messages + [{"role": "user", "content":
                                ANSWER_NOW_AGAIN if pressed else ANSWER_NOW}]
        round_text.clear()
        calls: list[dict] = []
        stats = {}
        names = tuple(getattr(host, "guard_names", ()) or ())
        guard = TurnGuard(names) if guarded else None
        stream = None
        rt: dict = {}
        if trace_rounds is not None:
            trace_rounds.append(rt)
        try:
            budget = THINK_BUDGET.get(effort, 3000)
            if not thinks and prof is not None and prof.thinks:
                budget = THINK_BUDGET["medium"]  # it thinks and can't be told not to
            stream = host.client.stream_chat(
                send, cancel=cancel,
                max_tokens=int(s["max_tokens"]) + budget,
                temperature=float(s["temperature"]),
                tools=host.toolbox.specs() if offer else None,
                reasoning_effort=effort,
                stop=(TURN_STOPS + [f"\n{n}:" for n in names])
                if guarded and host._stops_supported else None,
                implicit_think=host._implicit_think, trace=rt,
                sampler=s.get("sampler"))
            for kind, payload in stream:
                if not hooks.current():
                    break
                if kind == "done":
                    stats = payload
                    break
                if kind == "tool_call":
                    calls.append(payload)
                    continue
                if kind == "orphan_close":
                    note("A bare </think> arrived: everything before it was the "
                         "model's thinking. It was taken out of the answer, and thinking "
                         "is expected from the start from now on.")
                    round_text.clear()
                    answer_parts.clear()
                    hooks.leaked()
                    continue
                if kind == "thought":
                    hooks.thought(payload)
                    continue
                if len(round_text) < 120 and looks_broken("".join(round_text) + payload):
                    # gibberish of control tokens: stop before it's read out (0.18.15)
                    stats = {"finish_reason": "broken_model"}
                    note("The reply was mostly the model's control tokens (<unused…>), so "
                         "it was stopped: a broken model file or an unsuited llama.cpp build.")
                    hooks.info(BROKEN_REPLY)
                    break
                if guard is not None:
                    payload = guard.feed(payload)
                    if payload:
                        say(payload)
                    if guard.stopped:  # it began writing your next message: stop it
                        stats = {"finish_reason": "turn_guard"}
                        note("Turn guard: the model began writing the user's side of "
                             "the conversation, so the reply was cut off there.")
                        break
                    continue
                say(payload)
        except ToolsUnsupported as exc:
            host._tools_supported = False
            use_tools = False
            note(f"The server refused the tools ({exc}); asked again without them.")
            hooks.info(f"The model server refused the web tools, continuing without them ({exc}).")
            messages = rebuild(False)
            out.messages = messages
            continue
        except StopUnsupported:
            host._stops_supported = False  # this server wants no `stop` list
            note("The server refused the stop list; asked again without it.")
            continue
        finally:
            if stream is not None:
                stream.close()  # closes the connection, so the server stops generating
        if guard is not None:
            if guard.stopped:
                if not host._guard_noted:
                    host._guard_noted = True
                    hooks.info("The model started writing your side of the "
                               "conversation, so Phosphor cut its reply off there.")
            else:
                rest = guard.flush()
                if rest and hooks.current():
                    say(rest)
        if not hooks.current():
            break
        if last and calls:
            # told to answer, it asked for another lookup: that one is not run
            asked = ", ".join(c["name"] for c in calls)
            note(f"The lookup limit was reached and the model asked for another "
                 f"({asked}) instead of answering; it was not run.")
            calls = []
            if not "".join(round_text).strip():
                out.wanted_more = True
                if pressed < 1:
                    pressed += 1
                    hooks.state(THINKING)
                    continue
                break
        if not calls and not "".join(round_text).strip():
            # the reply ended with no answer: usually the thinking used up every token.
            # Ask once more with thinking switched off so there is always an answer.
            if not retried and effort != "none":
                retried = True
                effort = "none"
                why = ("thinking ran out of room" if stats.get("finish_reason") == "length"
                       else "no answer came back")
                note(f"The model's {why}; asked again with thinking off.")
                hooks.info(f"The model's {why}; answering again without thinking.")
                hooks.state(THINKING)
                continue
            break
        if not calls:
            break

        # the model asked for tools: run them, hand back the results, go again
        hooks.before_tools()
        call_msg = {
            "role": "assistant",
            "content": "".join(round_text) or None,
            "tool_calls": [{"id": c["id"], "type": "function", "function": {
                "name": c["name"],
                "arguments": c["arguments"] if isinstance(c["arguments"], str)
                else json.dumps(c["arguments"])}} for c in calls],
        }
        messages.append(call_msg)
        out.tool_msgs.append(call_msg)
        results: list[str] = []
        for call in calls:
            if not hooks.current():
                break
            args = call["arguments"]
            if isinstance(args, str):
                try:
                    args = json.loads(args) if args.strip() else {}
                except ValueError:
                    pass
            hooks.tool_call(call["name"], args if isinstance(args, dict) else {"raw": args})
            hooks.state(SEARCHING)
            result = host.toolbox.call(call["name"], args, cancel=cancel)
            results.append(result)
            hooks.tool_result(call["name"], result)
            tool_msg = {"role": "tool", "tool_call_id": call["id"],
                        "name": call["name"], "content": result}
            messages.append(tool_msg)
            out.tool_msgs.append(tool_msg)
        hooks.state(THINKING)
        round_no += 1
        if not all(r.startswith("Error:") for r in results):
            spent += 1
        if spent >= host.max_tool_rounds or round_no >= 2 * host.max_tool_rounds:
            failed = round_no - spent
            note(f"Lookup limit reached ({spent} round(s) that worked"
                 + (f", {failed} that failed" if failed else "")
                 + "); the model was told to answer from what it has.")
            hooks.info("Lookup limit reached; answering from what it found. "
                       "([tools] max_rounds in the settings file changes the limit.)")
        if answer_parts and not "".join(answer_parts).endswith((" ", "\n")):
            answer_parts.append(" ")

    out.interrupted = not hooks.current()
    out.answer = "".join(answer_parts).strip()
    out.stats = stats
    out.rounds = round_no
    return out
