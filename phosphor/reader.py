# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""/read: hand the model a local file to talk about. Nothing leaves the machine.

Plain text and code are read directly; PDFs through `pdftotext` (poppler-utils);
Word (.docx) and LibreOffice (.odt) documents by unzipping their XML, so no extra
Python packages are needed.
"""

from __future__ import annotations

import html
import re
import shutil
import subprocess
import zipfile
from dataclasses import dataclass
from pathlib import Path

MAX_FILE_BYTES = 50 * 1024 * 1024


class ReadError(Exception):
    pass


@dataclass
class Document:
    name: str
    path: str
    text: str
    words: int
    truncated: bool
    total_chars: int

    @property
    def approx_tokens(self) -> int:
        return approx_tokens(self.text)


def approx_tokens(text: str) -> int:
    """About 3.6 characters per token for English prose (code is a bit denser)."""
    return int(len(text) / 3.6) + 1 if text else 0


def _xml_text(xml: str, para_end: str) -> str:
    xml = re.sub(rf"</{para_end}>", "\n", xml)
    xml = re.sub(r"<[^>]+>", "", xml)
    return html.unescape(xml)


def _from_zip(path: Path, member: str, para_end: str) -> str:
    try:
        with zipfile.ZipFile(path) as z:
            return _xml_text(z.read(member).decode("utf-8", "replace"), para_end)
    except (zipfile.BadZipFile, KeyError) as exc:
        raise ReadError(f"{path.name} doesn't look like a valid document ({exc}).") from exc


def _from_pdf(path: Path) -> str:
    exe = shutil.which("pdftotext")
    if not exe:
        raise ReadError("Reading PDFs needs pdftotext. On Rocky or Fedora: "
                        "sudo dnf install poppler-utils")
    try:
        out = subprocess.run([exe, "-layout", "-enc", "UTF-8", str(path), "-"],
                             capture_output=True, timeout=90, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as exc:
        raise ReadError("pdftotext took too long on that PDF.") from exc
    if out.returncode != 0:
        raise ReadError("pdftotext could not read it: "
                        + out.stderr.decode("utf-8", "replace").strip()[:200])
    text = out.stdout.decode("utf-8", "replace")
    if not text.strip():
        raise ReadError("That PDF has no text layer (it is probably scanned images).")
    return text


def read_document(path: str, max_chars: int = 12000) -> Document:
    p = Path(path.strip().strip("'\"")).expanduser()
    if not p.exists():
        raise ReadError(f"No such file: {p}")
    if p.is_dir():
        raise ReadError(f"{p} is a folder. Give me a file inside it.")
    if p.stat().st_size > MAX_FILE_BYTES:
        raise ReadError(f"{p.name} is over {MAX_FILE_BYTES // 1024 // 1024} MB.")
    suffix = p.suffix.lower()
    if suffix == ".pdf":
        text = _from_pdf(p)
    elif suffix == ".docx":
        text = _from_zip(p, "word/document.xml", "w:p")
    elif suffix == ".odt":
        text = _from_zip(p, "content.xml", "text:p")
    else:
        raw = p.read_bytes()[: 8 * 1024 * 1024]
        if b"\0" in raw[:8192]:
            raise ReadError(f"{p.name} looks like a binary file, not text.")
        text = raw.decode("utf-8", "replace")
        if suffix in (".html", ".htm"):
            from .tools import html_to_text
            text = html_to_text(text)[1]
    text = re.sub(r"[ \t]+\n", "\n", text.replace("\r\n", "\n"))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        raise ReadError(f"{p.name} is empty.")
    total = len(text)
    truncated = total > max_chars
    if truncated:
        cut = text.rfind("\n", 0, max_chars)
        text = text[: cut if cut > max_chars * 0.7 else max_chars]
    return Document(name=p.name, path=str(p), text=text, words=len(text.split()),
                    truncated=truncated, total_chars=total)
