# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Shared test setup: the windows under test behave like Dennis's laptop, where Strata
is installed, unless a test says otherwise (pass strata=False via the fixture)."""

import sys

import pytest

# The Windows port (0.19): test files about what only Linux has, the shell scripts
# (install.sh, get-llama.sh, get-phosphor.sh, sign-release.sh) and the Linux distributions,
# aren't collected on Windows. Single tests of that kind are marked linux_only.
collect_ignore = (["test_get_llama.py", "test_get_phosphor.py", "test_sign_release.py",
                   "test_distros.py"] if sys.platform == "win32" else [])


@pytest.fixture(autouse=True)
def _strata_installed(monkeypatch, request):
    if "no_strata" in request.keywords:
        want = False
    else:
        want = True
    try:
        from phosphor.ui import picker
    except Exception:  # no Qt in this environment: nothing to patch
        return
    monkeypatch.setattr(picker, "strata_installed", lambda: want)
    from phosphor import models
    monkeypatch.setattr(models, "strata_installed", lambda: want)


@pytest.fixture(autouse=True)
def _no_internet(monkeypatch, request):
    """No test reaches the internet, or even asks a name server (0.21.0). Tests talk to
    stand-ins on 127.0.0.1; a name is never looked up and nothing connects to an address
    that isn't this computer's. So the suite gives the same answers on a laptop, in CI
    and in a distribution's build system, which has no network at all, and running it
    tells nobody which sites Phosphor knows. (A proxy set in the environment is taken out
    for the test too: a stand-in on 127.0.0.1 is never behind it.)
    @pytest.mark.real_network lifts this for a test that is about the network itself."""
    if "real_network" in request.keywords:
        return
    import ipaddress
    import socket
    for name in ("http_proxy", "https_proxy", "all_proxy", "ftp_proxy",
                 "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "FTP_PROXY"):
        monkeypatch.delenv(name, raising=False)
    real_lookup, real_connect = socket.getaddrinfo, socket.socket.connect

    def local(host) -> bool:
        if host in (None, "", "localhost") or isinstance(host, bytes):
            return True
        try:
            return ipaddress.ip_address(str(host).split("%", 1)[0]).is_loopback
        except ValueError:
            return False

    def lookup(host, *args, **kwargs):
        try:  # an address written out needs no name server
            ipaddress.ip_address(str(host).split("%", 1)[0])
        except ValueError:
            if not local(host):
                raise socket.gaierror(socket.EAI_NONAME,
                                      f"tests don't look names up ({host})") from None
        return real_lookup(host, *args, **kwargs)

    def connect(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and not local(address[0]):
            raise OSError(101, f"tests don't reach the network ({address[0]})")
        return real_connect(self, address)

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    monkeypatch.setattr(socket.socket, "connect", connect)


@pytest.fixture(autouse=True)
def _no_github(monkeypatch):
    """/update and the version button never reach GitHub from a test (test_updater.py
    puts a stand-in in its place), and no test restarts into an update."""
    import urllib.error
    from phosphor import updater

    def refuse(*a, **k):
        raise urllib.error.URLError("tests don't reach github.com")
    monkeypatch.setattr(updater, "_open", refuse)
    monkeypatch.setattr(updater, "RESTART_INTO", None)


@pytest.fixture(autouse=True)
def _private_load_failures(monkeypatch, tmp_path):
    """Load failures a test records stay in that test."""
    from phosphor import loadfail
    monkeypatch.setattr(loadfail, "PATH", tmp_path / "load-failures.json")


@pytest.fixture(autouse=True)
def _private_look(monkeypatch, tmp_path):
    """Each test starts in the CRT look (what the existing tests and screenshots expect)
    with its own look.json, and leaves the module as it found it."""
    try:
        from phosphor.ui import theme
    except Exception:
        yield
        return
    path = tmp_path / "look.json"
    path.write_text('{"theme": "crt"}')
    monkeypatch.setattr(theme, "_state_path", lambda: path)
    theme.FLATTEN = False
    theme.apply("crt")
    yield
    theme.FLATTEN = False
    theme.apply("crt")


@pytest.fixture(autouse=True)
def _private_stats_images(monkeypatch, tmp_path_factory):
    """Stats images a test saves land in that test's own 'Downloads' (kept apart from
    tmp_path, which some tests list)."""
    try:
        from phosphor.ui import card
    except Exception:
        return
    downloads = tmp_path_factory.mktemp("Downloads")
    monkeypatch.setattr(card, "downloads_dir", lambda: downloads)
    monkeypatch.setattr(card, "STATE_PATH", downloads.parent / (downloads.name + "-card.json"))


@pytest.fixture(autouse=True)
def _private_engine_archive(monkeypatch, tmp_path_factory):
    """llama.cpp archives and the update-check state stay inside the test."""
    monkeypatch.setenv("PHOSPHOR_ENGINES", str(tmp_path_factory.mktemp("engines")))
    try:
        from phosphor import llamabuilds
    except Exception:
        return
    d = tmp_path_factory.mktemp("llamacheck")
    monkeypatch.setattr(llamabuilds, "_check_path", lambda data_dir=None: d / "llama-check.json")


@pytest.fixture(autouse=True)
def _no_welcome_screen(monkeypatch, tmp_path, request):
    """Every test window is a first start (its data folder is empty); the welcome screen
    opens only in the tests that ask for it (mark: welcome). Its answer, the menu entry and
    the command stay inside the test."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg-data"))
    try:
        from phosphor import desktop
        from phosphor.ui import welcomedlg
    except Exception:
        return
    monkeypatch.setattr(desktop, "WELCOME_PATH", tmp_path / "welcome.json")
    monkeypatch.setattr(desktop, "command_path", lambda: tmp_path / "bin-home" / "phosphor")
    monkeypatch.setattr(welcomedlg, "ENABLED", "welcome" in request.keywords)


