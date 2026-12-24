# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
# shellcheck shell=bash disable=SC2034
# Versions and SHA-256 hashes of what the RPM carries (docs/DECISIONS.md, "The RPM"). The Python
# packages are pinned in packaging/bundle-requirements.txt. The same CPython build as Phosphor
# Calculator, so the suite's Python apps share one known interpreter.
PY="3.12"
PY_FULL="3.12.16"
PBS_RELEASE="20261211"
PBS_SHA_INSTALL="cd959f38722c05b785b263c2514ef9fae32ee0f216de415986e673d6af73dda7"
QT_VERSION="6.12.1"
PBS_URL="https://github.com/astral-sh/python-build-standalone/releases/download/$PBS_RELEASE"
PBS_BASE="cpython-$PY_FULL+$PBS_RELEASE-x86_64-unknown-linux-gnu"
PY_INSTALL="$PBS_BASE-install_only.tar.gz"
PKG="phosphor-local-ai"                    # the RPM's name (the store lists "Phosphor Local AI")
APP_ID="io.github.the_cate_tech.Phosphor"  # desktop file, store listing and icon names
app_version() { sed -n 's/^__version__ = "\(.*\)"/\1/p' "$1/phosphor/__init__.py"; }
say() { printf '\033[1;32m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m%s\033[0m\n' "$*" >&2; exit 1; }
