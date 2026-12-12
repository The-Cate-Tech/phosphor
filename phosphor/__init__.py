# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Phosphor: a retro voice front-end for the Strata local LLM engine."""

__version__ = "0.18.13"

# Every request Phosphor makes says only this: which program, which release (major.minor,
# as Wikimedia's User-Agent policy asks: name/version (contact)), and where it comes
# from. Nothing about you, your system or your computer. 0.16.4 dropped the version and
# the address; sites that want to know who is asking (Wikipedia) may then refuse.
USER_AGENT = ("Phosphor/" + ".".join(__version__.split(".")[:2])
              + " (https://github.com/The-Cate-Tech/phosphor)")

import os as _os

# CUDA numbers cards fastest-first unless told otherwise; nvidia-smi, sysfs and Phosphor's
# /gpu numbers follow the PCI bus. With a 4070 Ti SUPER in a later slot than a 3050,
# "card 0" meant the 3050 to Phosphor and the 4070 to CUDA: Whisper, sent to the spare
# card, landed on the fast one. One order everywhere, set before anything loads CUDA;
# llama-server, Strata and sd-server inherit it.
_os.environ.setdefault("CUDA_DEVICE_ORDER", "PCI_BUS_ID")
