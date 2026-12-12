#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# Build Phosphor as one AppImage: its own Python, Qt and Phosphor in a single file that
# runs on any x86_64 Linux from about 2016 on (glibc 2.17+), without installing anything.
#
#   scripts/build-appimage.sh [OUTPUT_FOLDER]      (default: dist/ in the source folder)
#
# What goes in: CPython from python-build-standalone (fetched with uv), Qt's essentials
# (PySide6-Essentials: Core, GUI, Widgets; not the 300 MB of add-ons Phosphor never
# uses), faster-whisper, Piper, pyte, numpy, gguf, segno, cryptography (update
# signatures), and Phosphor itself.
# What doesn't: llama.cpp, the Whisper model and the Piper voice. The AppImage fetches
# those on its first start (SET UP), so the file stays small and the engine can be
# updated without a new AppImage. Whisper runs on the processor in the AppImage; the
# full install (install.sh) adds the CUDA libraries for the graphics card.
#
# Needs: bash, curl, python3 (to fetch uv), about 3 GB of free space while it builds.
#
# It also writes Phosphor-VERSION-sources.tar next to the AppImage: Phosphor's source,
# the source packages of the GPL/LGPL Python parts inside (Piper with espeak-ng, pyte,
# PyAV), and SOURCES.txt naming the exact version and source of everything else. Publish
# it beside the AppImage: the GPL asks for it (docs/LICENSING.md).
#
# Offline or behind a proxy: PHOSPHOR_PYTHON_DIR=<an unpacked python-build-standalone
# cpython-3.12 folder> skips uv, APPIMAGETOOL=<appimagetool binary> skips its download,
# and APPIMAGE_RUNTIME=<runtime-x86_64 file> spares appimagetool fetching its runtime.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${1:-$SRC/dist}"
PY="3.12"
ARCH="x86_64"
TOOL_URL="https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$SRC/phosphor/__init__.py")"
WORK="$(mktemp -d -t phosphor-appimage.XXXXXX)"
trap 'rm -rf "$WORK"' EXIT
APPDIR="$WORK/Phosphor.AppDir"

say() { printf '\033[1;32m==>\033[0m %s\n' "$*"; }

say "Phosphor $VERSION: a relocatable Python $PY"
if [ -n "${PHOSPHOR_PYTHON_DIR:-}" ]; then
    PYSRC="$PHOSPHOR_PYTHON_DIR"
else
    python3 -m venv "$WORK/tools"
    "$WORK/tools/bin/pip" install --quiet uv
    # everything uv writes stays in the work folder (no python3.12 in your ~/.local/bin)
    UV_PYTHON_INSTALL_DIR="$WORK/pythons" UV_PYTHON_BIN_DIR="$WORK/bin" UV_CACHE_DIR="$WORK/cache" \
        "$WORK/tools/bin/uv" python install "$PY" >/dev/null
    PYSRC="$(ls -d "$WORK"/pythons/cpython-"$PY".*-linux-"$ARCH"-gnu | head -1)"
fi
mkdir -p "$APPDIR/usr"
cp -a "$PYSRC" "$APPDIR/usr/python"
PYBIN="$APPDIR/usr/python/bin/python3"
# this Python belongs to the AppImage alone, so pip may install into it
rm -f "$APPDIR/usr/python/lib/python$PY/EXTERNALLY-MANAGED"

say "Phosphor and what it needs"
export PIP_ROOT_USER_ACTION=ignore PIP_DISABLE_PIP_VERSION_CHECK=1
"$PYBIN" -m pip install --quiet --no-cache-dir --upgrade pip
"$PYBIN" -m pip install --quiet --no-cache-dir "PySide6-Essentials>=6.7" "pyte>=0.8.2" \
    "numpy>=1.26" "faster-whisper>=1.1" "piper-tts>=1.3" "gguf>=0.17" "segno>=1.6" "cryptography>=42"
