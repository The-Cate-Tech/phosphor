#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# Fetch a prebuilt llama.cpp (llama-server) into Phosphor's data folder, the build
# that suits this machine. install.sh runs this; run it again any time to switch.
#
#   scripts/get-llama.sh            pick for this machine (see below)
#   scripts/get-llama.sh vulkan     any GPU: NVIDIA, AMD, Intel, integrated (small download)
#   scripts/get-llama.sh cuda       NVIDIA, fastest there (about 600 MB with its runtime)
#   scripts/get-llama.sh rocm       AMD with ROCm 7 installed (on Rocky/RHEL 10 from EPEL, see
#                                   docs/HARDWARE.md); without it, says how and uses vulkan
#   scripts/get-llama.sh cpu        no GPU at all
#
# auto: NVIDIA with driver 570 or newer -> cuda (13.4 for driver 580+ and RTX 20 or newer,
# 12.8 for older cards or drivers); an AMD card with ROCm 7's runtime installed -> rocm;
# anything else with Vulkan -> vulkan; otherwise cpu.
# If the chosen build will not start here, the CPU build is used.
#
# Environment: PHOSPHOR_LLAMA_TAG  which release: a tag like b12017, "latest" (the newest
#                                  llama.cpp release), or "pinned" (the one Phosphor was
#                                  tested with). Unset: the one you chose last (/llama
#                                  update or use), else pinned. A choice is remembered.
#              PHOSPHOR_DATA (default ~/.local/share/phosphor),
#              PHOSPHOR_LLAMA_DRYRUN=1 (only print which build would be fetched),
#              PHOSPHOR_LLAMA_NOFALLBACK=1 (an update: never fall back to the CPU build)
#              PHOSPHOR_ENGINES (default ~/Phosphor/engines): your archive, see below
#              PHOSPHOR_LLAMA_OFFLINE=1 (use only the archive, never the internet)
#              PHOSPHOR_LLAMA_ARCHIVE_ONLY=1 (only put this release in the archive)
#              PHOSPHOR_LLAMA_NOARCHIVE=1 (keep nothing: for a small disk; old builds
#                                          are then deleted instead of kept)
# The build in use and the one before it stay installed, so going back is instant. Every
# older build is moved, whole, to $PHOSPHOR_ENGINES/builds/ (~/Phosphor/engines/builds),
# never deleted: /llama use TAG moves it back in seconds, with no download. Phosphor
# never deletes a kept build; you do, when you want the space.
#
# The archive: every release file this script downloads is kept, exactly as published,
# in $PHOSPHOR_ENGINES/llama.cpp/<tag>/, with the matching source code and checksums. A
# release in the archive installs from there, with no internet; the source builds
# llama-server yourself if the prebuilt files ever stop working (README.txt there says
# how). Nothing in the archive is ever deleted by Phosphor.
set -euo pipefail
# number the cards the way nvidia-smi and Phosphor do (by PCI slot), not fastest-first
export CUDA_DEVICE_ORDER="${CUDA_DEVICE_ORDER:-PCI_BUS_ID}"

PINNED="b12977"  # tested with this Phosphor on the reference workstation (Qwen 4 needs b12969+)
DATA="${PHOSPHOR_DATA:-${XDG_DATA_HOME:-$HOME/.local/share}/phosphor}"
WANT="${1:-auto}"
ROOT="$DATA/llama.cpp"
CHOSEN="$ROOT/chosen-tag"

say() { printf '  %s\n' "$*"; }
# HTTPS only, through every redirect
curl_s() { curl --proto '=https' --tlsv1.2 "$@"; }

