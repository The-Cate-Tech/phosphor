#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# Build the one self-contained folder the RPM carries (docs/DECISIONS.md, "The RPM"):
#   DEST/bin/phosphor     the launcher
#   DEST/python/          CPython, Qt (PySide6-Essentials), faster-whisper, Piper and the rest, and
#                         Phosphor itself
#   DEST/share/           what Phosphor reads beside itself: get-llama.sh, config.example.toml, icons
#   DEST/doc/             licences and notices
#
#   scripts/build-bundle.sh DEST          DEST must not exist yet
#
# Works offline from vendor/ (scripts/fetch-vendor.sh fills it). Needs bash, python3 and tar.
# Not inside: llama.cpp, Whisper models and voices. Phosphor fetches those on its first start
# (SET UP), as the AppImage does, so the package stays small and the engine updates on its own.
set -euo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
. "$SRC/scripts/pins.sh"
[ $# -eq 1 ] || die "usage: scripts/build-bundle.sh DEST"
[ ! -e "$1" ] || die "$1 already exists; give a new folder"
V="$SRC/vendor"
[ -d "$V/wheels" ] || die "vendor/ is missing: run scripts/fetch-vendor.sh first"
mkdir -p "$1"; D="$(cd "$1" && pwd)"

say "Phosphor $(app_version "$SRC"): CPython $PY_FULL"
echo "$PBS_SHA_INSTALL  $V/$PY_INSTALL" | sha256sum -c --quiet -
tar xzf "$V/$PY_INSTALL" -C "$D"
PYBIN="$D/python/bin/python3"
LIB="$D/python/lib/python$PY"
SP="$LIB/site-packages"
rm -f "$LIB/EXTERNALLY-MANAGED"   # this Python belongs to Phosphor alone

say "Python packages (hash-checked again) and Phosphor"
PIP_ROOT_USER_ACTION=ignore "$PYBIN" -I -m pip install --quiet --no-cache-dir --disable-pip-version-check \
    --break-system-packages --no-compile --no-index --find-links "$V/wheels" --no-deps --require-hashes \
    -r "$SRC/packaging/bundle-requirements.txt"
# Phosphor itself, with its fonts, manual and release key (package data lives in the folder)
cp -r "$SRC/phosphor" "$SP/"
find "$SP/phosphor" -name __pycache__ -prune -exec rm -rf {} +
got_qt="$("$PYBIN" -I -c 'from PySide6.QtCore import qVersion; print(qVersion())')"
[ "$got_qt" = "$QT_VERSION" ] || die "PySide6 brought Qt $got_qt, scripts/pins.sh says $QT_VERSION"

say "Removing what Phosphor never loads"
rm -rf "$LIB/test" "$LIB/idlelib" "$LIB/tkinter" "$LIB/turtledemo" "$LIB/ensurepip" \
       "$D/python/lib/libtcl"* "$D/python/lib/libtk"* "$D/python/lib/tcl"* "$D/python/lib/tk"* \
       "$D/python/lib/itcl"* "$D/python/lib/thread"* "$D/python/share" "$D/python/include" \
       "$LIB/lib-dynload/_tkinter"*
rm -rf "$SP/pip" "$SP"/pip-*.dist-info "$D/python/bin/pip"* "$D/python/bin/idle"* "$D/python/bin/pydoc"* \
       "$D/python/bin/2to3"* "$D/python/bin/python3-config" "$D/python/bin/python$PY-config"
# Qt's development tools come with the wheel; Phosphor runs none of them
rm -rf "$SP/PySide6/"{assistant,designer,linguist,lrelease,lupdate,qmllint,qmlformat,qmlls,qmlsc,qsb,balsam,balsamui,svgtoqml}* \
       "$SP/PySide6/include" "$SP/PySide6/typesystems" "$SP/PySide6/glue" "$SP/PySide6/scripts" 2>/dev/null || true

# Only the Qt that a desktop widgets app uses. The wheel also carries QML, Quick, SQL drivers for
# Oracle/MySQL/Firebird, Designer and more: each of those would pull system libraries into the
# RPM's Requires for nothing (docs/PACKAGING.md, "What the RPM needs from the system").
QT="$SP/PySide6/Qt"
KEEP_LIBS="Core Gui Widgets DBus Network OpenGL Svg XcbQpa WaylandClient WlShellIntegration Concurrent"
for f in "$QT"/lib/libQt6*.so*; do
    m="$(basename "$f" | sed -E 's/^libQt6([A-Za-z0-9]+)\.so.*/\1/')"
    case " $KEEP_LIBS " in *" $m "*) ;; *) rm -f "$f" ;; esac
done
for m in "$SP"/PySide6/Qt*.abi3.so "$SP"/PySide6/Qt*.pyi; do
    n="$(basename "$m")"; n="${n%%.*}"; n="${n#Qt}"
    case " $KEEP_LIBS " in *" $n "*) ;; *) rm -f "$m" ;; esac
done
rm -f "$SP"/PySide6/libpyside6qml.*
# piper-tts's old module name, kept by Piper only as an alias until 2.0; Phosphor imports piper_tts
rm -rf "$SP/piper"
rm -rf "$QT/qml" "$QT/libexec" "$QT/metatypes" "$SP/PySide6/doc" "$SP/PySide6/support/deploy"* \
       "$QT"/plugins/{designer,egldeviceintegrations,printsupport,qmltooling,sqldrivers,vectorimageformats,wayland-graphics-integration-server} \
       "$QT/plugins/platforms/"lib{qeglfs,qlinuxfb,qminimalegl,qvnc,qvkkhrdisplay}.so \
       "$QT/plugins/platformthemes/"libqgtk3.so \
       "$QT/plugins/platforminputcontexts/"libqtvirtualkeyboardplugin.so \
       "$QT/plugins/imageformats/"libqpdf.so \
       "$LIB/lib-dynload/"_crypt.*
