# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Requests to the model servers: never through a proxy when the server is yours (0.21.0).

Phosphor talks to llama-server, Strata and LM Studio over HTTP on this computer, and to
another Phosphor over your tailnet. Python's urlopen sends every request to the proxy named
in http_proxy / HTTP_PROXY unless no_proxy lists the address, 127.0.0.1 included. On a
computer set up for a proxy (an office network, a privacy proxy) that had two results: the
model never answered, because the proxy can't reach your 127.0.0.1, and what you typed was
handed to the proxy to deliver. A request to this computer, your home network, a VPN or a
tailnet now always goes straight there; anything on the public internet (a model you run
at a provider, set up by hand) still uses the system's proxy settings."""
from __future__ import annotations

import ipaddress
import urllib.parse
import urllib.request

# names that are never on the public internet: this computer, mDNS, home routers' own
# domains (RFC 6762, RFC 8375, RFC 6761), and Tailscale's MagicDNS
_LOCAL_SUFFIXES = (".localhost", ".local", ".lan", ".home.arpa", ".internal", ".ts.net")

_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def is_yours(host: str) -> bool:
    """Is this host on this computer, your own network or your tailnet (so: no proxy)?"""
    host = (host or "").strip().strip("[]").lower().rstrip(".")
    if not host:
        return False
    try:
        ip = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        # a name: this computer's, a one-word name on the home network, or a local domain
        return host == "localhost" or "." not in host or host.endswith(_LOCAL_SUFFIXES)
    mapped = getattr(ip, "ipv4_mapped", None)
    return not (mapped or ip).is_global


def urlopen(req, timeout: float | None = None):
    """urllib.request.urlopen, but straight to the server when it is one of yours."""
    url = req if isinstance(req, str) else req.full_url
    if is_yours(urllib.parse.urlsplit(url).hostname or ""):
        if timeout is None:
            return _direct.open(req)
        return _direct.open(req, timeout=timeout)
    if timeout is None:
        return urllib.request.urlopen(req)
    return urllib.request.urlopen(req, timeout=timeout)
