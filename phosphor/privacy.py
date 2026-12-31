# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Scrub text meant for sharing: no home folder, user name or computer name in it.

Logs and screens copied for a bug report or a post carry paths like
/home/<you>/Phosphor/models/... and a shell prompt with the computer's name, which on
many home networks is made from the machine's internet address. /copy runs everything
through scrub() first.
"""

from __future__ import annotations

import getpass
import re
import socket
from pathlib import Path


def scrub(text: str) -> str:
    if not text:
        return text
    home = str(Path.home())
    if len(home) > 1:
        text = text.replace(home, "~")
    try:
        user = getpass.getuser()
    except Exception:
        user = ""
    try:
        host = socket.gethostname()
    except OSError:
        host = ""
    for name, stand_in in ((host, "this-computer"), (host.split(".")[0], "this-computer")):
        if name and len(name) > 3 and name.lower() not in ("localhost",
                                                           "localhost.localdomain"):
            # whatever its capitals: a computer called Workstation is "workstation" in its
            # network names (workstation.local, workstation.tail1234.ts.net)
            text = re.sub(re.escape(name), stand_in, text, flags=re.I)
    if user and len(user) > 2 and user not in ("root", "user"):
        text = re.sub(rf"(?<![\w.-]){re.escape(user)}@", "you@", text)  # shell prompts
        text = re.sub(rf"/home/{re.escape(user)}\b", "~", text)
    return text
