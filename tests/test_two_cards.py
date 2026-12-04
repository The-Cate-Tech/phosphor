# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""0.12.5: two graphics cards, as on Dennis's workstation (an RTX 4070 Ti SUPER and an
RTX 3050, numbered by Vulkan with the 3050 first). 'auto' uses the fastest card alone
when the model fits, splits fastest first when not; the benchmark and the stats image
name every card that worked, the one holding the model first; and a benchmark is
forgotten when the model changes."""

import pytest

from phosphor import bench, hardware, llamacpp, placement
from phosphor.llamacpp import Device, choose_auto, fastest_first

from test_pages import HW, app, pump, win  # noqa: F401  (fixtures)
from test_unload import _load_folder_model, printed

SLOW = Device("Vulkan0", "NVIDIA GeForce RTX 3050", 8192, 7900)
FAST = Device("Vulkan1", "NVIDIA GeForce RTX 4070 Ti SUPER", 16376, 15200)
CARDS = [hardware.GPU(0, "NVIDIA GeForce RTX 3050", 8192, bus_id="0000:05:00.0"),
         hardware.GPU(1, "NVIDIA GeForce RTX 4070 Ti SUPER", 16376, bus_id="0000:01:00.0")]


@pytest.fixture(autouse=True)
def _listed(monkeypatch):
    """llama-server --list-devices, as a Vulkan build on that machine answers it."""
    llamacpp._devices_cache.clear()
    llamacpp._devices_cache["/x/llama-server"] = (1e12, [SLOW, FAST])
    monkeypatch.setattr(llamacpp, "list_devices", lambda exe, **k: [SLOW, FAST])
    yield
    llamacpp._devices_cache.clear()
    llamacpp.stop_current()  # the tests after these expect no model server left running


# ------------------------------------------------------------------ which card runs it

def test_the_fastest_card_comes_first_whatever_its_number():
    assert [d.id for d in fastest_first([SLOW, FAST])] == ["Vulkan1", "Vulkan0"]


def test_a_model_that_fits_runs_on_the_fastest_card_alone():
    chosen, why = choose_auto([SLOW, FAST], need_mb=11_000)
    assert chosen == "Vulkan1"
    assert "4070 Ti SUPER alone" in why


def test_a_model_too_big_for_it_is_split_fastest_first():
    chosen, why = choose_auto([SLOW, FAST], need_mb=19_000)
    assert chosen == "Vulkan1,Vulkan0"
    assert "the fastest first" in why
    cmd = llamacpp.build_command("/x/llama-server", "/m.gguf", device=chosen)
    assert cmd[cmd.index("--device") + 1] == "Vulkan1,Vulkan0"
    assert cmd[cmd.index("-sm") + 1] == "layer"


def test_unknown_size_splits_fastest_first_rather_than_guess():
    assert choose_auto([SLOW, FAST], need_mb=0)[0] == "Vulkan1,Vulkan0"


def test_a_running_model_doesnt_make_the_card_look_full():
    busy = Device("Vulkan1", FAST.name, 16376, 1200)  # Phosphor's previous model is on it
    assert choose_auto([SLOW, busy], need_mb=11_000)[0] == "Vulkan1,Vulkan0"
    assert choose_auto([SLOW, busy], need_mb=11_000, engine_running=True)[0] == "Vulkan1"


def test_one_card_leaves_it_to_llama_cpp():
    assert choose_auto([FAST], need_mb=11_000) == ("auto", "")


def test_resolve_auto_says_what_it_chose():
    said = []
    got = llamacpp.resolve_device("auto", "/x/llama-server", CARDS, said.append, need_mb=11_000)
    assert got == "Vulkan1"
    assert said and "4070 Ti SUPER alone" in said[0] and "/gpu" in said[0]


def test_all_cards_is_ordered_fastest_first_too():
    assert llamacpp.resolve_device("gpu:all", "/x/llama-server", CARDS) == "Vulkan1,Vulkan0"


def test_a_picked_card_is_still_obeyed():
    assert llamacpp.resolve_device("gpu:0", "/x/llama-server", CARDS) == "Vulkan0"
    assert llamacpp.resolve_device("cpu", "/x/llama-server", CARDS) == "cpu"


def test_a_vulkan_number_is_matched_by_name_not_by_slot():
    # by bus order the 4070 (01:00.0) would be "device 0"; llama-server says Vulkan0 is the 3050
    assert placement.gpu_for_device("Vulkan0", CARDS).name.endswith("3050")
    assert placement.gpu_for_device("Vulkan1", CARDS).name.endswith("4070 Ti SUPER")


# ------------------------------------------------------------------ what the benchmark says

def _card(name, util, vram, power=100.0):
    return {"name": name, "vendor": "nvidia", "util": {"avg": util, "max": util + 5},
            "power": {"avg": power, "max": power + 20}, "vram_used_mb": {"avg": vram, "max": vram},
            "temp": {"avg": 55.0, "max": 60.0}, "pcie_gen": {"avg": 4.0, "max": 4.0},
            "pcie_width": {"avg": 16.0, "max": 16.0}, "pcie_gen_max": 4, "pcie_width_max": 16}


def split_result():
    """A split run as it looked on the workstation: the 4070 holds most of the model but
    the 3050, slower, is busier for its share."""
    return {"model": "PhosphorONE", "mode": "quick",
            "runs": [{"tok_s": 61.0, "gen_tok_s": 60.2, "first_token_s": 0.5, "tokens": 300,
                      "gen_tokens": 300, "seconds": 5.0}],
            "monitor": {"samples": 20, "gpus": [
                _card("RTX 4070 Ti SUPER", 41.0, 9800.0, 140.0),
                _card("RTX 3050", 93.0, 5200.0, 115.0)]}}


def test_the_card_holding_the_model_is_named_first_not_the_busiest():
    s = bench.summarise(split_result())
    assert s["gpu"] == "RTX 4070 Ti SUPER"
    assert s["gpus_used"] == ["RTX 4070 Ti SUPER", "RTX 3050"]


def test_every_card_appears_in_the_benchmark_text():
    """Before 0.12.5 the 'other cards' loop skipped the first card in the list, so when
    the busiest card was second, the first never appeared."""
    r = split_result()
    r["monitor"]["gpus"].reverse()  # either order
    text = "\n".join(bench.result_lines(r, bench.summarise(r)))
    assert "RTX 4070 Ti SUPER" in text and "RTX 3050" in text


def test_an_idle_desktop_card_is_not_counted_as_used():
    r = split_result()
    r["monitor"]["gpus"][1] = _card("RTX 3050", 1.0, 400.0, 10.0)
    s = bench.summarise(r)
    assert s["gpus_used"] == ["RTX 4070 Ti SUPER"] and s["gpu"] == "RTX 4070 Ti SUPER"
    assert '"name":"RTX 3050"' in s["gpus"]  # still recorded, just not "used"


# ------------------------------------------------------------------ the stats image and the window

def test_the_stats_image_names_both_cards(app, win, monkeypatch):
    monkeypatch.setattr(win.hw, "gpus", list(CARDS))
    win._last_bench = split_result()
    d = win.commands.card_data()
    assert "RTX 4070 Ti SUPER 16 GB" in d["gpu"] and "RTX 3050 8 GB" in d["gpu"]
    assert d["gpu"].index("4070") < d["gpu"].index("3050") and d["gpu_mem"] == ""


def test_a_new_model_forgets_the_old_benchmark(app, win):
    _load_folder_model(app, win)
    win._last_bench = split_result()
    win._last_bench_text = "BENCH PhosphorONE"
    prof = win.engine.profile
    win.unload_btn.click()
    assert pump(app, lambda: "Unloaded " + prof.name in printed(win), 15)
    assert win._last_bench is None and win._last_bench_text == ""
    assert win.commands.card_data() is None  # STATS IMAGE now benchmarks what is loaded


def test_switching_models_forgets_it_too(app, win):
    _load_folder_model(app, win)
    win._last_bench = split_result()
    prof = win.engine.profile
    win.switch_model(prof)  # loading again (another card, another context) counts too
    assert pump(app, lambda: win.server_online() and win._last_bench is None, 20)


# ------------------------------------------------------------------ 0.13.0: cards switched off

from phosphor import cards  # noqa: E402


def test_a_card_switched_off_is_remembered_by_its_slot():
    assert cards.usable(CARDS) == CARDS
    cards.set_off(CARDS[0], True)
    assert cards.is_off(CARDS[0]) and not cards.is_off(CARDS[1])
    assert cards.usable(CARDS) == [CARDS[1]] and cards.off_names(CARDS) == ["RTX 3050"]
    moved = hardware.GPU(4, "NVIDIA GeForce RTX 3050", 8192, bus_id="0000:05:00.0")
    assert cards.is_off(moved)  # renumbered, same slot: still off
    cards.set_off(CARDS[0], False)
    assert cards.usable(CARDS) == CARDS


def test_with_the_3050_off_auto_names_the_4070_alone_even_for_a_big_model():
    cards.set_off(CARDS[0], True)
    said = []
    got = llamacpp.resolve_device("auto", "/x/llama-server", CARDS, said.append, need_mb=19_000)
    assert got == "Vulkan1"  # named: left alone, llama-server would use the 3050 too
    assert "only one switched on" in said[0]


def test_all_cards_leaves_out_one_switched_off():
    cards.set_off(CARDS[0], True)
    assert llamacpp.resolve_device("gpu:all", "/x/llama-server", CARDS) == "Vulkan1"


def test_picking_a_card_that_is_off_falls_back_to_the_ones_on():
    cards.set_off(CARDS[0], True)
    said = []
    assert llamacpp.resolve_device("gpu:0", "/x/llama-server", CARDS, said.append,
                                   need_mb=9_000) == "Vulkan1"
    assert "switched off" in said[0] and "/gpu on 0" in said[0]


def test_every_card_off_means_the_cpu():
    for g in CARDS:
        cards.set_off(g, True)
    said = []
    assert llamacpp.resolve_device("auto", "/x/llama-server", CARDS, said.append) == "cpu"
    assert "CPU" in said[0]


def test_programs_phosphor_starts_see_only_the_cards_that_are_on():
    assert cards.program_env(CARDS) == {}  # nothing off: nothing set
    cards.set_off(CARDS[0], True)
    env = cards.program_env(CARDS, vulkan_ids=llamacpp.vulkan_numbers(CARDS))
    assert env["CUDA_DEVICE_ORDER"] == "PCI_BUS_ID" and env["CUDA_VISIBLE_DEVICES"] == "1"
    assert env["GGML_VK_VISIBLE_DEVICES"] == "1"  # the 4070 is Vulkan1 on this machine
    assert cards.env_prefix(env).startswith("env CUDA_DEVICE_ORDER=PCI_BUS_ID ")


def test_whisper_never_goes_on_a_card_that_is_off():
    nv = [hardware.GPU(0, "NVIDIA GeForce RTX 4070 Ti SUPER", 16376, used_mb=12000,
                       bus_id="0000:01:00.0"),
          hardware.GPU(1, "NVIDIA GeForce RTX 3050", 8192, used_mb=300, bus_id="0000:05:00.0")]

    class HW:
        nvidia_gpus = nv
    assert hardware.whisper_placement(HW(), "auto", cuda_ok=True) == ("cuda", 1)
    cards.set_off(nv[1], True)
    assert hardware.whisper_placement(HW(), "auto", cuda_ok=True) == ("cpu", 0)


def test_gpu_off_and_on_commands(app, win, monkeypatch):
    monkeypatch.setattr(win.hw, "gpus", list(CARDS))
    win._send_text("/gpu off 0")
    assert cards.is_off(CARDS[0]) and "is off for Phosphor" in printed(win)
    win._send_text("/gpu")
    assert "OFF  RTX 3050" in printed(win)
    win._send_text("/gpu on 0")
    assert not cards.is_off(CARDS[0])
    win._send_text("/gpu off 9")
    assert "No GPU 9" in printed(win)


def test_strata_starts_without_the_card_that_is_off(app, win, monkeypatch):
    monkeypatch.setattr(win.hw, "gpus", list(CARDS))
    cards.set_off(CARDS[0], True)
    ran = []
    monkeypatch.setattr(win.term, "run", ran.append)
    win.cfg["strata"]["command"] = "strata launch --family qwen36"
    assert win._start_strata_monitor() == ""
    assert ran[0].startswith("env CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=1 ")
    assert ran[0].endswith("strata launch --family qwen36")
    assert "without the cards switched off" in printed(win)


# ------------------------------------------------------------------ 0.14.2: slower since the second card

def test_cuda_counts_cards_like_nvidia_smi_in_phosphor_and_what_it_starts():
    import os
    import phosphor  # noqa: F401  (sets it on import)
    assert os.environ.get("CUDA_DEVICE_ORDER") == "PCI_BUS_ID"


def test_a_model_near_the_edge_of_the_fast_card_is_split_not_spilled_to_ram(monkeypatch):
    usable = llamacpp.usable_mb(FAST)  # what fits on the 4070 alone
    spec, why = choose_auto([SLOW, FAST], int(usable * 0.97))  # "fits", by a hair
    assert spec == "Vulkan1,Vulkan0" and "split" in why
    spec, _ = choose_auto([SLOW, FAST], int(usable * 0.8))
    assert spec == "Vulkan1"


def test_a_split_fills_the_fast_card_first(monkeypatch):
    monkeypatch.setattr(llamacpp, "list_devices", lambda exe, **k: [SLOW, FAST])
    need = int(llamacpp.usable_mb(FAST) + 1000)  # overflows the 4070 by about a gigabyte
    ts = llamacpp.tensor_split("Vulkan1,Vulkan0", "x", need)
    fast, slow = (float(x) for x in ts.split(","))
    assert fast >= 0.75 and slow <= 0.25  # not the third llama.cpp would give the 3050
    assert llamacpp.tensor_split("Vulkan1,Vulkan0", "x", 10 ** 6) == ""  # RAM either way
    assert llamacpp.tensor_split("Vulkan1", "x", need) == ""


def test_the_stats_image_says_where_the_layers_ran():
    from phosphor.ui import card
    base = {"model": "dolphin3-8b", "tok_s": 14.4, "first_token_s": 0.25, "counts": "server"}
    assert "21 of 33 layers in system RAM" in card.card_lines(
        {**base, "layers_on_gpu": 12, "layers_total": 33})["second"]
    assert "all 33 layers on the GPU" in card.card_lines(
        {**base, "layers_on_gpu": 33, "layers_total": 33})["second"]
    assert "layers" not in card.card_lines(base)["second"]


def test_the_stats_image_shows_both_links_and_the_cpu_side():
    from phosphor import bench
    from phosphor.ui import card

    def gpu(name, util, vram, gen, width):
        st = lambda v: {"avg": v, "max": v}  # noqa: E731
        return {"name": name, "util": st(util), "power": st(50), "vram_used_mb": st(vram),
                "temp": st(40), "pcie_gen": st(gen), "pcie_width": st(width),
                "pcie_gen_max": 4, "pcie_width_max": 16}
    s = bench.summarise({"runs": [{"gen_tok_s": 62.1}], "monitor": {
        "gpus": [gpu("RTX 3050", 60, 5000, 3, 4), gpu("RTX 4070 Ti SUPER", 80, 14000, 4, 16)],
        "cpu_util": {"avg": 34.0, "max": 60.0}}})
    assert s["gpus_used"] == ["RTX 4070 Ti SUPER", "RTX 3050"]
    assert s["pcie_each"] == ["Gen4 x16", "Gen3 x4"]
    t = card.card_lines({"model": "m", "tok_s": 62.1, "gpu": "RTX 4070 Ti SUPER + RTX 3050",
                         "pcie_now": "Gen4 x16 + Gen3 x4", "cpu": "Ryzen 9 5900X",
                         "cpu_util": 34.0, "ram_gb": 125, "model_ram_gb": 10.0})
    assert "PCIe Gen4 x16 + Gen3 x4" in t["gpu"]
    assert "34% busy" in t["cpu"] and "125 GB RAM (10.0 GB of the model in it)" in t["cpu"]