def pytest_configure(config):
    config.addinivalue_line("markers", "no_strata: run as if Strata were not installed")
    config.addinivalue_line("markers", "fresh: a first start, with nothing picked before")
    config.addinivalue_line("markers", "welcome: open the welcome screen on the first start")
    config.addinivalue_line("markers", "images: talks to a fake image server for real")
    config.addinivalue_line("markers", "web_notice: the web tools' notice hasn't been answered")
    config.addinivalue_line("markers", "linux_only: about something only Linux has")
    config.addinivalue_line("markers", "real_network: may look names up and leave this "
                                       "computer (no test does today)")


# On Windows, tests of what only Linux has. Whole files, or single tests by name. Each
# reason is what Windows lacks; Phosphor says so to the user on Windows too.
WINDOWS_SKIPS = {
    "test_terminal.py": "CH1's shell needs a pseudo-terminal",
    "test_strata_model.py": "Strata runs on Linux",
    "test_strata_status.py": "Strata runs on Linux",
    "test_outside_engine.py": "reads /proc to find an engine Phosphor didn't start",
    "test_residency.py": "page residency (mincore) is Linux's",
    "test_llamabuilds.py": "llama.cpp downloads run get-llama.sh (Windows: stage 2)",
    "test_offline.py": "the offline packs install with bash",
    "test_loadfail.py": "its stand-in engines are shell scripts that crash on purpose",
    "test_audit_0164.py::test_get_phosphor_refuses": "get-phosphor.sh is a bash installer",
    "test_core.py::test_recorder_reads_30ms_frames_from_command": "Linux's recorder commands",
    "test_core.py::test_what_a_recorder_wrote_before_it_ended": "Linux's recorder commands",
    "test_core.py::test_a_recorder_that_ends_in_the_middle": "Linux's recorder commands",
    "test_core.py::test_player_pipes_pcm_to_command": "Linux's player commands",
    "test_lookups.py::test_recorder_": "Linux's recorder commands",
    "test_welcome.py::test_add_writes_only": "menu entries are Linux desktop files",
    "test_welcome.py::test_a_moved_or_newer_appimage": "menu entries are Linux desktop files",
    "test_models.py::test_lms_": "its stand-in lms is a shell script",
    "test_models.py::test_prepare_": "its stand-in lms is a shell script",
    "test_pictures.py::test_the_command_listens": "POSIX paths in the expected command",
    "test_pictures.py::test_the_engine_install_is_checked": "Unix permission bits",
    "test_llamacpp.py::test_a_server_that_falls_over_silently": "a shell script killing itself",
    "test_llamacpp.py::test_a_server_left_behind": "#! stand-ins started directly",
    "test_llamacpp.py::test_a_running_phosphors_server": "#! stand-ins started directly",
    "test_bug.py::test_the_engine_window_never_reads": "the llama.cpp archive (Windows: stage 2)",
    "test_unload.py::test_llama_lists_kept_builds": "the llama.cpp archive (Windows: stage 2)",
    "test_guide_and_tools.py::test_shell_button": "CH1's shell needs a pseudo-terminal",
    "test_pictures.py::test_an_engine_that_dies_says": "a shell-script stand-in",
    "test_pictures.py::test_a_video_with_sound_becomes_webm": "a shell-script ffmpeg",
}


