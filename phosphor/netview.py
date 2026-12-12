# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Which programs Phosphor started hold network connections, and to where.

Read from this computer's own tables in /proc (/proc/net/tcp, tcp6, udp, udp6, and each
program's open files in /proc/<pid>/fd): nothing is sent anywhere to find out, and no
address is turned into a name, because that would mean asking a DNS server.

The programs are Phosphor itself and everything it started (llama-server, sd-server,
Strata, the audio tools...), plus the engine it talks to when it didn't start it (LM
Studio's process, found by the model file it has open). That answers "does this model, or
its engine, reach out on its own?": a GGUF file is weights, not a program, so a model can
only reach the network through its engine or through the tools Phosphor offers it, and
both show up here.

A snapshot sees the connections open at that moment. /net watch samples every second and
writes down each new one, so a connection that lasts a second or more is caught; one
shorter than that can slip between two samples. For proof down to the packet, a firewall
rule that logs (nftables) is the tool; docs/PRIVACY.md says how.
"""

from __future__ import annotations

import csv
import ipaddress
import os
import time
from dataclasses import dataclass
from pathlib import Path

from .oscompat import WINDOWS

TCP_STATES = {"01": "ESTABLISHED", "02": "SYN_SENT", "03": "SYN_RECV", "04": "FIN_WAIT1",
              "05": "FIN_WAIT2", "06": "TIME_WAIT", "07": "CLOSE", "08": "CLOSE_WAIT",
              "09": "LAST_ACK", "0A": "LISTEN", "0B": "CLOSING"}
TAILSCALE_V4 = ipaddress.ip_network("100.64.0.0/10")
TAILSCALE_V6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")
# a home or office network: the private ranges themselves (ipaddress's is_private also
# counts reserved and documentation ranges, which are not anyone's home network)
HOME = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
                                           "169.254.0.0/16", "fc00::/7", "fe80::/10")]


@dataclass(frozen=True)
class Conn:
    pid: int
    program: str
    proto: str  # tcp | udp
    local: tuple[str, int]
    remote: tuple[str, int]
    state: str  # ESTABLISHED, LISTEN, ... ("" for udp)

    @property
    def listening(self) -> bool:
        """Waiting for others to connect (or, for udp, bound without a peer)."""
        return self.state == "LISTEN" or (self.proto == "udp" and self.remote[1] == 0)

    @property
    def kind(self) -> str:
        """Where the other end is: for a listening socket, who can reach it."""
        ip, port = self.local if self.listening else self.remote
        return classify(ip, port, listening=self.listening)

    @property
    def outside(self) -> bool:
        """A connection that leaves this computer for the internet."""
        return not self.listening and self.kind in ("internet", "DNS lookup (outside)")

    def key(self) -> tuple:
        """What makes a connection new for /net watch: who, to where (not the local port,
        which changes every time)."""
        return (self.program, self.proto, self.remote[0], self.remote[1])


def classify(ip: str, port: int = 0, listening: bool = False) -> str:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return "unknown"
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    if addr.is_unspecified:
        return "every network" if listening else "nowhere yet"
    if addr.is_loopback:
        return "DNS lookup (this computer)" if port == 53 and not listening else "this computer"
    if (addr.version == 4 and addr in TAILSCALE_V4) or (addr.version == 6 and addr in TAILSCALE_V6):
        return "Tailscale"
    if any(addr.version == n.version and addr in n for n in HOME):
        return "home network"
    if port == 53 and not listening:
        return "DNS lookup (outside)"
    return "internet"


# ------------------------------------------------------------------ reading /proc

def _hex_ip(h: str) -> str:
    """The kernel writes addresses as hex in its own byte order (little-endian words)."""
    if len(h) == 8:
        return str(ipaddress.IPv4Address(bytes.fromhex(h)[::-1]))
    raw = b"".join(bytes.fromhex(h[i:i + 8])[::-1] for i in range(0, 32, 8))
    return str(ipaddress.IPv6Address(raw))


def parse_table(text: str, proto: str) -> dict[int, tuple]:
    """One /proc/net/{tcp,tcp6,udp,udp6}: socket inode -> (proto, local, remote, state)."""
    out: dict[int, tuple] = {}
    for line in text.splitlines()[1:]:
        f = line.split()
        if len(f) < 10:
            continue
        try:
            lip, lport = f[1].split(":")
            rip, rport = f[2].split(":")
            local = (_hex_ip(lip), int(lport, 16))
            remote = (_hex_ip(rip), int(rport, 16))
            inode = int(f[9])
        except (ValueError, IndexError):
            continue
        state = TCP_STATES.get(f[3].upper(), f[3]) if proto == "tcp" else ""
        if inode:
            out[inode] = (proto, local, remote, state)
    return out


def tables(proc: str = "/proc") -> dict[int, tuple]:
    out: dict[int, tuple] = {}
    for name, proto in (("tcp", "tcp"), ("tcp6", "tcp"), ("udp", "udp"), ("udp6", "udp")):
        try:
            out.update(parse_table(Path(f"{proc}/net/{name}").read_text(), proto))
        except OSError:
            continue
    return out


def socket_inodes(pid: int, proc: str = "/proc") -> set[int]:
    fd_dir = f"{proc}/{pid}/fd"
    found: set[int] = set()
    try:
        fds = os.listdir(fd_dir)
    except OSError:
        return found
    for fd in fds:
        try:
            target = os.readlink(f"{fd_dir}/{fd}")
        except OSError:
            continue
        if target.startswith("socket:["):
            try:
                found.add(int(target[8:-1]))
            except ValueError:
                pass
    return found


def program_name(pid: int, proc: str = "/proc") -> str:
    try:
        return Path(f"{proc}/{pid}/comm").read_text().strip()
    except OSError:
        return "?"


def descendants(root: int, proc: str = "/proc") -> list[int]:
    """root and every process under it (children, their children...), from each
    process's parent in /proc/<pid>/stat."""
    if WINDOWS and proc == "/proc":
        import psutil
        try:
            return [root] + [c.pid for c in psutil.Process(root).children(recursive=True)]
        except psutil.NoSuchProcess:
            return [root]
    parent: dict[int, int] = {}
    try:
        entries = [p for p in os.listdir(proc) if p.isdigit()]
    except OSError:
        return [root]
    for p in entries:
        try:
            stat = Path(f"{proc}/{p}/stat").read_text()
            # "pid (comm) state ppid ...": comm may hold spaces or ')', so split at the last ')'
            ppid = int(stat.rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            continue
        parent[int(p)] = ppid
    out, todo = [root], [root]
    while todo:
        cur = todo.pop()
        for pid, pp in parent.items():
            if pp == cur and pid not in out:
                out.append(pid)
                todo.append(pid)
    return out


def _snapshot_psutil(pids: list[int]) -> list[Conn]:
    """Windows: the same, from the system's own connection table through psutil."""
    import psutil
    want = set(pids)
    names: dict[int, str] = {}
    out: list[Conn] = []
    try:
        rows = psutil.net_connections(kind="inet")
    except (psutil.AccessDenied, OSError):
        return []
    for r in rows:
        if r.pid not in want:
            continue
        if r.pid not in names:
            try:
                names[r.pid] = psutil.Process(r.pid).name()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                names[r.pid] = "?"
        proto = "tcp" if r.type == 1 else "udp"  # SOCK_STREAM
        local = (r.laddr.ip, r.laddr.port) if r.laddr else ("0.0.0.0", 0)
        remote = (r.raddr.ip, r.raddr.port) if r.raddr else ("0.0.0.0", 0)
        state = "" if proto == "udp" else (r.status or "")
        out.append(Conn(r.pid, names[r.pid], proto, local, remote, state))
    out.sort(key=lambda c: (c.program, c.pid, not c.listening, c.remote))
    return out


def snapshot(pids: list[int], proc: str = "/proc") -> list[Conn]:
    if WINDOWS and proc == "/proc":
        return _snapshot_psutil(pids)
    table = tables(proc)
    out: list[Conn] = []
    for pid in dict.fromkeys(pids):
        name = program_name(pid, proc)
        for inode in socket_inodes(pid, proc):
            row = table.get(inode)
            if row is None:
                continue  # a unix socket (local only), or closed since
            proto, local, remote, state = row
            out.append(Conn(pid, name, proto, local, remote, state))
    out.sort(key=lambda c: (c.program, c.pid, not c.listening, c.remote))
    return out


def phosphor_pids(extra: list[int] | None = None) -> list[int]:
    """Phosphor and everything it started, plus any engine it talks to (extra)."""
    pids = descendants(os.getpid())
    for p in extra or []:
        if p and p not in pids:
            pids.extend(descendants(p))
    return pids


# ------------------------------------------------------------------ in words

def _addr(ip: str, port: int) -> str:
    return f"[{ip}]:{port}" if ":" in ip else f"{ip}:{port}"


def describe(conns: list[Conn], me: int | None = None) -> list[str]:
    """The /net report's lines: per program, what it listens on and whom it talks to."""
    me = os.getpid() if me is None else me
    lines: list[str] = []
    by_pid: dict[int, list[Conn]] = {}
    for c in conns:
        by_pid.setdefault(c.pid, []).append(c)
    for pid, cs in by_pid.items():
        who = cs[0].program + (" (Phosphor itself)" if pid == me else "")
        lines.append(f"  {who}, pid {pid}")
        for c in cs:
            if c.listening:
                lines.append(f"      listening on {_addr(*c.local)} {c.proto}: "
                             f"reachable from {c.kind}")
            else:
                state = f", {c.state.lower()}" if c.state else ""
                mark = "   ← leaves this computer" if c.outside else ""
                lines.append(f"      {c.proto} to {_addr(*c.remote)}: {c.kind}{state}{mark}")
    return lines


# ------------------------------------------------------------------ watching

LOG_FIELDS = ("time", "program", "pid", "proto", "remote", "where")


class Watch:
    """/net watch: sample, and remember each connection the first time it is seen."""

    def __init__(self, log: Path | None = None) -> None:
        self.log = log
        self.seen: set[tuple] = set()
        self.started = time.time()
        self.samples = 0
        self.found: list[Conn] = []  # every new connection, in order

    def sample(self, pids: list[int], proc: str = "/proc") -> list[Conn]:
        """The connections not seen before (to anywhere but this computer)."""
        self.samples += 1
        new: list[Conn] = []
        for c in snapshot(pids, proc):
            if c.listening or c.kind == "this computer" or c.key() in self.seen:
                continue
            self.seen.add(c.key())
            new.append(c)
        if new:
            self.found.extend(new)
            self._write(new)
        return new

    def _write(self, conns: list[Conn]) -> None:
        if self.log is None:
            return
        try:
            self.log.parent.mkdir(parents=True, exist_ok=True)
            first = not self.log.exists()
            with self.log.open("a", newline="") as fh:
                w = csv.writer(fh)
                if first:
                    w.writerow(LOG_FIELDS)
                for c in conns:
                    w.writerow((time.strftime("%Y-%m-%d %H:%M:%S"), c.program, c.pid, c.proto,
                                _addr(*c.remote), c.kind))
        except OSError:
            pass