# translations: Qt's own dialogs only
find "$QT/translations" -type f ! -name 'qtbase_*' -delete 2>/dev/null || true
# Whatever still asks for a library that isn't here and isn't a plain system one goes too, or it
# would fail to load at the worst moment. The list it prints is reviewed in docs/PACKAGING.md.
find "$D/python" -name __pycache__ -prune -exec rm -rf {} +

say "What Phosphor reads beside itself"
mkdir -p "$D/share" "$D/bin"
cp "$SRC/scripts/get-llama.sh" "$SRC/config.example.toml" "$SRC/data/phosphor.svg" \
   "$SRC/data/phosphor-256.png" "$SRC/data/phosphor-48.png" "$D/share/"
chmod 755 "$D/share/get-llama.sh"

say "Licences and notices"
mkdir -p "$D/doc"
cp -r "$SRC/licenses" "$D/doc/licenses"
cp "$SRC/LICENSE" "$SRC/THIRD-PARTY.md" "$SRC/TRADEMARKS.md" "$D/doc/"
"$PYBIN" -I - "$SP" "$D/doc/python-packages" <<'PY'
# every bundled package's own licence files, under its name
import pathlib, shutil, sys
sp, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
for dist in sorted(sp.glob("*.dist-info")):
    name = dist.name.rsplit("-", 1)[0]
    for f in list(dist.glob("LICEN[CS]E*")) + list(dist.glob("COPYING*")) + list(dist.glob("NOTICE*")) \
            + list((dist / "licenses").rglob("*") if (dist / "licenses").is_dir() else []):
        if f.is_file():
            dest = out / name / f.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, dest)
PY
cp "$D/python/lib/python$PY/LICENSE.txt" "$D/doc/licenses/Python-$PY_FULL.txt" 2>/dev/null || true
# SOURCES.txt: what is inside, exactly, and where each part's source is
"$PYBIN" -I - "$SP" "$D/doc/SOURCES.txt" "$(app_version)" "$PY_FULL" "$PBS_RELEASE" <<'PY'
import importlib.metadata as md, sys
sp, out, version, py, pbs = sys.argv[1:6]
lines = [f"Phosphor {version} (the phosphor-local-ai RPM): what is inside and where its source is.",
         "", f"Phosphor itself: https://github.com/The-Cate-Tech/phosphor/tree/v{version}",
         f"The source of everything below, with the source packages of the GPL and LGPL parts beside the",
         f"binaries: phosphor-{version}-vendored.tar on https://github.com/The-Cate-Tech/phosphor/releases/tag/v{version}",
         "(vendor/sources/ inside it)", ""]
for d in sorted(md.distributions(path=[sp]), key=lambda d: d.metadata["Name"].lower()):
    m = d.metadata
    lic = m.get("License-Expression") or (m.get("License") or "").split("\n")[0][:80] or "; ".join(
        c.split("::")[-1].strip() for c in m.get_all("Classifier") or [] if c.startswith("License"))
    lines.append(f"{m['Name']} {d.version}\n  licence: {lic}\n  pypi:    https://pypi.org/project/{m['Name']}/{d.version}/")
lines += ["", "Inside PySide6-Essentials: Qt 6 (LGPL-3.0). Source: https://download.qt.io/official_releases/qt/",
          "  and PySide6's at https://download.qt.io/official_releases/QtForPython/pyside6/",
          "Inside av (PyAV): FFmpeg built with --enable-version3, x264, x265 and the libraries listed at",
          "  https://github.com/pyav-org/pyav-ffmpeg (GPL-3.0 as built). Source: https://ffmpeg.org/releases/",
          "Inside piper-tts: espeak-ng (GPL-3.0-or-later), in piper-tts's source package.",
          f"CPython {py}: https://www.python.org/downloads/source/, built by python-build-standalone {pbs}:",
          "  https://github.com/astral-sh/python-build-standalone",
          "", "Written offer: THIRD-PARTY.md, \"Source code for the GPL and LGPL parts\"."]
pathlib = __import__("pathlib")
pathlib.Path(out).write_text("\n".join(lines) + "\n")
PY
[ -d "$SRC/vendor/sources" ] && cp "$SRC/vendor/sources/bundle-sources.txt" "$D/doc/"

cat > "$D/bin/phosphor" <<'SH'
#!/bin/sh
# Phosphor with its own Python, isolated from what this computer has installed (-I).
HERE="$(dirname "$(dirname "$(readlink -f "$0")")")"
export PHOSPHOR_SHARE="$HERE/share"
export PHOSPHOR_PACKAGE=rpm
export PHOSPHOR_DESKTOP_ID=io.github.the_cate_tech.Phosphor
unset PYTHONHOME PYTHONPATH PYTHONSTARTUP
exec "$HERE/python/bin/python3" -I -m phosphor "$@"
SH
chmod 755 "$D/bin/phosphor"
# unchecked-hash: the folder is read-only once installed, so Python must never want to rewrite these
"$PYBIN" -I -m compileall -q -f -j 0 --invalidation-mode unchecked-hash -s "$D" -p /phosphor \
    "$LIB" >/dev/null

say "Does it start?"
"$D/bin/phosphor" --version
QT_QPA_PLATFORM=offscreen "$PYBIN" -I -c "import PySide6.QtWidgets, faster_whisper, piper_tts, pyte, gguf, segno, cryptography, numpy; import phosphor.ui.window, phosphor.manual; print('imports: ok')"
say "Bundle ready: $D ($(du -sh "$D" | cut -f1))"
