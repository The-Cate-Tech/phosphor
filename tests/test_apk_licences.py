# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.18.3: the phone apps carry their licences inside the APK (assets/licenses/), as the
GPL and the Apache and MIT licences of their parts ask, and show them on a Licences
screen. These fail when a library is added to an app without its notice."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APPS = {"android": "Phosphor Link", "android-u": "Phosphor U"}
# a Gradle dependency -> the words its line in NOTICES.md must have
KNOWN = {
    "androidx.compose": "Jetpack Compose", "androidx.activity": "AndroidX",
    "androidx.lifecycle": "AndroidX", "org.jetbrains.kotlinx:kotlinx-coroutines": "kotlinx.coroutines",
    "org.jetbrains.kotlinx:kotlinx-serialization": "kotlinx.serialization",
    "com.google.zxing:core": "ZXing core", "com.journeyapps:zxing-android-embedded": "zxing-android-embedded",
    "com.google.ai.edge.litertlm": "LiteRT-LM", "sherpa-onnx": "sherpa-onnx",
}


def deps(app: str) -> list[str]:
    text = (ROOT / app / "app" / "build.gradle.kts").read_text()
    return re.findall(r'^\s*implementation\((?:platform\()?(?:files\()?"([^"]+)"', text, re.M)


@pytest.mark.parametrize("app", APPS)
def test_every_library_in_the_app_is_in_its_notices(app):
    notices = (ROOT / app / "app/src/main/assets/licenses/NOTICES.md").read_text()
    for dep in deps(app):
        key = next((k for k in KNOWN if k in dep), None)
        assert key, f"{app}: {dep} isn't known to this test: add it to NOTICES.md and KNOWN"
        assert KNOWN[key] in notices, f"{app}: {dep} has no line in NOTICES.md"


@pytest.mark.parametrize("app", APPS)
def test_the_app_carries_the_gpl_and_says_where_the_source_is(app):
    lic = ROOT / app / "app/src/main/assets/licenses"
    assert (lic / "COPYING.txt").read_text() == (ROOT / "LICENSE").read_text()
    assert (lic / "Apache-2.0.txt").read_text() == (ROOT / "licenses/Apache-2.0.txt").read_text()
    notices = (lic / "NOTICES.md").read_text()
    assert "GPL-3.0-or-later" in notices and "github.com/The-Cate-Tech/phosphor" in notices
    # every file the index names is there (or fetched with the voice, for Phosphor U)
    for name in set(re.findall(r"(?<![\w./-])([\w./-]+\.(?:txt|md)|[\w./-]+/LICENSE)\b", notices.split("## What's inside")[1])):
        fetched = name.startswith(("litert-lm/", "../voice/"))
        assert fetched or (lic / name).exists(), f"{app}: NOTICES.md names {name}, which isn't there"
    screens = list((ROOT / app / "app/src/main/java").rglob("Licences.kt"))
    assert screens, f"{app} has no Licences screen"


def test_phosphor_u_pins_the_same_litert_lm_everywhere():
    gradle = (ROOT / "android-u/app/build.gradle.kts").read_text()
    ver = re.search(r'litertlm-android:([\d.]+)"', gradle).group(1)
    assert f"litertlm-android-{ver}.aar" in (ROOT / "scripts/fetch-u-parts.sh").read_text()
    assert f"LiteRT-LM {ver}" in (ROOT / "android-u/app/src/main/assets/licenses/NOTICES.md").read_text()


def test_phosphor_u_names_every_mit_part_with_its_copyright():
    mit = (ROOT / "android-u/app/src/main/assets/licenses/MIT-and-public-domain.txt").read_text()
    for who in ("The ggml authors", "Niels Lohmann", "yhirose", "OpenAI", "unencumbered"):
        assert who in mit
    llama = re.search(r"set\(LLAMA_TAG (b\d+)\)", (ROOT / "android-u/app/src/main/cpp/CMakeLists.txt").read_text()).group(1)
    assert f"({llama})" in mit and llama in (ROOT / "android-u/app/src/main/assets/licenses/NOTICES.md").read_text()
