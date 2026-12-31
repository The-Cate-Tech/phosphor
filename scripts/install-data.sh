#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# The menu entry, store listing, icons and manual page, the same in every package:
#   scripts/install-data.sh SHARE_FOLDER      (for example /usr/share)
set -euo pipefail
[ $# -eq 1 ] || { echo "usage: scripts/install-data.sh SHARE_FOLDER" >&2; exit 2; }
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ID="io.github.the_cate_tech.Phosphor"
install -Dm644 "$SRC/data/$ID.desktop" "$1/applications/$ID.desktop"
install -Dm644 "$SRC/data/$ID.metainfo.xml" "$1/metainfo/$ID.metainfo.xml"
install -Dm644 "$SRC/data/phosphor.svg" "$1/icons/hicolor/scalable/apps/$ID.svg"
install -Dm644 "$SRC/data/phosphor.1" "$1/man/man1/phosphor.1"
for s in 16 24 32 48 64 128 256 512; do
    install -Dm644 "$SRC/data/icons/phosphor-$s.png" "$1/icons/hicolor/${s}x${s}/apps/$ID.png"
done