def pytest_collection_modifyitems(config, items):
    if sys.platform != "win32":
        return
    for item in items:
        path, _, rest = item.nodeid.partition("::")  # parameters may hold slashes
        where = path.split("/")[-1] + "::" + rest
        why = next((r for k, r in WINDOWS_SKIPS.items() if where.startswith(k)), None)
        if why is None and "linux_only" in item.keywords:
            why = "Linux only"
        if why:
            item.add_marker(pytest.mark.skip(reason=f"Linux only: {why}"))


@pytest.fixture(autouse=True)
def _private_tools(monkeypatch, tmp_path_factory, request):
    """Tool modes stay in the test; the computer counts as online and no image server
    answers (an image server on the machine running the tests must not change them).
    Tests of the image servers start a fake one and say so with the 'images' marker."""
    from phosphor import images, tools
    d = tmp_path_factory.mktemp("tools")
    monkeypatch.setattr(tools, "_state_path", lambda: d / "tools.json")
    monkeypatch.setattr(tools, "online", lambda: True)
    # the web tools' notice (0.18.10): answered already, so tests behave as before, unless
    # the test is about it (mark: web_notice); either way it stays in the test
    monkeypatch.setattr(tools, "_notice_path", lambda: d / "privacy.json")
    if "web_notice" not in request.keywords:
        tools.mark_notice_seen(tools.WEB_NOTICE)
    images.forget()
    if "images" not in request.keywords:
        monkeypatch.setattr(images, "find", lambda cfg, fresh=False: None)
    try:
        from phosphor.ui import window
        monkeypatch.setattr(window, "_task_path", lambda: d / "task.json")
    except Exception:
        pass
    from phosphor import link, remote, sums
    monkeypatch.setattr(link, "_state_path", lambda: d / "link.json")
    monkeypatch.setattr(remote, "_path", lambda: d / "remotes.json")
    monkeypatch.setattr(sums, "_cache_path", lambda: d / "hashes.json")
    monkeypatch.setattr(sums, "_sources_path", lambda: d / "model-sources.json")
    pics = tmp_path_factory.mktemp("Pictures")
    monkeypatch.setattr(images, "folder", lambda cfg: pics)


@pytest.fixture(autouse=True)
def _private_voices(monkeypatch, tmp_path_factory):
    """Voices a test fetches, and the /voice choice it saves, stay in that test."""
    from phosphor import voices
    home = tmp_path_factory.mktemp("voices")
    monkeypatch.setattr(voices, "VOICES_DIR", home)
    monkeypatch.setattr(voices, "_choice_path", lambda: home / "voice.json")


@pytest.fixture(autouse=True)
def _quick_searches(monkeypatch):
    """No waiting between web searches in tests, and nothing remembered from one test
    to the next."""
    from phosphor import tools
    monkeypatch.setattr(tools, "SEARCH_GAP", 0.0)
    monkeypatch.setattr(tools, "SEARCH_RETRY", 0.0)
    monkeypatch.setattr(tools, "_search_last", 0.0)
    monkeypatch.setattr(tools, "_refused_until", 0.0)
    tools._search_seen.clear()


@pytest.fixture(autouse=True)
def _private_cards(monkeypatch, tmp_path):
    """Cards switched off (/gpu off) are kept per test, never in the real data folder."""
    from phosphor import cards
    monkeypatch.setattr(cards, "PATH", tmp_path / "cards.json")


@pytest.fixture(autouse=True)
def _private_fonts(monkeypatch, tmp_path):
    """Font choices (/font) are kept per test."""
    from phosphor import typefaces
    from phosphor.ui import theme
    monkeypatch.setattr(typefaces, "PATH", tmp_path / "fonts.json")
    yield
    theme.UI_FONT_OVERRIDE = ""


def pytest_sessionfinish(session, exitstatus):
    """Windows: report stand-in engines still running after their tests (each one is a
    llama-server Phosphor failed to stop there), then end them."""
    if sys.platform != "win32":
        return
    try:
        import psutil
    except ImportError:
        return
    left = []
    for p in psutil.process_iter(["pid", "cmdline", "create_time"]):
        cmd = " ".join(p.info.get("cmdline") or [])
        if "fake_llama_server.py" in cmd or "stand_in_sd_server.py" in cmd:
            left.append((p.info["pid"], cmd[-80:]))
            try:
                p.kill()
            except psutil.Error:
                pass
    from fakeprog import LEAKED
    print(f"\nSTAND-INS LEFT RUNNING AT THE END: {len(left)}; AFTER TESTS: {len(LEAKED)}")
    for line in LEAKED[:40]:
        print(f"  LEAK {line}")
