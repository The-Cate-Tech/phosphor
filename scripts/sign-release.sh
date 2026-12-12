#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# Sign a release's AppImage on this computer, so Phosphor's update button can trust it.
#
#   scripts/sign-release.sh --new-key   make the release key (once, ever)
#   scripts/sign-release.sh [VERSION]   sign that release (default: the version in
#                                       phosphor/__init__.py); tag-release.sh runs this
#
# GitHub builds the AppImage; this waits for it, downloads it, checks it against
# SHA256SUMS, signs it with the key in ~/.config/phosphor-release/ (asking for its
# passphrase), checks the signature the way Phosphor will, and adds
# Phosphor-x86_64.AppImage.minisig to the release: with the gh command if it is signed in,
# otherwise it tells you which file to drag onto the release page.
#
# The private key never leaves this computer, and never goes to GitHub: that's the point.
# A stolen GitHub account can upload a bad AppImage and a matching checksum, but it can't
# sign. Back the key up offline: lose it and Phosphors already out there can't take signed
# updates any more.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
ROOT="$PWD"
REPO="The-Cate-Tech/phosphor"
ASSET="Phosphor-x86_64.AppImage"
KEY="${XDG_CONFIG_HOME:-$HOME/.config}/phosphor-release/release.key"
die() { echo "sign-release: $*" >&2; exit 1; }

# the Python install.sh made has what signing needs (the cryptography package)
PY="${PHOSPHOR_PYTHON:-${XDG_DATA_HOME:-$HOME/.local/share}/phosphor/venv/bin/python}"
[ -x "$PY" ] || PY=python3
"$PY" -c 'import cryptography' 2>/dev/null \
    || die "this Python lacks the cryptography package: run ./install.sh first"
signing() { PYTHONPATH="$ROOT" "$PY" -m phosphor.signing "$@"; }

if [ "${1:-}" = "--new-key" ]; then
    [ ! -e "$KEY" ] || die "there is a release key already ($KEY). A second one would \
lock out every Phosphor that trusts the first."
    signing new-key
    cat <<EOF

Done. Two things now:
 1. Back up $KEY (and its passphrase, kept apart from it) somewhere offline.
 2. Put the public key in the repository, so the next release carries it:
      git add phosphor/release.pub && git commit -m "Release signing key" && git push origin main
EOF
    exit 0
fi

VERSION="${1:-$(sed -n 's/^__version__ = "\(.*\)"/\1/p' phosphor/__init__.py)}"
VERSION="${VERSION#v}"
TAG="v$VERSION"
[ -f "$KEY" ] || die "no release key yet: scripts/sign-release.sh --new-key makes one"
[ -s phosphor/release.pub ] || die "phosphor/release.pub is missing: it comes with the key"
URL="https://github.com/$REPO/releases/download/$TAG"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
echo "Waiting for GitHub to finish building $TAG (usually 10 to 15 minutes; Ctrl+C is safe,"
echo "and scripts/sign-release.sh $VERSION picks up again later)..."
for _ in $(seq 1 90); do  # 45 minutes
    if curl -fsIL -o /dev/null "$URL/SHA256SUMS" && curl -fsIL -o /dev/null "$URL/$ASSET"; then
        break
    fi
    sleep 30
done
curl -fsSL -o "$work/SHA256SUMS" "$URL/SHA256SUMS" || die "$TAG has no SHA256SUMS yet"
echo "Downloading the AppImage GitHub built..."
curl -fL --progress-bar -o "$work/$ASSET" "$URL/$ASSET" || die "couldn't download $ASSET"
( cd "$work" && grep " $ASSET\$" SHA256SUMS | sha256sum -c --quiet - ) \
    || die "the download doesn't match SHA256SUMS: not signed"

echo "Signing $ASSET $VERSION:"
signing sign "$work/$ASSET" "$VERSION" >/dev/null
SIG="$work/$ASSET.minisig"
echo "Signed, and the signature checks out the way Phosphor will check it."

if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
    gh release upload "$TAG" "$SIG" --clobber -R "$REPO"
    echo "Added $ASSET.minisig to https://github.com/$REPO/releases/tag/$TAG"
else
    mkdir -p "$ROOT/dist"
    cp "$SIG" "$ROOT/dist/$ASSET.minisig"
    cat <<EOF
The gh command isn't here (or isn't signed in), so add the signature by hand:
  1. open https://github.com/$REPO/releases/edit/$TAG
  2. drag $ROOT/dist/$ASSET.minisig onto "Attach binaries" (keep that exact name)
  3. press "Update release"
Until it's there, Phosphor's update button says this release isn't signed yet.
EOF
fi
