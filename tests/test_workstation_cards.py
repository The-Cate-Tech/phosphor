# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Workstation cards, and two cards of about the same speed: an RTX 4070 Ti SUPER (16 GB,
672 GB/s) beside an RTX A4500 (20 GB, 640 GB/s), the planned reference pair. A model too
big for the 4070 but small enough for the A4500 runs on the A4500 alone, as fast as a
split, and the 4070 stays free. A slower card is still never used alone."""

import pytest

from phosphor import learn, llamacpp
from phosphor.llamacpp import Device, as_fast, choose_auto, fastest_first

ADA = Device("CUDA0", "NVIDIA GeForce RTX 4070 Ti SUPER", 16376, 15200)
AMPERE = Device("CUDA1", "NVIDIA RTX A4500", 20470, 20100)
SLOW = Device("CUDA1", "NVIDIA GeForce RTX 3050", 8192, 7900)
BIG_SLOW = Device("CUDA1", "NVIDIA RTX A4000", 16376, 16100)  # 448 GB/s: not a twin
UNKNOWN = Device("CUDA1", "Some Future Card 32GB", 32768, 32000)


@pytest.mark.parametrize("name, gbs", [
    ("NVIDIA RTX A4500", 640),
    ("NVIDIA RTX A2000 12GB", 288),
    ("NVIDIA RTX A5500", 768),
    ("NVIDIA RTX A6000", 768),
    ("NVIDIA RTX 4000 Ada Generation", 360),
    ("NVIDIA RTX 4000 SFF Ada Generation", 280),
    ("NVIDIA RTX 4500 Ada Generation", 432),
    ("NVIDIA RTX 5000 Ada Generation", 576),
    ("NVIDIA RTX 6000 Ada Generation", 960),
    ("NVIDIA RTX PRO 4000 Blackwell", 672),
    ("NVIDIA RTX PRO 4000 Blackwell SFF Edition", 432),
    ("NVIDIA RTX PRO 4500 Blackwell", 896),
    ("NVIDIA RTX PRO 5000 Blackwell", 1344),
    ("NVIDIA RTX PRO 6000 Blackwell Workstation Edition", 1792),
    ("AMD Radeon AI PRO R9700", 644),
])
def test_workstation_cards_have_their_bandwidth(name, gbs):
    assert learn.gpu_bandwidth(name) == gbs


def test_the_new_names_take_nothing_from_the_geforce_cards():
    assert learn.gpu_bandwidth("NVIDIA GeForce RTX 4070 Ti SUPER") == 672
    assert learn.gpu_bandwidth("NVIDIA GeForce RTX 4060 Laptop GPU") == 256
    assert learn.gpu_bandwidth("NVIDIA GeForce RTX 3050") == 224


def test_the_a4500_is_ranked_by_its_speed_not_left_last_as_unknown():
    assert [d.name for d in fastest_first([AMPERE, ADA])] == [ADA.name, AMPERE.name]
    assert as_fast(AMPERE, ADA)
    assert not as_fast(SLOW, ADA)
    assert not as_fast(BIG_SLOW, ADA)
    assert not as_fast(UNKNOWN, ADA)


def test_a_model_that_fits_the_fastest_card_still_runs_there_alone():
    chosen, why = choose_auto([ADA, AMPERE], need_mb=11_000)
    assert chosen == "CUDA0"
    assert "4070 Ti SUPER alone" in why


def test_too_big_for_the_4070_but_fits_the_a4500_runs_on_the_a4500_alone():
    chosen, why = choose_auto([ADA, AMPERE], need_mb=16_500)  # a dense 27B at Q4
    assert chosen == "CUDA1"
    assert "RTX A4500 alone" in why and "stays free" in why


def test_too_big_for_either_card_is_split_the_fastest_first():
    chosen, why = choose_auto([ADA, AMPERE], need_mb=30_000)  # a 70B at IQ3
    assert chosen == "CUDA0,CUDA1"
    assert "the fastest first" in why


def test_a_slower_card_is_never_used_alone_even_when_the_model_fits_it():
    assert choose_auto([ADA, BIG_SLOW], need_mb=16_500)[0] == "CUDA0,CUDA1"
    assert choose_auto([ADA, UNKNOWN], need_mb=16_500)[0] == "CUDA0,CUDA1"


def test_a_twin_with_its_memory_taken_is_not_picked():
    busy = Device("CUDA1", AMPERE.name, 20470, 6000)  # another program holds most of it
    assert choose_auto([ADA, busy], need_mb=16_500)[0] == "CUDA0,CUDA1"


def test_of_two_twins_that_fit_the_one_with_more_room_is_picked():
    third = Device("CUDA2", "NVIDIA RTX A4500", 20470, 19000)  # the desktop is on it
    assert choose_auto([ADA, third, AMPERE], need_mb=16_500)[0] == "CUDA1"


def test_resolve_auto_says_it_chose_the_a4500(monkeypatch):
    from phosphor import hardware
    llamacpp._devices_cache.clear()
    llamacpp._devices_cache["/x/llama-server"] = (1e12, [ADA, AMPERE])
    monkeypatch.setattr(llamacpp, "list_devices", lambda exe, **k: [ADA, AMPERE])
    cards = [hardware.GPU(0, ADA.name, 16376, bus_id="0000:01:00.0"),
             hardware.GPU(1, AMPERE.name, 20470, bus_id="0000:02:00.0")]
    said = []
    try:
        got = llamacpp.resolve_device("auto", "/x/llama-server", cards, said.append,
                                      need_mb=16_500)
    finally:
        llamacpp._devices_cache.clear()
    assert got == "CUDA1"
    assert said and "RTX A4500 alone" in said[0]


def test_a_4070_ti_super_and_an_r9700_are_as_fast_as_each_other():
    r9700 = Device("Vulkan1", "AMD Radeon AI PRO R9700", 32624, 32500)
    assert as_fast(r9700, ADA)
    chosen, why = choose_auto([ADA, r9700], need_mb=24_000)  # a 32B at Q5, too big for 16 GB
    assert chosen == "Vulkan1" and "R9700 alone" in why
