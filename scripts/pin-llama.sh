#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# Maintainer's tool: download every file of the PINNED llama.cpp release that
# get-llama.sh can choose, and write their SHA-256 into get-llama.sh (pinned_sums).
# Run it after changing PINNED= there; tests/test_get_llama.py fails until it's done.
#
#   scripts/pin-llama.sh [folder]     the folder keeps the downloads (about 2.7 GB), so a
#                                     second run on another connection can be compared
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
S=scripts/get-llama.sh
TAG="$(sed -n 's/^PINNED="\([^"]*\)".*/\1/p' "$S")"
DIR="${1:-$(mktemp -d)}"
BASE="https://github.com/ggml-org/llama.cpp/releases/download/$TAG"
OUT="$(mktemp)"
mkdir -p "$DIR"
for arch in x64 arm64; do
    for kind in "" vulkan- rocm-10.0- cuda-13.5- cuda-12.8-; do
        for pre in llama cudart-llama; do
            case "$pre:$kind" in cudart-llama:cuda-*|llama:*) ;; *) continue ;; esac
            name="$pre-$TAG-bin-ubuntu-$kind$arch.tar.gz"
            # a kind this release doesn't have is skipped, and listed so that's visible
            code="$(curl --proto '=https' -sIL -o /dev/null -w '%{http_code}' --max-time 60 "$BASE/$name")"
            if [ "$code" = 404 ]; then echo "not in $TAG: $name"; continue; fi
            curl --proto '=https' --tlsv1.2 -fsSL --retry 3 -C - -o "$DIR/$name" "$BASE/$name" \
                || curl --proto '=https' --tlsv1.2 -fsSL --retry 3 -o "$DIR/$name" "$BASE/$name"
            gzip -t "$DIR/$name"
            (cd "$DIR" && sha256sum "$name") | tee -a "$OUT"
        done
    done
done
python3 - "$S" "$OUT" <<'PY'
import pathlib, re, sys
p = pathlib.Path(sys.argv[1]); s = p.read_text()
sums = pathlib.Path(sys.argv[2]).read_text().strip()
new, n = re.subn(r"(?s)(cat <<'SUMS'\n).*?(\nSUMS\n)", lambda m: m[1] + sums + m[2], s, count=1)
if n != 1:
    sys.exit("no pinned_sums block in get-llama.sh")
p.write_text(new)
PY
echo "wrote $(wc -l < "$OUT") checksums for $TAG into $S"
