# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""CH3 STATS and CH4 EXPERTS: pages of text for the CRT, drawn from plain data.

No Qt in here. The window gathers the data (hardware, the live sample, the model,
the last turn, the bench table, the engine's load report) and these functions turn
it into ANSI text at the CRT's width. Everything on the pages can be selected and
copied like any other CRT text.
"""

from __future__ import annotations

import textwrap

import json
import re
from datetime import datetime

from .. import bench as benchmark
from .. import brand
from .. import placement as placing

RESET = "\x1b[0m"
H = "\x1b[1;38;2;255;184;74m"  # headings: amber, bold
K = "\x1b[38;2;201;185;143m"  # keys / labels
V = "\x1b[38;2;200;255;216m"  # values
G = "\x1b[38;2;51;255;138m"  # good / highlighted
D = "\x1b[2;38;2;150;160;150m"  # dim notes
W = "\x1b[38;2;255;185;74m"  # warnings, amber (one step off the headings: its own role)
R = "\x1b[38;2;255;110;95m"  # bad
C = "\x1b[38;2;127;216;255m"  # cyan: devices


def _mem_gb(mb) -> str:
    """Memory size in GB: a decimal under 10 GB, so 512 MB reads 0.5 and not 0."""
    gb = (mb or 0) / 1024
    return f"{gb:.0f}" if gb >= 10 or abs(gb - round(gb)) < 0.05 else f"{gb:.1f}"


def _bar(frac: float | None, width: int) -> str:
    if frac is None:
        return "·" * width
    n = max(0, min(width, round(frac * width)))
    fill = G if frac < 0.75 else W if frac < 0.92 else R  # like the gauges under the screen
    return f"{fill}{'█' * n}{D}{'░' * (width - n)}{RESET}"


def _fit(text: str, width: int) -> str:
    return text if len(text) <= width else text[: max(0, width - 1)] + "…"


def _gb(b) -> str:
    return f"{b / 1e9:.1f} GB" if b else "0 GB"


def _mb_gb(mb) -> str:
    return f"{mb / 1024:.1f} GB" if mb else "0 GB"


def _k(n) -> str:
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "?"
    return f"{n / 1024:.1f}K" if n >= 1000 else str(n)


def _num(v, nd=1, suffix="") -> str:
    if v in (None, ""):
        return "-"
    try:
        return f"{float(v):.{nd}f}{suffix}"
    except (TypeError, ValueError):
        return str(v)


# ------------------------------------------------------------------ CH3 STATS

def render_stats(d: dict, cols: int, rows: int) -> str:
    """d: hw, live, model, last_turn, session, bench_rows, last_bench, version,
    engine, tested, placement_line."""
    out: list[str] = []
    w = max(40, cols)
    hw = d.get("hw")
    title = f"{H}STATS{RESET}  {D}CH3 · redraws every {d.get('refresh', 2)} s · Alt+3{RESET}"
    right = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} · Phosphor {d.get('version', '')} · {brand.AUTHOR}"
    out.append(_two(title, right, w, 5 + 32 + len(str(d.get('refresh', 2)))))
    if hw is not None:
        out.append("")
        out.append(f"{H}MACHINE{RESET}")
        isa = "AVX-512" if hw.avx512 else ("AVX2" if hw.avx2 else "no AVX2")
        gen = f"  {hw.cpu_generation}" if hw.cpu_generation else ""
        out.append(f"  {K}CPU {RESET}{V}{hw.cpu_short}{RESET}{D}{gen}{RESET}  "
                   f"{hw.physical_cores}c/{hw.threads}t  {isa}")
        out.append(f"  {K}RAM {RESET}{V}{hw.ram_gb:.0f} GB{RESET}"
                   + (f"   {K}OS {RESET}{V}{hw.distro}{RESET}" if hw.distro else ""))
        for g in hw.gpus:
            drv = f"   {D}driver {g.driver}{RESET}" if g.driver else ""
            if g.integrated:  # shares system RAM; its "PCIe" is an internal link, not a slot
                share = (f", up to {_mem_gb(g.gtt_mb)} GB of system RAM" if g.gtt_mb else "")
                out.append(f"  {K}GPU{g.index} {RESET}{C}{g.short}{RESET} {D}integrated: "
                           f"{_mem_gb(g.vram_mb)} GB reserved{share}{RESET}{drv}")
                continue
            pcie = f"   {K}PCIe {RESET}{g.pcie}" if g.pcie else f"   {D}PCIe unknown{RESET}"
            out.append(f"  {K}GPU{g.index} {RESET}{C}{g.short}{RESET} {_mem_gb(g.vram_mb)} GB"
                       f"{pcie}{drv}")
        if not hw.gpus:
            out.append(f"  {D}no GPU found: everything runs on the CPU{RESET}")
    live = d.get("live") or {}
    if live:
        out.append("")
        out.append(f"{H}LIVE{RESET}")
        cpu = live.get("cpu_util")
        parts = [f"{K}CPU {RESET}{_bar((cpu or 0) / 100, 10)} {_num(cpu, 0, '%')}"
                 + (f" {live['cpu_temp']:.0f}°C" if live.get("cpu_temp") is not None else "")]
        ram_used = live.get("ram_used")
        if ram_used is not None and hw is not None and hw.ram_gb:
            parts.append(f"{K}RAM {RESET}{_bar(ram_used / hw.ram_gb, 10)} "
                         f"{ram_used:.1f}/{hw.ram_gb:.0f} GB")
        out.append("  " + "   ".join(parts))
        for g in live.get("gpus") or []:
            bits = [f"{K}GPU{g.index} {RESET}{_bar((g.util or 0) / 100, 10)} {_num(g.util, 0, '%')}"]
            bits.append(f"{K}VRAM {RESET}{_bar(g.used_mb / max(1, g.vram_mb), 10)} "
                        f"{g.used_mb / 1024:.1f}/{_mem_gb(g.vram_mb)} GB")
            if g.temp is not None:
                bits.append(f"{g.temp:.0f}°C")
            if g.power is not None:
                bits.append(f"{g.power:.0f} W" + (f"/{g.power_limit:.0f}" if g.power_limit else ""))
            if g.pcie_gen and not g.integrated:
                bits.append(f"{K}link {RESET}Gen{g.pcie_gen} x{g.pcie_width}")
            out.append("  " + "   ".join(bits))
    m = d.get("model") or {}
    out.append("")
    out.append(f"{H}MODEL{RESET}")
    if m:
        out.append(f"  {V}{_fit(m.get('name', '?'), w - 2)}{RESET}")
        bits = []
        for key, label in (("engine", "engine"), ("device", "device"), ("context", "context"),
                           ("persona", "persona"), ("temperature", "temp"), ("size", "size"),
                           ("quant", "quant"), ("params", "params")):
            val = m.get(key)
            if val not in (None, "", 0):
                bits.append(f"{K}{label} {RESET}{val}")
        if bits:
            out.append("  " + "  ·  ".join(bits))
        if d.get("placement_line"):
            out.append(f"  {D}{_fit(d['placement_line'], w - 2)}{RESET}")
    else:
        out.append(f"  {D}none yet: /start gets you one, or MODEL{RESET}")
    lt = d.get("last_turn") or {}
    if lt:
        out.append("")
        out.append(f"{H}LAST TURN{RESET}")
        bits = []
        if lt.get("gen_tok_s"):
            bits.append(f"{G}{lt['gen_tok_s']:.1f} tok/s{RESET} generating")
        elif lt.get("approx_tok_s"):
            bits.append(f"{G}~{lt['approx_tok_s']:.1f} tok/s{RESET} generating (estimated)")
        if lt.get("prompt_tok_s"):
            bits.append(f"{lt['prompt_tok_s']:.0f} tok/s reading {lt.get('prompt_tokens', 0):,} tokens")
        if lt.get("first_token_s") is not None:
            bits.append(f"first word {lt['first_token_s']:.2f} s")
        n = lt.get("gen_tokens") or lt.get("pieces")
        if n:
            bits.append(f"{n} tokens in {lt.get('seconds', 0):.1f} s")
        if lt.get("ctx_tokens"):
            lim = d.get("context_limit") or 0
            bits.append(f"context {_k(lt['ctx_tokens'])}" + (f"/{_k(lim)}" if lim else ""))
        if lt.get("tool_rounds"):
            bits.append(f"{lt['tool_rounds']} lookup round(s)")
        if lt.get("finish_reason") and lt["finish_reason"] not in ("stop", None):
            bits.append(f"{W}ended by {lt['finish_reason']}{RESET}")
        out.append("  " + "  ·  ".join(bits))
    ss = d.get("session") or {}
    if ss.get("answers"):
        out.append("")
        out.append(f"{H}SESSION{RESET}")
        bits = [f"{ss['questions']} questions", f"{ss['answers']} answers"]
        if ss.get("avg_tok_s"):
            bits.append(f"average {ss['avg_tok_s']:.1f} tok/s")
        if ss.get("avg_first") is not None:
            bits.append(f"first word {ss['avg_first']:.1f} s on average")
        bits.append(f"about {ss.get('tokens', 0):,} tokens generated")
        if ss.get("lookups"):
            bits.append(f"{ss['lookups']} web lookups")
        out.append("  " + "  ·  ".join(bits))
    board = d.get("bench_rows") or []
    out.append("")
    out.append(f"{H}BENCH{RESET}  {D}best run per model on this machine · /bench, /bench full{RESET}")
    if board:
        name_w = max(12, min(30, max(len(b["model"]) for b in board)))
        head = (f"  {'model':<{name_w}} {'engine':<9} {'device':<8} {'gen t/s':>8} "
                f"{'read t/s':>9} {'first':>6} {'W pk':>5} {'PCIe':<9} day")
        out.append(f"{K}{_fit(head, w)}{RESET}")
        mark = d.get("current_model")
        for b in board[:8]:
            name = _fit(b["model"], name_w)
            star = G if b["model"] == mark else ""
            line = (f"  {name:<{name_w}} {_fit(b.get('engine') or '-', 9):<9} "
                    f"{_fit(b.get('device') or '-', 8):<8} {b['tok_s']:>8.1f} "
                    f"{_num(b.get('prompt_tok_s'), 0):>9} {_num(b.get('first_token_s'), 2):>6} "
                    f"{_num(b.get('gpu_power_max'), 0):>5} {_fit(b.get('pcie_now') or '-', 9):<9} "
                    f"{(b.get('date') or '')[5:10]}")
            out.append(f"{star}{_fit(line, w)}{RESET if star else ''}")
    else:
        out.append(f"  {D}no runs yet on this machine{RESET}")
    lb = d.get("last_bench")
    if lb:
        out.append("")
        out.append(f"{H}LAST BENCH{RESET}  {D}{lb.get('model', '')} · {lb.get('mode', 'quick')}{RESET}")
        for line in benchmark.result_lines(lb):
            out.append(f"{V}{_fit(line, w)}{RESET}")
    t = d.get("tested")
    if t is not None:
        out.append("")
        if t:
            out.append(f"{D}Tested here: Phosphor {t.get('version')} on {t.get('date')} "
                       f"({t.get('result')}). /testlog records another.{RESET}")
        else:
            out.append(f"{W}This version is not test-logged on this machine and OS yet.{RESET} "
                       f"{D}When it works "
                       f"(or doesn't), /testlog ok  or  /testlog fail NOTES{RESET}")
    return _page(out, rows, w)


def _two(left: str, right: str, width: int, left_len: int) -> str:
    """Left text, right text, on one line (left_len = visible length of left)."""
    gap = width - left_len - len(right)
    return left + (" " * gap if gap > 1 else "  ") + D + right + RESET


_ESC = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def visible_len(text: str) -> int:
    return len(_ESC.sub("", text))


_TAIL = re.compile(r"[ ·]+((?:\x1b\[[0-9;]*[A-Za-z])*)$")


def wrap_ansi(line: str, width: int) -> list[str]:
    """Wrap a coloured line at spaces, never inside a word; colour codes take no room.
    Continuation lines are indented two more than the line itself."""
    if visible_len(line) <= width:
        return [line]
    plain = _ESC.sub("", line)
    indent = " " * min(len(plain) - len(plain.lstrip(" ")) + 2, width // 3)
    out, cur, cur_len = [], "", 0
    # tokens: escape codes, runs of spaces, and words
    for tok in re.findall(r"\x1b\[[0-9;]*[A-Za-z]| +|[^ \x1b]+", line):
        if tok.startswith("\x1b"):
            cur += tok
            continue
        n = len(tok)
        if cur_len + n > width and cur_len > len(indent) and not tok.isspace():
            # no trailing spaces or a dangling "·" separator (a full-width line would also
            # make the terminal wrap by itself and leave an empty line)
            out.append(_TAIL.sub(r"\1", cur))
            cur, cur_len = indent, len(indent)
        if tok.isspace() and cur_len == len(indent) and out:
            continue  # no leading spaces after a wrap
        while n > width - len(indent) and cur_len + n > width:  # a word longer than a line
            room = width - cur_len
            cur += tok[:room]
            out.append(cur)
            tok, n = tok[room:], n - room
            cur, cur_len = indent, len(indent)
        cur += tok
        cur_len += n
    if cur.strip():
        out.append(cur)
    return out


def _page(lines: list[str], rows: int, cols: int = 0) -> str:
    """Join as a terminal page, words wrapped to the width: CR LF line ends, clear first."""
    if cols:
        lines = [part for line in lines for part in wrap_ansi(line, cols)]
    return "\x1b[2J\x1b[H" + "\r\n".join(lines)


# ------------------------------------------------------------------ CH4 EXPERTS

def render_experts(d: dict, cols: int, rows: int) -> str:
    """d: enabled, model (name/engine/device/context/cpu_moe), info (ModelInfo),
    placement (Placement), storage, report (LoadReport), hw, measured_tok_s, notes."""
    out: list[str] = []
    w = max(40, cols)
    out.append(f"{H}EXPERTS{RESET}  {D}CH4 · where the model's bytes live, and what each level "
               f"costs per token · Alt+4{RESET}")
    if not d.get("enabled", True):
        out.append("")
        out.append(f"{W}The experts screen is switched off.{RESET} {D}/experts on turns it back "
                   f"on (ui.experts_screen in config.toml). Off, Phosphor neither reads model "
                   f"headers nor follows the engine's log.{RESET}")
        return _page(out, rows, w)
    m = d.get("model") or {}
    info = d.get("info")
    out.append("")
    if not m:
        out.append(f"  {D}No model is running. /model starts one (/start if you have none).{RESET}")
        return _page(out, rows, w)
    out.append(f"{H}MODEL{RESET}  {V}{_fit(m.get('name', '?'), w - 8)}{RESET}")
    if info is not None and not info.error:
        moe = (f"{info.n_expert} experts per layer, {info.n_expert_used} fire per token"
               if info.is_moe else "dense: every weight is read for every token")
        out.append(f"  {K}file {RESET}{info.arch or '?'} · {info.n_layer} layers · {moe}"
                   + (f" · {info.file_type}" if info.file_type else ""))
        out.append(f"  {K}size {RESET}{_gb(info.size_bytes)}  "
                   f"{K}experts {RESET}{_gb(info.expert_bytes)}  "
                   f"{K}shared experts {RESET}{_gb(info.shared_bytes)}  "
                   f"{K}attention and the rest {RESET}"
                   f"{_gb(info.tensor_bytes - info.expert_bytes - info.shared_bytes)}")
        if info.is_moe and info.n_expert_used:
            out.append(f"  {K}per token {RESET}about {_gb(info.active_bytes_per_token)} is read "
                       f"of the {_gb(info.tensor_bytes)}: that is why a mixture of experts is "
                       f"fast for its size")
    elif info is not None and info.error:
        out.append(f"  {W}could not read the model file: {info.error}{RESET}")
    st = d.get("storage") or {}
    if st.get("kind") and st["kind"] != "unknown":
        out.append(f"  {K}drive {RESET}" + (f"{st['name']}, " if st.get("name") else "")
                   + st["kind"] + (f" ({st['device']})" if st.get("device") else ""))
    bits = []
    for key, label in (("engine", "engine"), ("device", "device"), ("context", "context"),
                       ("cpu_moe", "experts on CPU")):
        val = m.get(key)
        if val not in (None, "", 0):
            bits.append(f"{K}{label} {RESET}{val}")
    if bits:
        out.append("  " + "  ·  ".join(bits))
    pl: placing.Placement | None = d.get("placement")
    rep = d.get("report")
    if pl is None:
        out.extend(outside_drive_lines(d.get("outside"), w))
        out.append("")
        for line in d.get("notes") or []:
            out.extend(f"  {D}{part}{RESET}" for part in textwrap.wrap(line, max(20, w - 4)))
        return _page(out, rows, w)
    out.append("")
    out.append(f"{H}WHERE THE BYTES ARE{RESET}  {D}from {pl.source}{RESET}")
    total = max(1, sum(lv.bytes_total for lv in pl.levels))
    name_w = max(len(lv.name) for lv in pl.levels) + 2
    has_report = any(lv.reported_mb is not None for lv in pl.levels)
    head = f"  {'level':<{name_w}} {'bytes':>9} {'':<22} " + (f"{'engine says':>12}" if has_report else "")
    out.append(f"{K}{head}{RESET}")
    for lv in pl.levels:
        color = C if lv.name not in ("RAM", "disk") else (W if lv.name == "disk" and lv.bytes_total else K)
        rep_s = ""
        if has_report:
            rep_s = f"{_mb_gb(lv.reported_mb):>12}" if lv.reported_mb is not None else f"{'-':>12}"
            if lv.extra_mb:
                rep_s += f"  {D}+ {_mb_gb(lv.extra_mb)} cache/work{RESET}"
        out.append(f"  {color}{lv.name:<{name_w}}{RESET} {_gb(lv.bytes_total):>9} "
                   f"{_bar(lv.bytes_total / total, 20)}   {rep_s}")
    drive = getattr(pl, "drive", {}) or {}
    if drive.get("kind") and drive["kind"] != "unknown":
        out.append(f"  {K}disk{RESET} {D}" + ("measured now from what Linux holds in memory"
                   if pl.disk_measured else "estimated from the sizes: measured once the "
                   "model is loaded by Phosphor") + f"{RESET}")
        if pl.disk_read_gb is not None:
            rate = (f", {pl.disk_read_gb / pl.disk_read_s:.2f} GB/s" if pl.disk_read_s
                    and pl.disk_read_gb >= 0.01 else "")
            word = (f"{W}{pl.disk_read_gb:.2f} GB read from it{RESET}{rate}"
                    if pl.disk_read_gb >= 0.01 else f"{G}nothing read from it{RESET}")
            out.append(f"  {K}last answer{RESET} {word}  "
                       f"{D}(llama-server's count, exact){RESET}")
        if pl.disk_by_layer:
            worst = sorted(pl.disk_by_layer.items(), key=lambda kv: -kv[1])[:4]
            out.append(f"  {K}on the drive{RESET} " + ", ".join(
                f"layer {i}: {b / 1e9:.1f} GB" for i, b in worst)
                + (f" {D}(+{len(pl.disk_by_layer) - 4} more){RESET}"
                   if len(pl.disk_by_layer) > 4 else ""))
    out.append("")
    out.append(f"{H}PER TOKEN{RESET}  {D}each level is read at its own speed (estimates){RESET}")
    out.append(f"{K}  {'level':<{name_w}} {'bytes/token':>12} {'bandwidth':>11} {'time':>9}{RESET}")
    for lv in pl.levels:
        if not lv.bytes_per_token and lv.name == "disk":
            continue
        bw = (f"{lv.bandwidth_gbs:.0f} GB/s" if lv.bandwidth_gbs and lv.bandwidth_gbs >= 10
              else f"{lv.bandwidth_gbs:.2g} GB/s" if lv.bandwidth_gbs else "unknown")
        ms = lv.ms_per_token
        t = f"{ms:.1f} ms" if ms is not None else "?"
        out.append(f"  {lv.name:<{name_w}} {_gb(lv.bytes_per_token):>12} {bw:>11} {t:>9}")
    ceiling = pl.ceiling_tok_s
    meas = d.get("measured_tok_s")
    line = "  "
    if ceiling:
        line += (f"{K}memory ceiling {RESET}about "
                 + (f"{ceiling:.0f}" if ceiling >= 10 else f"{ceiling:.2g}") + " tok/s")
    if meas:
        line += f"   {K}measured {RESET}{G}{meas:.1f} tok/s{RESET} {D}(/bench){RESET}"
    elif ceiling:
        line += f"   {D}measure it: /bench{RESET}"
    if len(line) > 2:
        out.append(line)
    if pl.layer_map:
        out.append("")
        legend = "  ".join(f"{k} = {v}" for k, v in pl.legend.items())
        out.append(f"{H}LAYER MAP{RESET}  {D}{legend}{RESET}")
        for row in placing.map_rows(pl.layer_map, w - 2):
            out.append("  " + row)
        if pl.experts_on_cpu_layers:
            out.append(f"  {D}E: the experts of the first {pl.experts_on_cpu_layers} layers live "
                       f"in system RAM and the CPU computes them; the rest of those layers stays "
                       f"on the card{RESET}")
    for note in list(pl.notes) + list(d.get("notes") or []):
        out.extend(f"  {W}{part}{RESET}" for part in textwrap.wrap(note, max(20, w - 4)))
    if rep is not None and rep.errors:
        out.append(f"  {R}{_fit(rep.errors[-1], w - 2)}{RESET}")
    out.append("")
    out.append(f"{D}/experts off hides this and stops the tracking. /explain experts for the "
               f"idea.{RESET}")
    return _page(out, rows, w)


_ENGINE_NAMES = {"lmstudio": "LM Studio", "strata": "Strata"}


def outside_drive_lines(o: dict | None, w: int) -> list[str]:
    """CH4's DRIVE block for a model another engine runs: what can be measured from
    outside, and plainly what can't."""
    if not o:
        return []
    who = _ENGINE_NAMES.get(o.get("engine", ""), o.get("engine") or "the engine")
    out = ["", f"{H}DRIVE{RESET}  {D}measured from outside {who}: Linux's own counts{RESET}"]

    def say(text: str, color: str = D) -> None:
        out.extend(f"  {color}{part}{RESET}" for part in textwrap.wrap(text, max(20, w - 4)))
    use = o.get("use")
    if use is None:
        if o.get("searching"):
            say(f"Looking for {who}'s process...")
        else:
            say(f"No program of yours has this model file open, so nothing can be measured. "
                f"Is {who} running it, and as you (not another user or a container)?")
        return out
    proc = use.name or f"process {use.pid}"
    read = o.get("read_gb")
    if read is not None:
        rate = (f", {read / o['read_s']:.2f} GB/s" if o.get("read_s") and read >= 0.01
                else "")
        word = (f"{W}{read:.2f} GB read from the drive{RESET}{rate}" if read >= 0.01
                else f"{G}nothing read from the drive{RESET}")
        out.append(f"  {K}last answer{RESET} {word}  {D}({proc}'s count, exact){RESET}")
    else:
        out.append(f"  {K}last answer{RESET} {D}ask something: what {proc} reads from the "
                   f"drive while it answers is counted{RESET}")
    if not use.mapped:
        say(f"{proc} reads the file directly instead of mapping it into memory, so Linux "
            "can't say which layers are in memory; the count above is still exact.")
        return out
    total, off, worst = o.get("residency") or (0, 0, [])
    if not total:
        say("Measuring which parts of the file are in memory...")
        return out
    if not off:
        out.append(f"  {K}in memory{RESET} {G}all of the file{RESET} "
                   f"{D}({_gb(total)}): nothing has to come from the drive{RESET}")
        return out
    out.append(f"  {K}not in memory{RESET} {W}{_gb(off)}{RESET} of {_gb(total)}  "
               + ", ".join(f"layer {i}: {b / 1e9:.1f} GB" for i, b in worst[:4])
               + (f" {D}(+{len(worst) - 4} more){RESET}" if len(worst) > 4 else ""))
    say(f"At most this much is read from the drive: {who} doesn't say which layers it put "
        "on the graphics card, and those don't need to stay in memory. The last answer's "
        "count is the real amount.")
    return out


def experts_notes_for(engine: str) -> list[str]:
    if engine == "strata":
        return ["Strata manages the experts itself: the ones used most stay in graphics "
                "memory, the rest live in system RAM and move as needed. Phosphor cannot read "
                "that placement from outside; CH1 shows Strata's own monitor. The file layout "
                "and the drive above are still exact.",
                "A folder model run by Phosphor's own engine shows the full placement here."]
    if engine == "lmstudio":
        return ["LM Studio decides the placement when it loads a model (its GPU offload "
                "slider). Phosphor sees the file layout, the drive and the graphics memory "
                "in use, not LM Studio's split. The same file in your models folder shows "
                "everything."]
    return []


def placement_line(pl: placing.Placement | None, rep=None) -> str:
    """One line for the STATS page and the status bar."""
    if rep is not None and (rep.gpu_mb or rep.cpu_mb):
        bits = [f"{_mb_gb(rep.model_buffers_mb[dv])} on {dv}" for dv in rep.devices()]
        if rep.cpu_mb:
            bits.append(f"{_mb_gb(rep.cpu_mb)} in RAM")
        return "placed: " + ", ".join(bits)
    if pl is not None:
        bits = [f"{_gb(lv.bytes_total)} {lv.name}" for lv in pl.levels if lv.bytes_total]
        return "estimated placement: " + ", ".join(bits)
    return ""


def dump(d: dict) -> str:
    """The data behind a page as JSON-ish text, for bug reports (/copy stats)."""
    def default(o):
        if hasattr(o, "__dict__"):
            return {k: v for k, v in o.__dict__.items() if not k.startswith("_")}
        return str(o)
    return json.dumps(d, default=default, indent=1)


# ------------------------------------------------------------------ CH5 VRAM

def _seg_bar(parts: list[tuple[float, str, str]], total: float, width: int) -> str:
    """One bar, segments in order: [(MiB, character, colour)]. Rounds so the segments
    always fill exactly `width`, and a segment that holds anything shows at least one
    cell."""
    if total <= 0:
        return D + "·" * width + RESET
    cells = [max(1 if mb > 0 else 0, round(mb / total * width)) for mb, _, _ in parts]
    while sum(cells) > width:
        cells[cells.index(max(cells))] -= 1
    if sum(cells) < width:
        cells[-1] += width - sum(cells)
    return "".join(f"{colour}{ch * n}" for (_, ch, colour), n in zip(parts, cells)) + RESET


def render_vram(d: dict, cols: int, rows: int) -> str:
    """d: cards (vram.Card list), report (llamacpp.LoadReport or None), refresh (s),
    error (str), engine_model (str)."""
    from .. import vram as vr
    cards = d.get("cards") or []
    width = max(40, cols - 2)
    lines = [f"{H}CH5 VRAM{RESET}  {D}every MB of graphics memory, and who holds it · "
             f"every {d.get('refresh', 2)} s{RESET}", ""]
    if not cards:
        lines += [f"{K}No graphics card's memory could be read.{RESET}",
                  f"{D}NVIDIA: the driver's libnvidia-ml (or nvidia-smi) says who holds "
                  "what. AMD and Intel: the kernel's sysfs gives the totals. Without a "
                  f"card, models run in system RAM: CH3 shows it.{RESET}"]
        return _page(lines, rows, cols)
    n_nv = sum(1 for c in cards if c.per_process)
    bar_w = max(20, min(60, width - 4))
    for c in cards:
        lines.append(f"{C}{c.index}  {c.name}{RESET}  {V}{_mem_gb(c.total_mb)} GB{RESET}  "
                     f"{D}({c.source}){RESET}")
        mine = sum(h.mb or 0 for h in c.holders if h.role)
        others = c.others_mb()
        parts = [(mine, "█", G), (others, "▓", W), (c.unattributed_mb, "▒", K),
                 (c.free_mb, "░", D)]
        if not c.per_process:
            parts = [(c.used_mb, "█", W), (c.free_mb, "░", D)]
        lines.append("  " + _seg_bar(parts, c.total_mb, bar_w))
        lines.append(f"  {K}used{RESET} {V}{_mb_gb(c.used_mb)}{RESET}   {K}free{RESET} "
                     f"{G}{_mb_gb(c.free_mb)}{RESET}   " + (f"{G}█{RESET} Phosphor  "
                     f"{W}▓{RESET} other programs  {K}▒{RESET} driver/unseen  "
                     if c.per_process else "") + f"{D}░ free{RESET}")
        if not c.per_process:
            lines += [f"  {D}This card's driver gives the totals, not who holds them.{RESET}",
                      ""]
            continue
        name_w = max(18, min(44, width - 30))
        for h in c.holders:
            size = f"{h.mb:8,.0f} MB" if h.mb is not None else "       ? MB"
            colour = G if h.role else V
            lines.append(f"  {colour}{_fit(h.name, name_w):<{name_w}}{RESET} {V}{size}{RESET}"
                         + (f"  {D}pid {h.pid}{RESET}" if not h.role else ""))
            if h.role == "engine":
                eng = vr.engine_parts(d.get("report"), c, n_nv)
                if eng:
                    rest = max(0.0, (h.mb or 0) - sum(eng.values()))
                    for label, mb in (("weights (the model)", eng["weights"]),
                                      ("KV cache (the context)", eng["kv"]),
                                      ("compute buffers", eng["compute"]),
                                      ("CUDA/Vulkan runtime and the rest", rest)):
                        lines.append(f"    {K}{label:<{name_w - 2}}{RESET} {V}{mb:8,.0f} MB"
                                     f"{RESET}")
                    model = d.get("engine_model")
                    if model:
                        lines.append(f"    {D}{_fit(model, width - 6)}{RESET}")
        if c.unattributed_mb >= 1:
            lines.append(f"  {K}{'driver, desktop, unseen processes':<{name_w}}{RESET} "
                         f"{V}{c.unattributed_mb:8,.0f} MB{RESET}")
        lines.append(f"  {G}{'free':<{name_w}}{RESET} {G}{c.free_mb:8,.0f} MB{RESET}")
        lines.append("")
    if any(h.mb is None for c in cards for h in c.holders):
        lines.append(f"{D}? = the driver won't say for that process (it does inside some "
                     f"containers and with some drivers).{RESET}")
    if any(c.source == "nvidia-smi" for c in cards):
        lines.append(f"{D}Read with nvidia-smi, which lists compute programs only: the "
                     f"desktop and games count as unseen.{RESET}")
    lines.append(f"{D}What's here stays on this screen: process names never go into the "
                 f"stats image, /copy bench or Phosphor Link.{RESET}")
    if d.get("error"):
        lines.append(f"{W}{d['error']}{RESET}")
    return _page(lines, rows, cols)
