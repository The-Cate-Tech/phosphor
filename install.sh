#!/usr/bin/env bash
# Phosphor installer for Rocky Linux 10 (user space; asks for sudo only if an
# audio tool is missing). Safe to run again: it updates in place.
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/phosphor"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}/phosphor"
VENV="$DATA/venv"
BIN="$HOME/.local/bin"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
VOICE="${PHOSPHOR_VOICE:-en_US-lessac-medium}"
WHISPER="${PHOSPHOR_WHISPER:-small.en}"
export HF_HUB_DISABLE_TELEMETRY=1

say() { printf '\n\033[32m==>\033[0m %s\n' "$*"; }

say "Checking Python"
python3 - <<'EOF'
import sys
if sys.version_info < (3, 11):
    sys.exit(f"Python 3.11+ needed, found {sys.version.split()[0]}")
print("python", sys.version.split()[0])
EOF

say "Checking audio tools"
have_rec=0; have_play=0
for t in pw-cat parecord arecord; do command -v "$t" >/dev/null && have_rec=1; done
for t in pw-cat paplay aplay; do command -v "$t" >/dev/null && have_play=1; done
if [ "$have_rec$have_play" = 11 ]; then
    echo "found: $(command -v pw-cat parecord paplay arecord aplay 2>/dev/null | tr '\n' ' ')"
else
    echo "Missing a mic or speaker tool. Installing pipewire-utils (provides pw-cat)."
    sudo dnf install -y pipewire-utils
fi

say "Creating the app environment in $VENV"
mkdir -p "$DATA" "$CONF" "$BIN" "$APPS" "$DATA/voices"
python3 -m venv "$VENV"
"$VENV/bin/python" -m pip install --upgrade --quiet pip
"$VENV/bin/python" -m pip install --upgrade --quiet "$SRC"
ln -sfn "$VENV/bin/phosphor" "$BIN/phosphor"

say "Config"
if [ -f "$CONF/config.toml" ]; then
    echo "keeping your existing $CONF/config.toml"
else
    cp "$SRC/config.example.toml" "$CONF/config.toml"
    echo "wrote $CONF/config.toml"
fi
mkdir -p "$CONF/plugins"

if [ "${PHOSPHOR_SKIP_DOWNLOADS:-0}" = 1 ]; then
    say "Skipping voice and Whisper downloads (PHOSPHOR_SKIP_DOWNLOADS=1)"
else
    say "Downloading Piper voice $VOICE (one time, from Hugging Face)"
    if [ -f "$DATA/voices/$VOICE.onnx" ]; then
        echo "already have it"
    else
        "$VENV/bin/phosphor" --get-voice "$VOICE"
    fi

    say "Downloading Whisper model $WHISPER (one time, from Hugging Face)"
    "$VENV/bin/python" -c "
import sys
from faster_whisper import WhisperModel
WhisperModel(sys.argv[1], device='cpu', compute_type='int8')
print('whisper', sys.argv[1], 'ready')
" "$WHISPER"
fi

say "Menu entry and icon"
cp "$SRC/data/phosphor.svg" "$DATA/phosphor.svg"
cat > "$APPS/phosphor.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Phosphor
GenericName=Voice chat for local AI
Comment=Retro voice front-end for the Strata local LLM engine
Exec=$BIN/phosphor
Icon=$DATA/phosphor.svg
Terminal=false
Categories=Utility;Development;
Keywords=AI;LLM;Strata;voice;whisper;
EOF
command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 >/dev/null 2>&1 || true
command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" 2>/dev/null || true

say "Self-check"
"$VENV/bin/phosphor" --check || true

say "Done. Start it from the menu (Phosphor) or run: phosphor"
