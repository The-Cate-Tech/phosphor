#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# Phosphor installer. Works in your home folder; asks for sudo only to install a
# missing audio tool. Safe to run again: it upgrades in place and keeps your settings.
#
#   ./install.sh                 normal install
#   ./install.sh --gpu-whisper   also install CUDA libraries so Whisper can use a
#                                spare NVIDIA GPU (about 1.5 GB download). Done by
#                                itself on a machine with two or more NVIDIA cards,
#                                where Whisper runs on the spare one;
#                                --no-gpu-whisper skips it there.
#   ./install.sh --llama=BUILD   which llama.cpp build for the models folder:
#                                auto (default), cuda, vulkan, rocm, cpu or none
#   ./install.sh --starter       also download a small starter model that suits
#                                this machine into ~/Phosphor/models
#   ./install.sh --no-archive    don't keep a copy of the llama.cpp download (and its
#                                source) in ~/Phosphor/engines: for a small disk
#   ./install.sh --uninstall     take this install out again (the app, its menu entry, icons
#                                and command), keeping your settings, chats and models: do this
#                                before switching to the RPM from the Phosphor repository
#   PHOSPHOR_SKIP_DOWNLOADS=1 ./install.sh   skip the voice, Whisper and llama.cpp downloads
#   PHOSPHOR_SEARXNG=yes|no ./install.sh  answer the private-search question ahead of time
#
# With the offline packs unpacked here (an offline/ folder beside this script), nothing is
# downloaded at all: Python packages, voices, every Whisper model, llama.cpp,
# stable-diffusion.cpp, picture parts and the starter model all come from offline/.
#
# Tested on Rocky Linux 10; written for Fedora, Bazzite, CachyOS and Linux Mint too
# (docs/HARDWARE.md says what has been tried where).
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/phosphor"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}/phosphor"
VENV="$DATA/venv"
BIN="$HOME/.local/bin"
SHARE="${XDG_DATA_HOME:-$HOME/.local/share}"
APPS="$SHARE/applications"
ICONS="$SHARE/icons/hicolor"
VOICE="${PHOSPHOR_VOICE:-kokoro}"  # kokoro, or a Piper voice such as en_US-libritts_r-medium
WHISPER="${PHOSPHOR_WHISPER:-small.en}"
GPU_WHISPER=auto
LLAMA=auto
STARTER=0
UNINSTALL=0
for arg in "$@"; do
    case "$arg" in
        --gpu-whisper) GPU_WHISPER=1 ;;
        --no-gpu-whisper) GPU_WHISPER=0 ;;
        --llama=*) LLAMA="${arg#--llama=}" ;;
        --starter) STARTER=1 ;;
        --no-archive) export PHOSPHOR_LLAMA_NOARCHIVE=1 ;;
        --uninstall) UNINSTALL=1 ;;
        -h|--help) sed -n '2,21p' "$0"; exit 0 ;;
        *) echo "unknown option: $arg"; exit 2 ;;
    esac
done

