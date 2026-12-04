#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# Phosphor in one line, without cloning anything:
#
#   curl -fsSL https://raw.githubusercontent.com/The-Cate-Tech/phosphor/main/scripts/get-phosphor.sh | bash
#
# It downloads the newest Phosphor release from GitHub, checks it against the release's
# SHA256SUMS when one is published, unpacks it into ~/.local/share/phosphor/src and runs
# its install.sh (which asks for sudo only to install a missing audio tool). Run it again
# to upgrade; your settings and models stay. Arguments go to install.sh:
#
#   curl -fsSL .../get-phosphor.sh | bash -s -- --starter      also fetch a starter model
#
#   PHOSPHOR_REPO=owner/name   another GitHub repository (a fork)
#   PHOSPHOR_REF=v0.11.0       a particular release tag, or "main" for the newest code
#
# Prefer to read it first (you should): curl -fsSL URL -o get-phosphor.sh; less it; bash it.
set -euo pipefail

REPO="${PHOSPHOR_REPO:-The-Cate-Tech/phosphor}"
REF="${PHOSPHOR_REF:-latest}"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/phosphor"
DEST="$DATA/src"

say() { printf '\033[1;32m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31mxx\033[0m %s\n' "$*" >&2; exit 1; }

[ "$(uname -s)" = Linux ] || die "Phosphor runs on Linux."
[ "$(id -u)" -ne 0 ] || die "Run this as yourself, not root: it installs into your home folder."
for t in curl tar sha256sum; do command -v "$t" >/dev/null || die "needs $t"; done

if [ "$REF" = latest ]; then
    # the newest release's tag, from where github.com/OWNER/REPO/releases/latest points
    url="$(curl -fsSLI -o /dev/null -w '%{url_effective}' "https://github.com/$REPO/releases/latest")" \
        || die "can't reach github.com/$REPO"
    TAG="${url##*/}"
    [ -n "$TAG" ] && [ "$TAG" != latest ] || die "github.com/$REPO has no release yet (PHOSPHOR_REF=main for the newest code)"
    TARBALL="https://github.com/$REPO/archive/refs/tags/$TAG.tar.gz"
    SUMS="https://github.com/$REPO/releases/download/$TAG/SHA256SUMS"
elif [ "$REF" = main ]; then
    TAG=main
    TARBALL="https://github.com/$REPO/archive/refs/heads/main.tar.gz"
    SUMS=""
else
    TAG="$REF"
    TARBALL="https://github.com/$REPO/archive/refs/tags/$TAG.tar.gz"
    SUMS="https://github.com/$REPO/releases/download/$TAG/SHA256SUMS"
fi

# the tag names a folder that gets replaced below: only a plain version name will do
case "$TAG" in
    ""|.|..|*[!A-Za-z0-9._-]*) die "not a release name: '$TAG'" ;;
esac

WORK="$(mktemp -d -t get-phosphor.XXXXXX)"
trap 'rm -rf "$WORK"' EXIT
say "Downloading Phosphor $TAG from github.com/$REPO"
curl -fSL --progress-bar -o "$WORK/phosphor-$TAG.tar.gz" "$TARBALL" || die "download failed"

if [ -n "$SUMS" ] && curl -fsSL -o "$WORK/SHA256SUMS" "$SUMS" 2>/dev/null; then
    want="$(grep -E "[[:space:]]\*?phosphor-$TAG\.tar\.gz$" "$WORK/SHA256SUMS" | cut -d' ' -f1 || true)"
    if [ -n "$want" ]; then
        have="$(sha256sum "$WORK/phosphor-$TAG.tar.gz" | cut -d' ' -f1)"
        [ "$have" = "$want" ] || die "checksum mismatch: the download isn't the published release"
        say "Checksum matches the release's SHA256SUMS"
    else
        say "The release's SHA256SUMS doesn't list this archive; not checked"
    fi
else
    say "No SHA256SUMS published for $TAG; not checked"
fi

mkdir -p "$DEST"
rm -rf "${DEST:?}/${TAG:?}"
mkdir -p "$DEST/$TAG"
tar -xzf "$WORK/phosphor-$TAG.tar.gz" -C "$DEST/$TAG" --strip-components=1
[ -x "$DEST/$TAG/install.sh" ] || die "the archive has no install.sh"
ln -sfn "$TAG" "$DEST/current"
say "Unpacked into $DEST/$TAG; running its installer"
cd "$DEST/$TAG"
exec ./install.sh "$@"
