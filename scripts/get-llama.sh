#!/usr/bin/env bash
# Fetch a prebuilt llama.cpp (llama-server) into Phosphor's data folder, the build
# that suits this machine. install.sh runs this; run it again any time to switch.
#
#   scripts/get-llama.sh            pick for this machine (see below)
#   scripts/get-llama.sh vulkan     any GPU: NVIDIA, AMD, Intel, integrated (small download)
#   scripts/get-llama.sh cuda       NVIDIA, fastest there (about 600 MB with its runtime)
#   scripts/get-llama.sh rocm       AMD Radeon with ROCm support (opt-in, see docs/HARDWARE.md)
#   scripts/get-llama.sh cpu        no GPU at all
#
# auto: NVIDIA with driver 570 or newer -> cuda (13.4 for driver 580+ and RTX 20 or newer,
# 12.8 for older cards or drivers); anything else with Vulkan -> vulkan; otherwise cpu.
# If the chosen build will not start here, the CPU build is used.
#
# Environment: PHOSPHOR_LLAMA_TAG  which release: a tag like b12017, "latest" (the newest
#                                  llama.cpp release), or "pinned" (the one Phosphor was
#                                  tested with). Unset: the one you chose last (/llama
#                                  update or use), else pinned. A choice is remembered.
#              PHOSPHOR_DATA (default ~/.local/share/phosphor),
#              PHOSPHOR_LLAMA_DRYRUN=1 (only print which build would be fetched),
#              PHOSPHOR_LLAMA_NOFALLBACK=1 (an update: never fall back to the CPU build)
# The build in use and the one before it are kept, so going back is instant.
set -euo pipefail

PINNED="b12017"  # tested with this Phosphor
DATA="${PHOSPHOR_DATA:-${XDG_DATA_HOME:-$HOME/.local/share}/phosphor}"
WANT="${1:-auto}"
ROOT="$DATA/llama.cpp"
CHOSEN="$ROOT/chosen-tag"

say() { printf '  %s\n' "$*"; }

latest_tag() {  # the newest release, from where github.com/.../releases/latest redirects
    local url=""
    if command -v curl >/dev/null; then
        url="$(curl -fsSIL -o /dev/null -w '%{url_effective}' --max-time 30 \
            https://github.com/ggml-org/llama.cpp/releases/latest)" || return 1
    else
        url="$(wget -q -S --spider --max-redirect=5 --timeout=30 \
            https://github.com/ggml-org/llama.cpp/releases/latest 2>&1 \
            | awk '/^ *Location: /{l=$2} END{print l}')" || return 1
    fi
    url="${url%/}"
    local tag="${url##*/}"
    [[ "$tag" =~ ^[bv][0-9][0-9.]*$ ]] || return 1
    echo "$tag"
}

ASKED="${PHOSPHOR_LLAMA_TAG:-}"
case "$ASKED" in
    latest)
        TAG="$(latest_tag)" || { echo "could not find out which llama.cpp release is the newest (no connection to github.com?)"; exit 3; }
        say "the newest llama.cpp release is $TAG" ;;
    pinned) TAG="$PINNED" ;;
    "") TAG="$( [ -s "$CHOSEN" ] && tr -d '[:space:]' < "$CHOSEN" || echo "$PINNED")" ;;
    *) TAG="$ASKED" ;;
esac
BASE="https://github.com/ggml-org/llama.cpp/releases/download/$TAG"
PREV="$(readlink -f "$ROOT/current" 2>/dev/null || true)"

case "$(uname -m)" in
    x86_64) ARCH=x64 ;;
    aarch64|arm64) ARCH=arm64 ;;
    *) echo "llama.cpp has no prebuilt Linux build for $(uname -m); build it from source"; exit 1 ;;
esac