if [ "$UNINSTALL" = 1 ]; then
    # Only what this script wrote, and only where it is recognisably ours. Settings
    # (~/.config/phosphor), chats, benchmarks, models (~/Phosphor) and llama.cpp builds stay.
    gone=()
    if [ -f "$BIN/phosphor" ] && grep -q "$VENV/bin/phosphor" "$BIN/phosphor"; then
        rm -f "$BIN/phosphor"; gone+=("$BIN/phosphor")
    fi
    if [ -f "$APPS/phosphor.desktop" ] && grep -q "Exec=$BIN/phosphor" "$APPS/phosphor.desktop"; then
        rm -f "$APPS/phosphor.desktop"; gone+=("$APPS/phosphor.desktop")
    fi
    for icon in "$ICONS/scalable/apps/phosphor.svg" "$ICONS/256x256/apps/phosphor.png" \
                "$ICONS/48x48/apps/phosphor.png" "$DATA/phosphor.svg" "$DATA/get-llama.sh"; do
        [ -f "$icon" ] && { rm -f "$icon"; gone+=("$icon"); }
    done
    [ -d "$VENV" ] && { rm -rf "$VENV"; gone+=("$VENV"); }
    command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" 2>/dev/null || true
    command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q "$ICONS" 2>/dev/null || true
    if [ ${#gone[@]} -eq 0 ]; then
        echo "Nothing to take out: install.sh's Phosphor isn't on this computer."
    else
        printf 'Took out: %s\n' "${gone[@]}"
        echo "Your settings, chats and models are still there."
    fi
    exit 0
fi
export HF_HUB_DISABLE_TELEMETRY=1

say() { printf '\n\033[32m==>\033[0m %s\n' "$*"; }

OFF="$SRC/offline"
PIP_FROM=()
if [ -d "$OFF" ]; then
    say "Offline packs found in $OFF: nothing will be downloaded"
    bash "$SRC/scripts/offline-join.sh" "$OFF" || exit 1
    [ -d "$OFF/wheels" ] && PIP_FROM=(--no-index --find-links "$OFF/wheels")
    export PHOSPHOR_SKIP_DOWNLOADS=1  # what isn't in the packs is left for later, not fetched
fi

SUDO=sudo
if [ "$(id -u)" = 0 ]; then SUDO=""  # root (a container, a fresh server): no sudo needed
elif ! command -v sudo >/dev/null; then SUDO=""; fi
APT_FRESH=0
pkg_install() {  # pkg_install "<dnf names>" "<apt names>" "<pacman names>" "<zypper names>"
    # each argument may name several packages, separated by spaces
    if [ -e /run/ostree-booted ]; then
        # Bazzite, Silverblue, Kinoite: the system is image-based. Phosphor itself lives
        # in your home folder; a missing system tool needs rpm-ostree and a reboot.
        echo "This is an image-based system (rpm-ostree). Install $1 with:"
        echo "    rpm-ostree install $1   (then reboot), or use a Distrobox."
        return 1
    fi
    if [ "$(id -u)" != 0 ] && [ -z "$SUDO" ]; then
        echo "sudo isn't installed. As root, install: $1 (Fedora/Rocky), $2 (Debian/Ubuntu),"
        echo "$3 (Arch) or $4 (openSUSE), then run ./install.sh again."
        return 1
    fi
    # shellcheck disable=SC2086  # the names are meant to split into words
    if command -v dnf >/dev/null; then $SUDO dnf install -y $1
    elif command -v apt-get >/dev/null; then
        # a fresh Debian or Ubuntu has no package lists yet, and old ones point at
        # versions the mirror no longer has: refresh them once per run
        if [ "$APT_FRESH" = 0 ]; then $SUDO apt-get update -qq || true; APT_FRESH=1; fi
        $SUDO apt-get install -y $2
    elif command -v pacman >/dev/null; then $SUDO pacman -S --needed --noconfirm $3
    elif command -v zypper >/dev/null; then $SUDO zypper install -y $4
    else echo "Please install $1 with your package manager."; return 1
    fi
}

say "Checking Python (3.11 or newer)"
PY=""
for cand in python3.13 python3.12 python3.11 python3; do
    if command -v "$cand" >/dev/null && "$cand" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
        PY="$(command -v "$cand")"; break
    fi
done
if [ -z "$PY" ]; then
    echo "No Python 3.11+ found. Installing python3.12."
    pkg_install python3.12 python3.12-venv python python312 || true
    PY="$(command -v python3.12 || command -v python3 || true)"
    if [ -z "$PY" ] || ! "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
        echo "Phosphor needs Python 3.11 or newer, and this system's packages don't have it."
        echo "Debian 12, Ubuntu 24.04, Mint 22, Fedora, Rocky 9/10 and Arch all do; on an older"
        echo "release, install a newer Python (or use the AppImage, which brings its own)."
        exit 1
    fi
fi
# Debian, Ubuntu and Mint split venv's pip bootstrap (ensurepip) into python3-venv:
# "import venv" works without it, and making the environment fails
if ! "$PY" -c 'import venv, ensurepip' 2>/dev/null; then
    pyver="$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
    echo "Python $pyver can't make an app environment yet (no ensurepip). Installing it."
    pkg_install python3 "python3-venv python$pyver-venv" python python3 || true
    "$PY" -c 'import venv, ensurepip' 2>/dev/null || {
        echo "Python still can't make an app environment. On Debian, Ubuntu or Mint:"
        echo "    sudo apt install python$pyver-venv"
        echo "then run ./install.sh again."
        exit 1
    }
fi
echo "using $PY ($("$PY" --version))"

have_vulkan() {  # is the Vulkan loader installed? (ldconfig is in /sbin on Debian)
    local lc
    lc="$(command -v ldconfig || echo /sbin/ldconfig)"
    "$lc" -p 2>/dev/null | grep -q 'libvulkan\.so\.1' && return 0
    ls /usr/lib64/libvulkan.so.1 /usr/lib/libvulkan.so.1 /usr/lib/*-linux-gnu/libvulkan.so.1 >/dev/null 2>&1
}

say "Checking the machine"
grep -m1 'model name' /proc/cpuinfo | sed 's/.*: /  cpu: /' || true
grep -qw avx2 /proc/cpuinfo && echo "  AVX2: yes" || echo "  AVX2: NO (Strata needs it)"
grep -qw avx512f /proc/cpuinfo && echo "  AVX-512: yes" || true
awk '/MemTotal/ {printf "  ram: %.1f GB\n", $2/1048576}' /proc/meminfo
[ -r /etc/os-release ] && . /etc/os-release && echo "  os: ${PRETTY_NAME:-$NAME}"
if command -v nvidia-smi >/dev/null; then
    nvidia-smi --query-gpu=index,name,memory.total,driver_version,pcie.link.gen.max,pcie.link.width.max \
        --format=csv,noheader | sed 's/^/  nvidia gpu /' || true
fi
for card in /sys/class/drm/card[0-9]*; do
    case "$(basename "$card")" in *-*) continue ;; esac
    vendor="$(cat "$card/device/vendor" 2>/dev/null || true)"
    case "$vendor" in
        0x1002)
            slot="$(sed -n 's/^PCI_SLOT_NAME=//p' "$card/device/uevent" 2>/dev/null)"
            name="$(cat "$card/device/product_name" 2>/dev/null || true)"
            [ -z "$name" ] && command -v lspci >/dev/null && [ -n "$slot" ] \
                && name="$(lspci -s "$slot" 2>/dev/null | sed 's/^[^:]*: //; s/^[^:]*: //; s/ (rev .*)$//')"
            [ -z "$name" ] && name="AMD GPU $(cat "$card/device/device")"
            vram="$(cat "$card/device/mem_info_vram_total" 2>/dev/null || echo 0)"
            if [ "$vram" -le $((4 * 1024 * 1024 * 1024)) ] 2>/dev/null; then
                echo "  amd gpu: $name (integrated, $((vram / 1024 / 1024)) MB reserved; shares system RAM)"
            else
                echo "  amd gpu: $name, $((vram / 1024 / 1024 / 1024)) GB," \
                     "PCIe $(cat "$card/device/max_link_speed" 2>/dev/null) x$(cat "$card/device/max_link_width" 2>/dev/null)"
            fi ;;
        0x8086) echo "  intel gpu: $(cat "$card/device/device") (Intel graphics: experimental, see docs/HARDWARE.md)" ;;
    esac
done

say "Checking audio tools"
# pw-cat counts only with --raw (PipeWire 1.2 and newer): Debian 12, Ubuntu 24.04 and
# Mint 22 have an older one, and Phosphor uses parecord/paplay or arecord/aplay there
pw_raw() { command -v pw-cat >/dev/null && pw-cat --help 2>&1 | grep -q -- '--raw'; }
have_rec=0; have_play=0
pw_raw && { have_rec=1; have_play=1; }
for t in parecord arecord; do command -v "$t" >/dev/null && have_rec=1; done
for t in paplay aplay; do command -v "$t" >/dev/null && have_play=1; done
if [ "$have_rec$have_play" = 11 ]; then
    echo "found: $(command -v pw-cat parecord paplay arecord aplay 2>/dev/null | tr '\n' ' ')"
else
    echo "Missing a mic or speaker tool. Installing one."
    # PipeWire's pw-cat where it's new enough; PulseAudio's tools (which talk to
    # PipeWire too) on Debian, Ubuntu, Mint and openSUSE
    pkg_install pipewire-utils pulseaudio-utils pipewire-audio pulseaudio-utils || \
        echo "Could not install them. Voice needs pw-cat, parecord or arecord; text chat still works."
fi

say "Creating the app environment in $VENV"
mkdir -p "$DATA" "$CONF/plugins" "$BIN" "$APPS" "$DATA/voices"
if [ -x "$VENV/bin/python" ] && ! "$VENV/bin/python" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    rm -rf "$VENV"  # built with an old Python: start fresh
fi
"$PY" -m venv "$VENV"
"$VENV/bin/python" -m pip install --upgrade --quiet "${PIP_FROM[@]}" pip
# setuptools leaves build/lib in the source folder, and a later install copies from it:
# a file deleted from Phosphor (or an older copy with a newer date) would come back
[ -d "$SRC/build/lib/phosphor" ] && rm -rf "$SRC/build/lib/phosphor"
"$VENV/bin/python" -m pip install --upgrade --quiet "${PIP_FROM[@]}" "$SRC"
# Qt 6.5 and newer needs libxcb-cursor to open a window on X11 (Mint's Cinnamon, KDE or
# GNOME on Xorg), and some Debian, Ubuntu and Mint installs lack it: without it
# Phosphor stops at "could not load the Qt platform plugin xcb"
qxcb="$(ls "$VENV"/lib/python3*/site-packages/PySide6/Qt/plugins/platforms/libqxcb.so 2>/dev/null | head -1)"
if [ -n "$qxcb" ] && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] \
        && ldd "$qxcb" 2>/dev/null | grep -q 'libxcb-cursor\.so\.0 => not found'; then
    echo "Installing libxcb-cursor, which Qt needs to open a window on X11"
    pkg_install xcb-util-cursor libxcb-cursor0 xcb-util-cursor libxcb-cursor0 || \
        echo "Could not install it; if Phosphor won't open, install libxcb-cursor0 (xcb-util-cursor)."
fi
if [ "$GPU_WHISPER" = auto ]; then
    # two NVIDIA cards: Phosphor puts Whisper on the spare one, which needs NVIDIA's CUDA
    # libraries; without them the first thing you said failed (libcublas.so.12)
    cards=$(nvidia-smi -L 2>/dev/null | grep -c '^GPU ' || true)
    if [ "${cards:-0}" -ge 2 ]; then GPU_WHISPER=1; else GPU_WHISPER=0; fi
    if [ "$GPU_WHISPER" = 1 ]; then
        echo "two NVIDIA cards: Whisper runs on the spare one, so its CUDA libraries come too (--no-gpu-whisper skips them)"
    fi
fi
if [ "$GPU_WHISPER" = 1 ]; then
    say "Installing CUDA libraries for Whisper on GPU"
    "$VENV/bin/python" -m pip install --upgrade --quiet "${PIP_FROM[@]}" nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"
fi

say "Launcher"
# a small wrapper: lets Whisper find pip-installed CUDA libraries, keeps HF telemetry off
rm -f "$BIN/phosphor"
cat > "$BIN/phosphor" <<EOF
#!/usr/bin/env bash
export HF_HUB_DISABLE_TELEMETRY=1
libs=\$(ls -d "$VENV"/lib/python3*/site-packages/nvidia/*/lib 2>/dev/null | tr '\n' ':')
[ -n "\$libs" ] && export LD_LIBRARY_PATH="\${libs}\${LD_LIBRARY_PATH:-}"
exec "$VENV/bin/phosphor" "\$@"
EOF
chmod +x "$BIN/phosphor"
echo "wrote $BIN/phosphor"

say "llama.cpp: Phosphor's own engine for the models in your folder"
mkdir -p "$HOME/Phosphor/models"
"$VENV/bin/python" -c "from phosphor import llamacpp; llamacpp.ensure_default_folder()" \
    || echo "  (could not write the folder's README; Phosphor writes it on first use)"
echo "models folder: $HOME/Phosphor/models"
# a copy Phosphor itself runs for /llama update and /llama use
mkdir -p "$DATA" && cp "$SRC/scripts/get-llama.sh" "$DATA/get-llama.sh" && chmod +x "$DATA/get-llama.sh"
ENGINES="${PHOSPHOR_ENGINES:-$HOME/Phosphor/engines}"
if [ -d "$OFF/llama.cpp" ] && [ "$LLAMA" != none ]; then
    # the packs' llama.cpp goes into your archive, then installs from there, offline
    mkdir -p "$ENGINES/llama.cpp"
    for rel in "$OFF"/llama.cpp/*/; do
        tag="$(basename "$rel")"
        mkdir -p "$ENGINES/llama.cpp/$tag"
        cp -n "$rel"* "$ENGINES/llama.cpp/$tag/" 2>/dev/null || true
    done
    tag="$(ls "$OFF/llama.cpp" | sort -V | tail -1)"
    if [ "$LLAMA" != cpu ] && ! command -v nvidia-smi >/dev/null \
            && ! have_vulkan; then
        echo "  no NVIDIA driver and no Vulkan loader: llama.cpp will run on the processor"
        echo "  (install vulkan-loader, or your graphics driver, then /llama use $tag)"
    fi
    PHOSPHOR_DATA="$DATA" PHOSPHOR_ENGINES="$ENGINES" PHOSPHOR_LLAMA_OFFLINE=1 \
        PHOSPHOR_LLAMA_TAG="$tag" "$SRC/scripts/get-llama.sh" "$LLAMA" || \
        echo "llama.cpp could not be installed from the packs; in the app: ⚙ ENGINE"
elif [ "$LLAMA" = none ]; then
    echo "skipped (--llama=none): folder models need llama-server on your PATH"
elif [ "${PHOSPHOR_SKIP_DOWNLOADS:-0}" = 1 ]; then
    echo "skipped (PHOSPHOR_SKIP_DOWNLOADS=1); later: $SRC/scripts/get-llama.sh"
else
    if [ "$LLAMA" != cpu ] && ! command -v nvidia-smi >/dev/null \
            && ! have_vulkan; then
        echo "Installing the Vulkan loader so llama.cpp can use the graphics card"
        pkg_install vulkan-loader libvulkan1 vulkan-icd-loader libvulkan1 || true
    fi
    # llama.cpp's builds need OpenMP's libgomp, which a minimal system may not have
    lc="$(command -v ldconfig || echo /sbin/ldconfig)"
    if ! "$lc" -p 2>/dev/null | grep -q 'libgomp\.so\.1' \
            && ! ls /usr/lib64/libgomp.so.1 /usr/lib/libgomp.so.1 /usr/lib/*-linux-gnu/libgomp.so.1 >/dev/null 2>&1; then
        echo "Installing OpenMP's library (libgomp), which llama.cpp needs"
        pkg_install libgomp libgomp1 gcc-libs libgomp1 || true
    fi
    PHOSPHOR_DATA="$DATA" "$SRC/scripts/get-llama.sh" "$LLAMA" || \
        echo "llama.cpp could not be installed; Strata and LM Studio still work. Retry: $SRC/scripts/get-llama.sh"
fi

say "Config"
# configs written by earlier installers and never edited get replaced quietly
# every config.example.toml ever shipped (and, since 0.16.0, the same files as they read
# in the published history, where a machine name in one comment was taken out)
UNTOUCHED="c3d56b16d2a66403d0963ddea022b95cc046f04a5b778ee0d0de9ac69294999a 1d7411ef388f409f42dc4996edf834940ab98479f8abe2e62194aced6995df10 5a5ac96899319fa11188d41b86e26033930fc1d80638174cd86220b7e9e8e7ff eef9eebb16db937ac354ba8b29fbae4d97b694ccffe2fb48bda6517af1150c60 3ad05e02480b0309cfa010d76fe47f5b65c23d6ec098d3027d6c545c497e2b4f b946f74954b9ceae2e43a01792c9214bfa91906e50d92111c8daafca40078774 5c5cd9956f8256490135489520cf068bcf5983d16d77220e4d66a7168ecfa16e 56a042917602ca2a64f69807cb5608aa45fa0dfdfd61fb105c8059f7853266ba 14ffb906ce69b71877eab837e4a3dfd8c31698a9fb2b48de44e1b378d98b24c7 58ece48b35c92fedde77d9d8fc73968732485dc265f5975c3cd9935f318a9827 0e6bd831bcd6f49c5e23ee4afbd3c3eb9702f62905129bb047e0497c9206e3e4 a07a49fc8d413bfa2adaa952d9c1d87dcc3cefba1028456e362d43ca93f2867f 06600091aaf9836d834b31c568dd5eaa6c729733cd61f0d3398910c00d91b039 9c4fd7bc93867731439d219cc5b0f1531e143cb937237ec94e4f3eab775a97b0 3a0b2d1f76947b186f85f57c082d1d266084bc35a4f1e176f971497bbbbd28dd cea06b6e52bb9625e78e119339ab6b140226f4f08a9df71a60b8bd6eff02f092 fb549d56d9b0c420901b33cb76fdc4e6dba235b4fdd318e2d7179804fe858110 09b466fe165cf6792e56baf1598203cfb05f8d1b763eed7b038703b298fcdc36 1a3cad7f8648a725e64c6cf11bacadb095e99fe2f8fbbdc25f54f73be7dcfb1e dd9127ebb2094760f11ce24434e05d432f3c6fc7a5fbd30abb2c14ff7a04fd8b 6c365624d8f743f0c04834ef8cb71209a1123035fa7e2dbeaa531b10a1759e48 bab422f3e9a1b3b4a570cd769bd2eb2a6ad403ba7c65867f90dd2d7e96525f77"
if [ -f "$CONF/config.toml" ]; then
    cur="$(sha256sum "$CONF/config.toml" | cut -d' ' -f1)"
    if cmp -s "$CONF/config.toml" "$SRC/config.example.toml"; then
        echo "config is already current"
    elif [[ " $UNTOUCHED " == *" $cur "* ]]; then
        cp "$CONF/config.toml" "$CONF/config.toml.old.bak"
        cp "$SRC/config.example.toml" "$CONF/config.toml"
        echo "updated your unedited config (old copy: config.toml.old.bak)"
    else
        cp "$CONF/config.toml" "$CONF/config.toml.bak"
        echo "keeping your edited config (backup: config.toml.bak), adding what is new:"
        # the one change you asked for: answers only, no reading of thoughts
        sed -i 's/^speak_thoughts = true/speak_thoughts = false/' "$CONF/config.toml"
        grep -q '^\[tools\]' "$CONF/config.toml" || {
            printf '\n' >> "$CONF/config.toml"
            sed -n '/^\[tools\]/,/^timeout_s/p' "$SRC/config.example.toml" >> "$CONF/config.toml"
            echo "  added the [tools] section"
        }
        grep -q '^\[lmstudio\]' "$CONF/config.toml" || {
            printf '\n' >> "$CONF/config.toml"
            sed -n '/^\[lmstudio\]/,/^unload_others/p' "$SRC/config.example.toml" >> "$CONF/config.toml"
            echo "  added the [lmstudio] section"
        }
        grep -q '^\[models\]' "$CONF/config.toml" || {
            printf '\n' >> "$CONF/config.toml"
            sed -n '/^\[models\]/,/^folders/p' "$SRC/config.example.toml" >> "$CONF/config.toml"
            echo "  added the [models] section (your models folder)"
        }
        grep -q '^\[llamacpp\]' "$CONF/config.toml" || {
            printf '\n' >> "$CONF/config.toml"
            sed -n '/^\[llamacpp\]/,/^extra_args/p' "$SRC/config.example.toml" >> "$CONF/config.toml"
            echo "  added the [llamacpp] section (Phosphor's own engine)"
        }
        grep -q '^reasoning_effort' "$CONF/config.toml" || \
            sed -i '/^\[strata\]/a reasoning_effort = "none"   # none, low, medium, high' "$CONF/config.toml"
        echo "  speak_thoughts = false; reasoning_effort added (none) if it was missing"
        echo "  tip: set  command = \"auto\"  under [strata] to build the Strata command per machine"
    fi
else
    cp "$SRC/config.example.toml" "$CONF/config.toml"
    echo "wrote $CONF/config.toml"
fi

if [ -d "$OFF" ]; then
    say "Voices, Whisper, the picture engine and models from the packs"
    place() {  # place SRC DEST: move each file in (same disk: instant), never overwrite
        [ -d "$1" ] || return 0
        mkdir -p "$2"
        (cd "$1" && find . -type f) | while IFS= read -r f; do
            mkdir -p "$2/$(dirname "$f")"
            [ -e "$2/$f" ] || mv "$1/$f" "$2/$f"
        done
        echo "  $(basename "$1") -> $2"
    }
    place "$OFF/voices" "$DATA/voices"
    place "$OFF/whisper" "$DATA/whisper"
    place "$OFF/picture-parts" "$HOME/Phosphor/models/picture-parts"
    place "$OFF/models" "$HOME/Phosphor/models"
    for z in "$OFF"/stable-diffusion.cpp/*/*.zip; do
        [ -f "$z" ] || continue
        tag="$(basename "$(dirname "$z")")"
        case "$z" in *-vulkan.zip) kind=vulkan ;; *-x86_64.zip) kind=cpu ;; *) continue ;; esac
        dest="$ENGINES/stable-diffusion.cpp/$tag/$kind"
        if [ ! -x "$dest/sd-server" ]; then
            mkdir -p "$dest" && "$VENV/bin/python" -m zipfile -e "$z" "$dest" \
                && chmod +x "$dest/sd-server" "$dest/sd-cli" 2>/dev/null
            echo "  stable-diffusion.cpp $tag ($kind) -> $dest"
        fi
    done
    have="$(ls "$DATA/whisper" 2>/dev/null | tr '\n' ' ')"
    echo "  Whisper models kept: ${have:-none}  (/whisper switches between them)"
