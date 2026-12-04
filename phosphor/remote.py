# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Remote engines: another Phosphor's models (a bigger computer's, say), used from this one through
its Phosphor Link, over Tailscale.

  on the other computer   /link on, then /link pair: it shows a code
  here                    /remote add phosphor+link://100.x.y.z:8765/?t=...
                          its models show on MODEL's REMOTE tab; pick one and chat

The other computer loads the model and answers; this one sends your words and shows the
reply (speech to text and the voice stay here). Pairings are kept in remotes.json in
Phosphor's data folder, readable by you only, since each holds that computer's token.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from . import link
from .config import DATA_DIR

TIMEOUT_LIST = 3.0  # a remote that's asleep must not hold up the model list


def _path() -> Path:
    return DATA_DIR / "remotes.json"


def load() -> list[dict]:
    try:
        j = json.loads(_path().read_text())
    except (OSError, ValueError):
        return []
    return [r for r in j if isinstance(r, dict) and r.get("url") and r.get("token")] \
        if isinstance(j, list) else []


def _save(items: list[dict]) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(items, f, indent=1)
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def add(code: str) -> dict:
    """Pair with a remote from its pairing code (or "URL TOKEN"). Checks it answers."""
    code = code.strip()
    if code.startswith(link.SCHEME + "://"):
        url, tok, name = link.parse_pairing(code)
    else:
        parts = code.split()
        if len(parts) != 2 or not parts[0].startswith("http"):
            raise ValueError("give the pairing code the other computer's /link pair shows")
        url, tok, name = parts[0].rstrip("/"), parts[1], ""
    r = link.Remote(url, tok, timeout=8)
    st = r.status()
    models = r.models()
    name = name if name and name != "Phosphor" else (st.get("name") or "Phosphor")
    if name == "Phosphor":
        name = f"Phosphor@{url.split('//', 1)[-1].split(':')[0]}"
    items = [x for x in load() if x["url"] != url]
    names = {x["name"] for x in items}
    base, n = name, 2
    while name in names:
        name, n = f"{base}-{n}", n + 1
    items.append({"name": name, "url": url, "token": tok})
    _save(items)
    return {"name": name, "url": url, "models": len(models), "version": st.get("version")}


def remove(which: str) -> str:
    items = load()
    keep = [x for x in items if which not in (x["name"], x["url"])]
    if len(keep) == len(items):
        return ""
    _save(keep)
    return which


def profiles() -> list:
    """Every paired remote's models, as profiles (kind "link"). Remotes that don't answer
    within a few seconds are left out of this scan."""
    from .models import Profile
    out: list = []
    lock = threading.Lock()

    def one(r: dict) -> None:
        try:
            ms = link.Remote(r["url"], r["token"], timeout=TIMEOUT_LIST).models()
        except link.LinkError:
            return
        found = []
        for m in ms:
            if not m.get("runs", True) or m.get("engine") == "link":
                continue
            bits = [f"on {r['name']}"]
            if m.get("loaded"):
                bits.append("loaded there now")
            if m.get("note"):
                bits.append(m["note"])
            found.append(Profile(
                name=f"{m['id']} @ {r['name']}", url=r["url"], model=m["id"], kind="link",
                source="remote", api_key=r["token"], size_gb=float(m.get("size_gb") or 0),
                params=m.get("params") or "", quant=m.get("quant") or "",
                note="; ".join(bits), tools=True))
        with lock:
            out.extend(found)

    threads = [threading.Thread(target=one, args=(r,), daemon=True) for r in load()]
    for t in threads:
        t.start()
    for t in threads:
        t.join(TIMEOUT_LIST + 2)
    return sorted(out, key=lambda p: p.name.lower())


def token_for(url: str) -> str:
    """The token for a paired remote (saved profiles never keep it: models.json isn't
    private, remotes.json is)."""
    return next((r["token"] for r in load() if r["url"].rstrip("/") == url.rstrip("/")), "")


def prepare(profile, say, cancel=None) -> str | None:
    """Ask the remote to load the model (it may take minutes); the model id, or None."""
    if not profile.api_key:
        profile.api_key = token_for(profile.url)
    if not profile.api_key:
        say(f"{profile.url} isn't paired any more: /remote add its code again.")
        return None
    remote = link.Remote(profile.url, profile.api_key)
    say(f"Asking {profile.url.split('//', 1)[-1]} to load {profile.model}...")
    box: dict = {}

    def run():
        try:
            box["id"] = remote.load(profile.model)
        except link.LinkError as exc:
            box["err"] = exc

    t = threading.Thread(target=run, daemon=True)
    t.start()
    while t.is_alive():
        t.join(0.25)
        if cancel is not None and cancel.is_set():
            say("Stopped waiting; the other computer may still finish loading it.")
            return None
    if "err" in box:
        say(f"The other computer said: {box['err']}")
        return None
    return box["id"]
