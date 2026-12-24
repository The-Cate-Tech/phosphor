#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# dist/phosphor-VERSION.tar.gz            the source
# dist/phosphor-VERSION-vendored.tar      the same plus vendor/, so the RPM builds with no network
#                                         (not compressed: vendor/ already is). rpmbuild -ta finds
#                                         the spec inside.
set -euo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
. "$SRC/scripts/pins.sh"
N="phosphor-$(app_version "$SRC")"
"$SRC/scripts/fetch-vendor.sh"
mkdir -p "$SRC/dist"
[ -z "$(git -C "$SRC" status --porcelain)" ] || echo "Note: changes that are not committed are not in the tarballs." >&2
git -C "$SRC" archive --format=tar --prefix="$N/" HEAD | gzip -9n > "$SRC/dist/$N.tar.gz"
T="$SRC/dist/$N-vendored.tar"
# one pax archive written in one go: some wheel names are longer than the ustar format that
# git archive writes allows, and GNU tar won't append them to one
W="$(mktemp -d)"; trap 'rm -rf "$W"' EXIT
git -C "$SRC" archive --format=tar --prefix="$N/" HEAD | tar xf - -C "$W"
cp -r "$SRC/vendor" "$W/$N/vendor"
when="$(git -C "$SRC" log -1 --format=%ct HEAD)"
tar cf "$T" -H pax --sort=name --owner=0 --group=0 --numeric-owner --mtime="@$when" \
    --pax-option=exthdr.name=%d/PaxHeaders/%f,delete=atime,delete=ctime -C "$W" "$N"
say "dist/$N.tar.gz ($(du -h "$SRC/dist/$N.tar.gz" | cut -f1)) and dist/$N-vendored.tar ($(du -h "$T" | cut -f1))"
