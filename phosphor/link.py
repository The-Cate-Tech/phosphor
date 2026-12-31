# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Phosphor Link: your models, voice and benchmarks, from your phone or another computer,
over Tailscale only.

Off until you switch it on (/link on). Then a small HTTP server listens on this
computer's Tailscale address (100.x.y.z) and nowhere else: not on your home network, not
on localhost, not on the internet. Every request must come from a Tailscale address and
carry the link's token (Authorization: Bearer ...). Ten wrong tokens from one address
lock it out for five minutes. Nothing here reaches the internet; the phone talks to this
computer through your tailnet, encrypted end to end by WireGuard.

What a paired device can do (docs/LINK-API.md has the details for app authors):
  GET  /v1/link                 who this is, the model loaded, whether voice is ready
  GET  /v1/models               the models it can switch to (OpenAI-style list)
  POST /v1/models/load          switch model (waits until it is loaded)
  POST /v1/models/unload        take the model out of memory (RELOAD on the computer)
  POST /v1/chat/completions     chat with the loaded model (OpenAI API, streaming too)
  POST /v1/audio/transcriptions speech to text with Phosphor's Whisper
  POST /v1/audio/speech         text to speech with Phosphor's voice (WAV)
  POST /v1/bench                benchmark the loaded model
  GET  /v1/bench/last           the last result; /v1/bench/card.png its stats image
  GET  /v1/chats                the conversations kept on this computer (0.17.0)
  POST /v1/chats                start one; .../{id}/messages answers in it, streamed live,
                                with Phosphor's own tools and thinking level