nvidia_min_cap() {  # lowest compute capability among the NVIDIA cards, x10 (75 = 7.5)
    nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>/dev/null \
        | tr -d ' .' | sort -n | head -1 | tr -dc '0-9' || true
}
nvidia_driver() {  # major version, or 0
    command -v nvidia-smi >/dev/null || { echo 0; return; }
    nvidia-smi --query-gpu=driver_version --format=csv,noheader 2>/dev/null \
        | head -1 | cut -d. -f1 | tr -dc '0-9' || echo 0
}
have_vulkan() { ldconfig -p 2>/dev/null | grep -q 'libvulkan\.so\.1' || ls /usr/lib*/libvulkan.so.1 /usr/lib/*/libvulkan.so.1 >/dev/null 2>&1; }

choose() {
    local drv cap
    drv="$(nvidia_driver)"; drv="${drv:-0}"
    cap="$(nvidia_min_cap)"; cap="${cap:-75}"
    # CUDA 13 dropped Maxwell, Pascal and Volta (below compute 7.5): those cards get 12.8
    if [ "$cap" -lt 75 ] && [ "$drv" -ge 580 ]; then drv=579; fi
    case "$WANT" in
        cuda)
            if [ "$drv" -ge 580 ]; then echo cuda-13.4
            elif [ "$drv" -ge 570 ] && [ "$ARCH" = x64 ]; then echo cuda-12.8
            else echo "cuda wanted, but the NVIDIA driver is ${drv:-missing} (570+ needed); using vulkan" >&2; echo vulkan
            fi ;;
        vulkan|rocm|cpu) echo "$WANT" ;;
        auto)
            if [ "$drv" -ge 580 ]; then echo cuda-13.4
            elif [ "$drv" -ge 570 ] && [ "$ARCH" = x64 ]; then echo cuda-12.8
            elif have_vulkan; then echo vulkan
            else echo cpu
            fi ;;
        *) echo "unknown build '$WANT' (auto, cuda, vulkan, rocm or cpu)" >&2; exit 2 ;;
    esac
}

asset() {  # backend -> archive name
    case "$1" in
        cpu) echo "llama-$TAG-bin-ubuntu-$ARCH.tar.gz" ;;
        vulkan) echo "llama-$TAG-bin-ubuntu-vulkan-$ARCH.tar.gz" ;;
        rocm) echo "llama-$TAG-bin-ubuntu-rocm-10.0-$ARCH.tar.gz" ;;
        cuda-*) echo "llama-$TAG-bin-ubuntu-$1-$ARCH.tar.gz" ;;
    esac
}

fetch() {  # url dest
    if command -v curl >/dev/null; then
        curl -fL --retry 3 --progress-bar -o "$2" "$1"
    else
        wget -q --show-progress -O "$2" "$1"
    fi
}

install_build() {  # backend -> 0 if llama-server runs afterwards
    local backend="$1" dest="$ROOT/$TAG-$1" tmp
    if [ -x "$dest/llama-server" ] && "$dest/llama-server" --version >/dev/null 2>&1; then
        say "llama.cpp $TAG ($backend) is already here"
        ln -sfn "$dest" "$ROOT/current"
        return 0
    fi
    [ "$backend" = rocm ] && [ "$ARCH" != x64 ] && { say "no ROCm build for $ARCH"; return 1; }
    tmp="$(mktemp -d)"
    trap 'rm -rf "$tmp"' RETURN
    say "downloading llama.cpp $TAG, $backend build"
    fetch "$BASE/$(asset "$backend")" "$tmp/llama.tgz" || { say "download failed"; return 1; }
    if [[ "$backend" == cuda-* ]]; then
        say "downloading the CUDA runtime it needs (large, one time)"
        fetch "$BASE/cudart-llama-$TAG-bin-ubuntu-$backend-$ARCH.tar.gz" "$tmp/cudart.tgz" \
            || { say "CUDA runtime download failed"; return 1; }
    fi
    mkdir -p "$tmp/x"
    tar -xzf "$tmp/llama.tgz" -C "$tmp/x"
    [ -f "$tmp/cudart.tgz" ] && mkdir -p "$tmp/rt" && tar -xzf "$tmp/cudart.tgz" -C "$tmp/rt"
    local srv
    srv="$(find "$tmp/x" -type f -name llama-server | head -1)"
    [ -n "$srv" ] || { say "no llama-server in the archive"; return 1; }
    rm -rf "$dest" && mkdir -p "$dest"
    cp -a "$(dirname "$srv")"/. "$dest/"
    # the runtime libraries sit next to llama-server, where it looks first
    [ -d "$tmp/rt" ] && find "$tmp/rt" \( -type f -o -type l \) -name '*.so*' -exec cp -a {} "$dest/" \;
    if ! LD_LIBRARY_PATH="$dest" "$dest/llama-server" --version >/dev/null 2>&1; then
        say "the $backend build does not start on this machine:"
        LD_LIBRARY_PATH="$dest" "$dest/llama-server" --version 2>&1 | tail -2 | sed 's/^/    /'
        rm -rf "$dest"
        return 1
    fi
    ln -sfn "$dest" "$ROOT/current"
    say "installed: $dest/llama-server ($("$dest/llama-server" --version 2>&1 | head -1))"
    return 0
}

BACKEND="$(choose)"
if [ -n "${PHOSPHOR_LLAMA_DRYRUN:-}" ]; then  # print the choice and the archive, nothing else
    echo "$BACKEND $(asset "$BACKEND")"
    exit 0
fi
mkdir -p "$ROOT"
if ! install_build "$BACKEND"; then
    if [ -n "${PHOSPHOR_LLAMA_NOFALLBACK:-}" ]; then
        echo "llama.cpp $TAG ($BACKEND) could not be installed; the build you had is still in use"
        exit 1
    fi
    if [ "$BACKEND" != cpu ]; then
        say "falling back to the CPU build (models still run, only slower)"
        install_build cpu || { echo "could not install llama.cpp"; exit 1; }
        [ "$BACKEND" = vulkan ] && say "for the GPU build, install your distro's Vulkan loader (vulkan-loader / libvulkan1 / vulkan-icd-loader) and run this again"
    else
        echo "could not install llama.cpp"; exit 1
    fi
fi
# remember an explicit choice, so reinstalling Phosphor keeps it
case "$ASKED" in
    pinned) rm -f "$CHOSEN" ;;
    "") ;;
    *) echo "$TAG" > "$CHOSEN" ;;
esac
# keep the build in use and the one before it (a CUDA build is large; two is enough to
# go back with /llama use)
NOW="$(readlink -f "$ROOT/current")"
for d in "$ROOT"/*/; do
    d="${d%/}"
    [ "$d" = "$NOW" ] || [ "$d" = "$PREV" ] || [ "$(basename "$d")" = current ] || rm -rf "$d"
done
devices="$("$ROOT/current/llama-server" --list-devices 2>/dev/null || true)"
printf '%s\n' "$devices" | sed 's/^/  /'
if [[ "$(basename "$(readlink -f "$ROOT/current")")" != *-cpu ]] && ! printf '%s' "$devices" | grep -q ': '; then
    say "this build sees no graphics card, so models will run on the CPU. Check the GPU driver"
    say "and the Vulkan loader (vulkan-loader / libvulkan1 / vulkan-icd-loader), then run:"
    say "  $0 $WANT"
fi
