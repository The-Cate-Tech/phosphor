# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.21.0: a release says how it was made (scripts/how_made.py, called by the release
workflow), and the tag isn't made for a commit that a tool is named the author of or that
GitHub's checks haven't passed (scripts/tag-release.sh).

The suite's rule since 2026-12-31: the notes of every release give the version and the
commit, what it was built on, the RPM's SHA-256, which tests ran there and what wasn't
tested. No build log is quoted: logs hold user names and folder paths."""
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("how_made", ROOT / "scripts" / "how_made.py")
how_made = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(how_made)

SHA = "f80b539e83ead4796d59a58fb372f6c138329db94264f23bf90b6563cd1a5480"
RPM = "phosphor-local-ai-0.21.0-1.el10.x86_64.rpm"
COMMIT = "69b7a454f727beca429302ad8cf6f619e4254e41"
INFO = f"os=Rocky Linux release 10.1 (Red Quartz)\nrpmbuild=4.19.1.1\nrpm={RPM}\nsha256={SHA}\n"


def _run(tmp_path, *extra, info=INFO, sums=None):
    (tmp_path / "info.txt").write_text(info)
    (tmp_path / "SHA256SUMS").write_text(
        sums if sums is not None else f"{'0' * 64}  Phosphor-0.21.0-x86_64.AppImage\n{SHA}  {RPM}\n")
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "how_made.py"), "--tag", "v0.21.0", "--commit",
         COMMIT, "--rpm-info", str(tmp_path / "info.txt"), "--sums", str(tmp_path / "SHA256SUMS"),
         *extra], capture_output=True, text=True)


def test_the_notes_say_what_the_rule_asks_for(tmp_path):
    r = _run(tmp_path, "--appimage-on", "Ubuntu 22.04.5 LTS", "--checks",
             "success https://github.com/The-Cate-Tech/phosphor/actions/runs/7",
             "--build-url", "https://github.com/The-Cate-Tech/phosphor/actions/runs/9")
    assert r.returncode == 0, r.stderr
    text = r.stdout
    assert text.startswith("\n## How this release was made\n\n")
    lines = [ln for ln in text.splitlines() if ln.startswith("- **")]
    assert [ln.split("**")[1] for ln in lines] == [
        "Version and commit:", "The RPM", "The AppImage", "Tests in this build:",
        "Tests before the tag:", "Not tested in this build:"]
    assert f"0.21.0, commit `{COMMIT}` (tag `v0.21.0`)" in lines[0]
    assert "actions/runs/9" in lines[0]
    assert "a container of Rocky Linux release 10.1 (Red Quartz), with rpm 4.19.1.1" in lines[1]
    assert f"SHA-256: `{SHA}`" in lines[1]
    # the repository's copy is signed, so its checksum is another: said, or it looks wrong
    assert "signs a copy" in lines[1] and "a different checksum" in lines[1]
    assert lines[2] == "- **The AppImage** was built on Ubuntu 22.04.5 LTS."
    assert "ran on this commit and passed ([the run](https://github.com/The-Cate-Tech/phosphor/actions/runs/7))" in lines[4]
    assert "blob/v0.21.0/docs/TESTING.md" in lines[5]


def test_what_ran_before_the_tag_is_what_the_check_workflow_runs():
    """The sentence names the jobs of check.yml. If they change, it must change with them."""
    import re
    wf = (ROOT / ".github" / "workflows" / "check.yml").read_text()
    jobs = re.findall(r"^  ([a-z_-]+):\s*$", wf[wf.index("\njobs:"):], flags=re.M)
    assert sorted(jobs) == ["appimage", "fedora", "tests", "windows"]
    said = how_made.checks_sentence("success https://example.invalid/run")
    assert said.startswith("the test suite on Linux and on Windows, an AppImage build, and the "
                           "Fedora package's build, install and start all ran on this commit")


@pytest.mark.parametrize("checks, says", [
    ("failure https://github.com/x/y/actions/runs/3", "ended as `failure`, not as passed"),
    ("cancelled https://github.com/x/y/actions/runs/3", "ended as `cancelled`, not as passed"),
    ("", "couldn't be read while these notes were written"),
    ("null null", "couldn't be read while these notes were written"),
])
def test_checks_that_did_not_pass_or_could_not_be_read_are_said_as_that(checks, says):
    """Never "passed" when it isn't known: the notes are what a person goes by."""
    said = how_made.checks_sentence(checks)
    assert says in said and "and passed" not in said


