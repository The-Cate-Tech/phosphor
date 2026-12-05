# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Phosphor: a retro voice front-end for the Strata local LLM engine."""

# every request Phosphor makes says only this: no version, no system, nothing about you
USER_AGENT = "Phosphor (local AI front-end)"

__version__ = "0.16.5"

import os as _os

# CUDA numbers cards fastest-first unless told otherwise; nvidia-smi, sysfs and Phosphor's
# /gpu numbers follow the PCI bus. With a 4070 Ti SUPER in a later slot than a 3050,
# "card 0" meant the 3050 to Phosphor and the 4070 to CUDA: Whisper, sent to the spare
# card, landed on the fast one. One order everywhere, set before anything loads CUDA;
# llama-server, Strata and sd-server inherit it.
_os.environ.setdefault("CUDA_DEVICE_ORDER", "PCI_BUS_ID")
