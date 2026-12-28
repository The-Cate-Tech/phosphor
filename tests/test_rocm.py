# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""ROCm readiness (0.19.2): chips read from the kernel, the runtime, /dev/kfd, and the
override for chips rocBLAS has no kernels for. The kernel sets below are EPEL 10's
rocblas 7.2.0 as measured on Rocky 10."""
from types import SimpleNamespace

import pytest

from phosphor import rocm

EPEL_KERNELS = set("gfx1010 gfx1012 gfx1030 gfx1031 gfx1035 gfx1036 gfx1100 gfx1101 gfx1102 "
                   "gfx1103 gfx1150 gfx1151 gfx1152 gfx1153 gfx1200 gfx1201 gfx900 gfx906 "
                   "gfx908 gfx90a gfx942 gfx950".split())


@pytest.mark.parametrize("v,name", [(110000, "gfx1100"), (100302, "gfx1032"), (90010, "gfx90a"),
                                    (120001, "gfx1201"), (90402, "gfx942"), (110501, "gfx1151"),
                                    (0, "")])
def test_gfx_names(v, name):
    assert rocm.gfx_name(v) == name


def node(root, n, gfx_version, bus=0, uid=0, domain=0):
    d = root / str(n)
    d.mkdir(parents=True)
    (d / "properties").write_text(f"cpu_cores_count 0\ngfx_target_version {gfx_version}\n"
                                  f"location_id {bus << 8}\ndomain {domain}\nunique_id {uid}\n")


def test_agents_from_the_kernel(tmp_path):
    node(tmp_path, 0, 0)  # the CPU
    node(tmp_path, 1, 120001, bus=3, uid=0x1234abcd)  # an R9700
    node(tmp_path, 2, 110003, bus=0x74)  # a 780M, no unique id
    ags = rocm.agents(tmp_path)
    assert [(a.gfx, a.bus_id, a.unique_id) for a in ags] == [
        ("gfx1201", "0000:03:00.0", "000000001234abcd"), ("gfx1103", "0000:74:00.0", "")]
    on = [SimpleNamespace(vendor="amd", bus_id="0000:74:00.0")]
    assert rocm.visible_devices(on, ags) == "1"  # the R9700 switched off
    on.append(SimpleNamespace(vendor="amd", bus_id="0000:03:00.0"))
    assert rocm.visible_devices(on, ags) == "GPU-000000001234abcd,1"
    assert rocm.visible_devices(on, []) is None


@pytest.mark.parametrize("gfxs,expect", [
    (["gfx1100"], (None, [])),  # RX 7900 XTX: its own kernels
    (["gfx1201"], (None, [])),  # R9700 / RX 9070
    (["gfx1032"], ("10.3.0", [])),  # RX 6600: borrows the RX 6800's
    (["gfx1034"], ("10.3.0", [])),  # RX 6500
    (["gfx1011"], ("10.1.0", [])),  # RX 5500
    (["gfx1032", "gfx1030"], ("10.3.0", [])),  # same family: one override fits both
    (["gfx1032", "gfx1100"], (None, ["gfx1032"])),  # an override would break the 7900
    (["gfx1013"], ("10.1.0", [])),
    (["gfx803"], (None, ["gfx803"])),  # Polaris: nothing safe to stand in
])
def test_override(gfxs, expect):
    assert rocm.override_for(gfxs, EPEL_KERNELS) == expect


def test_no_guessing_without_rocblas():
    assert rocm.override_for(["gfx1032"], set()) == (None, [])


def test_launch_env_respects_the_persons_own(monkeypatch):
    assert rocm.launch_env({}, ["gfx1032"], EPEL_KERNELS) == {"HSA_OVERRIDE_GFX_VERSION": "10.3.0"}
    assert rocm.launch_env({"HSA_OVERRIDE_GFX_VERSION": "10.3.1"}, ["gfx1032"], EPEL_KERNELS) == {}
    assert rocm.launch_env({}, ["gfx1100"], EPEL_KERNELS) == {}


def test_runtime_and_kernels_on_disk(tmp_path):
    libs = tmp_path / "lib64"
    libs.mkdir()
    assert rocm.runtime_missing((str(libs),), ldcache="") == list(rocm.RUNTIME)
    (libs / "libamdhip64.so.7").write_text("")
    assert rocm.runtime_missing((str(libs),), ldcache="\tlibhipblas.so.3 => x\n") == ["librocblas.so.5"]
    kd = tmp_path / "rocblas"
    kd.mkdir()
    for n in ("Kernels.so-000-gfx1100.hsaco", "TensileLibrary_lazy_gfx1201.dat", "x.co"):
        (kd / n).write_text("")
    assert rocm.rocblas_kernels((str(kd),)) == {"gfx1100", "gfx1201"}


def test_status_lines_say_what_to_do():
    st = rocm.Status([rocm.Agent("gfx1032", "0000:03:00.0", "", 1)], ["librocblas.so.5"], False,
                     EPEL_KERNELS, "10.3.0", [])
    text = "\n".join(st.lines())
    assert not st.ready
    assert "epel-release" in text and "rocblas" in text
    assert "render" in text
    assert "HSA_OVERRIDE_GFX_VERSION=10.3.0" in text
    ready = rocm.Status([rocm.Agent("gfx1100", "0000:03:00.0", "", 1)], [], True,
                        EPEL_KERNELS, None, [])
    assert ready.ready and ready.lines()[-1] == "ROCm: ready"
    assert "no AMD card" in rocm.Status([], [], None, set(), None, []).lines()[0]


def test_doctor_reports_rocm_problems():
    from phosphor import doctor
    st = rocm.Status([rocm.Agent("gfx1100", "0000:03:00.0", "", 1)], ["libamdhip64.so.7"], False,
                     EPEL_KERNELS, None, [])
    titles = [f.title for f in doctor.diagnose({"engine": "llamacpp", "backend": "rocm",
                                                "rocm": st})]
    assert "ROCm's runtime isn't installed" in titles
    assert "This user can't open the AMD card for compute" in titles
    # the Vulkan build: nothing about ROCm
    titles = [f.title for f in doctor.diagnose({"engine": "llamacpp", "backend": "vulkan",
                                                "rocm": st})]
    assert not any("ROCm" in t for t in titles)


def test_rocm_env_from_the_card_switches(monkeypatch, tmp_path):
    from phosphor import cards
    ags = [rocm.Agent("gfx1201", "0000:03:00.0", "00000000000000aa", 1),
           rocm.Agent("gfx1201", "0000:04:00.0", "00000000000000bb", 2)]
    monkeypatch.setattr(rocm, "agents", lambda root=None: ags)
    gpus = [SimpleNamespace(vendor="amd", bus_id="0000:03:00.0", index=0, name="R9700 a",
                            short="R9700", integrated=False),
            SimpleNamespace(vendor="amd", bus_id="0000:04:00.0", index=1, name="R9700 b",
                            short="R9700", integrated=False)]
    monkeypatch.setattr(cards, "_key", lambda g: g.bus_id)
    monkeypatch.setattr(cards, "load", lambda path=None: [{"key": "0000:04:00.0"}])
    env = cards.program_env(gpus)
    assert env["ROCR_VISIBLE_DEVICES"] == "GPU-00000000000000aa"


@pytest.mark.skipif(__import__("os").name != "posix", reason="ROCm is Linux; the stand-in is a #! script")
def test_the_override_reaches_the_engine_and_ch1(monkeypatch, tmp_path):
    """The ROCm build is started with the override, and CH1 is told (0.19.2)."""
    import sys
    from phosphor import llamacpp
    exe = tmp_path / "b12977-rocm" / "llama-server"
    exe.parent.mkdir()
    (exe.parent / "libggml-hip.so").write_text("")
    exe.write_text(f"#!{sys.executable}\nimport os\nprint('HSA=' + os.environ.get('HSA_OVERRIDE_GFX_VERSION', ''))\n")
    exe.chmod(0o755)
    monkeypatch.delenv("HSA_OVERRIDE_GFX_VERSION", raising=False)
    monkeypatch.setattr(rocm, "agents", lambda root=None: [rocm.Agent("gfx1032", "0000:03:00.0", "", 1)])
    monkeypatch.setattr(rocm, "rocblas_kernels", lambda dirs=None: EPEL_KERNELS)
    srv = llamacpp.Server([str(exe)], port=18999)
    seen = []
    srv.on_line = seen.append
    srv.start()
    srv.proc.wait(timeout=30)
    import time
    for _ in range(50):
        if any(x.startswith("HSA=") for x in seen):
            break
        time.sleep(0.1)
    assert "HSA=10.3.0" in seen
    assert any("HSA_OVERRIDE_GFX_VERSION=10.3.0" in x for x in seen)
    assert seen.index(next(x for x in seen if "[phosphor]" in x)) < seen.index("HSA=10.3.0")
