#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# Publish the version in phosphor/__init__.py: tag it with its CHANGELOG.md entry and push
# the tag. GitHub then builds the AppImage from that tag and makes the Release
# (.github/workflows/appimage.yml); watch it under the repository's Actions tab.
#
#   scripts/tag-release.sh          run from your copy of the repository, on main
#
# It refuses when there's no CHANGELOG entry for the version, when the tag exists, when
# you have uncommitted changes, or when your main isn't exactly GitHub's main.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' phosphor/__init__.py)"
TAG="v$VERSION"
die() { echo "tag-release: $*" >&2; exit 1; }
[ -z "$(git status --porcelain)" ] || die "you have uncommitted changes; commit or stash them first"
git fetch -q origin main --tags
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] \
    || die "your copy isn't GitHub's main: git pull --ff-only origin main"
git rev-parse -q --verify "refs/tags/$TAG" >/dev/null && die "$TAG already exists"
notes="$(python3 scripts/release_notes.py "$VERSION")" || die "no CHANGELOG.md entry for $VERSION"
printf '%s\n' "$notes" | sed '1s/\*\*//g' | git tag -a "$TAG" -F -
git push origin "$TAG"
echo "Pushed $TAG. GitHub is building it: https://github.com/The-Cate-Tech/phosphor/actions"
