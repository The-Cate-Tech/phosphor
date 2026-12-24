#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# What building Phosphor's packages needs on Rocky/RHEL 10. Shows what is missing; dnf then asks
# before it installs anything. All of it is in BaseOS and AppStream.
set -euo pipefail
need=(rpm-build python3 python3-pip git-core curl tar gzip binutils desktop-file-utils
      libappstream-glib appstream mesa-libGL mesa-libEGL fontconfig libxkbcommon dbus-libs)
missing=(); for p in "${need[@]}"; do rpm -q --quiet "$p" || missing+=("$p"); done
[ ${#missing[@]} -eq 0 ] && { echo "Everything needed to build Phosphor's packages is installed."; exit 0; }
echo "Missing: ${missing[*]}"
sudo dnf install "${missing[@]}"
