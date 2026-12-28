# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""/doctor: why is the model as fast (or slow) as it is, and what would change it.

Text generation is mostly limited by how fast the model's bytes can be read: graphics
memory is fast, system RAM several times slower, a disk slower still. So the doctor
looks first at where the bytes are, then at what else slows a card down (a stuck PCIe
link, heat, battery power, other programs holding graphics memory, the wrong build),
and puts a rough number on each fix. The numbers are estimates from memory bandwidth;
/bench before and after is the proof.

Everything here is plain functions on plain data, so it can be checked without a GPU.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import learn

# bits per weight of common quantizations, for "a smaller quant would fit" estimates
QUANT_BPW = {"F32": 32, "F16": 16, "BF16": 16, "Q8_0": 8.5, "Q6_K": 6.6, "Q5_K_M": 5.7,
             "Q5_K_S": 5.5, "Q5_0": 5.5, "Q4_K_M": 4.8, "Q4_K_S": 4.6, "Q4_0": 4.5,
             "IQ4_XS": 4.3, "IQ4_NL": 4.5, "Q3_K_L": 4.3, "Q3_K_M": 3.9, "Q3_K_S": 3.5,
             "IQ3_M": 3.7, "IQ3_XXS": 3.1, "Q2_K": 3.4, "IQ2_M": 2.7, "MXFP4": 4.25}
SMALLER = ["Q6_K", "Q5_K_M", "Q4_K_M", "IQ4_XS", "Q3_K_M", "IQ3_M", "Q2_K"]


@dataclass
class Finding:
    level: str  # fix | check | ok
    title: str
    why: str
    action: str = ""
    gain: float | None = None  # rough speed-up factor, when there is one

    @property
    def gain_text(self) -> str:
        if not self.gain or self.gain < 1.15:
            return ""
        return f"about {self.gain:.1f}× faster (estimate)"


def on_battery(root: str | Path = "/sys/class/power_supply") -> bool | None:
    """True on battery, False on mains, None when there is no battery (a desktop)."""
    root = Path(root)
    mains, battery = None, False
    try:
        for d in root.iterdir():
            kind = (d / "type").read_text().strip() if (d / "type").exists() else ""
            if kind == "Mains":
                try:
                    mains = (d / "online").read_text().strip() == "1"
                except OSError:
                    pass
            elif kind == "Battery":
                battery = True
    except OSError:
        return None
    if not battery or mains is None:
        return None
    return not mains


def _quant_of(name: str) -> str:
    up = name.upper()
    for q in sorted(QUANT_BPW, key=len, reverse=True):
        if q in up:
            return q
    return ""


def smaller_quant(size_gb: float, quant: str, room_gb: float) -> tuple[str, float] | None:
    """The biggest common quantization of the same model that fits in room_gb."""
    bpw = QUANT_BPW.get(quant)
    if not bpw or size_gb <= 0:
        return None
    for q in SMALLER:
        if QUANT_BPW[q] >= bpw:
            continue
        new = size_gb * QUANT_BPW[q] / bpw
        if new <= room_gb:
            return q, new
    return None