def test_a_package_that_is_not_the_one_built_stops_the_release(tmp_path):
    r = _run(tmp_path, sums=f"{'1' * 64}  {RPM}\n")
    assert r.returncode == 1 and r.stdout == ""
    assert "not the file that was built and tried" in r.stderr
    r = _run(tmp_path, sums="")  # not listed at all
    assert r.returncode == 1 and r.stdout == ""
    r = _run(tmp_path, info="os=Rocky Linux release 10.1\nrpm=x.rpm\n")  # half a note
    assert r.returncode == 1 and "doesn't say: rpmbuild, sha256" in r.stderr


def test_the_release_workflow_writes_the_note_and_does_not_publish_it():
    wf = (ROOT / ".github" / "workflows" / "appimage.yml").read_text()
    made = wf.index("> how-made-rpm.txt")
    assert wf.index("dnf remove -y -q phosphor-local-ai") < made  # after it was tried
    assert made < wf.index("actions/upload-artifact@v4")
    notes = wf.index("python3 scripts/how_made.py")
    assert wf.index("> SHA256SUMS") < notes < wf.index("rm dist/how-made-rpm.txt") \
        < wf.index("gh release create")
    assert "--sums dist/SHA256SUMS" in wf and "actions: read" in wf
    # both stores are named in what people read on the release page (GNOME and KDE count the same)
    assert "from Software (GNOME) or Discover (KDE)" in wf


# ---------------------------------------------------------------- scripts/tag-release.sh
needs_git = pytest.mark.skipif(sys.platform == "win32" or shutil.which("git") is None
                               or shutil.which("bash") is None, reason="needs git and bash")


