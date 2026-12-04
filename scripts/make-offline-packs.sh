#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# Build Phosphor's offline packs on a computer that is online, once. The result is a
# folder of phosphor-<version>-offline-*.tar parts (each under 2 GB) to keep, copy to a USB
# disk, or carry to a computer with no internet; there, unpack them beside the release and
# run ./install.sh: nothing is downloaded.
#
#   scripts/make-offline-packs.sh [OUT] [PACK ...]
#     OUT    where the parts go (default: ~/Phosphor/offline-packs)
#     PACK   wheels core whisper engines starter pictures (default: all of them, ~40 GB)
#
# Every file is checked against its publisher's SHA-256. A run that stops (network,
# Ctrl+C) picks up where it was: finished downloads are kept and checked, not fetched again.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$HOME/Phosphor/offline-packs}"
shift || true
PACKS=("$@")
[ ${#PACKS[@]} -gt 0 ] || PACKS=(wheels core whisper engines starter pictures)
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$HERE/phosphor/__init__.py")"
PY="${PHOSPHOR_PYTHON:-}"
for c in "$HOME/.local/share/phosphor/venv/bin/python" python3.12 python3.13 python3; do
    [ -n "$PY" ] && break
    command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 11))' && PY="$c"
done
[ -n "$PY" ] || { echo "needs Python 3.11 or newer"; exit 2; }
mkdir -p "$OUT/.staging"
need=$(( 45 * 1024 * 1024 ))  # KB: the largest pack (16 GB) twice, plus the rest
free=$(df -Pk "$OUT" | awk 'NR==2 {print $4}')
if [ "$free" -lt "$need" ] && [ ${#PACKS[@]} -ge 6 ]; then
    echo "warning: $(( free / 1024 / 1024 )) GB free in $OUT; all packs need about 60 GB while"
    echo "they are built (40 GB when done). Name fewer packs, or another OUT."
fi
for p in "${PACKS[@]}"; do
    echo "== $p"
    if ls "$OUT"/phosphor-"$VERSION"-offline-"$p"-*.tar >/dev/null 2>&1; then
        echo "   already made: $(ls "$OUT"/phosphor-"$VERSION"-offline-"$p"-*.tar | wc -l) parts"
        continue
    fi
    "$PY" "$HERE/scripts/offline_packs.py" fetch "$p" "$OUT/.staging/$p"
    "$PY" "$HERE/scripts/offline_packs.py" parts "$OUT/.staging/$p" "$OUT" "$p" "$VERSION"
    rm -rf "${OUT:?}/.staging/$p"
done
rmdir "$OUT/.staging" 2>/dev/null || true
cp -f "$HERE/scripts/offline-join.sh" "$OUT/" 2>/dev/null || true
( cd "$OUT" && sha256sum phosphor-"$VERSION"-offline-*.tar > "SHA256SUMS-offline-$VERSION" )
echo
echo "Done: $(ls "$OUT"/phosphor-"$VERSION"-offline-*.tar | wc -l) parts, $(du -sh "$OUT" | cut -f1) in $OUT"
echo "On the offline computer, in the folder with phosphor-$VERSION.tar.gz and these parts:"
echo "  sha256sum -c SHA256SUMS-offline-$VERSION && tar xzf phosphor-$VERSION.tar.gz && \\"
echo "  for f in phosphor-$VERSION-offline-*.tar; do tar xf \"\$f\"; done && cd phosphor-$VERSION && ./install.sh"
