# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.16.4: what the start-to-finish audit found (docs/AUDIT-0.16.4.md), kept fixed."""

import os
import re
import subprocess
from pathlib import Path

import pytest

import phosphor
from phosphor import config

ROOT = Path(__file__).resolve().parent.parent


def test_every_request_carries_the_same_plain_user_agent():
    # Wikimedia's policy: name/version (contact). Major.minor only, and nothing about
    # you or your machine (0.17.0: 0.16.4's version-less string was refused by Wikipedia)
    major_minor = ".".join(phosphor.__version__.split(".")[:2])
    assert phosphor.USER_AGENT == (f"Phosphor/{major_minor} "
                                   "(https://github.com/The-Cate-Tech/phosphor)")
    for py in (ROOT / "phosphor").rglob("*.py"):
        text = py.read_text()
        for m in re.finditer(r"User-Agent[\"']\s*:\s*([^,}\n]+)", text):
            assert "USER_AGENT" in m.group(1), f"{py.name}: {m.group(0)}"


@pytest.mark.parametrize("ref", ["..", ".", "../../x", "v1;rm", "a b", "v0.16.4/.."])
def test_get_phosphor_refuses_a_tag_that_is_not_a_release_name(tmp_path, ref):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for tool in ("curl", "tar", "sha256sum"):  # nothing is fetched: it must stop first
        (bin_ / tool).write_text("#!/bin/sh\necho called >> \"$HOME/called\"\nexit 1\n")
        (bin_ / tool).chmod(0o755)
    env = dict(os.environ, PATH=f"{bin_}:/usr/bin:/bin", HOME=str(tmp_path),
               PHOSPHOR_REF=ref, XDG_DATA_HOME=str(tmp_path / "data"))
    if os.geteuid() == 0:
        pytest.skip("the script refuses root before it reads the tag")
    r = subprocess.run(["bash", str(ROOT / "scripts/get-phosphor.sh")], env=env,
                       capture_output=True, text=True)
    assert r.returncode != 0 and "not a release name" in r.stderr
    assert not (tmp_path / "called").exists()


def test_strata_start_timeout_has_a_default_and_is_in_the_example():
    assert config.DEFAULTS["strata"]["start_timeout"] == 600
    example = (ROOT / "config.example.toml").read_text()
    assert "start_timeout = 600" in example


def test_offline_packs_fetch_the_build_get_llama_installs():
    pinned = re.search(r'^PINNED="(b\d+)"', (ROOT / "scripts/get-llama.sh").read_text(), re.M)
    packs = re.search(r'^LLAMA_BUILD = "(b\d+)"', (ROOT / "scripts/offline_packs.py").read_text(),
                      re.M)
    assert pinned and packs and pinned.group(1) == packs.group(1)
    assert int(pinned.group(1)[1:]) >= 12969  # Qwen 4's pre-tokenizer