class Repo:
    """A copy of the repository's release scripts in a small repository of its own, with a
    folder standing in for GitHub and a stand-in for gh."""

    def __init__(self, tmp_path, author="Dennis Godowsky <d@example.invalid>", body=""):
        self.tmp = tmp_path
        self.origin = tmp_path / "origin.git"
        self.work = tmp_path / "work"
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        self.env = {**os.environ, "HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / "cfg"),
                    "GIT_CONFIG_GLOBAL": str(tmp_path / "gitconfig"), "GIT_CONFIG_NOSYSTEM": "1",
                    "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}"}
        self.git("init", "-q", "--bare", "-b", "main", str(self.origin), cwd=tmp_path)
        self.git("clone", "-q", str(self.origin), str(self.work), cwd=tmp_path)
        # whoever runs the script has a git identity of their own (the tag carries it)
        self.git("config", "user.name", "The Maintainer")
        self.git("config", "user.email", "maintainer@example.invalid")
        (self.work / "scripts").mkdir()
        (self.work / "phosphor").mkdir()
        for name in ("tag-release.sh", "release_notes.py"):
            shutil.copy(ROOT / "scripts" / name, self.work / "scripts" / name)
        (self.work / "phosphor" / "__init__.py").write_text('__version__ = "9.9.9"\n')
        (self.work / "CHANGELOG.md").write_text("# Changes\n\n## 9.9.9 (2027-01-01): a test\n\n- One line.\n")
        self.git("add", "-A")
        name, _, mail = author.partition(" <")
        self.git("-c", f"user.name={name}", "-c", f"user.email={mail.rstrip('>')}", "commit", "-q",
                 "-m", "A release\n\n" + body)
        self.git("push", "-q", "origin", "main")

    def git(self, *args, cwd=None):
        r = subprocess.run(["git", *args], cwd=cwd or self.work, env=self.env,
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()

    def gh_says(self, line, code=0):
        gh = self.bin / "gh"
        gh.write_text(f"#!/bin/sh\necho \"$@\" >> '{self.tmp}/gh.log'\nprintf '%s\\n' '{line}'\nexit {code}\n")
        gh.chmod(0o755)

    def tag(self, *args, env=None):
        return subprocess.run(["bash", "scripts/tag-release.sh", *args], cwd=self.work,
                              env=env or self.env, capture_output=True, text=True, timeout=60)

    def tagged(self) -> bool:
        return "v9.9.9" in self.git("ls-remote", "--tags", str(self.origin))


@needs_git
def test_the_tag_is_made_when_the_checks_passed(tmp_path):
    repo = Repo(tmp_path)
    repo.gh_says("completed success")
    r = repo.tag()
    assert r.returncode == 0, r.stderr
    assert "GitHub's checks passed on this commit." in r.stdout and repo.tagged()
    asked = (tmp_path / "gh.log").read_text()
    assert "--workflow check.yml" in asked and repo.git("rev-parse", "HEAD") in asked


@needs_git
@pytest.mark.parametrize("state, says", [
    ("completed failure", "did not pass on this commit (failure)"),
    ("completed cancelled", "did not pass on this commit (cancelled)"),
    ("in_progress null", "are still running on this commit (in_progress)"),
    ("queued null", "are still running on this commit (queued)"),
    ("null null", "has no check run for this commit yet"),
])
def test_no_tag_while_the_checks_are_red_or_running(tmp_path, state, says):
    """Four times while 0.21.0 was made, a test failed on GitHub's machines and nowhere
    else. A tag starts a release; it waits for that answer."""
    repo = Repo(tmp_path)
    repo.gh_says(state)
    r = repo.tag()
    assert r.returncode == 1 and says in r.stderr and not repo.tagged()
    assert "--anyway" in r.stderr  # the way out is named
    r = repo.tag("--anyway")
    assert r.returncode == 0 and repo.tagged(), r.stderr
    assert "not waiting for GitHub's checks" in r.stdout


@needs_git
def test_checks_that_cannot_be_read_do_not_hold_a_release_up(tmp_path):
    """gh not signed in, or too old to know --commit: said, and the tag is made. The
    release notes then say that the checks' result couldn't be read."""
    repo = Repo(tmp_path)
    repo.gh_says("", code=1)
    r = repo.tag()
    assert r.returncode == 0 and repo.tagged(), r.stderr
    assert "couldn't be read (is gh signed in?). Going on." in r.stdout


@needs_git
@pytest.mark.parametrize("author", ["Claude <noreply@anthropic.com>", "claude-code[bot] <b@example.invalid>",
                                    "Phosphor <p@example.invalid>", "Codex <c@example.invalid>"])
def test_no_tag_for_a_commit_that_names_a_tool_as_its_author(tmp_path, author):
    """A restarted cloud workspace loses its git identity; another app of the suite went
    out with "Claude" as the author that way (2026-12-31). --anyway is about the checks
    and doesn't override this."""
    repo = Repo(tmp_path, author=author)
    repo.gh_says("completed success")
    for args in ((), ("--anyway",)):
        r = repo.tag(*args)
        assert r.returncode == 1 and not repo.tagged()
        assert "names a tool as its author, not a person" in r.stderr
        assert author.split(" <")[0] in r.stderr


@needs_git
def test_no_tag_for_co_authored_by_a_tool_but_assisted_by_is_the_rule(tmp_path):
    repo = Repo(tmp_path, body="Co-Authored-By: Claude <noreply@anthropic.com>\n")
    repo.gh_says("completed success")
    r = repo.tag()
    assert r.returncode == 1 and "Co-Authored-By: for an AI tool" in r.stderr and not repo.tagged()
    (tmp_path / "two").mkdir()
    ok = Repo(tmp_path / "two", body="Assisted-by: Claude Fable 5.2 (Anthropic)\n")
    ok.gh_says("completed success")
    r = ok.tag()
    assert r.returncode == 0 and ok.tagged(), r.stderr


@needs_git
@pytest.mark.parametrize("mail", ["workstation@thepc.lan", "me@thepc", "me@pc.tail1234.ts.net",
                                  "me@localhost", "me@box.home.arpa"])
def test_a_tag_is_never_signed_with_a_computers_own_name(tmp_path, mail):
    """Fourteen old tags said who made them as ACCOUNT@COMPUTER.NETWORK: git guesses that
    when it has been told nothing, and a tag is public for good. Even --anyway doesn't
    pass it (the suite's rule of 2027-01-01: no computer's own name in a repository)."""
    repo = Repo(tmp_path)
    repo.gh_says("completed success")
    repo.git("config", "user.email", mail)
    for args in ((), ("--anyway",)):
        r = repo.tag(*args)
        assert r.returncode == 1 and "Nothing was tagged" in r.stderr, r.stderr
        assert "this computer" in r.stderr and "users.noreply.github.com" in r.stderr
        assert not repo.tagged() and repo.git("tag") == ""


@needs_git
def test_nor_when_git_has_been_told_no_name_at_all(tmp_path):
    repo = Repo(tmp_path)
    repo.gh_says("completed success")
    repo.git("config", "--unset", "user.email")
    r = repo.tag()
    assert r.returncode == 1 and "Nothing was tagged" in r.stderr and not repo.tagged()
    repo.git("config", "user.email", "1234+someone@users.noreply.github.com")
    r = repo.tag()
    assert r.returncode == 0 and repo.tagged(), r.stderr
    assert "1234+someone@users.noreply.github.com" in repo.git("for-each-ref", "refs/tags",
                                                               "--format=%(taggeremail)")
