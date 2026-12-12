# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Streaming client for Strata's OpenAI-compatible API (standard library only).

Strata streams reasoning as `reasoning_content`, supports `reasoning_effort`
(none/low/medium/high) and OpenAI-style tool calling. For servers that pass the
model's raw text through instead, <think> and <tool_call> tags are handled too.
"""

from __future__ import annotations

import ast
import http.client
import json
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from typing import Iterator

from .textproc import TOOL_SEP, TagSplitter


POSITIONAL = "__positional__"  # arguments a written-out tool call gave without names


class ToolsUnsupported(Exception):
    """The server rejected the request because of the tools parameter."""


class StopUnsupported(Exception):
    """The server rejected the request because of the stop list."""


class StrataClient:
    def __init__(self, url: str, model: str = "", timeout: float = 600,
                 api_key: str = "") -> None:
        self.base = url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.api_key = api_key
        # how to switch thinking on and off for this server:
        #   "strata"   reasoning_effort plus chat_template_kwargs (Strata documents both)
        #   "template" chat_template_kwargs.enable_thinking only (llama-server, Qwen3)
        #   ""         nothing is sent (plain OpenAI-style servers, LM Studio)
        self.think_switch = "strata"
        self.extra: dict = {}  # more request fields from the profile, e.g. top_p
        self.effort_ok = True  # False once the model's template refused reasoning_effort
        self._resp = None  # the reply being streamed, so abort() can cut it off
        self._resp_lock = threading.Lock()

    def clone(self) -> "StrataClient":
        """The same server, model and settings on a connection of its own: stopping one
        (abort) never stops the other. Phosphor Link answers the phone with one."""
        c = type(self)(self.base, self.model, self.timeout, self.api_key)
        c.think_switch = self.think_switch
        c.effort_ok = self.effort_ok
        c.extra = dict(self.extra)
        return c

    @property
    def send_reasoning(self) -> bool:
        return self.think_switch == "strata"

    @send_reasoning.setter
    def send_reasoning(self, on: bool) -> None:
        self.think_switch = "strata" if on else ""

    def _headers(self, **more: str) -> dict:
        h = dict(more)
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def abort(self) -> None:
        """Cut off the reply being streamed right now (HUSH, or a new question).

        Closing the connection makes the server stop generating, and frees the
        worker straight away instead of after the next token arrives, which can
        be many seconds while a long prompt is still being read.
        """
        with self._resp_lock:
            resp = self._resp
        if resp is None:
            return
        try:
            sock = resp.fp.raw._sock  # the socket under http.client's buffered reader
            sock.shutdown(socket.SHUT_RDWR)
            if sys.platform == "win32":
                # Windows doesn't wake a read blocked in another thread on shutdown; closing
                # the socket itself does (a plain close() waits for the reader's file to go)
                getattr(sock, "_real_close", sock.close)()
        except (AttributeError, OSError, ValueError):
            try:
                resp.close()
            except Exception:
                pass

    def list_models(self, timeout: float = 2.0) -> list[str]:
        req = urllib.request.Request(f"{self.base}/v1/models", headers=self._headers())
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.load(r)
        return [m.get("id", "") for m in data.get("data", [])]

    def ping(self) -> str | None:
        """Return the served model id, or None if the server is not up."""
        try:
            models = self.list_models()
        except (OSError, ValueError, urllib.error.URLError):
            return None
        return models[0] if models else ""

    def stream_chat(
        self,
        messages: list[dict],
        cancel: threading.Event | None = None,
        max_tokens: int = 700,
        temperature: float = 0.7,
        tools: list[dict] | None = None,
        reasoning_effort: str | None = None,
        stop: list[str] | None = None,
        implicit_think: bool = False,
        trace: dict | None = None,
        sampler: dict | None = None,
    ) -> Iterator[tuple[str, object]]:
        """Yield ('thought', text), ('answer', text), ('tool_call', call), maybe
        ('orphan_close', '') and finally ('done', stats).

        `trace`, if given, is filled with the exact request and every streamed piece
        as it arrived (for /raw and /copy raw).

        A tool call is {'id', 'name', 'arguments'} with arguments as a JSON string
        (native tool calls) or a dict (parsed from a tool call written out as text). Closing the
        generator early closes the connection, which tells the server to stop.
        """
        model = self.model or self.ping() or "local"
        payload = {"model": model, "messages": messages, "stream": True,
                   "max_tokens": max_tokens, "temperature": temperature}
        payload.update(self.extra)
        if sampler:  # the task's or the story's sampling, over the profile's
            payload.update({k: v for k, v in sampler.items() if v is not None})
        if stop:
            payload["stop"] = list(stop)
        if tools:
            payload["tools"] = tools
        if reasoning_effort and self.think_switch == "strata":
            payload["reasoning_effort"] = reasoning_effort
            if reasoning_effort == "none":
                # Strata documents both switches; send both so thinking is really off
                payload["chat_template_kwargs"] = {"enable_thinking": False}
        elif reasoning_effort and self.think_switch == "template":
            payload["chat_template_kwargs"] = {"enable_thinking": reasoning_effort != "none"}
            # llama-server hands reasoning_effort to the model's template (gpt-oss-style
            # templates use low/medium/high). "none" isn't sent: enable_thinking already
            # says it, and some templates refuse any value they don't know (Gemma 4's
            # raises "Unexpected reasoning effort"). One that refuses even low/medium/high
            # is asked again without it, and isn't sent it again (0.18.15).
            if reasoning_effort != "none" and self.effort_ok:
                payload["reasoning_effort"] = reasoning_effort
        req = urllib.request.Request(
            f"{self.base}/v1/chat/completions",
            data=json.dumps(payload).encode(),
            headers=self._headers(**{"Content-Type": "application/json",
                                     "Accept": "text/event-stream"}),
        )
        st = {"splitter": TagSplitter(implicit=implicit_think), "calls": {},
              "tool_text": [], "first": None, "pieces": 0, "answer_chars": 0,
              "finish": None, "stopped": False, "trace": trace, "timings": None,
              "usage": None}
        if trace is not None:
            trace.update(url=f"{self.base}/v1/chat/completions",
                         request=json.loads(json.dumps(payload)), pieces=[])
        t0 = time.perf_counter()  # fine-grained on Windows too (monotonic: 15 ms steps)
        try:
            try:
                resp = urllib.request.urlopen(req, timeout=self.timeout)
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:600]
                if "reasoning_effort" not in payload or "reasoning effort" not in detail.lower():
                    raise urllib.error.HTTPError(exc.url, exc.code, detail, exc.headers,
                                                 None) from exc
                # the template refuses reasoning_effort: ask again without it, and
                # remember for this model
                self.effort_ok = False
                del payload["reasoning_effort"]
                req = urllib.request.Request(  # the body is shorter now: a fresh length
                    req.full_url, data=json.dumps(payload).encode(),
                    headers={k: v for k, v in req.header_items()
                             if k.lower() != "content-length"})
                if trace is not None:
                    trace.update(request=json.loads(json.dumps(payload)),
                                 note="the template refused reasoning_effort; asked again "
                                      "without it")
                resp = urllib.request.urlopen(req, timeout=self.timeout)
        except urllib.error.HTTPError as exc:
            detail = (exc.msg if exc.fp is None and isinstance(exc.msg, str) and exc.msg
                      else exc.read().decode("utf-8", "replace"))[:300]
            if trace is not None:
                trace["error"] = f"HTTP {exc.code}: {detail}"
            if tools and exc.code in (400, 422, 501):
                raise ToolsUnsupported(detail) from exc
            if stop and exc.code in (400, 422):
                raise StopUnsupported(detail) from exc
            if exc.code == 401:
                raise RuntimeError("The model server wants an API key (HTTP 401). Set "
                                   "api_key for this model or in [lmstudio].") from exc
            raise RuntimeError(f"The model server answered HTTP {exc.code}: {detail}") from exc
        with self._resp_lock:
            self._resp = resp
        if cancel is not None and cancel.is_set():
            self.abort()
        try:
            yield from self._read(resp, cancel, st)
        except GeneratorExit:  # the caller stopped reading (HUSH, the turn guard)
            if trace is not None:
                trace.update(closed_early=True, seconds=time.perf_counter() - t0,
                             first_token_s=(st["first"] - t0) if st["first"] else None,
                             finish_reason=st["finish"])
            raise
        finally:  # also when the caller closes us early
            with self._resp_lock:
                if self._resp is resp:
                    self._resp = None
            resp.close()
        st["stopped"] = st["stopped"] or (cancel is not None and cancel.is_set())
        for kind, text in st["splitter"].flush():
            if kind == "tool":
                st["tool_text"].append(text)
            else:
                st["answer_chars"] += len(text) if kind == "answer" else 0
                yield (kind, text)

        n = 0
        for _, call in sorted(st["calls"].items()):
            if call["name"]:
                n += 1
                yield ("tool_call", {"id": call["id"] or f"call_{n}", "name": call["name"],
                                     "arguments": call["arguments"]})
        if st["tool_text"] and not st["stopped"]:
            for blob in "".join(st["tool_text"]).split(TOOL_SEP):
                for parsed in parse_tool_text(blob):
                    n += 1
                    yield ("tool_call", {"id": f"call_{n}", **parsed})

        end = time.perf_counter()
        first, pieces = st["first"], st["pieces"]
        gen_time = end - (first or end)
        if trace is not None:
            trace["finish_reason"] = st["finish"]
            trace["seconds"] = end - t0
            trace["first_token_s"] = (first - t0) if first else None
            trace["tok_s"] = (pieces - 1) / gen_time if pieces > 1 and gen_time > 0 else None
        done = {
            "model": model,
            "pieces": pieces,
            "seconds": end - t0,
            "first_token_s": (first - t0) if first else None,
            # one streamed piece is usually one token, so this is an estimate
            "approx_tok_s": (pieces - 1) / gen_time if pieces > 1 and gen_time > 0 else None,
            "cancelled": st["stopped"],
            # "length" means max_tokens ran out; with no answer_chars that happened mid-thought
            "finish_reason": st["finish"],
            "answer_chars": st["answer_chars"],
        }
        done.update(server_counts(st["timings"], st["usage"]))
        if trace is not None and done.get("gen_tok_s"):
            trace["tok_s"] = done["gen_tok_s"]
        yield ("done", done)

    @staticmethod
    def _read(resp, cancel, st: dict) -> Iterator[tuple[str, object]]:
        """Parse the server-sent events of one reply."""
        splitter, calls = st["splitter"], st["calls"]
        for raw in _iter_lines(resp, cancel):
            if cancel is not None and cancel.is_set():
                st["stopped"] = True
                return
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                return
            try:
                obj = json.loads(data)
            except ValueError:
                continue
            if isinstance(obj.get("timings"), dict):  # llama-server: real token counts
                st["timings"] = obj["timings"]
            if isinstance(obj.get("usage"), dict):  # LM Studio and others
                st["usage"] = obj["usage"]
            choices = obj.get("choices") or []
            if not choices:
                continue
            st["finish"] = choices[0].get("finish_reason") or st["finish"]
            delta = choices[0].get("delta") or {}
            reasoning = delta.get("reasoning_content") or delta.get("reasoning") or ""
            content = delta.get("content") or ""
            for tc in delta.get("tool_calls") or []:
                slot = calls.setdefault(tc.get("index", len(calls)),
                                        {"id": "", "name": "", "arguments": ""})
                slot["id"] = tc.get("id") or slot["id"]
                fn = tc.get("function") or {}
                slot["name"] += fn.get("name") or ""
                slot["arguments"] += fn.get("arguments") or ""
            if reasoning or content or delta.get("tool_calls"):
                st["pieces"] += 1
                if st["first"] is None:
                    st["first"] = time.perf_counter()
                tr = st["trace"]
                if tr is not None:
                    if reasoning:
                        tr["pieces"].append(("reasoning", reasoning))
                    if content:
                        tr["pieces"].append(("content", content))
                    for tc in delta.get("tool_calls") or []:
                        tr["pieces"].append(("tool_call", json.dumps(tc)))
            if reasoning:
                splitter.explicit()  # the server separates the thinking itself
                yield ("thought", reasoning)
            if content:
                for kind, text in splitter.feed(content):
                    if kind == "tool":
                        st["tool_text"].append(text)
                    else:
                        st["answer_chars"] += len(text) if kind == "answer" else 0
                        yield (kind, text)


def server_counts(timings: dict | None, usage: dict | None) -> dict:
    """Exact numbers when the server gave them (one streamed piece is only roughly
    one token): prompt tokens and how fast they were read, tokens generated and the
    generation speed. Empty when nothing was sent."""
    out: dict = {}
    if timings:
        pn, pms = timings.get("prompt_n"), timings.get("prompt_ms")
        gn, gms = timings.get("predicted_n"), timings.get("predicted_ms")
        if isinstance(pn, (int, float)):
            out["prompt_tokens"] = int(pn)
        if isinstance(gn, (int, float)):
            out["gen_tokens"] = int(gn)
        if isinstance(pn, (int, float)) and isinstance(pms, (int, float)) and pms > 0:
            out["prompt_tok_s"] = pn / (pms / 1000)
            out["prompt_s"] = pms / 1000
        if isinstance(gn, (int, float)) and isinstance(gms, (int, float)) and gms > 0:
            out["gen_tok_s"] = gn / (gms / 1000)
            out["gen_s"] = gms / 1000
        if isinstance(timings.get("cache_n"), (int, float)):
            out["cached_tokens"] = int(timings["cache_n"])
    if usage:
        if "prompt_tokens" not in out and isinstance(usage.get("prompt_tokens"), (int, float)):
            out["prompt_tokens"] = int(usage["prompt_tokens"])
        if "gen_tokens" not in out and isinstance(usage.get("completion_tokens"), (int, float)):
            out["gen_tokens"] = int(usage["completion_tokens"])
    return out


def _iter_lines(resp, cancel):
    """Lines of the event stream; ends quietly when abort() shuts the socket."""
    try:
        for raw in resp:
            yield raw
            if cancel is not None and cancel.is_set():
                return
    except (OSError, ValueError, AttributeError, http.client.HTTPException):
        if cancel is not None and cancel.is_set():
            return
        raise


def parse_tool_text(blob: str) -> list[dict]:
    """The tool calls in one written-out region: JSON ({"name": ..., "arguments": {...}})
    or the Python-like list LFM2 writes ([read_page(url='https://...')])."""
    one = _parse_tool_json(blob)
    return [one] if one else _parse_tool_calls(blob)


def _parse_tool_json(blob: str) -> dict | None:
    blob = blob.strip()
    if not blob:
        return None
    start, end = blob.find("{"), blob.rfind("}")
    if start < 0 or end < 0:
        return None
    try:
        obj = json.loads(blob[start:end + 1])
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    name = obj.get("name")
    if not name:
        return None
    return {"name": name, "arguments": obj.get("arguments") or obj.get("parameters") or {}}


_WORDS = {"true": True, "false": False, "null": None, "none": None}


def _value(node):
    """A literal from a written-out call. Never runs anything: names other than
    true/false/null are kept as their text."""
    if isinstance(node, ast.Name):
        return _WORDS.get(node.id.lower(), node.id)
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError, TypeError):
        return ast.unparse(node)


def _parse_tool_calls(blob: str) -> list[dict]:
    """[name(arg='x', n=2), other(...)] -> calls. Arguments given without a name are
    kept in order under POSITIONAL; Toolbox.call fits them to the tool's parameters."""
    blob = blob.strip()
    if not blob or "(" not in blob:
        return []
    try:
        tree = ast.parse(blob, mode="eval").body
    except (SyntaxError, ValueError, MemoryError, RecursionError):
        return []
    nodes = tree.elts if isinstance(tree, (ast.List, ast.Tuple)) else [tree]
    out = []
    for node in nodes:
        if not isinstance(node, ast.Call):
            continue
        if not isinstance(node.func, ast.Name):  # a plain tool name, nothing dotted
            continue
        name = node.func.id
        args = {kw.arg: _value(kw.value) for kw in node.keywords if kw.arg}
        if node.args:
            args[POSITIONAL] = [_value(a) for a in node.args]
        out.append({"name": name, "arguments": args})
    return out