fi

if [ "${PHOSPHOR_SKIP_DOWNLOADS:-0}" = 1 ]; then
    say "Skipping voice and Whisper downloads (PHOSPHOR_SKIP_DOWNLOADS=1, or offline packs)"
else
    say "Voice: $VOICE (one-time download from Hugging Face, checked against its SHA-256)"
    "$BIN/phosphor" --get-voice "$VOICE"
    if grep -q 'en_US-lessac' "$CONF/config.toml" 2>/dev/null; then
        echo "  note: your config uses the Lessac voice, trained on research-only recordings."
        echo "  Phosphor 0.12 defaults to Kokoro (Apache-2.0). Switch any time with /voice kokoro."
    fi
    say "Whisper model $WHISPER (one-time download from Hugging Face)"
    "$VENV/bin/python" -c "
import sys
from faster_whisper import WhisperModel
from phosphor import whisper_models
WhisperModel(whisper_models.path_for(sys.argv[1]), device='cpu', compute_type='int8')
print('whisper', sys.argv[1], 'ready')
" "$WHISPER"
fi

if [ "$STARTER" = 1 ]; then
    say "Starter model (one-time download from Hugging Face)"
    "$BIN/phosphor" --get-model auto || echo "could not download it; in the app, /get tries again"
fi

say "Menu entry and icons"
mkdir -p "$ICONS/scalable/apps" "$ICONS/256x256/apps" "$ICONS/48x48/apps"
cp "$SRC/data/phosphor.svg" "$ICONS/scalable/apps/phosphor.svg"
cp "$SRC/data/phosphor-256.png" "$ICONS/256x256/apps/phosphor.png"
cp "$SRC/data/phosphor-48.png" "$ICONS/48x48/apps/phosphor.png"
cp "$SRC/data/phosphor.svg" "$DATA/phosphor.svg"
[ -f "$ICONS/index.theme" ] || cp /usr/share/icons/hicolor/index.theme "$ICONS/" 2>/dev/null || true
# right-click "Start with Strata" only where Strata is installed (0.18.11)
STRATA_ACTION=""
if command -v strata >/dev/null || [ -x "$HOME/.local/bin/strata" ]; then
    STRATA_ACTION="Actions=launch;