# SHA-256 of every file of the PINNED release this script can choose. They ship with
# Phosphor (signed, in the RPM), so a file changed at the source is refused before
# anything in it runs. Written by scripts/pin-llama.sh; never edited by hand.
pinned_sums() {
    cat <<'SUMS'
59087e9af2e630a53bc41949c297b69a34d8c2b5aa6b60e1aa1fe11804d0a76b  llama-b12977-bin-ubuntu-x64.tar.gz
0c594d3959fc30b3bec61f7a6a488552bc78d97f3793ebd9e96400a4c168381a  llama-b12977-bin-ubuntu-vulkan-x64.tar.gz
5ceb725790715a57e3dce0f4098bb46e8794fcc7cebb1d8af828d033d6a5f911  llama-b12977-bin-ubuntu-rocm-10.0-x64.tar.gz
2681e4e0c6ce86cd6ff90130b830a8afbeeb8da66ecb31003c22fd9b3e12b043  llama-b12977-bin-ubuntu-cuda-13.5-x64.tar.gz
3be25df1d65371c4d7bba014ed12b8c4f2fcc557c3df2202b781503b6b876ba2  cudart-llama-b12977-bin-ubuntu-cuda-13.5-x64.tar.gz
894a5a682bf6dd95782b2f3225da8eb042ec99dc1d934b0d6d8ac1088a2b9ef9  llama-b12977-bin-ubuntu-cuda-12.8-x64.tar.gz
55bdcd57443b431f9397a7256dc9d292ceb9b001e452405be0d72662bc948964  cudart-llama-b12977-bin-ubuntu-cuda-12.8-x64.tar.gz
529eec8ca95e3efda5bfe0adc5d9b14ea034dfeb43d6916028f75e74aa071b8d  llama-b12977-bin-ubuntu-arm64.tar.gz
de471cf4f19b56cf41e08ea224ab821977a5d04073e493719e1b37fea0148611  llama-b12977-bin-ubuntu-vulkan-arm64.tar.gz
add44c88a3ba71f6738f7d8532786d1281a93606410e6e1cd53dd219828e0ca1  llama-b12977-bin-ubuntu-cuda-13.5-arm64.tar.gz
30ce779518936d77631f76c507dfe944074b3b1e3018e900c4252377e1378853  cudart-llama-b12977-bin-ubuntu-cuda-13.5-arm64.tar.gz
SUMS
}

latest_tag() {  # the newest release, from where github.com/.../releases/latest redirects
    local url=""
    if command -v curl >/dev/null; then
        url="$(curl_s -fsSIL -o /dev/null -w '%{url_effective}' --max-time 30 \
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

build_of_version() {  # v1.1.0 -> b12774: a versioned release names the build that has the files
    local t=""
    if command -v curl >/dev/null; then
        t="$(curl_s -fsL --max-time 30 "https://github.com/ggml-org/llama.cpp/releases/download/$1/nightly-tag.txt" 2>/dev/null)"
    else
        t="$(wget -qO- --timeout=30 "https://github.com/ggml-org/llama.cpp/releases/download/$1/nightly-tag.txt" 2>/dev/null)"
    fi
    t="$(printf '%s' "$t" | tr -d '[:space:]')"
    [[ "$t" =~ ^b[0-9]+$ ]] || return 1
    echo "$t"
}

ARCHIVE="${PHOSPHOR_ENGINES:-$HOME/Phosphor/engines}/llama.cpp"
BUILDS="${PHOSPHOR_ENGINES:-$HOME/Phosphor/engines}/builds"  # installed builds, set aside
OFFLINE="${PHOSPHOR_LLAMA_OFFLINE:-}"

ASKED="${PHOSPHOR_LLAMA_TAG:-}"
case "$ASKED" in
    latest)
        [ -n "$OFFLINE" ] && { echo "offline: 'latest' needs the internet; name a release from your archive instead"; exit 3; }
        TAG="$(latest_tag)" || { echo "could not find out which llama.cpp release is the newest (no connection to github.com?)"; exit 3; }
        say "the newest llama.cpp release is $TAG" ;;
    pinned) TAG="$PINNED" ;;
    "") TAG="$( [ -s "$CHOSEN" ] && tr -d '[:space:]' < "$CHOSEN" || echo "$PINNED")" ;;
    *) TAG="$ASKED" ;;
