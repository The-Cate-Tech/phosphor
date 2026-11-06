#!/usr/bin/env bash
# Build Phosphor as one AppImage: its own Python, Qt and Phosphor in a single file that
# runs on any x86_64 Linux from about 2016 on (glibc 2.17+), without installing anything.
#
#   scripts/build-appimage.sh [OUTPUT_FOLDER]      (default: dist/ in the source folder)
#
# What goes in: CPython from python-build-standalone (fetched with uv), Qt's essentials
# (PySide6-Essentials: Core, GUI, Widgets; not the 300 MB of add-ons Phosphor never
# uses), faster-whisper, Piper, pyte, numpy, gguf, segno, and Phosphor itself.
# What doesn't: llama.cpp, the Whisper model and the Piper voice. The AppImage fetches
# those on its first start (SET UP), so the file stays small and the engine can be
# updated without a new AppImage. Whisper runs on the processor in the AppImage; the
# full install (install.sh) adds the CUDA libraries for the graphics card.
#
# Needs: bash, curl, python3 (to fetch uv), about 3 GB of free space while it builds.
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
python3 -m venv "$WORK/tools"
"$WORK/tools/bin/pip" install --quiet uv
# everything uv writes stays in the work folder (no python3.12 in your ~/.local/bin)
UV_PYTHON_INSTALL_DIR="$WORK/pythons" UV_PYTHON_BIN_DIR="$WORK/bin" UV_CACHE_DIR="$WORK/cache" \
    "$WORK/tools/bin/uv" python install "$PY" >/dev/null
PYSRC="$(ls -d "$WORK"/pythons/cpython-"$PY".*-linux-"$ARCH"-gnu | head -1)"
mkdir -p "$APPDIR/usr"
cp -a "$PYSRC" "$APPDIR/usr/python"
PYBIN="$APPDIR/usr/python/bin/python3"
# this Python belongs to the AppImage alone, so pip may install into it
rm -f "$APPDIR/usr/python/lib/python$PY/EXTERNALLY-MANAGED"

say "Phosphor and what it needs"
export PIP_ROOT_USER_ACTION=ignore PIP_DISABLE_PIP_VERSION_CHECK=1
"$PYBIN" -m pip install --quiet --no-cache-dir --upgrade pip
"$PYBIN" -m pip install --quiet --no-cache-dir "PySide6-Essentials>=6.7" "pyte>=0.8.2" \
    "numpy>=1.26" "faster-whisper>=1.1" "piper-tts>=1.3" "gguf>=0.17" "segno>=1.6"
"$PYBIN" -m pip install --quiet --no-cache-dir --no-deps "$SRC"
"$PYBIN" -I -c "import PySide6.QtWidgets, faster_whisper, piper, pyte, gguf, segno, phosphor"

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

say "Launcher, menu entry and icon"
mkdir -p "$APPDIR/usr/share/phosphor"
cp "$SRC/scripts/get-llama.sh" "$APPDIR/usr/share/phosphor/"
cp "$SRC/config.example.toml" "$APPDIR/usr/share/phosphor/"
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
curl -fsSL -o "$WORK/appimagetool" "$TOOL_URL"
chmod 755 "$WORK/appimagetool"
mkdir -p "$OUT"
TARGET="$OUT/Phosphor-$VERSION-$ARCH.AppImage"
# no FUSE needed to build (containers, CI): the tool unpacks itself and runs
APPIMAGE_EXTRACT_AND_RUN=1 ARCH="$ARCH" "$WORK/appimagetool" --no-appstream \
    --comp zstd "$APPDIR" "$TARGET" >/dev/null 2>&1 \
  || APPIMAGE_EXTRACT_AND_RUN=1 ARCH="$ARCH" "$WORK/appimagetool" --no-appstream \
    "$APPDIR" "$TARGET"
( cd "$OUT" && sha256sum "$(basename "$TARGET")" > "$(basename "$TARGET").sha256" )
say "Done: $TARGET ($(du -h "$TARGET" | cut -f1))"
echo "    chmod +x $(basename "$TARGET") && ./$(basename "$TARGET")"