[Desktop Action launch]
Name=Start with Strata
Exec=$BIN/phosphor --launch
"
fi
cat > "$APPS/phosphor.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Phosphor
GenericName=Voice chat for local AI
Comment=Chat and talk with AI models on your own computer (by Cate-Tech)
Exec=$BIN/phosphor
Icon=phosphor
Terminal=false
Categories=Utility;Development;
Keywords=AI;LLM;Strata;llama.cpp;GGUF;voice;whisper;chat;benchmark;
StartupNotify=true
StartupWMClass=phosphor
$STRATA_ACTION
EOF
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t "$ICONS" 2>/dev/null || true
command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 >/dev/null 2>&1 || true
command -v kbuildsycoca5 >/dev/null && kbuildsycoca5 >/dev/null 2>&1 || true  # Plasma 5 (Debian 12)
command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" 2>/dev/null || true
echo "Phosphor is in your app menu (search for Phosphor)."
[ -n "$STRATA_ACTION" ] && echo "Right-click it for 'Start with Strata'."

say "Self-check"
"$BIN/phosphor" --check || true

# Optional: a search engine of your own (SearXNG) for web search. Asked once, default no,
# only when Podman is here, someone is at the keyboard, and the computer is online.
# PHOSPHOR_SEARXNG=yes or no answers it ahead of time.
if command -v podman >/dev/null && ! podman container exists searxng 2>/dev/null \
        && [ "${PHOSPHOR_SKIP_DOWNLOADS:-0}" != 1 ]; then
    answer="${PHOSPHOR_SEARXNG:-}"
    if [ -z "$answer" ] && [ -t 0 ]; then
        say "Private web search (optional)"
        echo "Phosphor's web search asks DuckDuckGo, which limits how often one computer may"
        echo "search. SearXNG is a search engine you run on this computer instead: no account,"
        echo "no limit, reachable from this computer only (a Podman container, about 200 MB)."
        read -r -p "Set up SearXNG now? [y/N] " answer || answer=""
    fi
    case "$answer" in
        y|Y|yes|YES) "$SRC/scripts/setup-searxng.sh" || echo "SearXNG wasn't set up; later: $SRC/scripts/setup-searxng.sh" ;;
        *) if [ -t 0 ]; then echo "Not set up. Any time later: $SRC/scripts/setup-searxng.sh"; fi ;;
    esac
fi

if [ -n "${STRATA_ACTION:-}" ]; then
    say "Done. Start it from the menu or run: phosphor   (or: phosphor --launch for Strata)"
else
    say "Done. Start it from the menu or run: phosphor"
fi
