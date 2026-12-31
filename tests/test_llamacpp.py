# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Phosphor's own engine: folder scanning, the llama-server command, its log, and
starting it (a fake llama-server; the real one too when PHOSPHOR_TEST_LLAMA_SERVER
points at a binary)."""

import json
import os
import shutil
import stat
import sys
from pathlib import Path

import pytest

from phosphor import oscompat, config, hardware, llamacpp, models
from phosphor.llm import StrataClient

pytest.importorskip("gguf")
from make_gguf import write_tiny  # noqa: E402

FAKE = Path(__file__).with_name("fake_llama_server.py")
from fakeprog import python_program  # noqa: E402


@pytest.fixture
def fake_server(tmp_path):
    """A llama-server stand-in on PATH-less absolute path, and a clean port."""
    yield python_program(tmp_path / "bin" / "llama-server", FAKE)  # .cmd on Windows
    llamacpp.stop_current()


def test_folders_default_and_config(tmp_path):
    assert llamacpp.folders({}) == [Path.home() / "Phosphor" / "models"]
    cfg = {"models": {"folders": ["~/Downloads", str(tmp_path), "~/Downloads"]}}
    assert llamacpp.folders(cfg) == [Path.home() / "Downloads", tmp_path]
    assert llamacpp.folders({"models": {"folders": str(tmp_path)}}) == [tmp_path]


def test_server_binary_prefers_config_then_own_copy_then_path(tmp_path, monkeypatch):
    own = tmp_path / "data" / "llama.cpp" / "b12017-vulkan" / f"llama-server{oscompat.EXE}"
    own.parent.mkdir(parents=True)
    own.write_text("#!/bin/sh\n")
    own.chmod(0o755)
    assert llamacpp.server_binary({}, data_dir=tmp_path / "data") == str(own)
    mine = tmp_path / "my-server"
    mine.write_text("#!/bin/sh\n")
    mine.chmod(0o755)
    assert llamacpp.server_binary({"llamacpp": {"command": str(mine)}}, tmp_path / "data") == str(mine)
    monkeypatch.setattr(shutil, "which", lambda n: None)
    assert llamacpp.server_binary({}, data_dir=tmp_path / "empty") is None
    assert llamacpp.backend_of(str(own)) == "vulkan"  # from the folder name


def test_backend_from_libraries(tmp_path):
    d = tmp_path / "b1"
    d.mkdir()
    (d / "llama-server").write_text("")
    (d / "libggml-cuda.so").write_text("")
    assert llamacpp.backend_of(str(d / "llama-server")) == "cuda"
    (d / "libggml-cuda.so").unlink()
    (d / "libggml-hip.so").write_text("")
    assert llamacpp.backend_of(str(d / "llama-server")) == "rocm"
    (d / "libggml-hip.so").unlink()
    assert llamacpp.backend_of(str(d / "llama-server")) == "cpu"


def test_parse_devices_and_matching():
    devs = llamacpp.parse_devices(
        "Available devices:\n"
        "  CUDA0: NVIDIA GeForce RTX 4060 (8188 MiB, 7900 MiB free)\n"
        "  CUDA1: NVIDIA GeForce RTX 4060 (8188 MiB, 8000 MiB free)\n"
        "  Vulkan0: AMD Radeon 780M Graphics (RADV PHOENIX) (512 MiB, 400 MiB free)\n")
    assert [d.id for d in devs] == ["CUDA0", "CUDA1", "Vulkan0"]
    assert devs[0].backend == "CUDA" and devs[2].total_mb == 512
    g0 = hardware.GPU(0, "NVIDIA GeForce RTX 4060", 8188)
    g1 = hardware.GPU(1, "NVIDIA GeForce RTX 4060", 8188)
    assert llamacpp.match_device(devs, g0, [g0, g1]).id == "CUDA0"
    assert llamacpp.match_device(devs, g1, [g0, g1]).id == "CUDA1"
    apu = hardware.GPU(2, "AMD Radeon 780M Graphics", 512, vendor="amd", integrated=True)
    assert llamacpp.match_device(devs, apu, [g0, g1, apu]).id == "Vulkan0"
    assert llamacpp.match_device(devs, hardware.GPU(3, "Arc A770", 16384), []) is None
    assert llamacpp.parse_devices("") == []


def test_build_command_variants():
    base = llamacpp.build_command("/x/llama-server", "/m/a.gguf", port=8083, alias="a")
    assert base[:3] == ["/x/llama-server", "-m", "/m/a.gguf"]
    assert "--fit" in base and "-a" in base and "--device" not in base and "-c" not in base
    cpu = llamacpp.build_command("/x/s", "/m/a.gguf", device="cpu", context=8192, threads=12)
    assert cpu[cpu.index("--device") + 1] == "none" and cpu[cpu.index("-c") + 1] == "8192"
    assert cpu[cpu.index("-t") + 1] == "12"
    two = llamacpp.build_command("/x/s", "/m/a.gguf", device="CUDA0,CUDA1", cpu_moe=10)
    assert two[two.index("--device") + 1] == "CUDA0,CUDA1" and "-sm" in two
    assert two[two.index("--n-cpu-moe") + 1] == "10"
    allcpu = llamacpp.build_command("/x/s", "/m/a.gguf", cpu_moe=-1, extra=["--flash-attn", "on"])
    assert "--cpu-moe" in allcpu and allcpu[-2:] == ["--flash-attn", "on"]
    assert "'" not in llamacpp.shell_line(base)


def test_load_report_reads_a_real_log():
    rep = llamacpp.LoadReport()
    for line in """0.00.021.411 I print_info: file format = GGUF V3 (latest)