"$PYBIN" -m pip install --quiet --no-cache-dir --no-deps "$SRC"
"$PYBIN" -I -c "import PySide6.QtWidgets, faster_whisper, piper, pyte, gguf, segno, cryptography, phosphor"

say "Trimming"
LIB="$APPDIR/usr/python/lib/python$PY"
rm -rf "$LIB/test" "$LIB/idlelib" "$LIB/tkinter" "$LIB/turtledemo" "$LIB/ensurepip" \
       "$APPDIR/usr/python/lib/libtcl"* "$APPDIR/usr/python/lib/libtk"* \
       "$APPDIR/usr/python/lib/tcl"* "$APPDIR/usr/python/lib/tk"* \
       "$APPDIR/usr/python/share" "$APPDIR/usr/python/include"
find "$APPDIR/usr/python" -name __pycache__ -prune -exec rm -rf {} +
# Qt's own development tools come with the wheel; Phosphor runs none of them
rm -rf "$LIB/site-packages/PySide6/"{assistant,designer,linguist,lrelease,lupdate,qmllint,qmlformat,qmlls,qmlsc,qsb,balsam,balsamui,svgtoqml}* 2>/dev/null || true
rm -rf "$LIB/site-packages/PySide6/include" "$LIB/site-packages/PySide6/typesystems" \
       "$LIB/site-packages/PySide6/glue" "$LIB/site-packages/PySide6/scripts" 2>/dev/null || true
"$PYBIN" -I -m compileall -q -j 0 "$LIB" >/dev/null 2>&1 || true

say "libxcb-cursor for Qt's X11 window"
# Qt 6.5+ needs libxcb-cursor to open a window on X11, and some Debian, Ubuntu and Mint
# installs lack it ("could not load the Qt platform plugin xcb"). It's small and MIT:
# it goes beside Qt's libraries, where the xcb plugin looks first ($ORIGIN).
QTLIB="$LIB/site-packages/PySide6/Qt/lib"
# (ls fails on the paths that don't exist here; with pipefail that alone stopped the
# 0.18.7 build, so the first path that exists is found without ls)
cursor=""
for c in /usr/lib/x86_64-linux-gnu/libxcb-cursor.so.0 /usr/lib64/libxcb-cursor.so.0 \
         /usr/lib/libxcb-cursor.so.0; do
    if [ -e "$c" ]; then cursor="$c"; break; fi
done
if [ -n "$cursor" ]; then
    cp -L "$cursor" "$QTLIB/libxcb-cursor.so.0"
    mkdir -p "$APPDIR/usr/share/doc/phosphor/licenses/libxcb-cursor"
    for c in /usr/share/doc/libxcb-cursor0/copyright /usr/share/licenses/xcb-util-cursor/COPYING; do
        if [ -f "$c" ]; then cp "$c" "$APPDIR/usr/share/doc/phosphor/licenses/libxcb-cursor/"; break; fi
    done
    echo "bundled $cursor"
else
    echo "libxcb-cursor isn't on this build machine: the AppImage will need the system's"
    echo "(install libxcb-cursor0 or xcb-util-cursor here and build again)"
fi

say "Licences, notices and the source package"
DOC="$APPDIR/usr/share/doc/phosphor"
mkdir -p "$DOC"
cp "$SRC/LICENSE" "$SRC/THIRD-PARTY.md" "$SRC/TRADEMARKS.md" "$DOC/"
cp -r "$SRC/licenses" "$DOC/licenses"
cp "$SRC/LICENSE" "$APPDIR/LICENSE"
SOURCES="$WORK/Phosphor-$VERSION-sources"
mkdir -p "$SOURCES"
# every package's own licence files, and SOURCES.txt: what is inside, exactly, and where
# its source is; then the source packages of the GPL/LGPL parts from PyPI
"$PYBIN" -I - "$DOC" "$SOURCES" "$VERSION" <<'PYEOF'
import importlib.metadata as md, json, shutil, sys, urllib.request
from pathlib import Path
doc, sources, version = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
lines = [f"Phosphor {version}: what is inside this AppImage and where its source is.",
         "Phosphor's own source: Phosphor-" + version + "-source.tar.gz in this archive.", ""]
