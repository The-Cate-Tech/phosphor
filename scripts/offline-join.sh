#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# Join the pieces of files too big for one offline part (NAME.000, NAME.001 ...) and check
# every file of the offline packs against MANIFEST-*.tsv's SHA-256.
#   scripts/offline-join.sh [OFFLINE_DIR]     (default: offline/ beside this script's folder)
# install.sh runs this; you can too, to check a set of packs before carrying it somewhere.
set -euo pipefail
OFF="${1:-$(cd "$(dirname "$0")/.." && pwd)/offline}"
[ -d "$OFF" ] || { echo "no offline packs in $OFF"; exit 2; }
while IFS= read -r first; do
    whole="${first%.000}"
    n=$(ls "$whole".[0-9][0-9][0-9] | wc -l)
    echo "  joining $(basename "$whole") from $n pieces"
    cat "$whole".[0-9][0-9][0-9] > "$whole.joining"
    mv "$whole.joining" "$whole"
    rm -f "$whole".[0-9][0-9][0-9]
done < <(find "$OFF" -name '*.000' -type f | sort)
bad=0 checked=0 missing=0
for m in "$OFF"/MANIFEST-*.tsv; do
    [ -f "$m" ] || continue
    while IFS=$'\t' read -r file _bytes sha _src _lic; do
        [ "$file" = file ] && continue
        if [ ! -f "$OFF/$file" ]; then
            missing=$((missing + 1)); continue  # moved into place by an earlier install
        fi
        checked=$((checked + 1))
        if [ "$(sha256sum "$OFF/$file" | cut -d' ' -f1)" != "$sha" ]; then
            echo "  DAMAGED: $file (doesn't match $(basename "$m"))"; bad=1
        fi
    done < "$m"
done
if [ "$bad" != 0 ]; then
    echo "Some files are damaged: extract the part that holds them again."
    exit 1
fi
[ "$missing" -gt 0 ] && more=", $missing already installed" || more=""
echo "  $checked files checked$more"