0.00.021.411 I print_info: file type   = Q4_K - Medium
0.00.021.413 I print_info: file size   = 17.94 GiB (4.74 BPW)
0.00.021.845 I print_info: arch                  = qwen3moe
0.00.021.849 I print_info: n_ctx_train           = 40960
0.00.021.852 I print_info: n_layer               = 48
0.00.021.889 I print_info: n_expert              = 128
0.00.021.890 I print_info: n_expert_used         = 8
0.00.021.898 I print_info: model params          = 30.53 B
0.00.021.911 I load_tensors: loading model tensors, this can take a while... (load_mode = none)
0.00.022.311 I load_tensors:          CUDA0 model buffer size =  9000.00 MiB
0.00.022.312 I load_tensors:          CPU model buffer size =  9000.00 MiB
0.00.026.123 I load_tensors: loading model tensors, this can take a while... (load_mode = mmap)
0.00.026.129 D load_tensors: layer   0 assigned to device CPU, is_swa = 0
0.00.026.130 D load_tensors: layer   1 assigned to device CUDA0, is_swa = 0
0.00.022.306 I load_tensors: offloaded 40/49 layers to GPU
0.00.022.311 I load_tensors:          CUDA0 model buffer size =  6100.50 MiB
0.00.022.312 I load_tensors:   CPU_Mapped model buffer size =  11000.00 MiB
0.00.022.313 I load_tensors:   CPU_Mapped model buffer size =   300.00 MiB
0.00.022.485 I llama_kv_cache:      CUDA0 KV buffer size =   768.00 MiB
0.00.024.374 I sched_reserve:      CUDA0 compute buffer size =   400.00 MiB
0.00.050.000 I llama_context: n_ctx         = 8192
0.00.060.000 I srv  server_run_i: model loaded""".splitlines():
        rep.feed(line)
    assert (rep.arch, rep.n_layer, rep.n_expert, rep.n_expert_used) == ("qwen3moe", 48, 128, 8)
    assert rep.params == pytest.approx(30.53e9) and rep.file_size_mb == pytest.approx(17.94 * 1024)
    assert rep.file_type == "Q4_K"
    assert (rep.layers_offloaded, rep.layers_total) == (40, 49)
    # the second load pass replaced the first (the --fit measuring pass)
    assert rep.model_buffers_mb == {"CUDA0": 6100.5, "CPU_Mapped": 11300.0}
    assert rep.gpu_mb == 6100.5 and rep.cpu_mb == 11300.0 and rep.devices() == ["CUDA0"]
    assert rep.layer_devices == {0: "CPU", 1: "CUDA0"}
    assert rep.kv_buffers_mb == {"CUDA0": 768.0} and rep.compute_buffers_mb == {"CUDA0": 400.0}
    assert rep.n_ctx == 8192 and rep.n_ctx_train == 40960 and rep.ready


def test_scan_folders_reads_headers(tmp_path):
    folder = tmp_path / "models"
    (folder / "pub").mkdir(parents=True)
    write_tiny(folder / "pub" / "Tiny-Dense-Q4_K_M.gguf")
    write_tiny(folder / "moe-thinking.gguf", n_expert=8, n_expert_used=2)
    write_tiny(folder / "Big-8B.gguf", parts=2)
    (folder / "mmproj-skip.gguf").write_bytes(b"x")
    (folder / "notes.txt").write_text("not a model")
    found = sorted(models.scan_folders([folder, tmp_path / "missing"]), key=lambda p: p.name)
    names = [p.name for p in found]
    assert names == ["Big-8B", "moe-thinking", "pub/Tiny-Dense-Q4_K_M"]
    big, moe, dense = found
    assert all(p.source == "folder" and p.kind == "llamacpp" for p in found)
    assert all(p.resolved_persona() == "plain" for p in found)
    assert dense.quant == "F16" and dense.arch == "llama" and dense.max_context == 512
    assert dense.path == str(folder / "pub" / "Tiny-Dense-Q4_K_M.gguf")
    assert dense.model == "Tiny-Dense-Q4_K_M" and dense.key == "pub/Tiny-Dense-Q4_K_M.gguf"
    assert "2 layers, dense" in dense.note
    assert moe.thinks and moe.reasoning and "8 experts per layer" in moe.note
    assert moe.think_switch == "template" and dense.think_switch == ""
    assert big.params == "8B"
    assert big.path.endswith("Big-8B-00001-of-00002.gguf")
    assert not dense.is_lmstudio and dense.is_folder


def test_profile_roundtrip_keeps_run_settings(tmp_path):
    p = models.Profile(name="x", kind="llamacpp", source="folder", device="CUDA1",
                       want_context=16384, cpu_moe=12, path="/m/x.gguf")
    models.save_profile(p, tmp_path / "s.json")
    back = models.saved_profiles(models.load_state(tmp_path / "s.json"))[0]
    assert (back.device, back.want_context, back.cpu_moe, back.is_folder) == (
        "CUDA1", 16384, 12, True)


def test_prepare_folder_starts_the_server_and_reads_placement(fake_server, tmp_path):
    folder = tmp_path / "models"
    folder.mkdir()
    write_tiny(folder / "tiny.gguf")
    prof = models.scan_folders([folder], port=18555)[0]
    prof.device = "CUDA0,CUDA1"
    prof.cpu_moe = 4
    said = []
    cfg = {"llamacpp": {"command": fake_server, "port": 18555, "threads": 4}}
    hw = hardware.Hardware(physical_cores=8)
    model_id = models.prepare(prof, said.append, cfg=cfg, hw=hw, load_timeout=30)
    assert model_id == "tiny"
    srv = llamacpp.current
    assert srv is not None and srv.running
    assert srv.cmd[srv.cmd.index("--device") + 1] == "CUDA0,CUDA1"
    assert srv.cmd[srv.cmd.index("--n-cpu-moe") + 1] == "4"
    assert srv.cmd[srv.cmd.index("-t") + 1] == "4"
    rep = srv.report
    assert rep.devices() == ["CUDA0", "CUDA1"] and rep.gpu_mb == pytest.approx(3800)
    assert rep.cpu_mb == pytest.approx(1000 + 4 * 90)
    assert rep.n_expert == 128 and rep.layers_total == 49
    assert prof.context == 512 and prof.url == "http://127.0.0.1:18555"
    assert any("Starting llama-server" in s for s in said)
    assert any(s.startswith("Loaded in") and "system RAM" in s for s in said)
    # the same settings again: the running server is kept
    n = len(said)
    assert models.prepare(prof, said.append, cfg=cfg, hw=hw) == "tiny"
    assert len(said) == n and llamacpp.current is srv
    # a real chat through it, with llama-server's exact counts
    client = StrataClient(prof.url, model_id)
    done = [p for k, p in client.stream_chat([{"role": "user", "content": "hi"}],
                                             max_tokens=6) if k == "done"][0]
    assert done["gen_tokens"] == 6 and done["prompt_tokens"] == 1  # "hi": 2 characters
    assert done["gen_tok_s"] > 0 and done["prompt_tok_s"] == pytest.approx(2960, rel=0.01)
    # different settings: a new server replaces it
    prof.device = "cpu"
    assert models.prepare(prof, said.append, cfg=cfg, hw=hw) == "tiny"
    assert llamacpp.current is not srv and not srv.running
    assert llamacpp.current.report.devices() == [] and llamacpp.current.report.cpu_mb > 4000
    assert llamacpp.stop_current() and llamacpp.current is None


def test_prepare_folder_reports_failures(fake_server, tmp_path, monkeypatch):
    folder = tmp_path / "models"
    folder.mkdir()
    write_tiny(folder / "tiny.gguf")
    prof = models.scan_folders([folder], port=18556)[0]
    said = []
    cfg = {"llamacpp": {"command": fake_server, "port": 18556}}
    monkeypatch.setenv("FAKE_LLAMA_FAIL", "1")
    assert models.prepare(prof, said.append, cfg=cfg) is None
    assert any("out of memory" in s for s in said)
    assert llamacpp.current is None
    monkeypatch.delenv("FAKE_LLAMA_FAIL")
    # no binary at all
    assert models.prepare(prof, said.append, cfg={"llamacpp": {"command": "/nope/llama-server"}}) is None
    assert "not installed" in said[-1]
    # the file went away
    os.remove(prof.path)
    assert models.prepare(prof, said.append, cfg=cfg) is None
    assert "gone" in said[-1]


def test_list_devices_uses_the_binary(fake_server):
    devs = llamacpp.list_devices(fake_server)
    assert [d.id for d in devs] == ["CUDA0", "CUDA1"]
    assert llamacpp.list_devices(fake_server) is devs  # cached


REAL = os.environ.get("PHOSPHOR_TEST_LLAMA_SERVER")


@pytest.mark.skipif(not REAL or not os.access(REAL or "", os.X_OK),
                    reason="set PHOSPHOR_TEST_LLAMA_SERVER=/path/to/llama-server")
def test_real_llama_server_end_to_end(tmp_path):
    folder = tmp_path / "models"
    folder.mkdir()
    write_tiny(folder / "tiny.gguf")
    prof = models.scan_folders([folder], port=18557)[0]
    said = []
    cfg = {"llamacpp": {"command": REAL, "port": 18557}}
    try:
        assert models.prepare(prof, said.append, cfg=cfg, load_timeout=120) == "tiny"
        rep = llamacpp.current.report
        assert rep.n_layer == 2 and rep.arch == "llama" and rep.ready
        assert rep.cpu_mb >= 0 and rep.n_ctx > 0
        client = StrataClient(prof.url, "tiny")
        done = [p for k, p in client.stream_chat([{"role": "user", "content": "hi"}],
                                                 max_tokens=5) if k == "done"][0]
        assert done["gen_tokens"] == 5 and done["prompt_tokens"] > 0
        p = llamacpp.props(prof.url)
        assert p and p["model_alias"] == "tiny"
        assert json.loads(json.dumps(p))  # serialisable
    finally:
        llamacpp.stop_current()


def test_config_defaults_have_the_new_sections():
    cfg = config.load(Path("/nonexistent.toml"))
    assert cfg["models"]["folders"] == ["~/Phosphor/models"]
    assert cfg["llamacpp"]["port"] == 8083 and cfg["llamacpp"]["command"] == "auto"
    assert cfg["ui"]["experts_screen"] is True


def test_default_context_is_capped_and_one_slot(fake_server):
    from phosphor import hardware, models
    prof = models.Profile(name="big", url="http://127.0.0.1:18556", model="big", kind="llamacpp",
                          source="folder", path=str(fake_server), max_context=131072)
    cfg = {"llamacpp": {"command": fake_server, "port": 18556}}
    cmd = None
    try:
        models.prepare(prof, lambda *_: None, cfg=cfg, hw=hardware.Hardware(physical_cores=2),
                       load_timeout=30)
        cmd = llamacpp.current.cmd
    finally:
        llamacpp.stop_current()
    assert cmd[cmd.index("-c") + 1] == "32768"
    assert cmd[cmd.index("-np") + 1] == "1"


def test_last_error_prefers_the_real_cause_over_the_generic_exit_line():
    srv = llamacpp.Server.__new__(llamacpp.Server)
    import threading
    srv._lock = threading.Lock()
    srv.lines = []
    srv.exit_code = 1
    srv.report = llamacpp.LoadReport()
    srv.report.errors = [
        "0.00.7 E llama_model_load: error loading model: unknown model architecture: 'foo'",
        "0.00.7 E srv  server_run_i: exiting due to model loading error"]
    assert "unknown model architecture" in srv.last_error()


def test_a_slow_load_can_be_cancelled(fake_server, monkeypatch):
    import threading
    import time

    from phosphor import hardware, models
    monkeypatch.setenv("FAKE_LLAMA_SLOW", "30")
    prof = models.Profile(name="slow", url="http://127.0.0.1:18557", model="slow",
                          kind="llamacpp", source="folder", path=str(fake_server))
    cfg = {"llamacpp": {"command": fake_server, "port": 18557}}
    cancel, said = threading.Event(), []
    threading.Timer(1.0, cancel.set).start()
    t0 = time.monotonic()
    got = models.prepare(prof, said.append, cfg=cfg, hw=hardware.Hardware(physical_cores=2),
                         load_timeout=60, cancel=cancel)
    assert got is None and time.monotonic() - t0 < 10
    assert "Load cancelled." in said
    assert llamacpp.current is None or not llamacpp.current.running


def test_run_stops_a_command_when_cancelled():
    import threading
    import time
    cancel = threading.Event()
    threading.Timer(0.5, cancel.set).start()
    t0 = time.monotonic()
    rc, out = models._run(["sleep", "30"], 60, cancel)
    assert rc != 0 and out == "cancelled" and time.monotonic() - t0 < 5


def test_a_server_that_falls_over_silently_is_explained_and_its_log_kept(tmp_path):
    exe = tmp_path / "llama-server"
    exe.write_text("#!/bin/sh\necho '0.00.2 I common_params_fit_impl: getting device memory'\n"
                   "kill -SEGV $$\n")
    exe.chmod(0o755)
    said = []
    got = llamacpp.start([str(exe), "-m", "x.gguf"], 18560, say=said.append, timeout=20)
    assert got is None
    msg = next(m for m in said if "did not come up" in m)
    assert "killed by signal 11" in msg and "/copy log" in msg
    assert llamacpp.last_failed is not None
    assert "getting device memory" in llamacpp.last_failed.log_text()


def test_a_server_left_behind_by_a_dead_phosphor_is_stopped_but_a_live_ones_is_not(
        tmp_path, monkeypatch):
    import json
    import subprocess
    import sys
    import time
    monkeypatch.setattr(llamacpp, "DATA_DIR", tmp_path)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "llama-server"
    fake.write_text(f"#!{sys.executable}\nimport time\nwhile True: time.sleep(1)\n")
    fake.chmod(0o755)
    srv = subprocess.Popen([str(fake), "--port", "1"], start_new_session=True)
    try:
        time.sleep(0.3)
        # its Phosphor is still running (us): leave it alone
        llamacpp._write_pidfile(srv.pid, 18999, str(fake))
        assert llamacpp.reap_leftover() == "" and srv.poll() is None  # owner: this process
        info = json.loads((tmp_path / "llama-server.pid").read_text())
        info["owner"] = 999999  # a Phosphor that is gone
        (tmp_path / "llama-server.pid").write_text(json.dumps(info))
        msg = llamacpp.reap_leftover()
        assert "left running" in msg and "port 18999" in msg
        srv.wait(timeout=10)
        assert not (tmp_path / "llama-server.pid").exists()
        # a pid that now belongs to something else is never touched
        other = subprocess.Popen(["sleep", "30"])
        llamacpp._write_pidfile(other.pid, 1, "x")
        info = json.loads((tmp_path / "llama-server.pid").read_text())
        info["owner"] = 999999
        (tmp_path / "llama-server.pid").write_text(json.dumps(info))
        assert llamacpp.reap_leftover() == "" and other.poll() is None
        other.kill()
    finally:
        if srv.poll() is None:
            srv.kill()


def test_a_running_phosphors_server_is_not_reaped(tmp_path, monkeypatch):
    import subprocess
    import sys
    monkeypatch.setattr(llamacpp, "DATA_DIR", tmp_path)
    fake = tmp_path / "llama-server"
    fake.write_text(f"#!{sys.executable}\nimport time\nwhile True: time.sleep(1)\n")
    fake.chmod(0o755)
    owner = subprocess.Popen(["sleep", "30"])  # another Phosphor, alive
    srv = subprocess.Popen([str(fake)], start_new_session=True)
    try:
        import json
        (tmp_path / "llama-server.pid").write_text(json.dumps(
            {"pid": srv.pid, "owner": owner.pid, "port": 8083, "exe": str(fake)}))
        assert llamacpp.reap_leftover() == "" and srv.poll() is None
    finally:
        srv.kill()
        owner.kill()


def test_out_of_memory_retries_with_fit_then_a_shorter_context(fake_server, tmp_path,
                                                               monkeypatch):
    folder = tmp_path / "models"
    folder.mkdir()
    write_tiny(folder / "tiny.gguf")
    prof = models.scan_folders([folder], port=18557)[0]
    prof.device = "CUDA0,CUDA1"
    prof.want_context = 32768
    monkeypatch.setattr(llamacpp, "tensor_split", lambda *a, **k: "0.80,0.20")
    cfg = {"llamacpp": {"command": fake_server, "port": 18557}}
    said = []
    # a hand-made split switches --fit off; out of memory -> try again without it
    monkeypatch.setenv("FAKE_LLAMA_FAIL_IF_TS", "1")
    assert models.prepare(prof, said.append, cfg=cfg, load_timeout=30) == "tiny"
    assert "-ts" not in llamacpp.current.cmd
    assert any("placing it itself" in s for s in said)
    llamacpp.stop_current()
    monkeypatch.delenv("FAKE_LLAMA_FAIL_IF_TS")
    # still out of memory with a long conversation -> 8,192 tokens
    said.clear()
    monkeypatch.setenv("FAKE_LLAMA_FAIL_CTX_OVER", "8192")
    assert models.prepare(prof, said.append, cfg=cfg, load_timeout=30) == "tiny"
    cmd = llamacpp.current.cmd
    assert cmd[cmd.index("-c") + 1] == "8192"
    assert any("8,192-token" in s for s in said)
    llamacpp.stop_current()


@pytest.mark.linux_only  # a distribution's /usr/bin and /usr/lib64
def test_a_systems_own_llama_server_is_found_and_its_kind_read(tmp_path, monkeypatch):
    """Fedora's package (0.21.0): /usr/bin/llama-server with its libraries in /usr/lib64,
    found on the PATH when Phosphor has no copy of its own."""
    usr = tmp_path / "usr"
    (usr / "bin").mkdir(parents=True)
    (usr / "lib64").mkdir()
    exe = usr / "bin" / "llama-server"
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)
    assert llamacpp.backend_of(str(exe)) == "cpu"            # nothing says otherwise
    for name in ("libggml-base.so.0", "libggml-cpu.so.0", "libggml-hip.so.0"):
        (usr / "lib64" / name).write_text("")
    assert llamacpp.backend_of(str(exe)) == "rocm"           # Fedora builds it with ROCm
    assert llamacpp.build_of(str(exe)) == ""                 # and gives it no build number
    monkeypatch.setenv("PATH", f"{usr / 'bin'}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.delenv("PHOSPHOR_LLAMA_SERVER", raising=False)
    cfg = {"llamacpp": {"command": "auto"}}
    assert llamacpp.server_binary(cfg, tmp_path / "no-copy-of-its-own") == str(exe)