for d in sorted(md.distributions(), key=lambda d: d.metadata["Name"].lower()):
    m = d.metadata
    name = m["Name"]
    lic = m.get("License-Expression") or (m.get("License") or "").split("\n")[0][:80] or \
        "; ".join(c.split("::")[-1].strip() for c in m.get_all("Classifier") or []
                  if c.startswith("License"))
    url = m.get("Home-page") or next((u.split(",", 1)[1].strip() for u in
                                      m.get_all("Project-URL") or []), "")
    lines.append(f"{name} {d.version}\n  licence: {lic}\n  source: {url}\n"
                 f"  pypi:   https://pypi.org/project/{name}/{d.version}/")
    for f in d.files or []:
        if any(k in f.name.upper() for k in ("LICEN", "COPYING", "NOTICE")):
            dest = doc / "licenses" / "python" / name / f.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copyfile(d.locate_file(f), dest)
            except OSError:
                pass
lines += ["", "Inside PySide6-Essentials: Qt 6 (LGPL-3.0). Source: https://download.qt.io/"
          "official_releases/qt/ (the version above), and PySide6's at "
          "https://download.qt.io/official_releases/QtForPython/pyside6/",
          "Inside av (PyAV): FFmpeg 9.0.1 built with --enable-version3, x264, x265 and the "
          "other libraries listed at https://github.com/pyav-org/pyav-ffmpeg (GPL-3.0 as "
          "built). Source: https://ffmpeg.org/releases/ and the build at that repository.",
          "Inside piper-tts: espeak-ng (GPL-3.0-or-later), in its source package here.",
          "CPython: https://www.python.org/downloads/source/ (python-build-standalone: "
          "https://github.com/astral-sh/python-build-standalone)",
          "", "Written offer: THIRD-PARTY.md, \"Source code for the GPL and LGPL parts\"."]
(doc / "SOURCES.txt").write_text("\n".join(lines) + "\n")
shutil.copyfile(doc / "SOURCES.txt", sources / "SOURCES.txt")
for spec in ("piper-tts", "pyte", "av"):
    try:
        ver = md.version(spec)
        info = json.load(urllib.request.urlopen(
            f"https://pypi.org/pypi/{spec}/{ver}/json", timeout=60))
        sd = next(u for u in info["urls"] if u["packagetype"] == "sdist")
        with urllib.request.urlopen(sd["url"], timeout=300) as r, \
                open(sources / sd["filename"], "wb") as out:
            shutil.copyfileobj(r, out)
        print(f"  source: {sd['filename']}")
    except Exception as exc:  # say so: the release needs it
        print(f"  WARNING: no source package for {spec}: {exc}", file=sys.stderr)
PYEOF
if git -C "$SRC" rev-parse --git-dir >/dev/null 2>&1; then
    git -C "$SRC" archive --format=tar.gz --prefix="phosphor-$VERSION/" \
        -o "$SOURCES/Phosphor-$VERSION-source.tar.gz" HEAD
else
    tar czf "$SOURCES/Phosphor-$VERSION-source.tar.gz" -C "$(dirname "$SRC")" \
        --exclude=.venv --exclude=build --exclude=dist --exclude=__pycache__ \
        --transform "s,^$(basename "$SRC"),phosphor-$VERSION," "$(basename "$SRC")"
fi

