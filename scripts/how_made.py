#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Print "How this release was made" for a release's notes.

The suite's rule since 2026-12-31: a release says which version and commit it is, what it
was built on, the RPM's SHA-256, which tests ran there, and what wasn't tested. The
release workflow (.github/workflows/appimage.yml) calls this once everything is built:

    scripts/how_made.py --tag v0.21.0 --commit SHA --rpm-info FILE --sums SHA256SUMS \\
        --appimage-on "Ubuntu 22.04.5 LTS" --checks "success URL" --build-url URL

FILE is what the RPM's build job wrote down: the lines "os=", "rpmbuild=", "rpm=" and
"sha256=". Nothing here reads a build log: logs hold user names and folder paths.

Exits 1 when the RPM's checksum isn't the one in SHA256SUMS: the file that is published
must be the file that was built and tried.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO = "https://github.com/The-Cate-Tech/phosphor"
_SHA = re.compile(r"^[0-9a-f]{64}$")
_COMMIT = re.compile(r"^[0-9a-f]{7,40}$")


def read_info(path: Path) -> dict:
    """The "key=value" lines of the RPM job's note. A value may hold spaces and brackets
    ("Rocky Linux release 10.1 (Red Quartz)"); it is one line, cut at 120 characters."""
    info = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and key in ("os", "rpmbuild", "rpm", "sha256"):
            info[key] = " ".join(value.split())[:120]
    return info


def in_sums(sums: str, name: str) -> str | None:
    """The checksum SHA256SUMS gives for a file, or None when it isn't listed."""
    for line in sums.splitlines():
        digest, _, listed = line.strip().partition(" ")
        if listed.strip().lstrip("*") == name:
            return digest
    return None


def checks_sentence(checks: str) -> str:
    """What is known of the checks on this commit. `checks` is "CONCLUSION URL", as the
    workflow read it from GitHub, or empty when it couldn't be read."""
    conclusion, _, url = checks.strip().partition(" ")
    url = url.strip()
    link = f" ([the run]({url}))" if url.startswith("https://") else ""
    if conclusion == "success":
        return ("the test suite on Linux and on Windows, an AppImage build, and the Fedora "
                "package's build, install and start all ran on this commit and passed" + link + ".")
    if conclusion and conclusion != "null":
        return (f"the checks on this commit ended as `{conclusion}`, not as passed{link}. "
                "Read that before relying on this build.")
    return ("the checks run on every push to main (the test suite on Linux and on Windows, "
            "an AppImage build, the Fedora package). Their result for this commit couldn't "
            "be read while these notes were written.")


def section(tag: str, commit: str, info: dict, appimage_on: str = "", checks: str = "",
            build_url: str = "", repo: str = REPO) -> str:
    version = tag.lstrip("v")
    built = f" ([the build]({build_url}))" if build_url.startswith("https://") else ""
    lines = [
        "## How this release was made",
        "",
        f"- **Version and commit:** {version}, commit `{commit}` (tag `{tag}`). GitHub Actions "
        f"built it from that commit on GitHub's own machines{built}.",
        f"- **The RPM** (`{info['rpm']}`) was built in a container of {info['os']}, with rpm "
        f"{info['rpmbuild']} and with no network once its parts were fetched. SHA-256: "
        f"`{info['sha256']}`. The Phosphor repository signs a copy of it, so the file that "
        "`dnf` or your software app installs has a signature and a different checksum.",
    ]
    if appimage_on:
        lines.append(f"- **The AppImage** was built on {appimage_on}.")
    lines += [
        "- **Tests in this build:** the RPM was installed with `dnf` in that container, "
        "started (`phosphor --version`), compared with its own file list (`rpm -V`), its "
        "store listing was validated, and it was removed again. The AppImage was started "
        "once (`--version`).",
        "- **Tests before the tag:** " + checks_sentence(checks),
        "- **Not tested in this build:** anything with a window, a desktop, a graphics card, "
        "a microphone, a speaker or a phone. What was tried for this version, on what, and "
        f"what wasn't, is in [docs/TESTING.md]({repo}/blob/{tag}/docs/TESTING.md).",
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--tag", required=True)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--rpm-info", required=True, type=Path)
    ap.add_argument("--sums", type=Path)
    ap.add_argument("--appimage-on", default="")
    ap.add_argument("--checks", default="")
    ap.add_argument("--build-url", default="")
    a = ap.parse_args(argv)
    info = read_info(a.rpm_info)
    missing = [k for k in ("os", "rpmbuild", "rpm", "sha256") if not info.get(k)]
    if missing:
        print(f"how_made: {a.rpm_info} doesn't say: {', '.join(missing)}", file=sys.stderr)
        return 1
    if not _SHA.match(info["sha256"]) or not _COMMIT.match(a.commit):
        print("how_made: that isn't a SHA-256 or a commit", file=sys.stderr)
        return 1
    if a.sums is not None:
        listed = in_sums(a.sums.read_text(encoding="utf-8"), info["rpm"])
        if listed != info["sha256"]:
            print(f"how_made: {info['rpm']} was built as {info['sha256']}, but SHA256SUMS "
                  f"says {listed}: not the file that was built and tried", file=sys.stderr)
            return 1
    print()
    print(section(a.tag, a.commit, info, " ".join(a.appimage_on.split())[:80], a.checks,
                  a.build_url), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