def diagnose(d: dict) -> list[Finding]:
    """d keys (all optional): engine, model (name), size_gb, quant, is_moe, hw (Hardware),
    live_gpus (fresh GPU readings), placement (placement.Placement), report (LoadReport),
    n_ctx, backend (cuda|vulkan|rocm|cpu), device (what the user picked), last (the last
    turn's stats), bench (the last bench summary dict), battery (True/False/None),
    lmstudio_loaded (models LM Studio holds), strata_running, thinks (bool), rocm
    (rocm.Status, when the ROCm build is in use)."""
    out: list[Finding] = []
    engine = d.get("engine") or ""
    hw = d.get("hw")
    gpus = list(getattr(hw, "gpus", []) or [])
    discrete = [g for g in gpus if not g.integrated]
    pl = d.get("placement")
    rep = d.get("report")
    last = d.get("last") or {}
    bench = d.get("bench") or {}
    size = float(d.get("size_gb") or 0)
    quant = d.get("quant") or _quant_of(d.get("model") or "")

    if engine == "none":
        return [Finding("fix", "No model yet", "There is nothing to diagnose until a model "
                        "runs.", "/start walks you through getting one.")]
    if engine in ("lmstudio", "openai"):
        out.append(Finding(
            "check", "Placement can't be seen from outside",
            "LM Studio decides where the model's layers go and doesn't say. Phosphor can "
            "still read speed, memory and the link, below.",
            "For the full picture, /import the model so Phosphor's own engine runs it."))
    if engine == "strata":
        out.append(Finding(
            "check", "Strata manages its own placement",
            "Strata keeps the most-used experts in graphics memory and the rest in RAM; its "
            "monitor on CH1 shows its own numbers."))

    # ---- where the bytes are
    levels = {lv.name: lv for lv in (pl.levels if pl else [])}
    ram = levels.get("RAM")
    disk = levels.get("disk")
    gpu_levels = [lv for n, lv in levels.items() if n not in ("RAM", "disk")]
    if disk is not None and disk.bytes_total:
        out.append(Finding(
            "fix", "Part of the model is read from the disk",
            f"About {disk.bytes_total / 1e9:.1f} GB doesn't fit in graphics memory and RAM "
            "together, so it is paged in from the drive on demand: the slowest place there is.",
            "Use a smaller model or quantization, or close programs that use a lot of RAM.",
            gain=None))
    if ram is not None and ram.bytes_per_token and gpu_levels and pl is not None:
        ms_now = pl.ms_per_token or 0
        gpu_bw = max((lv.bandwidth_gbs or 0) for lv in gpu_levels) or None
        total_per_tok = sum(lv.bytes_per_token for lv in pl.levels)
        gain = None
        if gpu_bw and ms_now:
            ms_all_gpu = total_per_tok / (gpu_bw * 1e9) * 1000
            gain = ms_now / ms_all_gpu if ms_all_gpu else None
        room = sum(lv.bytes_total for lv in gpu_levels) / 1e9
        tips = []
        if d.get("is_moe") and pl.experts_on_cpu_layers == 0 and pl.layers_on_cpu:
            tips.append("this is a mixture of experts: /moe all keeps every expert in RAM "
                        "and the rest on the card, usually faster than splitting whole layers")
        sq = smaller_quant(size, quant, room * 0.92) if size else None
        if sq:
            tips.append(f"a {sq[0]} file of the same model (about {sq[1]:.1f} GB) would fit "
                        "on the card")
        n_ctx = int(d.get("n_ctx") or 0)
        if n_ctx > 16384:
            tips.append(f"/context 8k frees the memory a {n_ctx:,}-token context reserves")
        moe = bool(d.get("is_moe"))
        planned = moe and pl.experts_on_cpu_layers > 0 and not pl.layers_on_cpu
        if planned:
            why = (f"About {ram.bytes_total / 1e9:.1f} GB of experts live in system RAM, as "
                   "set with /moe. For a mixture of experts that is the normal trade: only a "
                   "few experts are read per word, so RAM's slower speed costs less.")
        else:
            why = (f"About {ram.bytes_total / 1e9:.1f} GB lives in system RAM, which the CPU "
                   f"reads at roughly {ram.bandwidth_gbs or 0:.0f} GB/s against the card's "
                   f"{gpu_bw or 0:.0f} GB/s.")
        out.append(Finding(
            "check" if planned else "fix", "The model spills out of graphics memory", why,
            ("Options: " + "; ".join(tips) + ".") if tips else "",
            gain=None if planned else gain))
    elif pl is not None and gpu_levels and not ram:
        out.append(Finding("ok", "Everything is in graphics memory",
                           "The whole model sits on the card: the fastest way to run it."))
    elif pl is not None and gpu_levels and ram and not ram.bytes_per_token:
        out.append(Finding(
            "ok", "All the layers run on the card",
            f"Only {ram.bytes_total / 1e9:.1f} GB (the word-lookup table) stays in system "
            "RAM, and reading it costs no speed: it is touched once per word, not once "
            "per layer."))

    # ---- the engine build and the device
    backend = d.get("backend") or ""
    on_card = rep is not None and rep.gpu_mb > 0  # the engine's own word beats a guess
    if engine == "llamacpp" and discrete and not on_card and (
            backend == "cpu" or d.get("device") == "cpu"
            or (rep is not None and rep.ready and rep.cpu_mb)):
        bw = learn.gpu_bandwidth(discrete[0].name) or 0
        gain = bw / learn.RAM_BANDWIDTH if bw else None
        why = ("The CPU build of llama.cpp is installed" if backend == "cpu" else
               "The model was started on the CPU" if d.get("device") == "cpu" else
               "The engine put nothing on the graphics card")
        out.append(Finding(
            "fix", "The graphics card isn't being used",
            f"{why}, so the {discrete[0].short} sits idle.",
            "./install.sh --llama=auto fetches the right build" if backend == "cpu" else
            "/gpu 0 runs it on the card", gain=gain))
    if engine == "llamacpp" and rep is not None and discrete:
        on_igpu = [dv for dv in rep.devices() if dv.lower().startswith("vulkan")
                   and any(g.integrated for g in gpus) and len(gpus) > 1]
        if on_igpu and backend == "vulkan" and d.get("device") in ("auto", "", None):
            out.append(Finding(
                "check", "The integrated GPU may be getting part of the model",
                "With Vulkan, 'auto' uses every GPU it sees, the integrated one included, "
                "and that one shares the slower system RAM.",
                "/gpu 0 keeps it on the graphics card only."))

    # ---- the link, heat, power
    if bench.get("pcie_now") and bench.get("pcie_max") and bench["pcie_now"] != bench["pcie_max"]:
        now, mx = bench["pcie_now"], bench["pcie_max"]
        stuck = now.startswith("Gen1")
        out.append(Finding(
            "check", f"PCIe link reached {now} of {mx} while busy",
            ("It stayed at its idle speed even under load: power saving that never woke up."
             if stuck else
             "Generating text barely uses the link once a model is loaded, but loading, long "
             "prompts and splitting a model across two cards do."),
            "Check the slot (a CPU-attached x16 slot is fastest) and the BIOS PCIe setting."
            if not stuck else "the BIOS ASPM/PCIe power setting, or a driver update."))
    elif bench.get("pcie_now"):
        out.append(Finding("ok", f"PCIe link ran at {bench['pcie_now']} under load",
                           "The card talked at its full link speed during the benchmark."))
    temps = [g.temp for g in (d.get("live_gpus") or []) if g.temp is not None]
    hot = max([*temps, bench.get("gpu_temp_max") or 0], default=0)
    if hot >= 85:
        out.append(Finding(
            "fix", f"The graphics card reached {hot:.0f}°C",
            "Cards slow themselves down to protect themselves when they run this hot.",
            "Clean the fans and vents, raise the laptop at the back, or set a lower power "
            "limit (nvidia-smi -pl) for steadier speed."))
    if d.get("battery") is True:
        out.append(Finding(
            "fix", "Running on battery",
            "Laptops cap the graphics card's power on battery, often to a third or less.",
            "Plug in the charger.", gain=2.0))

    # ---- other programs in graphics memory
    live = d.get("live_gpus") or []
    if rep is not None and rep.gpu_mb and live:
        mine = rep.gpu_mb + sum(v for k, v in {**rep.kv_buffers_mb}.items()
                                if not k.startswith("CPU")) \
            + sum(v for k, v in rep.compute_buffers_mb.items() if not k.startswith("CPU"))
        mine += 400  # the CUDA/Vulkan context itself
        used = sum(g.used_mb for g in live if not g.integrated)
        other = used - mine
        if other > 1200:
            out.append(Finding(
                "check", f"About {other / 1024:.1f} GB of graphics memory is used by "
                "something else",
                "A game, a browser, LM Studio or Strata may be holding memory the model "
                "could use.", "Close it, then reload the model (MODEL, pick it again)."))
    if d.get("lmstudio_loaded") and engine != "lmstudio":
        out.append(Finding(
            "fix", "LM Studio still has a model loaded",
            "It holds graphics memory while Phosphor's engine runs another model.",
            "Pick the model again with 'free GPU memory first' ticked, or eject it in LM "
            "Studio."))
    if d.get("strata_running") and engine != "strata":
        out.append(Finding(
            "fix", "Strata is still running",
            "It holds graphics memory and CPU while another model answers.",
            "⏏ UNLOAD while Strata is the model, or pick the model again with 'free GPU "
            "memory first' ticked."))

    # ---- the answer itself
    gen = last.get("gen_tok_s") or last.get("tok_s")
    first = last.get("first_token_s")
    if d.get("thinks") and last.get("thought_chars", 0) > 3 * max(1, last.get("answer_chars", 0)):
        out.append(Finding(
            "check", "Most of the time went into thinking",
            "This model reasons before it answers; the thinking was several times longer "
            "than the answer.", "THINK none (or /think low) answers sooner."))
    if first and first > 5 and (last.get("prompt_tokens") or 0) < 2000:
        out.append(Finding(
            "check", f"The first word took {first:.1f} s",
            "For a short prompt that usually means the model was still loading or warming "
            "up, or another program had the card.", "Ask again: the second answer shows the "
            "real wait."))
    ceiling = pl.ceiling_tok_s if pl is not None else None
    if gen and ceiling and gen < 0.35 * ceiling and not (ram and ram.bytes_per_token):
        out.append(Finding(
            "check", f"{gen:.0f} tok/s is well under what the memory allows "
            f"(about {ceiling:.0f})",
            "Everything is on the card, so something else is in the way: heat, power, "
            "another program, or a very long conversation.", "/forget, then /bench again."))
    if gen and ceiling and gen >= 0.35 * ceiling:
        out.append(Finding(
            "ok", f"{gen:.0f} tok/s is {100 * gen / ceiling:.0f}% of what the memory allows "
            f"(about {ceiling:.0f})",
            "Every word needs the whole model read once, so memory speed sets the ceiling. "
            "Small models land well below it because each word also carries a fixed cost "
            "of launching the work; bigger models get closer."))
    # ---- ROCm (0.19.2): the ROCm build on a machine where ROCm can't run it
    st = d.get("rocm")
    if d.get("backend") == "rocm" and st is not None:
        from . import rocm as _rocm
        if not st.agents:
            out.append(Finding("fix", "The ROCm build has no AMD card to run on",
                               "Everything runs on the processor instead.",
                               "/llama install vulkan, or /llama install cuda for NVIDIA."))
        if st.missing:
            out.append(Finding("fix", "ROCm's runtime isn't installed",
                               "llama.cpp's ROCm build loads " + ", ".join(st.missing)
                               + " from the system, and they're missing.",
                               _rocm.INSTALL_RHEL + "  (or /llama install vulkan)"))
        if st.kfd is False:
            out.append(Finding("fix", "This user can't open the AMD card for compute",
                               "ROCm works through /dev/kfd, which on Rocky Linux and RHEL "
                               "belongs to the render group.", _rocm.GROUPS_FIX))
        if st.unsupported:
            out.append(Finding("fix", "rocBLAS has no kernels for " + ", ".join(st.unsupported),
                               "That card's chip has neither its own kernels nor a family "
                               "member's that could stand in.", "/llama install vulkan"))
        elif st.override:
            out.append(Finding("ok", f"ROCm runs with HSA_OVERRIDE_GFX_VERSION={st.override}",
                               "Your card's chip has no rocBLAS kernels of its own in this "
                               "ROCm, so Phosphor gives it its family's: AMD's own "
                               "workaround for these cards."))
    if not out:
        out.append(Finding("ok", "Nothing stands out",
                           "Run /bench full for the link, power and temperature too."))
    order = {"fix": 0, "check": 1, "ok": 2}
    out.sort(key=lambda f: (order[f.level], -(f.gain or 0)))
    return out


def report_lines(findings: list[Finding], width: int, head: str = "") -> list[str]:
    import textwrap
    mark = {"fix": "▸ FIX  ", "check": "? CHECK", "ok": "✓ OK   "}
    out = [f"## DOCTOR   {head}".rstrip()]
    w = max(30, width - 10)
    for f in findings:
        out.append(f"{mark[f.level]} {f.title}" + (f"  ({f.gain_text})" if f.gain_text else ""))
        for part in textwrap.wrap(f.why, w):
            out.append("        " + part)
        if f.action:
            for i, part in enumerate(textwrap.wrap(f.action, w - 5)):
                out.append(("        try: " if i == 0 else "             ") + part)
    out += textwrap.wrap("Estimates come from memory bandwidth. /bench before and after shows "
                         "the real change.", w)
    return out
