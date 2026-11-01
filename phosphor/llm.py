"""Streaming client for Strata's OpenAI-compatible API (standard library only)."""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from typing import Iterator

from .textproc import ThinkSplitter


class StrataClient:
    def __init__(self, url: str, model: str = "", timeout: float = 600) -> None:
        self.base = url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def list_models(self, timeout: float = 2.0) -> list[str]:
        with urllib.request.urlopen(f"{self.base}/v1/models", timeout=timeout) as r:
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
    ) -> Iterator[tuple[str, object]]:
        """Yield ('thought', text), ('answer', text) and finally ('done', stats).

        Reasoning is picked up from either a separate `reasoning_content` /
        `reasoning` field or from <think> tags inside the content, whichever the
        server uses.
        """
        model = self.model or self.ping() or "local"
        body = json.dumps(
            {
                "model": model,
                "messages": messages,
                "stream": True,
                "max_tokens": max_tokens,
                "temperature": temperature,
            }
        ).encode()
        req = urllib.request.Request(
            f"{self.base}/v1/chat/completions",
            data=body,
            headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
        )
        splitter = ThinkSplitter()
        t0 = time.monotonic()
        first = None
        pieces = 0
        stopped = False
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            for raw in resp:
                if cancel is not None and cancel.is_set():
                    stopped = True
                    break
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    obj = json.loads(data)
                except ValueError:
                    continue
                choices = obj.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                reasoning = delta.get("reasoning_content") or delta.get("reasoning") or ""
                content = delta.get("content") or ""
                if reasoning or content:
                    pieces += 1
                    if first is None:
                        first = time.monotonic()
                if reasoning:
                    yield ("thought", reasoning)
                if content:
                    for kind, text in splitter.feed(content):
                        yield (kind, text)
        for kind, text in splitter.flush():
            yield (kind, text)
        end = time.monotonic()
        gen_time = end - (first or end)
        yield (
            "done",
            {
                "model": model,
                "pieces": pieces,
                "seconds": end - t0,
                "first_token_s": (first - t0) if first else None,
                # one streamed piece is usually one token, so this is an estimate
                "approx_tok_s": (pieces - 1) / gen_time if pieces > 1 and gen_time > 0 else None,
                "cancelled": stopped,
            },
        )
