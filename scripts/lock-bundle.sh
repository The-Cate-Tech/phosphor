#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# Write packaging/bundle-requirements.txt again: the newest versions of what Phosphor needs, and
# everything they need, each with its SHA-256. Read the licence of anything new before committing.
set -euo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
. "$SRC/scripts/pins.sh"
W="$(mktemp -d)"; trap 'rm -rf "$W"' EXIT
python3 -m pip download --quiet --disable-pip-version-check --only-binary=:all: \
    --python-version "$PY" --implementation cp --abi cp312 --abi abi3 --abi none \
    --platform manylinux_2_34_x86_64 --platform manylinux_2_28_x86_64 --platform manylinux_2_17_x86_64 \
    --platform manylinux2014_x86_64 --platform any -d "$W" \
    "PySide6-Essentials==$QT_VERSION" "pyte>=0.8.2" "numpy>=1.26" "faster-whisper>=1.1" \
    "piper-tts>=1.3" "gguf>=0.17" "segno>=1.6" "cryptography>=42"
python3 - "$W" "$SRC/packaging/bundle-requirements.txt" <<'PY'
import hashlib, pathlib, sys
head = [l for l in pathlib.Path(sys.argv[2]).read_text().splitlines() if l.startswith("#")]
out = head[:]
for w in sorted(pathlib.Path(sys.argv[1]).glob("*.whl"), key=lambda p: p.name.lower()):
    name, ver = w.name.split("-")[:2]
    out.append(f"{name.replace('_', '-')}=={ver} \\\n    --hash=sha256:{hashlib.sha256(w.read_bytes()).hexdigest()}")
pathlib.Path(sys.argv[2]).write_text("\n".join(out) + "\n")
PY
python3 "$SRC/scripts/lock-sources.py" >/dev/null
say "packaging/bundle-requirements.txt and bundle-sources.txt written; git diff shows what changed"
