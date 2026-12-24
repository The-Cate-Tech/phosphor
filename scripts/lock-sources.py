# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Write packaging/bundle-sources.txt: the source packages (from PyPI) of the GPL and LGPL parts
the RPM carries, at the versions in packaging/bundle-requirements.txt, each with its SHA-256.
scripts/fetch-vendor.sh downloads them into vendor/sources, so the vendored tarball that every
release offers holds the source beside the binaries, as the GPL asks. Qt and FFmpeg are too big
for that and are covered as the AppImage covers them: where to get them, and the written offer in
THIRD-PARTY.md (docs/LICENSING.md).

python3 scripts/lock-sources.py      (needs the network; run after scripts/lock-bundle.sh)
"""
import json
import pathlib
import re
import sys
import urllib.request

COPYLEFT = ("piper-tts", "pyte", "av")   # GPL-3.0-or-later, LGPL-3.0, PyAV (carries GPL FFmpeg)
ROOT = pathlib.Path(__file__).resolve().parent.parent
req = (ROOT / "packaging/bundle-requirements.txt").read_text()
out = ["# name version file sha256 url  (written by scripts/lock-sources.py; don't edit by hand)"]
for name in COPYLEFT:
    m = re.search(rf"^{re.escape(name)}==(\S+)", req, re.M)
    if not m:
        sys.exit(f"{name} isn't in packaging/bundle-requirements.txt")
    ver = m.group(1)
    info = json.load(urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{ver}/json", timeout=60))
    sd = next((u for u in info["urls"] if u["packagetype"] == "sdist"), None)
    if not sd:
        sys.exit(f"PyPI has no source package for {name} {ver}")
    out.append(f"{name} {ver} {sd['filename']} {sd['digests']['sha256']} {sd['url']}")
(ROOT / "packaging/bundle-sources.txt").write_text("\n".join(out) + "\n")
print("\n".join(out))
