#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# Set up SearXNG (searxng.org, AGPL-3.0): a search engine of your own, on this computer,
# for Phosphor's web search (/search searxng). It asks Brave, Mojeek, Bing, Wikipedia and
# others and merges what they find: no account, no key, no limit on how often you search.
#
#   scripts/setup-searxng.sh          set it up (asks first) and start it
#
# What it does, and nothing else:
#   ~/.config/searxng/settings.yml    created if missing: SearXNG's defaults, a random
#                                     secret key, JSON answers switched on (Phosphor reads
#                                     those), its rate limiter off (only you use it)
#   ~/.cache/searxng/                 SearXNG's cache
#   a Podman container "searxng"      docker.io/searxng/searxng, reachable on this
#                                     computer only: 127.0.0.1:8888
# Phosphor never runs this by itself. install.sh asks whether to (default: no).
# Remove it again: podman rm -f searxng && rm -rf ~/.config/searxng ~/.cache/searxng
set -euo pipefail

PORT="${SEARXNG_PORT:-8888}"
IMAGE="${SEARXNG_IMAGE:-docker.io/searxng/searxng:latest}"
CONF="$HOME/.config/searxng"
CACHE="$HOME/.cache/searxng"

if ! command -v podman >/dev/null 2>&1; then
    echo "Podman isn't installed: sudo dnf install podman (Fedora, Rocky, RHEL),"
    echo "sudo apt install podman (Debian, Ubuntu, Mint) or sudo pacman -S podman (Arch)."
    echo "(Docker works too: docs/WEB-TOOLS.md shows the same command with docker.)"
    exit 1
fi
if podman container exists searxng 2>/dev/null; then
    echo "A container named searxng already exists: starting it (nothing else changed)."
    podman start searxng >/dev/null
else
    mkdir -p "$CONF" "$CACHE"
    if [ ! -f "$CONF/settings.yml" ]; then
        printf 'use_default_settings: true\nserver:\n  secret_key: "%s"\n  limiter: false\nsearch:\n  formats: [html, json]\n' \
            "$(openssl rand -hex 32 2>/dev/null || head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')" \
            > "$CONF/settings.yml"
        chmod 600 "$CONF/settings.yml"
        echo "wrote $CONF/settings.yml"
    else
        echo "kept your $CONF/settings.yml (it needs  formats: [html, json]  under  search:)"
    fi
    echo "fetching $IMAGE (about 200 MB, once)..."
    podman run -d --name searxng -p "127.0.0.1:$PORT:8080" \
        -v "$CONF:/etc/searxng:Z" -v "$CACHE:/var/cache/searxng:Z" "$IMAGE" >/dev/null
fi
for _ in $(seq 1 30); do
    if curl -fsS --noproxy 127.0.0.1 "http://127.0.0.1:$PORT/search?q=test&format=json" \
            -o /dev/null 2>/dev/null; then
        echo "SearXNG answers at http://127.0.0.1:$PORT. In Phosphor: /search searxng"
        echo "After a reboot: podman start searxng"
        exit 0
    fi
    sleep 1
done
echo "SearXNG was started but isn't answering yet; give it a minute, then: podman logs searxng"
