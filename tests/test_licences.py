# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""The licence stays true from one version to the next (docs/LICENSING.md, "Keeping it
true"). These fail loudly when something new arrives unchecked."""

import hashlib
import importlib.metadata as md
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
GPL3_SHA256 = "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986"  # gnu.org text
HEADER = ("# SPDX-License-Identifier: GPL-3.0-or-later\n"
          "# Copyright (C) 2026 Dennis Godowsky\n")
ALLOWED = ("MIT", "BSD", "ISC", "Apache", "PSF", "Python Software Foundation", "MPL-2.0",
           "Mozilla Public License 2.0", "LGPL-3", "LGPLv3", "Lesser General Public License v3",
           "GPL-3.0", "GPLv3", "Zlib", "CC0", "0BSD")
# Packages whose wheels ship no licence text, and the file in licenses/ that covers them
CARRIED = {"ctranslate2": "MIT-CTranslate2.txt", "tokenizers": "Apache-2.0.txt",
           "flatbuffers": "Apache-2.0.txt", "pyside6": "LGPL-3.0.txt",
           "pyside6-essentials": "LGPL-3.0.txt", "pyside6-addons": "LGPL-3.0.txt",
           "pyside6-pdf": "LGPL-3.0.txt", "pyside6-webengine": "LGPL-3.0.txt",
           "shiboken6": "LGPL-3.0.txt"}


def test_licence_is_the_gpl3_text_word_for_word():
    assert hashlib.sha256((ROOT / "LICENSE").read_bytes()).hexdigest() == GPL3_SHA256
    for name in CARRIED.values():
        assert (ROOT / "licenses" / name).is_file()


def test_pyproject_says_gpl3_or_later_and_takes_the_version_from_the_code():
    meta = tomllib.loads((ROOT / "pyproject.toml").read_text())
    proj = meta["project"]
    assert proj["license"] == "GPL-3.0-or-later" and "version" not in proj
    assert proj["dynamic"] == ["version"]
    assert meta["tool"]["setuptools"]["dynamic"]["version"] == {"attr": "phosphor.__version__"}
    assert "LICENSE" in proj["license-files"]


def _sources():
    files = [*ROOT.joinpath("phosphor").rglob("*.py"), *ROOT.joinpath("tests").rglob("*.py"),
             *ROOT.joinpath("scripts").glob("*.sh"), ROOT / "install.sh",
             ROOT / "config.example.toml", ROOT / "pyproject.toml"]
    return [f for f in files if "__pycache__" not in f.parts]


def test_every_source_file_carries_the_licence_header():
    missing = []
    for f in _sources():
        text = f.read_text(encoding="utf-8")
        if text.startswith("#!"):
            text = text.split("\n", 1)[1]
        if not text.startswith(HEADER):
            missing.append(str(f.relative_to(ROOT)))
    assert not missing, f"add the two-line SPDX header to: {missing}"


def _runtime_closure() -> dict:
    """Every package Phosphor's dependencies pull in on this machine, however indirectly."""
    from packaging.requirements import Requirement
    deps = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]
    seen: dict = {}
    todo = [Requirement(d) for d in deps]
    while todo:
        r = todo.pop()
        if r.marker is not None and not r.marker.evaluate({"extra": ""}):
            continue
        key = r.name.lower().replace("_", "-")
        if key in seen:
            continue
        try:
            d = md.distribution(r.name)
        except md.PackageNotFoundError:
            continue  # not installed here (another platform's dependency)
        seen[key] = d
        todo += [Requirement(q) for q in d.requires or []]
    return seen


def _licence_text(d) -> str:
    m = d.metadata
    parts = [m.get("License-Expression") or "", (m.get("License") or "")[:200]]
    parts += [c for c in m.get_all("Classifier") or [] if c.startswith("License")]
    return " ".join(parts)


def test_every_installed_dependency_has_a_gpl3_compatible_licence():
    closure = _runtime_closure()
    if "piper-tts" not in closure:
        pytest.skip("Phosphor's dependencies aren't installed in this environment")
    bad = {}
    for name, d in closure.items():
        text = _licence_text(d)
        if not any(a in text for a in ALLOWED):
            bad[name] = text or "no licence stated"
        if re.search(r"GPL-2\.0-only(?! OR)", text) and "LGPL-3" not in text:
            bad[name] = text  # GPL-2.0-only alone can't join a GPL-3.0 program
        if re.search(r"\b(NC|NonCommercial|Proprietary|AGPL)\b", text, re.I):
            bad[name] = text
    assert not bad, f"check these licences and record them in docs/LICENSING.md: {bad}"


def test_every_dependency_ships_its_licence_text_or_phosphor_carries_it():
    closure = _runtime_closure()
    if "piper-tts" not in closure:
        pytest.skip("Phosphor's dependencies aren't installed in this environment")
    lacking = []
    for name, d in closure.items():
        if (d.read_text("INSTALLER") or "").strip() == "rpm":
            # the distribution's own package: it keeps the licence in /usr/share/licenses,
            # and Phosphor's package for that distribution carries no copy of it
            continue
        has = any(re.search(r"(LICEN[CS]E|COPYING)", str(f).split("/")[-1], re.I)
                  for f in d.files or [])
        if not has and name not in CARRIED:
            lacking.append(name)
    assert not lacking, f"no licence text ships with {lacking}: add it to licenses/"


def test_third_party_lists_every_dependency():
    closure = _runtime_closure()
    if "piper-tts" not in closure:
        pytest.skip("Phosphor's dependencies aren't installed in this environment")
    text = (ROOT / "THIRD-PARTY.md").read_text().lower()
    missing = [n for n in closure if n.replace("-", "_") not in text.replace("-", "_")
               and n not in text and not n.startswith("pyside6-")]
    assert not missing, f"add to THIRD-PARTY.md: {missing}"


def test_every_listed_voice_and_model_is_free_to_use():
    from phosphor import catalog, getmodel, voices
    for e in [*catalog.ENTRIES, *getmodel.STARTERS]:
        assert e.license == "Apache-2.0", e.key
    assert all(lic.ok for _files, lic in voices.PIPER_VOICES.values())
    assert voices.KOKORO_LICENCE.ok
    assert not any(lic.ok for lic in voices.FLAGGED_PIPER.values())


def test_the_installer_recognises_every_config_it_ever_shipped_as_untouched():
    """An unedited config from any earlier version is replaced on upgrade (so the voice
    moves to Kokoro), never mistaken for one the user edited."""
    try:
        commits = subprocess.run(["git", "-C", str(ROOT), "log", "--format=%h", "--",
                                  "config.example.toml"], capture_output=True, text=True,
                                 timeout=20).stdout.split()
    except (OSError, subprocess.SubprocessError):
        commits = []
    if not commits:
        pytest.skip("no git history here")
    install = (ROOT / "install.sh").read_text()
    missing = []
    for c in commits:
        blob = subprocess.run(["git", "-C", str(ROOT), "show", f"{c}:config.example.toml"],
                              capture_output=True, timeout=20).stdout
        if hashlib.sha256(blob).hexdigest() not in install:
            missing.append(c)
    assert not missing, f"add these configs' SHA-256 to UNTOUCHED in install.sh: {missing}"
