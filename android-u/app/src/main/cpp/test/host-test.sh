#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Build Phosphor U's engine for this computer and run it on a real model:
#   android-u/app/src/main/cpp/test/host-test.sh MODEL.gguf [LLAMA_SRC]
# A small model with a thinking switch is best (Qwen3 1.7B). LLAMA_SRC: a llama.cpp
# checkout at the pinned commit, to build without fetching it.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
model="${1:?usage: host-test.sh MODEL.gguf [LLAMA_SRC]}"
build="${TMPDIR:-/tmp}/phosphor-u-host"
extra=()
[ -n "${2:-}" ] && extra+=("-DLLAMA_SRC=$2")
cmake -S "$here" -B "$build" -DCMAKE_BUILD_TYPE=Release "${extra[@]}" >/dev/null
cmake --build "$build" --target u_host_test -j"$(nproc)" >/dev/null
"$build/u_host_test" "$model"
