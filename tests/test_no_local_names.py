# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""No computer's own name in the repository (the suite's rule of 2027-01-01).

Not the name a network gave a machine, not an account's prompt, not a home folder: not in
a file, and not in who a commit or a tag says made it. It had happened four ways: a test
built from a pasted terminal line, tags signed with git's own guess (ACCOUNT@COMPUTER),
packages that name the computer that built them, and a picture of a real window.

This test can't know the real names, and must not: written here they would be public.
So it holds every file to made-up ones. A prompt, a home folder, a tailnet name or a
name that carries an address is either one of those below, or the test fails and says
where. Where the real names are known, on the maintainer's computers, git is told never
to sign with a guessed name and rpm is told the build host; scripts/tag-release.sh checks
the tag itself before it is made.

Adding a name to a list below is saying "I made this one up". Don't add one you read
off a screen."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# the only tailnet, accounts and computers that files may name
TAILNETS = {"tail1234"}
ACCOUNTS = {"you", "user", "otheruser", "alex", "me", "w", "x"}
PROMPT_HOSTS = {"this-computer", "syn-2001-0db8-0000-0000-0000-0000-0000-0001"}
# tailnet addresses (100.64.0.0/10): the range itself and four invented ones
TAILNET_ADDRESSES = {"100.64.0.0", "100.64.0.9", "100.101.102.103", "100.101.102.104",
                     "100.101.102.105"}
# text that is other people's and stays as they wrote it
# (and this file, whose examples of what is caught would otherwise catch themselves)
NOT_OURS = ("LICENSE", "phosphor/fontfiles/", "tests/data/phosphor-search-0.1.0/",
            "tests/test_no_local_names.py")

TS_NET = re.compile(rb"\b[A-Za-z0-9-]+\.([A-Za-z0-9-]+)\.ts\.net\b")
PROMPT = re.compile(rb"(?<![\w.@/-])([a-z_][a-z0-9_.-]{0,31})@([A-Za-z0-9][A-Za-z0-9.-]{0,62}):[~/]")
HOME = re.compile(rb"/home/([A-Za-z0-9_.-]+)/")
# a name an internet provider or a cloud gives a machine carries its address:
# syn-2600-..., ip-10-0-0-7, c-73-12-..., pool-96-...
CARRIES_V6 = re.compile(rb"\b[a-z]{1,8}-((?:[0-9a-f]{1,4}-){5,7}[0-9a-f]{1,4})\b", re.I)
CARRIES_V4 = re.compile(rb"\b(?:ip|c|pool|static|dyn|dhcp|host|cpe|syn)-((?:\d{1,3}-){3}\d{1,3})\b", re.I)
TAILNET_ADDRESS = re.compile(rb"(?<![\d.])100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}(?![\d.])")
DOC_V4 = ("192-0-2-", "198-51-100-", "203-0-113-")


def _tracked() -> list[Path]:
    if shutil.which("git") is None or not (ROOT / ".git").exists():
        pytest.skip("not a git checkout: the files are checked where they are pushed from")
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [ROOT / p.decode() for p in out.split(b"\0")
            if p and not p.decode().startswith(NOT_OURS)]


def _problems(data: bytes) -> list[str]:
    bad = []
    for m in TS_NET.finditer(data):
        if m.group(1).decode() not in TAILNETS:
            bad.append(f"a tailnet name that isn't the made-up one: {m.group(0).decode()}")
    for m in PROMPT.finditer(data):
        user, host = m.group(1).decode(), m.group(2).decode()
        if user not in ACCOUNTS or host not in PROMPT_HOSTS:
            bad.append(f"a terminal prompt with an account or computer that isn't made up: {user}@{host}")
    for m in HOME.finditer(data):
        if m.group(1).decode() not in ACCOUNTS:
            bad.append(f"a home folder that isn't a made-up account's: /home/{m.group(1).decode()}/")
    for m in CARRIES_V6.finditer(data):
        if not m.group(1).lower().startswith(b"2001-0db8-"):
            bad.append("a computer's name that carries a real-looking address (use 2001-0db8-...): "
                       + m.group(0).decode())
    for m in CARRIES_V4.finditer(data):
        if not m.group(1).decode().startswith(DOC_V4):
            bad.append("a computer's name that carries a real-looking address (use 192-0-2-...): "
                       + m.group(0).decode())
    for m in TAILNET_ADDRESS.finditer(data):
        if m.group(0).decode() not in TAILNET_ADDRESSES:
            bad.append(f"a tailnet address that isn't one of the made-up ones: {m.group(0).decode()}")
    return bad


def test_every_file_names_only_made_up_computers_and_accounts():
    found = []
    for path in _tracked():
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if b"\0" in data[:4000]:
            continue  # a picture or a font: looked at by eye (docs/TESTING.md says when)
        found += [f"{path.relative_to(ROOT)}: {p}" for p in _problems(data)]
    assert not found, ("\n".join(found[:20])
                       + "\nUse a made-up name from tests/test_no_local_names.py, never one read off a screen.")


@pytest.mark.parametrize("text, caught", [
    (b"ssh pc.tail9f3c21.ts.net", True),
    (b"dana@greybox:~/Downloads$ phosphor", True),
    (b"File \"/home/dana/.local/share/phosphor/x.py\"", True),
    (b"gethostname -> syn-2600-1700-1a2b-3c4d-0000-0000-0000-00ff", True),
    (b"from ip-172-31-4-9.ec2.internal", True),
    (b"tailscale ip -> 100.87.12.4", True),
    (b"ssh desktop.tail1234.ts.net; alex@syn-2001-0db8-0000-0000-0000-0000-0000-0001:~$ ls", False),
    (b"you@this-computer:~$ phosphor   /home/you/Phosphor/models   100.101.102.103", False),
    (b"git clone git@github.com:The-Cate-Tech/phosphor.git  https://me:pw@host.org/x", False),
    (b"version 1.2.3-4-5-6-7-8, sha 0a1b2c3d, mailto:someone@example.org", False),
])
def test_the_check_tells_a_pasted_name_from_a_made_up_one(text, caught):
    assert bool(_problems(text)) is caught, _problems(text)


def test_commits_and_tags_here_say_who_made_them_without_a_computers_name():
    """git's own guess for a missing name is ACCOUNT@COMPUTER. Looks at what this checkout
    holds (on GitHub's machines that is the newest commit); the release script checks the
    tag before it is made."""
    if shutil.which("git") is None or not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    mails = set(subprocess.run(["git", "log", "-200", "--format=%ae%n%ce"], cwd=ROOT,
                               capture_output=True, text=True).stdout.split())
    local = re.compile(r"@([^.@]+|.*\.(lan|local|localdomain|internal|home|home\.arpa|ts\.net))$", re.I)
    assert not [m for m in mails if local.search(m)], "a commit here names a computer in its address"


def test_a_package_never_names_the_computer_that_built_it():
    """rpm writes the building computer's name into every package (BUILDHOST). Nineteen of
    the suite's published packages carried the maintainer's workstation that way."""
    specs = [ROOT / "packaging" / kind / "phosphor-local-ai.spec" for kind in ("rpm", "fedora")]
    here = [s for s in specs if s.exists()]  # a release archive holds only one of the two
    assert here
    for spec in here:
        assert "%global _buildhost localhost" in spec.read_text(), spec
