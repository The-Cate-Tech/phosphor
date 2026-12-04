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

def test_the_stats_image_names_both_cards(app, win):
    win.hw.gpus = list(CARDS)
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