esac
# Since v1.0.0 llama.cpp also makes versioned releases (v1.1.0). They carry no programs,
# only nightly-tag.txt naming the numbered build (b12774) that has them; that build is
# what gets fetched, kept and installed.
if [[ "$TAG" =~ ^v[0-9] ]]; then
    if [ -n "$OFFLINE" ]; then
        echo "offline: $TAG is a version name; name its build (bNNNNN) from your archive instead"; exit 3
    fi
    BUILD="$(build_of_version "$TAG")" || { echo "could not find which build llama.cpp $TAG is (no connection to github.com?)"; exit 3; }
    say "llama.cpp $TAG is build $BUILD"
    TAG="$BUILD"
fi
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
pkg_hint() {  # pkg_hint <dnf> <apt> <pacman> <zypper>: the install command for this system
    if command -v dnf >/dev/null; then echo "sudo dnf install $1"
    elif command -v apt-get >/dev/null; then echo "sudo apt install $2"
    elif command -v pacman >/dev/null; then echo "sudo pacman -S $3"
    elif command -v zypper >/dev/null; then echo "sudo zypper install $4"
    else echo "install $1 with your package manager"; fi
}
# llama.cpp's ROCm build brings its own code for each AMD chip but loads AMD's runtime
# from the system: these three (ROCm 7)
ROCM_LIBS="libamdhip64.so.7 libhipblas.so.3 librocblas.so.5"
have_rocm() {
    local cache so
    cache="$("$(command -v ldconfig || echo /sbin/ldconfig)" -p 2>/dev/null || true)"
    for so in $ROCM_LIBS; do
        case "$cache" in *"$so"*) continue ;; esac
        ls "/opt/rocm/lib/$so" "/usr/lib64/$so" >/dev/null 2>&1 || return 1
    done
}
amd_compute() {  # an AMD GPU that ROCm's kernel driver (amdkfd) can run work on
    grep -qsE '^gfx_target_version [1-9]' "${PHOSPHOR_SYS:-/sys}"/class/kfd/kfd/topology/nodes/*/properties
}
rocm_hint() {
    echo "    ROCm 7 isn't installed. On Rocky Linux or RHEL 10 it comes from EPEL (about 1.4 GB):"
    echo "      sudo dnf install epel-release && sudo dnf install --setopt=install_weak_deps=False rocm-hip hipblas rocblas"
    echo "    then: sudo usermod -aG render,video \$USER   (log out and in), and run this again."
}
# ldconfig is in /sbin on Debian, outside a normal user's PATH
have_vulkan() { "$(command -v ldconfig || echo /sbin/ldconfig)" -p 2>/dev/null | grep -q 'libvulkan\.so\.1' || ls /usr/lib*/libvulkan.so.1 /usr/lib/*/libvulkan.so.1 >/dev/null 2>&1; }

choose() {
    local drv cap
    drv="$(nvidia_driver)"; drv="${drv:-0}"
    cap="$(nvidia_min_cap)"; cap="${cap:-75}"
    # CUDA 13 dropped Maxwell, Pascal and Volta (below compute 7.5): those cards get 12.8
    if [ "$cap" -lt 75 ] && [ "$drv" -ge 580 ]; then drv=579; fi
    case "$WANT" in
        cuda)
            if [ "$drv" -ge 580 ]; then echo cuda-13.5
            elif [ "$drv" -ge 570 ] && [ "$ARCH" = x64 ]; then echo cuda-12.8
            else echo "cuda wanted, but the NVIDIA driver is ${drv:-missing} (570+ needed); using vulkan" >&2; echo vulkan
            fi ;;
        rocm)
            # say so before a 300 MB download that can't start (a copy for the archive is fine)
            if have_rocm || [ -n "${PHOSPHOR_LLAMA_ARCHIVE_ONLY:-}" ]; then echo rocm
            else
                { echo "rocm wanted, but:"; rocm_hint; } >&2
                if have_vulkan; then echo "    using vulkan meanwhile" >&2; echo vulkan
                else echo cpu; fi
            fi ;;
        vulkan|cpu) echo "$WANT" ;;
        auto)
            if [ "$drv" -ge 580 ]; then echo cuda-13.5
            elif [ "$drv" -ge 570 ] && [ "$ARCH" = x64 ]; then echo cuda-12.8
            elif [ "$ARCH" = x64 ] && amd_compute && have_rocm; then echo rocm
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

remote_has() {  # is this file in the release? (your archive, else a HEAD request)
    local url="https://github.com/ggml-org/llama.cpp/releases/download/$TAG/$1"
    [ -s "$ARCHIVE/$TAG/$1" ] && return 0
    [ -n "$OFFLINE" ] && return 1
    if command -v curl >/dev/null; then
        curl_s -fsIL --max-time 20 -o /dev/null "$url"
    else
        wget -q --spider --timeout=20 "$url"
    fi
}

cuda_label() {  # cuda-13.5 -> the CUDA 13 build this release really carries
    # Releases move to newer CUDA minors (v1.1.0 ships cuda-13.5, not 13.4); a driver
    # that runs one 13.x runs them all, so take the newest 13.x (or 12.x) on offer.
    local want="$1" major minor label
    major="${want#cuda-}"; major="${major%%.*}"
    for minor in 9 8 7 6 5 4 3 2 1 0; do
        label="cuda-$major.$minor"
        if remote_has "$(asset "$label")"; then echo "$label"; return 0; fi
    done
    echo "$want"
}

fetch() {  # url dest
    if command -v curl >/dev/null; then
        curl_s -fL --retry 3 --progress-bar -o "$2" "$1"
    else
        # a progress bar on a terminal; in a log (the app, a pipe), no thousand lines of dots
        if [ -t 2 ]; then wget -q --show-progress -O "$2" "$1"; else wget -q -O "$2" "$1"; fi
    fi
}

sum_of() { sha256sum "$1" 2>/dev/null | cut -d' ' -f1; }

published_sum() {  # file name -> the SHA-256 GitHub publishes for it; 'none' when the release
    # is there but has no checksum for it (before mid-2025); fails when GitHub can't be asked
    local json sum
    if command -v curl >/dev/null; then
        json="$(curl_s -fsSL --retry 2 --max-time 30 "https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/$TAG")" || return 1
    else
        json="$(wget -qO- --timeout=30 "https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/$TAG")" || return 1
    fi
    # one "key": value a line, whichever way the answer is laid out; an asset's name
    # comes before its digest
    sum="$(printf '%s' "$json" | tr ',{}' '\n\n\n' | awk -v want="$1" '
        match($0, /"name": *"[^"]*"/)   { v = substr($0, RSTART, RLENGTH); sub(/^"name": *"/, "", v); sub(/"$/, "", v); name = v }
        match($0, /"digest": *"sha256:[0-9a-f]+"/) && name == want {
            v = substr($0, RSTART, RLENGTH); sub(/.*sha256:/, "", v); sub(/"$/, "", v); print v; exit }')"
    if [[ "$sum" =~ ^[0-9a-f]{64}$ ]]; then echo "$sum"; else echo none; fi
}

check() {  # file, release file name, expected sum, where the sum is from
    local got
    got="$(sum_of "$1")"
    [ -n "$got" ] && [ "$got" = "$3" ] && return 0
    say "$2 does NOT match its checksum, so it was not opened."
    say "  expected $3 ($4)"
    say "  got      ${got:-nothing}"
    return 1
}

record_sum() {  # folder, file name, sum: one line a file, the newest
    local f="$1/SHA256SUMS"
    { grep -vF "  $2" "$f" 2>/dev/null || true; echo "$3  $2"; } > "$f.new" 2>/dev/null \
        && mv "$f.new" "$f" || rm -f "$f.new"
}

keep() {  # file name -> copy into the archive (with its checksum), once
    local src="$1" name="$2" dir="$ARCHIVE/$TAG"
    [ -n "${PHOSPHOR_LLAMA_NOARCHIVE:-}" ] && return 0
    [ -s "$dir/$name" ] && return 0
    mkdir -p "$dir" || return 0
    cp "$src" "$dir/$name.part" && mv "$dir/$name.part" "$dir/$name" || return 0
    record_sum "$dir" "$name" "$(sum_of "$src")"
    archive_readme
}

fetch_kept() {  # release file name, dest -> a checked copy: from the archive, else a download
    # What it's checked against, before anything in it is opened or run:
    #  - the pinned release: the checksums above, that came with Phosphor
    #  - any other release: the one GitHub publishes for the file. GitHub not answering
    #    stops here; a release too old to have one goes on, and says so
    #  - from the archive: the pinned checksum, else the one written when it was kept
    local name="$1" dest="$2" kept="$ARCHIVE/$TAG/$1" want="" from=""
    want="$(pinned_sums | awk -v n="$name" '$2 == n {print $1}')"
    [ -n "$want" ] && from="came with Phosphor"
    if [ -z "$want" ] && [ "$TAG" = "$PINNED" ]; then
        say "Phosphor has no checksum for $name, so it won't be used. Please report this."
        return 1
    fi
    if [ -s "$kept" ]; then
        local kwant="$want" kfrom="$from"
        if [ -z "$kwant" ]; then
            kwant="$(awk -v n="$name" '$2 == n {s=$1} END {print s}' "$ARCHIVE/$TAG/SHA256SUMS" 2>/dev/null || true)"
            kfrom="written in SHA256SUMS when it was kept"
        fi
        cp "$kept" "$dest" || return 1
        if [ -z "$kwant" ]; then
            say "from your archive: $name (it has no checksum in SHA256SUMS there, so it can't be checked)"
            return 0
        elif check "$dest" "$name" "$kwant" "$kfrom"; then
            say "from your archive: $name (checksum matches)"
            return 0
        fi
        rm -f "$dest"
        say "the damaged or changed file: $kept"
        [ -n "$OFFLINE" ] && { say "offline, so there is nothing to replace it with"; return 1; }
        mv "$kept" "$kept.bad" 2>/dev/null && say "set aside as $name.bad; downloading a fresh copy"
    fi
    if [ -n "$OFFLINE" ]; then
        say "not in your archive: $name (and offline)"
        return 1
    fi
    if [ -z "$want" ]; then
        want="$(published_sum "$name")" || {
            say "GitHub didn't give the checksum of $name, so it was not downloaded. Try again in a while."
            return 1; }
        from="published by GitHub"
    fi
    fetch "$BASE/$name" "$dest" || return 1
    if [ "$want" = none ]; then
        say "NOT CHECKED: llama.cpp $TAG is too old to have published checksums. Only HTTPS vouches for it."
    else
        check "$dest" "$name" "$want" "$from" || { rm -f "$dest"; return 1; }
        say "checksum matches ($from)"
    fi
    keep "$dest" "$name"
}

keep_source() {  # the source code of this release, for building it yourself one day
    local name="llama.cpp-$TAG-source.tar.gz" dir="$ARCHIVE/$TAG"
    [ -n "${PHOSPHOR_LLAMA_NOARCHIVE:-}" ] && return 0
    [ -s "$dir/$name" ] && return 0
    [ -n "$OFFLINE" ] && return 0
    mkdir -p "$dir" || return 0
    say "keeping the source code of $TAG in your archive"
    if fetch "https://github.com/ggml-org/llama.cpp/archive/refs/tags/$TAG.tar.gz" "$dir/$name.part"; then
        mv "$dir/$name.part" "$dir/$name"
        record_sum "$dir" "$name" "$(sum_of "$dir/$name")"
        archive_readme
    else
        rm -f "$dir/$name.part"
        say "(the source could not be fetched; the prebuilt files are kept anyway)"
    fi
}

archive_readme() {
    local f="$ARCHIVE/README.txt"
    [ -f "$f" ] && return 0
    mkdir -p "$ARCHIVE"
    cat > "$f" <<'TXT'
PHOSPHOR ENGINE ARCHIVE: llama.cpp
==================================

Every llama.cpp release Phosphor downloaded is kept here, exactly as published, one
folder per release (b12774/, b12977/ ...):

  llama-<tag>-bin-ubuntu-<kind>-x64.tar.gz   the prebuilt llama-server (cuda, vulkan, cpu...)
  cudart-llama-<tag>-...tar.gz               the CUDA runtime it needs (CUDA builds only)
  llama.cpp-<tag>-source.tar.gz              the source code of the same release
  SHA256SUMS                                 checksums: sha256sum -c SHA256SUMS
  *.bad                                      a file that no longer matched; safe to delete

With this folder and ~/Phosphor/models you can run local AI with no internet at all.
Copy both to another drive or your NAS now and then.

Going back to a release in here (works offline):   /llama use <tag>   (in Phosphor)
Install from here without the internet:            PHOSPHOR_LLAMA_OFFLINE=1 and get-llama.sh, which is in
  /usr/lib64/phosphor-local-ai/share (the RPM) or ~/.local/share/phosphor (install.sh)

If the prebuilt files ever stop working on your system, build llama-server from the
source in here (needs cmake, a C++ compiler; for NVIDIA the CUDA toolkit, for other GPUs
the Vulkan SDK headers):

  tar xzf llama.cpp-<tag>-source.tar.gz && cd llama.cpp-<tag>
  cmake -B build -DGGML_CUDA=ON          # NVIDIA;  or -DGGML_VULKAN=ON;  or nothing for CPU
  cmake --build build --config Release -j
  # then in ~/.config/phosphor/config.toml, under [llamacpp]:
  #   command = "/full/path/to/llama.cpp-<tag>/build/bin/llama-server"

llama.cpp is MIT-licensed: this copy is yours to keep, build and share.
TXT
}

install_build() {  # backend -> 0 if llama-server runs afterwards
    local backend="$1" dest="$ROOT/$TAG-$1" tmp
    if [ ! -x "$dest/llama-server" ] && [ -x "$BUILDS/$TAG-$backend/llama-server" ]; then
        say "bringing back llama.cpp $TAG ($backend) from your kept builds"
        mkdir -p "$ROOT" && rm -rf "$dest" && mv "$BUILDS/$TAG-$backend" "$dest"
    fi
    if [ -x "$dest/llama-server" ] && "$dest/llama-server" --version >/dev/null 2>&1; then
        say "llama.cpp $TAG ($backend) is already here"
        ln -sfn "$dest" "$ROOT/current"
        return 0
    fi
    [ "$backend" = rocm ] && [ "$ARCH" != x64 ] && { say "no ROCm build for $ARCH"; return 1; }
    tmp="$(mktemp -d)"
    trap 'rm -rf "$tmp"' RETURN
    say "getting llama.cpp $TAG, $backend build"
    fetch_kept "$(asset "$backend")" "$tmp/llama.tgz" || { say "download failed"; return 1; }
    if [[ "$backend" == cuda-* ]]; then
        say "getting the CUDA runtime it needs (large, one time)"
        fetch_kept "cudart-llama-$TAG-bin-ubuntu-$backend-$ARCH.tar.gz" "$tmp/cudart.tgz" \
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
        why="$(LD_LIBRARY_PATH="$dest" "$dest/llama-server" --version 2>&1 | tail -2)"
        echo "$why" | sed 's/^/    /'
        case "$why" in
            *libgomp.so.1*) echo "    it needs OpenMP's library: $(pkg_hint libgomp libgomp1 gcc-libs libgomp1)" ;;
            *libvulkan.so.1*) echo "    it needs the Vulkan loader: $(pkg_hint vulkan-loader libvulkan1 vulkan-icd-loader libvulkan1)" ;;
            *libamdhip64*|*libhipblas*|*librocblas*) rocm_hint ;;
        esac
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
if [[ "$BACKEND" == cuda-* ]]; then
    BACKEND="$(cuda_label "$BACKEND")"
fi
if [ -n "${PHOSPHOR_LLAMA_ARCHIVE_ONLY:-}" ]; then  # keep a copy of this release, install nothing
    tmp="$(mktemp -d)"
    trap 'rm -rf "$tmp"' EXIT
    fetch_kept "$(asset "$BACKEND")" "$tmp/a" || { echo "could not keep llama.cpp $TAG ($BACKEND)"; exit 1; }
    if [[ "$BACKEND" == cuda-* ]]; then
        fetch_kept "cudart-llama-$TAG-bin-ubuntu-$BACKEND-$ARCH.tar.gz" "$tmp/b" \
            || { echo "could not keep the CUDA runtime of $TAG"; exit 1; }
    fi
    keep_source
    say "llama.cpp $TAG ($BACKEND) is in your archive: $ARCHIVE/$TAG"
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
        [ "$BACKEND" = vulkan ] && say "for the GPU build, install the Vulkan loader ($(pkg_hint vulkan-loader libvulkan1 vulkan-icd-loader libvulkan1)) and run this again"
    else
        echo "could not install llama.cpp"; exit 1
    fi
fi
keep_source
if [ -d "$ARCHIVE/$TAG" ] && [ -z "${PHOSPHOR_LLAMA_NOARCHIVE:-}" ]; then
    say "kept in your archive: $ARCHIVE/$TAG ($(du -sh "$ARCHIVE/$TAG" 2>/dev/null | cut -f1)); delete it there if you need the space"
fi
# remember an explicit choice, so reinstalling Phosphor keeps it
case "$ASKED" in
    pinned) rm -f "$CHOSEN" ;;
    "") ;;
    *) echo "$TAG" > "$CHOSEN" ;;
esac
# the build in use and the one before it stay installed; older ones are set aside whole
# in $BUILDS (moved, never deleted), unless you asked to keep nothing
NOW="$(readlink -f "$ROOT/current")"
for d in "$ROOT"/*/; do
    d="${d%/}"
    name="$(basename "$d")"
    { [ "$d" = "$NOW" ] || [ "$d" = "$PREV" ] || [ "$name" = current ]; } && continue
    if [ -n "${PHOSPHOR_LLAMA_NOARCHIVE:-}" ]; then
        rm -rf "$d"
        say "removed the old build $name (PHOSPHOR_LLAMA_NOARCHIVE: nothing is kept)"
    elif [ -e "$BUILDS/$name" ]; then
        rm -rf "$d"  # the same release and build is already kept there
    else
        mkdir -p "$BUILDS" && mv "$d" "$BUILDS/$name" \
            && say "kept the old build $name in $BUILDS (/llama use ${name%%-*} brings it back)"
    fi
done
devices="$("$ROOT/current/llama-server" --list-devices 2>/dev/null || true)"
printf '%s\n' "$devices" | sed 's/^/  /'
if [[ "$(basename "$(readlink -f "$ROOT/current")")" != *-cpu ]] && ! printf '%s' "$devices" | grep -q ': '; then
    case "$(basename "$(readlink -f "$ROOT/current")")" in
        *-rocm)
            say "the ROCm build sees no AMD card, so models will run on the CPU. Usually this user"
            say "can't open /dev/kfd: sudo usermod -aG render,video \$USER, then log out and in."
            say "If /dev/kfd doesn't exist, the amdgpu driver isn't running for this card."
            say "Phosphor's /gpu rocm checks each of these. Then run: $0 $WANT" ;;
        *)
            say "this build sees no graphics card, so models will run on the CPU. Check the GPU driver"
            say "and the Vulkan loader (vulkan-loader / libvulkan1 / vulkan-icd-loader), then run:"
            say "  $0 $WANT" ;;
    esac
fi