The token lives in Phosphor's data folder (link.json, readable by you only). /link pair
shows it as a QR code to scan; /link new-token replaces it, which unpairs every device.
"""

from __future__ import annotations

import base64
import contextlib
import email.parser
import email.policy
import hmac
import ipaddress
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path

from . import __version__
from . import link_chats
from . import statefile
from .config import DATA_DIR

DEFAULT_PORT = 8765
TAILNET4 = ipaddress.ip_network("100.64.0.0/10")
TAILNET6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")
MAX_JSON = 8 << 20
# Pairing by a short code (0.18.0): typed on the phone with the computer's name, instead
# of scanning the QR or pasting the long code. Eight letters and digits without the ones
# that look alike (40 bits), good for one pairing, for ten minutes; five wrong tries
# cancel it, and wrong tries also count toward the lockout. Tailscale-only, like the rest.
PAIR_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
PAIR_SECONDS = 600
PAIR_TRIES = 5
MAX_MESSAGE = 64 << 10  # one chat message: 64 KB of text
API = 2  # 1: 0.11-0.16; 2: adds /v1/chats and /v1/media (0.17.0)
MAX_AUDIO = 32 << 20
LOCKOUT_TRIES, LOCKOUT_S = 10, 300
SCHEME = "phosphor+link"

# never through a proxy: chat is forwarded to the model server on this computer
_local = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class LinkError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


# ------------------------------------------------------------------ settings

def _state_path() -> Path:
    return DATA_DIR / "link.json"


def load_state() -> dict:
    return statefile.read_json(_state_path())


def port_of(state: dict) -> int:
    """The port kept in link.json, when it is one; else the usual one."""
    port = state.get("port")
    if isinstance(port, int) and not isinstance(port, bool) and 0 < port < 65536:
        return port
    return DEFAULT_PORT


def save_state(state: dict) -> None:
    statefile.write_json(_state_path(), state, private=True)


def token(state: dict | None = None, new: bool = False) -> str:
    state = load_state() if state is None else state
    kept = state.get("token")
    # anything but a long random word (a damaged file, a hand edit) is replaced: a weak
    # token would be worse than pairing the devices again
    if new or not isinstance(kept, str) or len(kept) < 32:
        state["token"] = secrets.token_urlsafe(32)
        save_state(state)
    return state["token"]


def in_tailnet(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr in TAILNET4 if addr.version == 4 else addr in TAILNET6


def tailscale_ip() -> str | None:
    """This computer's Tailscale IPv4 address, or None when Tailscale isn't up."""
    exe = shutil.which("tailscale")
    if exe:
        try:
            out = subprocess.run([exe, "ip", "-4"], capture_output=True, text=True, timeout=4)
            for line in out.stdout.split():
                if in_tailnet(line.strip()):
                    return line.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    ip = shutil.which("ip")
    if ip:
        try:
            out = subprocess.run([ip, "-j", "-4", "addr"], capture_output=True, text=True,
                                 timeout=4)
            for dev in json.loads(out.stdout or "[]"):
                for a in dev.get("addr_info", []):
                    if in_tailnet(a.get("local", "")):
                        return a["local"]
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    return None


def tailscale_dns_name() -> str | None:
    """This computer's MagicDNS name ("workstation.tail1234.ts.net"), or None. Put in the
    pairing code so the phone still finds the computer when its 100.x address changes
    (a new tailnet, a re-login). Asks the local tailscale command only."""
    exe = shutil.which("tailscale")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "status", "--json", "--self", "--peers=false"],
                             capture_output=True, text=True, timeout=4)
        name = (json.loads(out.stdout or "{}").get("Self") or {}).get("DNSName") or ""
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    name = name.rstrip(".")
    return name if name.endswith(".ts.net") or name.count(".") >= 2 else None


def pairing_uri(host: str, port: int, tok: str, name: str = "Phosphor",
                dns: str | None = None) -> str:
    """The code the phone scans. `h`, when there is one: the computer's Tailscale name,
    tried when its address no longer answers (since 0.17.0; older apps ignore it)."""
    fields = {"t": tok, "n": name, "v": 1}
    if dns:
        fields["h"] = dns
    q = urllib.parse.urlencode(fields)
    return f"{SCHEME}://{host}:{port}/?{q}"


def parse_pairing(text: str) -> tuple[str, str, str]:
    """(base url, token, name) from a pairing link, or ValueError."""
    text = text.strip()
    u = urllib.parse.urlsplit(text)
    if u.scheme != SCHEME or not u.hostname:
        raise ValueError("not a Phosphor Link pairing code")
    q = urllib.parse.parse_qs(u.query)
    tok = (q.get("t") or [""])[0]
    if len(tok) < 20:
        raise ValueError("the pairing code has no token")
    host = f"[{u.hostname}]" if ":" in u.hostname else u.hostname
    return f"http://{host}:{u.port or DEFAULT_PORT}", tok, (q.get("n") or ["Phosphor"])[0]


def qr_modules(data: str, border: int = 4) -> list[list[bool]]:
    """The QR code for `data` as rows of modules (True = dark), with a quiet zone of
    `border` light modules around it. Made with segno, or with python-qrcode where that is
    what the system has (Fedora ships qrcode, not segno): the code is the same standard QR
    either way. ImportError when neither is installed."""
    try:
        import segno
    except ImportError:
        import qrcode
        from qrcode.constants import ERROR_CORRECT_M
        qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, border=border, box_size=1)
        qr.add_data(data)
        qr.make(fit=True)
        return [[bool(c) for c in row] for row in qr.get_matrix()]
    qr = segno.make(data, error="m", micro=False)
    return [[bool(c) for c in row] for row in qr.matrix_iter(scale=1, border=border)]


def qr_text(data: str) -> str:
    """The pairing code as a QR made of half blocks, for CH2.

    The blocks are the code's LIGHT parts: a terminal draws characters light on dark, so
    drawing the dark modules as blocks made an inverted code (light on dark), which most
    scanners, ZXing among them, don't read (0.18.0). Four modules of quiet zone, as the
    QR standard asks, so the code stands clear of the dark screen around it."""
    rows = [[not dark for dark in row] for row in qr_modules(data, border=4)]
    out = []
    for y in range(0, len(rows), 2):
        top, bottom = rows[y], rows[y + 1] if y + 1 < len(rows) else [True] * len(rows[y])
        out.append("".join(" " if not t and not b else "▀" if t and not b else "▄" if b and not t
                           else "█" for t, b in zip(top, bottom)))
    return "\n".join(out)


def qr_png(data: str, path: Path, scale: int = 8) -> Path:
    """The code as a PNG: black on white, each module `scale` pixels. Written here, so it
    needs no imaging library whichever QR library made the code."""
    import struct
    import zlib
    rows = qr_modules(data, border=3)
    scale = max(1, int(scale))
    raw = bytearray()
    for row in rows:
        line = b"\x00" + bytes(0 if dark else 255 for dark in row for _ in range(scale))
        raw += line * scale

    def chunk(tag: bytes, body: bytes) -> bytes:
        return (struct.pack(">I", len(body)) + tag + body
                + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF))

    side = len(rows) * scale
    statefile.write(path, b"\x89PNG\r\n\x1a\n"
                    + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 0, 0, 0, 0))
                    + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))
    return path


# ------------------------------------------------------------------ audio

def wav_bytes(pcm: bytes, rate: int) -> bytes:
    buf = BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def _wav_samples(data: bytes):
    """A WAV file of any rate, width or channel count as 16 kHz mono int16-range samples,
    with nothing but numpy; None when it isn't plain PCM."""
    import numpy as np
    try:
        with wave.open(BytesIO(data)) as w:
            width, rate, chans = w.getsampwidth(), w.getframerate(), w.getnchannels()
            raw = w.readframes(w.getnframes())
    except (wave.Error, EOFError):
        return None
    if width == 2:
        x = np.frombuffer(raw, dtype="<i2").astype(np.float32)
    elif width == 1:
        x = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) * 256.0
    elif width == 4:
        x = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 65536.0
    elif width == 3:
        b = np.frombuffer(raw[:len(raw) // 3 * 3], dtype=np.uint8).reshape(-1, 3)
        x = ((b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8)
              | (b[:, 2].astype(np.int8).astype(np.int32) << 16)) / 256.0).astype(np.float32)
    else:
        return None
    if chans > 1:
        x = x[:len(x) // chans * chans].reshape(-1, chans).mean(axis=1)
    if rate != 16000 and rate > 0 and len(x) > 1:
        n = max(1, round(len(x) * 16000 / rate))
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)
    return x.astype(np.float32)


def decode_audio(data: bytes, suffix: str = ".bin"):
    """Any audio a phone records (wav, m4a/aac, ogg/opus, webm, mp3, flac) as 16 kHz mono
    int16-range samples. A plain WAV needs nothing; the rest is decoded with PyAV (part
    of faster-whisper) or, where that isn't installed, with the ffmpeg command."""
    import numpy as np
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        samples = _wav_samples(data)
        if samples is not None:
            return samples
    # closed before it is read by name: Windows can't open a file that is still open here
    fd, name = tempfile.mkstemp(suffix=suffix if re.fullmatch(r"\.\w{1,8}", suffix) else ".bin")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        try:
            from faster_whisper.audio import decode_audio as fw_decode
        except ImportError:
            fw_decode = None
        if fw_decode is not None:
            return fw_decode(name, sampling_rate=16000) * 32768.0
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise RuntimeError("this computer can decode WAV recordings only: ffmpeg isn't "
                               "installed (sudo dnf install ffmpeg-free)")
        done = subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-i", name, "-f", "s16le",
                               "-ac", "1", "-ar", "16000", "-"], capture_output=True,
                              timeout=120, stdin=subprocess.DEVNULL)
        if done.returncode != 0 or not done.stdout:
            raise RuntimeError("ffmpeg couldn't read it: "
                               + done.stderr.decode("utf-8", "replace").strip()[-200:])
        return np.frombuffer(done.stdout[:len(done.stdout) // 2 * 2],
                             dtype="<i2").astype(np.float32)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(name)


def multipart_file(content_type: str, body: bytes) -> tuple[bytes, str, dict]:
    """(file bytes, file name, other fields) from a multipart/form-data body."""
    msg = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(
        b"Content-Type: " + content_type.encode() + b"\r\n\r\n" + body)
    data, name, fields = b"", "", {}
    for part in msg.iter_parts():
        key = part.get_param("name", header="content-disposition")
        if part.get_filename() or key == "file":
            data = part.get_payload(decode=True) or b""
            name = part.get_filename() or "audio"
        elif key:
            fields[key] = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
    return data, name, fields


# ------------------------------------------------------------------ the server

class Host:
    """What the server asks of Phosphor. The window provides the real one (ui/linkhost.py);
    tests provide a fake. Every method may be called from a server thread."""
    name = "Phosphor"

    def status(self) -> dict: ...
    def models(self) -> list[dict]: ...
    def load(self, model_id: str, timeout: float) -> str: ...
    def unload(self) -> str: ...  # the name unloaded; LinkError(409) when nothing can be
    def chat_target(self) -> tuple[str, str, str]: ...  # (base url, model id, api key)
    def transcribe(self, samples) -> str: ...
    def speak(self, text: str) -> tuple[bytes, int]: ...
    def bench(self, mode: str) -> dict: ...
    def last_bench(self) -> dict | None: ...
    def card_png(self) -> bytes | None: ...
    def note(self, text: str) -> None: ...
    # 0.17.0: chats answered on this computer (link_chats.py)
    def turn_host(self) -> "link_chats.TurnHost | None": ...  # None: no model loaded
    # 0.18.1: pictures straight from the phone
    def picture_problem(self) -> str: return "this computer can't draw pictures"  # "" = can
    def draw_picture(self, prompt: str): ...  # the finished picture's Path, or raises


class LinkServer:
    def __init__(self, host: Host, bind: str, port: int, tok: str,
                 allow_local: bool = False) -> None:
        self.host = host
        self.bind = bind
        self.token = tok
        self.allow_local = allow_local  # tests only: accept 127.0.0.1 too
        self._fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()
        self.loading = threading.Lock()
        self.chats = link_chats.ChatStore()
        self._pair: dict | None = None  # {"code", "until", "tries"}: the short pairing code
        self.running: link_chats.Running | None = None  # the phone answer in progress
        self._turn_lock = threading.Lock()
        server = self

        class Handler(_Handler):
            link = server

        self.httpd = ThreadingHTTPServer((bind, port), Handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True,
                                        name="phosphor-link")

    @property
    def url(self) -> str:
        host = f"[{self.bind}]" if ":" in self.bind else self.bind
        return f"http://{host}:{self.port}"

    def start(self) -> "LinkServer":
        self._thread.start()
        return self

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()

    # -- who may ask
    def allowed_peer(self, ip: str) -> bool:
        if in_tailnet(ip):
            return True
        if self.allow_local:
            try:
                return ipaddress.ip_address(ip).is_loopback
            except ValueError:
                return False
        return False

    def locked_out(self, ip: str) -> bool:
        with self._lock:
            now = time.monotonic()
            tries = [t for t in self._fails.get(ip, []) if now - t < LOCKOUT_S]
            self._fails[ip] = tries
            return len(tries) >= LOCKOUT_TRIES

    def failed(self, ip: str) -> None:
        with self._lock:
            self._fails.setdefault(ip, []).append(time.monotonic())

    def new_pair_code(self) -> str:
        """A fresh short code ("K7QM-4XRP"), replacing any earlier one."""
        code = "".join(secrets.choice(PAIR_ALPHABET) for _ in range(8))
        with self._lock:
            self._pair = {"code": code, "until": time.monotonic() + PAIR_SECONDS, "tries": 0}
        return f"{code[:4]}-{code[4:]}"

    def redeem_pair_code(self, typed: str) -> bool:
        """True once, for the right code in time; a wrong one counts toward cancelling it."""
        want = "".join(ch for ch in typed.upper() if ch.isalnum())
        with self._lock:
            p = self._pair
            if p is None or time.monotonic() > p["until"]:
                self._pair = None
                return False
            if hmac.compare_digest(want.encode(), p["code"].encode()):
                self._pair = None  # once
                return True
            p["tries"] += 1
            if p["tries"] >= PAIR_TRIES:
                self._pair = None
            return False

    def token_ok(self, header: str) -> bool:
        if not header.startswith("Bearer "):
            return False
        return hmac.compare_digest(header[7:].strip().encode(), self.token.encode())


class _Handler(BaseHTTPRequestHandler):
    link: LinkServer
    server_version = "PhosphorLink"
    sys_version = ""
    timeout = 120  # a connection that goes quiet this long is closed

    def log_message(self, *a) -> None:
        pass

    # -- plumbing
    def _send(self, code: int, body, ctype: str = "application/json") -> None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _error(self, code: int, message: str) -> None:
        self._send(code, {"error": {"message": message, "code": code}})

    def _body(self, limit: int) -> bytes:
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0:
            raise LinkError(400, "a bad Content-Length")
        if n > limit:
            raise LinkError(413, f"too big (over {limit >> 20} MB)")
        return self.rfile.read(n) if n else b""

    def _json(self) -> dict:
        raw = self._body(MAX_JSON)
        try:
            j = json.loads(raw or b"{}")
        except ValueError as exc:
            raise LinkError(400, "the body isn't JSON") from exc
        if not isinstance(j, dict):
            raise LinkError(400, "the body must be a JSON object")
        return j

    def _pair_with_code(self) -> None:
        """POST /v1/pair {"code": "K7QM-4XRP"}: the short code from /link pair for the
        link's token. Tailscale peers only; wrong codes count toward the lockout."""
        ip = self.client_address[0]
        if not self.link.allowed_peer(ip):
            self._error(403, "Phosphor Link answers Tailscale addresses only")
            return
        if self.link.locked_out(ip):
            self._error(429, "too many wrong tries; wait a few minutes")
            return
        try:
            typed = str(self._json().get("code", ""))
        except LinkError as exc:
            self._error(exc.code, str(exc))
            return
        if not self.link.redeem_pair_code(typed):
            self.link.failed(ip)
            self.link.host.note(f"refused {ip}: wrong or expired pairing code")
            self._error(401, "wrong or expired code: show a new one with /link pair")
            return
        self.link.host.note(f"paired {ip} with the short code")
        self._send(200, {"token": self.link.token, "name": self.link.host.name,
                         "port": self.link.port, "dns": tailscale_dns_name() or "",
                         "api": API})

    def _gate(self) -> bool:
        ip = self.client_address[0]
        if not self.link.allowed_peer(ip):
            self._error(403, "Phosphor Link answers Tailscale addresses only")
            return False
        if self.link.locked_out(ip):
            self._error(429, "too many wrong tokens; try again in a few minutes")
            return False
        if not self.link.token_ok(self.headers.get("Authorization", "")):
            self.link.failed(ip)
            self.link.host.note(f"refused {ip}: wrong or missing token")
            self._error(401, "missing or wrong token (pair again: /link pair on the computer)")
            return False
        return True

    def _route(self, method: str) -> None:
        path = urllib.parse.urlsplit(self.path).path.rstrip("/") or "/"
        if (method, path) == ("POST", "/v1/pair"):
            self._pair_with_code()  # the one request without a token: it gets the token
            return
        if not self._gate():
            return
        routes = {
            ("GET", "/v1/link"): self.get_link,
            ("GET", "/v1/models"): self.get_models,
            ("POST", "/v1/models/load"): self.post_load,
            ("POST", "/v1/models/unload"): self.post_unload,
            ("POST", "/v1/chat/completions"): self.post_chat,
            ("POST", "/v1/audio/transcriptions"): self.post_transcribe,
            ("POST", "/v1/audio/speech"): self.post_speech,
            ("POST", "/v1/bench"): self.post_bench,
            ("GET", "/v1/bench/last"): self.get_bench_last,
            ("GET", "/v1/bench/card.png"): self.get_card,
            ("GET", "/v1/chats"): self.get_chats,
            ("POST", "/v1/chats"): self.post_chats,
            ("GET", "/v1/characters"): self.get_characters,
        }
        fn = routes.get((method, path))
        args: tuple = ()
        if fn is None:
            fn, args = self._chat_route(method, path)
        if fn is None:
            self._error(404, f"no {method} {path}")
            return
        try:
            fn(*args)
        except LinkError as exc:
            self._error(exc.code, str(exc))
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:  # a bug must not take the server down
            self._error(500, f"{type(exc).__name__}: {exc}")

    def do_GET(self) -> None:
        self._route("GET")

    def do_POST(self) -> None:
        self._route("POST")

    def do_DELETE(self) -> None:
        self._route("DELETE")

    def _chat_route(self, method: str, path: str):
        """/v1/chats/<id>[/messages|/stop|/rename] and /v1/media/<id>/<name>."""
        parts = path.split("/")[1:]  # "", then v1, chats, id, ...
        if len(parts) >= 3 and parts[:2] == ["v1", "chats"]:
            cid, rest = parts[2], "/".join(parts[3:])
            table = {("GET", ""): self.get_chat, ("DELETE", ""): self.delete_chat,
                     ("POST", "delete"): self.delete_chat, ("POST", "rename"): self.rename_chat,
                     ("POST", "messages"): self.post_message, ("POST", "stop"): self.stop_chat,
                     ("POST", "picture"): self.post_picture,
                     ("POST", "remember"): self.remember_chat, ("GET", "export"): self.export_chat}
            fn = table.get((method, rest))
            return (fn, (cid,)) if fn else (None, ())
        if len(parts) == 4 and parts[:2] == ["v1", "media"] and method == "GET":
            return self.get_media, (parts[2], urllib.parse.unquote(parts[3]))
        return None, ()

    # -- endpoints
    def get_link(self) -> None:
        st = dict(self.link.host.status())
        run = self.link.running
        st.update({"app": "phosphor", "version": __version__, "name": self.link.host.name,
                   "api": API, "loading": self.link.loading.locked(),
                   "answering": run.chat_id if run is not None else None})
        self._send(200, st)

    def get_models(self) -> None:
        self._send(200, {"object": "list", "data": self.link.host.models()})

    def post_load(self) -> None:
        want = str(self._json().get("model", "")).strip()
        if not want:
            raise LinkError(400, "say which model: {\"model\": \"id from /v1/models\"}")
        self._not_while_answering("switching models")
        if not self.link.loading.acquire(blocking=False):
            raise LinkError(409, "another model is loading")
        try:
            self.link.host.note(f"{self.client_address[0]} asked for {want}")
            got = self.link.host.load(want, timeout=900)
        finally:
            self.link.loading.release()
        self._send(200, {"ok": True, "model": got})

    def post_unload(self) -> None:
        if self.link.loading.locked():
            raise LinkError(409, "a model is loading; wait for it, then unload")
        self._not_while_answering("unloading")
        self.link.host.note(f"{self.client_address[0]} asked to unload the model")
        self._send(200, {"ok": True, "unloaded": self.link.host.unload()})

    def _not_while_answering(self, what: str) -> None:
        """0.18.2: switching or unloading under an answer cut it off mid-sentence."""
        run = self.link.running
        if run is not None:
            raise LinkError(409, f"a chat is being answered; stop it (■) or wait before {what}")

    def post_chat(self) -> None:
        if self.link.loading.locked():
            raise LinkError(503, "a model is loading; try again when /v1/link says it's done")
        body = self._json()
        base, model_id, key = self.link.host.chat_target()
        if not base:
            raise LinkError(503, "no model is loaded on the computer")
        body["model"] = model_id
        stream = bool(body.get("stream"))
        req = urllib.request.Request(base.rstrip("/") + "/v1/chat/completions",
                                     data=json.dumps(body).encode(), headers={
                                         "Content-Type": "application/json",
                                         **({"Authorization": f"Bearer {key}"} if key else {})})
        try:
            resp = _local.open(req, timeout=900)
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:2000]
            self._send(exc.code, detail or b"{}", exc.headers.get("Content-Type",
                                                                  "application/json"))
            return
        except (urllib.error.URLError, OSError) as exc:
            raise LinkError(502, f"the model server isn't answering ({exc})") from exc
        with resp:
            if not stream:
                self._send(resp.status, resp.read(), resp.headers.get("Content-Type",
                                                                      "application/json"))
                return
            self.send_response(resp.status)
            self.send_header("Content-Type", resp.headers.get("Content-Type",
                                                              "text/event-stream"))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            for line in resp:  # server-sent events, passed on as they come
                self.wfile.write(line)
                self.wfile.flush()

    def post_transcribe(self) -> None:
        ctype = self.headers.get("Content-Type", "")
        body = self._body(MAX_AUDIO)
        if not body:
            raise LinkError(400, "no audio in the request")
        name = "audio"
        if ctype.startswith("multipart/form-data"):
            body, name, _fields = multipart_file(ctype, body)
            if not body:
                raise LinkError(400, "no file field in the form")
        suffix = Path(name).suffix or {"audio/wav": ".wav", "audio/x-wav": ".wav",
                                       "audio/ogg": ".ogg", "audio/webm": ".webm",
                                       "audio/mp4": ".m4a", "audio/aac": ".aac",
                                       "audio/mpeg": ".mp3", "audio/flac": ".flac"}.get(
            ctype.split(";")[0].strip(), ".bin")
        try:
            samples = decode_audio(body, suffix)
        except RuntimeError as exc:  # said in a sentence: what is missing, or why
            raise LinkError(415, f"couldn't decode that audio: {exc}") from exc
        except Exception as exc:
            raise LinkError(415, f"couldn't decode that audio ({type(exc).__name__})") from exc
        text = self.link.host.transcribe(samples)
        self._send(200, {"text": text})

    def post_speech(self) -> None:
        j = self._json()
        text = str(j.get("input", "")).strip()
        if not text:
            raise LinkError(400, "nothing to say: {\"input\": \"text\"}")
        if len(text) > 4000:
            raise LinkError(413, "at most 4000 characters at a time")
        pcm, rate = self.link.host.speak(text)
        self._send(200, wav_bytes(pcm, rate), "audio/wav")

    def post_bench(self) -> None:
        mode = str(self._json().get("mode", "quick"))
        if mode not in ("quick", "full"):
            raise LinkError(400, "mode is quick or full")
        if self.link.loading.locked():
            raise LinkError(503, "a model is loading")
        self._send(200, self.link.host.bench(mode))

    def get_bench_last(self) -> None:
        last = self.link.host.last_bench()
        if not last:
            raise LinkError(404, "no benchmark yet: POST /v1/bench")
        self._send(200, last)

    def get_card(self) -> None:
        png = self.link.host.card_png()
        if not png:
            raise LinkError(404, "no benchmark yet: POST /v1/bench")
        self._send(200, png, "image/png")


    # -- chats (0.17.0)
    def get_chats(self) -> None:
        self._send(200, {"object": "list", "data": self.link.chats.list()})

    def post_chats(self) -> None:
        from . import story
        body = self._json()
        title = str(body.get("title", ""))
        card = None
        if body.get("character"):
            card = story.find(str(body["character"]))
            if card is None:
                raise LinkError(404, "no such character (GET /v1/characters lists them)")
        self._send(201, link_chats.public_chat(self.link.chats.create(title, card)))

    def get_characters(self) -> None:
        """The computer's character library (0.18.0): pick one when starting a chat."""
        from . import story
        self._send(200, {"object": "list", "data": [
            {"id": c.slug, "name": c.name, "mode": c.mode, "mode_label": story.MODES[c.mode],
             "you_play": c.you_name, "about": " ".join(c.who.split())[:200]}
            for c in story.library()]})

    def remember_chat(self, cid: str) -> None:
        """The model writes the story so far into this chat's copy of its card."""
        from . import story
        chat = self._chat(cid)
        card = link_chats.card_of(chat)
        if card is None:
            raise LinkError(400, "this chat has no character")
        if not self.link._turn_lock.acquire(blocking=False):
            raise LinkError(409, "already answering a message; wait, or stop it")
        try:
            host = self.link.host.turn_host()
            if host is None:
                raise LinkError(503, "no model is loaded on the computer")
            history = [{"role": r, "content": t} for r, t in link_chats.transcript_of(chat)]
            note = story.remember(host.client, card, history, host.settings)
            if not note:
                raise LinkError(502, "the model wrote nothing; try again")
            self.link.chats.set_memory(cid, note)
        finally:
            self.link._turn_lock.release()
        self._send(200, {"ok": True, "memory": note})

    def export_chat(self, cid: str) -> None:
        """The chat as one Markdown file: a story's handoff, or a plain transcript.
        ?format=fountain (0.18.3): a character chat's script as a Fountain screenplay."""
        from . import story
        chat = self._chat(cid)
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        name = re.sub(r"[^A-Za-z0-9._-]+", "-", str(chat.get("title") or "chat")).strip("-")[:60] \
            or "chat"
        if query.get("format", [""])[0] == "fountain":
            card = link_chats.card_of(chat)
            if card is None:
                raise LinkError(400, "only a character chat has a script to save")
            text = story.fountain(card, link_chats.transcript_of(chat)).encode()
            ctype, ext = "text/plain; charset=utf-8", "fountain"
        else:
            text = link_chats.export_markdown(chat).encode()
            ctype, ext = "text/markdown; charset=utf-8", "md"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Disposition", f'attachment; filename="{name}.{ext}"')
        self.send_header("Content-Length", str(len(text)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(text)

    def _chat(self, cid: str) -> dict:
        try:
            return self.link.chats.get(cid)
        except KeyError as exc:
            raise LinkError(404, "no such chat (GET /v1/chats lists them)") from exc

    def get_chat(self, cid: str) -> None:
        chat = link_chats.public_chat(self._chat(cid))
        run = self.link.running
        chat["answering"] = run is not None and run.chat_id == cid
        self._send(200, chat)

    def rename_chat(self, cid: str) -> None:
        title = str(self._json().get("title", "")).strip()
        if not title:
            raise LinkError(400, "say what to call it: {\"title\": \"...\"}")
        self._chat(cid)
        self._send(200, link_chats.public_chat(self.link.chats.rename(cid, title)))

    def delete_chat(self, cid: str) -> None:
        run = self.link.running
        if run is not None and run.chat_id == cid:
            raise LinkError(409, "that chat is answering; stop it first")
        try:
            self.link.chats.delete(cid)
        except KeyError as exc:
            raise LinkError(404, "no such chat") from exc
        self._send(200, {"ok": True, "deleted": cid})

    def stop_chat(self, cid: str) -> None:
        run = self.link.running
        if run is None or run.chat_id != cid:
            self._send(200, {"ok": True, "stopped": False})
            return
        run.cancel.set()
        abort = getattr(run.client, "abort", None)
        if abort:
            abort()  # cuts the model's reply off now, not at its next piece
        self._send(200, {"ok": True, "stopped": True})

    def get_media(self, cid: str, name: str) -> None:
        try:
            path = self.link.chats.media_path(cid, name)
        except KeyError as exc:
            raise LinkError(404, "no such picture") from exc
        ctype = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                 ".webp": "image/webp", ".gif": "image/gif", ".mp4": "video/mp4",
                 ".webm": "video/webm"}.get(path.suffix.lower(), "application/octet-stream")
        self._send(200, path.read_bytes(), ctype)

    def post_message(self, cid: str) -> None:
        """Answer a message in a chat, streamed as server-sent events:
        data: {"type": "start"|"thought"|"answer"|"reset"|"tool"|"tool_done"|"picture"|
               "state"|"info"|"done"|"error", ...}"""
        if self.link.loading.locked():
            raise LinkError(503, "a model is loading; try again when /v1/link says it's done")
        body = self._json()
        text = str(body.get("text", "")).strip()
        if not text:
            raise LinkError(400, "nothing to answer: {\"text\": \"...\"}")
        if len(text.encode()) > MAX_MESSAGE:
            raise LinkError(413, "that message is too long (64 KB at most)")
        if link_chats.picture_prompt(text):  # "/image a lighthouse", as on the desktop
            return self._picture(cid, link_chats.picture_prompt(text))
        level = str(body.get("thinking", "medium")).lower()
        if level not in link_chats.LEVELS:
            raise LinkError(400, f"thinking is one of {', '.join(link_chats.LEVELS)}")
        self._chat(cid)
        if not self.link._turn_lock.acquire(blocking=False):
            raise LinkError(409, "already answering a message; wait, or stop it")
        try:
            host = self.link.host.turn_host()
            if host is None:
                raise LinkError(503, "no model is loaded on the computer")
            running = link_chats.Running(cid, client=host.client)
            self.link.running = running
            self.link.host.note(f"{self.client_address[0]} asked in a chat: "
                                f"{link_chats.title_from(text, 60)}")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            gone = {"phone": False}

            def emit(event: dict) -> None:
                if gone["phone"]:
                    return  # the phone left: the answer still finishes and is saved
                try:
                    self.wfile.write(b"data: " + json.dumps(event).encode() + b"\n\n")
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    gone["phone"] = True
            try:
                link_chats.answer(self.link.chats, cid, text, level, host, emit, running)
            except Exception as exc:  # after the headers: say it as an event
                emit({"type": "error", "text": f"{type(exc).__name__}: {exc}"})
        finally:
            self.link.running = None
            self.link._turn_lock.release()

    def post_picture(self, cid: str) -> None:
        """0.18.1: draw a picture in a chat with the computer's picture engine (CH6),
        without the chat model. {"prompt": "..."}; streamed like a message."""
        if self.link.loading.locked():
            raise LinkError(503, "a model is loading; try again when /v1/link says it's done")
        prompt = str(self._json().get("prompt", "")).strip()
        if not prompt:
            raise LinkError(400, "what should it draw? {\"prompt\": \"...\"}")
        self._picture(cid, prompt)

    def _picture(self, cid: str, prompt: str) -> None:
        if len(prompt.encode()) > MAX_MESSAGE:
            raise LinkError(413, "that prompt is too long (64 KB at most)")
        self._chat(cid)
        why = self.link.host.picture_problem()
        if why:
            raise LinkError(503, why)
        if not self.link._turn_lock.acquire(blocking=False):
            raise LinkError(409, "already answering a message; wait, or stop it")
        try:
            self.link.running = link_chats.Running(cid)
            self.link.host.note(f"{self.client_address[0]} asked for a picture: "
                                f"{link_chats.title_from(prompt, 60)}")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            gone = {"phone": False}

            def emit(event: dict) -> None:
                if gone["phone"]:
                    return
                try:
                    self.wfile.write(b"data: " + json.dumps(event).encode() + b"\n\n")
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    gone["phone"] = True
            try:
                link_chats.picture(self.link.chats, cid, prompt, self.link.host.draw_picture,
                                   emit)
            except Exception as exc:
                emit({"type": "error", "text": f"{type(exc).__name__}: {exc}"})
        finally:
            self.link.running = None
            self.link._turn_lock.release()


def start(host: Host, *, port: int = 0, bind: str | None = None, tok: str | None = None,
          allow_local: bool = False) -> LinkServer:
    """Start on the Tailscale address (or `bind`, for tests). Raises LinkError when
    Tailscale isn't up, OSError when the port is taken."""
    bind = bind or tailscale_ip()
    if not bind:
        raise LinkError(503, "Tailscale isn't up on this computer (no 100.x address). Start "
                             "it (sudo systemctl enable --now tailscaled; tailscale up), "
                             "then /link on again")
    state = load_state()
    return LinkServer(host, bind, port or port_of(state), tok or token(state),
                      allow_local).start()


# ------------------------------------------------------------------ the other side

class Remote:
    """Another Phosphor's link, used as an engine (remote.py builds on this)."""

    def __init__(self, base: str, tok: str, timeout: float = 20.0) -> None:
        self.base = str(base).rstrip("/")
        self.token = str(tok)
        self.timeout = timeout

    def _req(self, method: str, path: str, body: dict | None = None,
             timeout: float | None = None):
        if urllib.parse.urlsplit(self.base).scheme not in ("http", "https"):
            raise LinkError(400, f"{self.base!r} isn't the address of a Phosphor Link")
        try:
            req = urllib.request.Request(
                self.base + path, method=method,
                data=json.dumps(body).encode() if body is not None else None,
                headers={"Authorization": f"Bearer {self.token}",
                         "Content-Type": "application/json"})
        except ValueError as exc:
            raise LinkError(400, f"{self.base!r} isn't the address of a Phosphor Link") \
                from exc
        try:
            with _local.open(req, timeout=timeout or self.timeout) as resp:
                raw = resp.read()
                if resp.headers.get_content_type() != "application/json":
                    return raw
                try:
                    return json.loads(raw)
                except ValueError as exc:  # the other side isn't a Phosphor, or cut off
                    raise LinkError(502, f"{self.base} answered something that isn't "
                                         "a Phosphor Link's answer") from exc
        except urllib.error.HTTPError as exc:
            try:
                msg = json.loads(exc.read())["error"]["message"]
            except Exception:
                msg = f"HTTP {exc.code}"
            raise LinkError(exc.code, msg) from exc
        except (urllib.error.URLError, OSError) as exc:
            raise LinkError(502, f"can't reach {self.base} ({getattr(exc, 'reason', exc)})") \
                from exc

    def status(self) -> dict:
        return self._answer("GET", "/v1/link")

    def _answer(self, method: str, path: str, body: dict | None = None,
                timeout: float | None = None) -> dict:
        """_req for the calls that answer with a JSON object; anything else is the other
        side's fault and is said as that, never an error of ours."""
        got = self._req(method, path, body, timeout)
        if not isinstance(got, dict):
            raise LinkError(502, f"{self.base} answered something that isn't a Phosphor "
                                 "Link's answer")
        return got

    def models(self) -> list[dict]:
        data = self._answer("GET", "/v1/models").get("data")
        return [m for m in data if isinstance(m, dict) and isinstance(m.get("id"), str)] \
            if isinstance(data, list) else []

    def load(self, model_id: str) -> str:
        got = self._answer("POST", "/v1/models/load", {"model": model_id}, timeout=960)
        return str(got.get("model") or model_id)


def b64_png(data: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(data).decode()