say "Launcher, menu entry and icon"
mkdir -p "$APPDIR/usr/share/phosphor"
cp "$SRC/scripts/get-llama.sh" "$APPDIR/usr/share/phosphor/"
cp "$SRC/config.example.toml" "$APPDIR/usr/share/phosphor/"
# Whisper small.en inside the AppImage (about 485 MB, MIT): the mic works from the first
# start, with no download. Fetched from Systran's faster-whisper repository on Hugging
# Face, each file checked against the SHA-256 the repository lists.
if [ "${PHOSPHOR_APPIMAGE_WHISPER:-small.en}" != none ]; then
    say "Whisper ${PHOSPHOR_APPIMAGE_WHISPER:-small.en}, built in"
    "$PYBIN" -I - "$SRC/scripts" "$APPDIR/usr/share/phosphor" \
        "${PHOSPHOR_APPIMAGE_WHISPER:-small.en}" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import offline_packs as op
name = sys.argv[3]
p = op.Pack(Path(sys.argv[2]))
p.hf(op.WHISPER[name], op.whisper_files(name), "whisper", "MIT")
if not (Path(sys.argv[2]) / "whisper" / name / "model.bin").is_file():
    sys.exit(f"Whisper {name} didn't arrive")
PY
fi
# the icons the welcome screen copies when you ask for a menu entry (/menu add)
cp "$SRC/data/phosphor.svg" "$SRC/data/phosphor-256.png" "$SRC/data/phosphor-48.png" \
    "$APPDIR/usr/share/phosphor/"
cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
# Phosphor's own Python, isolated from anything installed on this computer (-I).
HERE="$(dirname "$(readlink -f "$0")")"
export PHOSPHOR_SHARE="$HERE/usr/share/phosphor"
export PHOSPHOR_APPIMAGE="${APPIMAGE:-$HERE}"
unset PYTHONHOME PYTHONPATH PYTHONSTARTUP
exec "$HERE/usr/python/bin/python3" -I -m phosphor "$@"
EOF
chmod 755 "$APPDIR/AppRun"
cat > "$APPDIR/phosphor.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Phosphor
GenericName=Local AI voice assistant
Comment=Talk to AI models on your own computer (by Cate-Tech)
Exec=phosphor %F
Icon=phosphor
Categories=Utility;Development;
Terminal=false
StartupWMClass=phosphor
X-AppImage-Version=$VERSION
EOF
cp "$SRC/data/phosphor-256.png" "$APPDIR/phosphor.png"
ln -s phosphor.png "$APPDIR/.DirIcon"

say "Packing"
if [ -n "${APPIMAGETOOL:-}" ]; then
    cp "$APPIMAGETOOL" "$WORK/appimagetool"
else
    curl -fsSL -o "$WORK/appimagetool" "$TOOL_URL"
fi
chmod 755 "$WORK/appimagetool"
mkdir -p "$OUT"
TARGET="$OUT/Phosphor-$VERSION-$ARCH.AppImage"
# no FUSE needed to build (containers, CI): the tool unpacks itself and runs
RUNTIME=()
[ -n "${APPIMAGE_RUNTIME:-}" ] && RUNTIME=(--runtime-file "$APPIMAGE_RUNTIME")
APPIMAGE_EXTRACT_AND_RUN=1 ARCH="$ARCH" "$WORK/appimagetool" --no-appstream "${RUNTIME[@]}" \
    --comp zstd "$APPDIR" "$TARGET" >/dev/null 2>&1 \
  || APPIMAGE_EXTRACT_AND_RUN=1 ARCH="$ARCH" "$WORK/appimagetool" --no-appstream \
    "${RUNTIME[@]}" "$APPDIR" "$TARGET"
tar cf "$OUT/Phosphor-$VERSION-sources.tar" -C "$WORK" "Phosphor-$VERSION-sources"
( cd "$OUT" && sha256sum "$(basename "$TARGET")" "Phosphor-$VERSION-sources.tar" \
    > "$(basename "$TARGET").sha256" )
say "Done: $TARGET ($(du -h "$TARGET" | cut -f1)), and its sources: Phosphor-$VERSION-sources.tar ($(du -h "$OUT/Phosphor-$VERSION-sources.tar" | cut -f1))"
echo "    chmod +x $(basename "$TARGET") && ./$(basename "$TARGET")"
