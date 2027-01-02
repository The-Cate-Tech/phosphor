# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""scripts/publish-fedora.sh asks COPR, Fedora's build service, to build the Fedora package
from a release tag. It runs here against stand-ins for copr-cli, git and COPR's library, on
a PATH that holds nothing else, so no test reaches a network or a real account.

What the stand-ins answer was read from the real ones on 2027-01-02 (copr-cli 2.9): `whoami`
only reads the file, a project list is `Name: ...` lines, and COPR refuses a bad token with
"Login invalid/expired"."""
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "publish-fedora.sh"
pytestmark = pytest.mark.skipif(sys.platform == "win32" or shutil.which("bash") is None,
                                reason="needs bash")
TOKEN_FILE = ("[copr-cli]\nlogin = abcdefgh\nusername = alex\ntoken = not-a-real-token\n"
              "copr_url = https://copr.fedorainfracloud.org\n")
TOOLS = ("cat", "mkdir", "dirname", "sed", "head", "sort", "grep")

COPR = '''#!{python}
import json, os, sys
a = sys.argv[1:]
open(os.environ["STUB_LOG"], "a").write(json.dumps(a) + "\\n")
if a[0] == "whoami": print("alex")
elif a[0] == "list":
    if os.environ.get("STUB_LIST_FAILS"): sys.exit(1)
    if os.environ.get("STUB_HAS_PROJECT"): print("Name: phosphor\\n  Description: Phosphor apps\\n")
    else: sys.stderr.write("No copr retrieved for user: 'alex'\\n")
elif a[0] == "create": sys.exit(int(os.environ.get("STUB_CREATE_EXIT", "0")))
elif a[0] == "buildscm":
    print("Build was added to phosphor:\\n  https://copr.example/build/1\\nCreated builds: 1")
    sys.exit(int(os.environ.get("STUB_BUILD_EXIT", "0")))
'''
GIT = '''#!{python}
import os, sys
a = sys.argv[1:]
tags = ["v0.21.0", "v0.20.0", "v0.19.3"]
if a[:1] != ["ls-remote"]: sys.exit("stand-in git: only ls-remote")
if os.environ.get("STUB_GIT_FAILS"): sys.exit(128)
if "--exit-code" in a:
    sys.exit(0 if a[-1].removeprefix("refs/tags/") in tags else 2)
for t in tags: print("0" * 40 + "\\trefs/tags/" + t)
'''
# COPR's own library, asked two things: who the token belongs to, and what is published
LIBRARY = '''#!{python}
import os, sys
print(os.environ.get("STUB_HAVE", "") if len(sys.argv) > 2 else os.environ.get("STUB_WHO", "SKIP"))
'''


def _world(tmp_path, copr=True, token=True):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for tool in TOOLS:
        os.symlink(shutil.which(tool), bin_ / tool)
    stubs = {"git": GIT, "copr-python": LIBRARY}
    if copr:
        stubs["copr-cli"] = COPR
    for name, text in stubs.items():
        f = bin_ / name
        f.write_text(text.format(python=sys.executable))
        f.chmod(0o755)
    home = tmp_path / "home"
    (home / ".config").mkdir(parents=True)
    if token:
        (home / ".config" / "copr").write_text(TOKEN_FILE)
    return {"PATH": str(bin_), "HOME": str(home), "STUB_LOG": str(tmp_path / "copr.log"),
            "PHOSPHOR_COPR_PYTHON": str(bin_ / "copr-python"), "LC_ALL": "C"}


def _run(env, *args, **more):
    r = subprocess.run([shutil.which("bash"), str(SCRIPT), *args], env={**env, **more},
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
    log = Path(env["STUB_LOG"])
    calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    return r, calls


def _verbs(calls):
    return [c[0] for c in calls]


def test_the_first_time_it_makes_the_project_and_builds_the_newest_release(tmp_path):
    r, calls = _run(_world(tmp_path))
    assert r.returncode == 0, r.stdout + r.stderr
    assert _verbs(calls) == ["whoami", "list", "create", "buildscm"]
    create, build = calls[2], calls[3]
    assert create[1] == "phosphor"
    chroots = [create[i + 1] for i, word in enumerate(create) if word == "--chroot"]
    assert chroots == ["fedora-45-x86_64", "fedora-rawhide-x86_64"]
    # both stores read the repository's catalogue, and the next Fedora gets the package by itself
    assert create[create.index("--appstream") + 1] == "on"
    assert create[create.index("--follow-fedora-branching") + 1] == "on"
    text = create[create.index("--description") + 1] + create[create.index("--instructions") + 1]
    assert "sudo dnf copr enable alex/phosphor" in text and "AI assistance" in text
    assert build == ["buildscm", "phosphor", "--clone-url", "https://github.com/The-Cate-Tech/phosphor.git",
                     "--commit", "v0.21.0", "--spec", "packaging/fedora/phosphor-local-ai.spec",
                     "--type", "git", "--method", "make_srpm"]
    assert "Published: Phosphor Local AI 0.21.0 for Fedora." in r.stdout
    assert "sudo dnf copr enable alex/phosphor" in r.stdout
    assert "sudo dnf install phosphor-local-ai" in r.stdout
    assert "docs/INSTALL.md still says" in r.stdout            # what it leaves to a person, said


def test_a_project_that_is_there_is_not_made_again(tmp_path):
    r, calls = _run(_world(tmp_path), STUB_HAS_PROJECT="1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert _verbs(calls) == ["whoami", "list", "buildscm"]
    assert "The project is there already." in r.stdout


def test_a_release_that_is_published_already_is_not_built_twice(tmp_path):
    r, calls = _run(_world(tmp_path), STUB_WHO="OK alex", STUB_HAVE="0.21.0-1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert calls == []                                          # COPR's library answered both
    assert "is published there already (build 0.21.0-1)" in r.stdout
    assert "sudo dnf copr enable alex/phosphor" in r.stdout


def test_an_older_build_there_does_not_count_as_this_release(tmp_path):
    r, calls = _run(_world(tmp_path), STUB_WHO="OK alex", STUB_HAVE="0.20.9-1", STUB_HAS_PROJECT="1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert _verbs(calls) == ["list", "buildscm"]               # the library said who; no whoami


def test_a_token_that_copr_refuses_stops_it_before_anything_is_asked_for(tmp_path):
    r, calls = _run(_world(tmp_path), STUB_WHO="NO Login invalid/expired. Please visit the API page.")
    assert r.returncode == 1
    assert calls == []
    assert "COPR says: Login invalid/expired." in r.stderr
    assert "COPR didn't accept the token" in r.stderr and "asks for a new one" in r.stderr
    assert "not-a-real-token" not in r.stdout + r.stderr        # a token is never shown


def test_without_copr_cli_it_says_how_to_get_it(tmp_path):
    r, calls = _run(_world(tmp_path, copr=False))
    assert r.returncode == 1 and calls == []
    assert "sudo dnf install copr-cli" in r.stderr and "EPEL" in r.stderr


def test_without_a_token_and_without_a_terminal_it_stops_and_saves_nothing(tmp_path):
    env = _world(tmp_path, token=False)
    r, calls = _run(env)
    assert r.returncode == 1 and calls == []
    assert "Run this in a terminal" in r.stderr
    assert not (Path(env["HOME"]) / ".config" / "copr").exists()


def test_the_token_pasted_into_a_terminal_is_saved_for_its_owner_only(tmp_path):
    pty = pytest.importorskip("pty")
    env = _world(tmp_path, token=False)
    master, slave = pty.openpty()
    p = subprocess.Popen([shutil.which("bash"), str(SCRIPT)], env={**env, "STUB_HAS_PROJECT": "1"},
                         stdin=slave, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    os.close(slave)
    os.write(master, TOKEN_FILE.encode() + b"\x04")
    out, err = p.communicate(timeout=60)
    os.close(master)
    assert p.returncode == 0, out + err
    saved = Path(env["HOME"]) / ".config" / "copr"
    assert saved.read_text().strip() == TOKEN_FILE.strip()
    assert stat.S_IMODE(saved.stat().st_mode) == 0o600
    assert "https://copr.fedorainfracloud.org/api/" in out and "Saved as ~/.config/copr" in out
    assert "not-a-real-token" not in out + err


def test_something_else_pasted_is_not_saved(tmp_path):
    pty = pytest.importorskip("pty")
    env = _world(tmp_path, token=False)
    master, slave = pty.openpty()
    p = subprocess.Popen([shutil.which("bash"), str(SCRIPT)], env=env, stdin=slave,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    os.close(slave)
    os.write(master, b"sudo dnf install copr-cli\n\x04")
    out, err = p.communicate(timeout=60)
    os.close(master)
    assert p.returncode == 1 and "Nothing was saved" in err
    assert not (Path(env["HOME"]) / ".config" / "copr").exists()


@pytest.mark.parametrize("tag, says", [
    ("v0.20.0", "older than v0.21.0, the first release with a Fedora package"),
    ("v9.9.9", "there is no tag v9.9.9 on GitHub"),
])
def test_a_tag_that_cannot_be_built_stops_it_before_copr_is_asked(tmp_path, tag, says):
    r, calls = _run(_world(tmp_path), tag)
    assert r.returncode == 1 and says in r.stderr
    assert not {"create", "buildscm"} & set(_verbs(calls))


def test_github_out_of_reach_is_said_and_nothing_is_built(tmp_path):
    r, calls = _run(_world(tmp_path), STUB_GIT_FAILS="1")
    assert r.returncode == 1 and "couldn't read the newest release tag" in r.stderr
    assert not {"create", "buildscm"} & set(_verbs(calls))


def test_copr_out_of_reach_is_not_taken_for_a_missing_project(tmp_path):
    r, calls = _run(_world(tmp_path), STUB_LIST_FAILS="1")
    assert r.returncode == 1 and "couldn't ask COPR for your projects" in r.stderr
    assert _verbs(calls) == ["whoami", "list"]


@pytest.mark.parametrize("what, says", [
    ("STUB_CREATE_EXIT", "COPR didn't make the project"),
    ("STUB_BUILD_EXIT", "A failed build publishes nothing."),
])
def test_what_copr_refuses_is_not_called_published(tmp_path, what, says):
    r, calls = _run(_world(tmp_path), **{what: "4"})
    assert r.returncode == 1 and says in r.stderr
    assert "Published" not in r.stdout
    if what == "STUB_CREATE_EXIT":
        assert "buildscm" not in _verbs(calls)


def test_another_project_can_be_named_for_trying_things_out(tmp_path):
    r, calls = _run(_world(tmp_path), PHOSPHOR_COPR_PROJECT="phosphor-test")
    assert r.returncode == 0, r.stdout + r.stderr
    assert calls[2][:2] == ["create", "phosphor-test"] and calls[3][:2] == ["buildscm", "phosphor-test"]
    assert "sudo dnf copr enable alex/phosphor-test" in r.stdout


def test_it_names_what_the_repository_has():
    text = SCRIPT.read_text()
    if (ROOT / "packaging" / "fedora").is_dir():                # left out of release archives
        assert (ROOT / "packaging" / "fedora" / "phosphor-local-ai.spec").is_file()
        assert (ROOT / ".copr" / "Makefile").is_file()
    assert "SPEC=packaging/fedora/phosphor-local-ai.spec" in text
    assert "fedora-44" not in text.split("CHROOTS=(")[1].split(")")[0]
    assert os.access(SCRIPT, os.X_OK)
    docs = (ROOT / "docs" / "PACKAGING.md").read_text()
    assert "scripts/publish-fedora.sh" in docs
