# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Entry point: `phosphor` opens the app; `phosphor --check` tests the setup."""

from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__, config, hardware
from .audio import playback_command, record_command


def _fetch_hint(what: str) -> str:
    """How to get what is missing: the AppImage's first-start SET UP (or /setup), or
    install.sh for an install from source."""
    from . import howinstalled
    if howinstalled.system_build() and "llama" in what:  # the distribution's own llama.cpp
        return f"sudo dnf install {howinstalled.engine_package()} ({what})"
    if howinstalled.self_contained() or howinstalled.system_build():
        # the RPMs and the AppImage fetch it on the first start (voices; the engine too,
        # except in a distribution's package)
        return f"start Phosphor and press SET UP, or /setup ({what})"
    return f"run install.sh again ({what})"


def check(cfg: dict) -> int:
    ok = True

    def line(good: bool | None, label: str, detail: str = "") -> None:
        nonlocal ok
        mark = {True: "\033[32m OK \033[0m", False: "\033[31mFAIL\033[0m",
                None: "\033[33mWARN\033[0m"}[good]
        if good is False:
            ok = False
        print(f"[{mark}] {label:<22} {detail}")

    print(f"Phosphor {__version__} by Cate-Tech  config: {cfg['_path']}"
          f"{'' if Path(cfg['_path']).exists() else ' (not created yet, using defaults)'}\n")
    for problem in cfg.get("_problems") or []:
        line(False, "settings", problem)
    for mod, label in (("PySide6", "Qt GUI (PySide6)"), ("pyte", "terminal emulator"),
                       ("numpy", "numpy")):
        line(importlib.util.find_spec(mod) is not None, label)

    from .plugins import STT_MODULES, stt_backend, stt_missing
    stt = stt_backend(cfg)
    if stt in STT_MODULES:
        line(not stt_missing(stt), "whisper (STT)",
             stt_missing(stt) or f"{stt}: {cfg['stt']['model']} on {cfg['stt']['device']}")
    tts = cfg["tts"]["backend"]
    if tts in ("kokoro", "piper"):
        from . import voices
        line((importlib.util.find_spec("piper_tts") or importlib.util.find_spec("piper")) is not None, "piper-tts",
             "Piper's voices, and espeak-ng's phonemes for Kokoro")
        ok = voices.ready(cfg, tts)
        lic = voices.licence(cfg, tts)
        line(ok, f"{tts} voice", voices.describe(cfg) if ok else
             f"missing: run  phosphor --get-voice {tts if tts == 'kokoro' else voices.DEFAULT_PIPER}")
        if ok and lic is not None and not lic.ok:
            line(None, "voice licence", lic.note)
    elif tts == "espeak":
        line(bool(shutil.which("espeak-ng") or shutil.which("espeak")), "espeak-ng (TTS)")

    rec = record_command(cfg["voice"]["record_cmd"])
    if os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        # an X11 session: Qt 6.5+ won't open a window without libxcb-cursor
        qt_missing = hardware.qt_missing_libraries()
        line(not qt_missing, "Qt on X11", "" if not qt_missing else
             f"needs {', '.join(qt_missing)}: " + hardware.install_hint(*qt_missing))
    from .audio import uses_portaudio
    if uses_portaudio(cfg["voice"]["record_cmd"]) or uses_portaudio(cfg["voice"]["playback_cmd"]):
        try:
            import sounddevice
            ins = [d for d in sounddevice.query_devices() if d["max_input_channels"] > 0]
            outs = [d for d in sounddevice.query_devices() if d["max_output_channels"] > 0]
            line(bool(ins), "microphone", ins[0]["name"] if ins else "no input device found")
            line(bool(outs), "speakers", outs[0]["name"] if outs else "no output device found")
        except (ImportError, OSError) as exc:
            line(False, "audio (PortAudio)", f"not available: {exc}")
    else:
        line(rec is not None, "microphone tool", " ".join(rec) if rec else
             "need pw-cat/parecord/arecord: " + hardware.install_hint("audio"))
        play = playback_command(22050, cfg["voice"]["playback_cmd"])
        line(play is not None, "speaker tool", " ".join(play) if play else
             "need pw-cat/paplay/aplay: " + hardware.install_hint("audio"))

    strata = shutil.which("strata") or (os.path.expanduser("~/.local/bin/strata")
                                        if os.path.exists(os.path.expanduser("~/.local/bin/strata"))
                                        else None)
    from .llm import StrataClient
    model = StrataClient(cfg["strata"]["url"]).ping()
    custom = (cfg["strata"].get("command") or "auto") != "auto"
    if strata or custom or model is not None:
        line(True if strata or custom else None, "strata command", strata or
             ("your own [strata] command" if custom else "not found"))
        line(True if model is not None else None, "strata server",
             f"online: {model}" if model is not None else f"offline at {cfg['strata']['url']} "
             "(fine: pick Strata under MODEL to start it)")
    else:
        # Strata is optional: someone who never installed it shouldn't be told about it
        line(True, "engine", "Phosphor's own (llama.cpp). Strata isn't installed, and "
             "isn't needed")

    from . import models
    lm = cfg["lmstudio"]
    rest = models.rest_models(lm["url"], lm.get("api_key", ""))
    lms = models.lms_bin()
    if rest is not None:
        loaded = [e["display_name"] for e in rest if e["loaded"]]
        line(True, "LM Studio server", f"online at {lm['url']}, {len(rest)} chat models"
             + (f", loaded: {', '.join(loaded)}" if loaded else ""))
    else:
        line(None, "LM Studio server",
             f"offline at {lm['url']} (fine: "
             + ("the MODEL window starts it)" if lms else
                "switch it on in LM Studio's Developer tab when you want it)"))
    line(True if lms else None, "lms command", lms or
         "not found (optional: Phosphor uses LM Studio's server API instead)")
    found = models.discover_lmstudio(lm["url"], lm.get("api_key", ""))
    starred = sum(p.uncensored_looking for p in found)
    line(True if found else None, "LM Studio models", f"{len(found)} chat models"
         + (f", {starred} with uncensored-looking names" if starred else "")
         if found else "none found in ~/.lmstudio/models")

    from . import llamacpp
    exe = llamacpp.server_binary(cfg)
    devs = []
    if exe:
        devs = llamacpp.list_devices(exe)
        line(True, "llama-server", f"{exe} ({llamacpp.backend_of(exe)} build)")
        line(True if devs else None, "llama.cpp devices",
             ", ".join(f"{d.id} {d.name}" for d in devs) if devs else
             "none: folder models run on the CPU (GPU driver or Vulkan loader missing?)")
        from . import llamabuilds
        tag = llamacpp.build_of(exe)
        if tag:
            kept = {k.tag: k for k in llamabuilds.archived()}
            line(True, "llama.cpp archive",
                 f"{tag} kept in {llamabuilds.archive_root()} ({kept[tag].size_text})"
                 if tag in kept else
                 f"{tag} not kept yet: /llama archive in Phosphor keeps a copy with its source")
    else:
        line(None, "llama-server", "not installed: " + _fetch_hint("it fetches it") + " "
             "(only needed for models in your own folder)")
    for folder in models.model_folders(cfg):
        mine = models.scan_folders([folder]) if folder.is_dir() else []
        line(True if mine else None, "models folder",
             f"{folder}: {len(mine)} models" if folder.is_dir() else
             f"{folder} does not exist yet ({_fetch_hint('it is made then')})")

    hw = hardware.detect()
    print("\nThis machine")
    line(True if hw.distro else None, "os", hw.distro or "unknown (no /etc/os-release)")
    line(hw.avx2, "cpu", f"{hw.cpu_short}, {hw.physical_cores} cores / {hw.threads} threads, "
         + ("AVX-512" if hw.avx512 else "AVX2" if hw.avx2 else "no AVX2 (Strata needs it)")
         + (f", {hw.cpu_generation}" if hw.cpu_generation else ""))
    line(True, "ram", f"{hw.ram_gb:.1f} GB")
    if not hw.gpus:
        line(None, "gpu", "none found: models run on the CPU")
    for g in hw.gpus:
        pcie = f", PCIe {g.pcie}" if g.pcie else ""
        if g.vendor == "nvidia":
            major = int(g.driver.split(".")[0]) if g.driver[:1].isdigit() else 0
            line(True if major >= 580 else None, f"gpu {g.index}",
                 f"{g.short}, {g.vram_mb / 1024:.0f} GB, {g.used_mb / 1024:.1f} GB in use, "
                 f"driver {g.driver}{pcie}"
                 + ("" if major >= 580 else " (Strata wants 580+ for CUDA 13)"))
        elif g.vendor == "amd":
            if g.integrated:
                size = f"{g.vram_mb / 1024:.1f} GB reserved"
                size += f", up to {g.gtt_mb / 1024:.0f} GB of system RAM" if g.gtt_mb else ""
                where = f"AMD, integrated, {size}"
            else:
                where = f"AMD, {g.vram_mb / 1024:.1f} GB{pcie}"
            seen = exe and any("vulkan" in d.id.lower() for d in devs)
            usable = ("llama.cpp sees it through Vulkan" if seen else
                      "not used by this llama.cpp build; ./install.sh --llama=vulkan adds it"
                      if exe else "usable once llama-server is installed")
            line(True if seen else None, f"gpu {g.index}", f"{g.short} ({where}): {usable}")
        else:
            line(None, f"gpu {g.index}", f"{g.short} (Intel): experimental; small models may "
                 "run through Vulkan, see docs/HARDWARE.md")
    try:
        import ctranslate2
        cuda = ctranslate2.get_cuda_device_count() > 0
    except Exception:
        cuda = False
    if stt == "whisper.cpp":
        line(True, "whisper runs on",
             f"CPU, {hardware.cpu_threads(hw, cfg['stt']['cpu_threads'])} threads (whisper.cpp)")
    else:
        device, idx = hardware.whisper_placement(hw, str(cfg["stt"]["device"]), cuda_ok=cuda)
        where = f"GPU {idx}" if device == "cuda" else \
            f"CPU, {hardware.cpu_threads(hw, cfg['stt']['cpu_threads'])} threads"
        line(True, "whisper runs on", where + (
            "" if cuda or not hw.gpus or len(hw.gpus) < 2
            else "  (install.sh --gpu-whisper to use a spare GPU)"))
    if strata or (cfg["strata"].get("command") or "auto") != "auto":
        print(f"\nPicking Strata under MODEL will run:\n  {config.strata_command(cfg, hw)}")
    tools_on = [k for k in ("web_search", "wikipedia", "vatican", "read_page")
                if cfg["tools"]["enabled"] and cfg["tools"].get(k, True)]
    print(f"Web tools: {', '.join(tools_on) if tools_on else 'off'}")
    print("\nAll good." if ok else "\nFix the FAIL lines above, then run phosphor --check again.")
    return 0 if ok else 1


def get_model(key: str, cfg: dict) -> int:
    """phosphor --get-model qwen3-0.6b (or auto: the starter that suits this machine)."""
    from . import getmodel, llamacpp, models
    if key == "list":
        from . import catalog
        for s in list(getmodel.STARTERS) + list(catalog.ENTRIES):
            print(f"{s.key:<22} " + getmodel.describe(s))
        return 0
    hw = hardware.detect()
    s = getmodel.pick_for(hw.ram_gb, hw.max_vram_gb) if key == "auto" else getmodel.by_key(key)
    if s is None:
        print(f"no starter model '{key}'; phosphor --get-model list shows them")
        return 2
    folder = models.model_folders(cfg)[0]
    if folder == llamacpp.DEFAULT_FOLDER:
        llamacpp.ensure_default_folder()
    if (folder / s.filename).exists():
        print(f"{s.filename} is already in {folder}")
        return 0
    print(getmodel.describe(s))
    print(f"downloading into {folder}")

    def progress(done, total):
        pct = f" ({100 * done / total:.0f}%)" if total else ""
        print(f"\r  {done / 1e6:,.0f} MB{pct}   ", end="", flush=True)
    report: dict = {}
    try:
        path = getmodel.download(s, folder, progress, report=report)
    except OSError as exc:
        print(f"\nfailed: {exc} (run it again to resume)")
        return 1
    print(f"\nsaved {path}")
    print("  SHA-256 " + ("matches Hugging Face's" if report.get("verified") else
                          "recorded (Hugging Face published none to check against)")
          + "; added to SHA256SUMS")
    return 0


def pick(task: str, cfg: dict) -> int:
    """phosphor --pick code: models that suit this computer for a job."""
    from . import catalog
    if task not in catalog.TASKS:
        print(f"no task '{task}': choose {', '.join(catalog.TASKS)}")
        return 2
    hw = hardware.detect()
    vram = max((g.vram_mb for g in hw.gpus if not g.integrated), default=0) / 1024
    print(f"{task.upper()} on this computer ({vram:.0f} GB graphics memory, "
          f"{hw.ram_gb:.0f} GB RAM):\n")
    for p in catalog.recommend(task, vram, hw.ram_gb):
        print(f"  {p.why}\n    phosphor --get-model {p.entry.key}\n    {catalog.describe(p)}\n")
    return 0


def sums_cli(cfg: dict, verify: bool, online: bool) -> int:
    """phosphor --manifest / --verify [--online]."""
    from . import models, sums
    folders = [f for f in models.model_folders(cfg) if f.is_dir()]
    if not folders:
        print("no models folder yet")
        return 1

    def progress(name, done, total):
        pct = f"{100 * done / total:3.0f}%" if total else ""
        print(f"\r  {name[:60]:<60} {pct}", end="", flush=True)
    bad = 0
    for folder in folders:
        print(folder)
        if not verify:
            path, n, hashed = sums.manifest(folder, progress)
            print(f"\r  wrote {path} ({n} models, {hashed} read now)".ljust(70))
            continue
        marks = {"ok": "ok", "upstream_ok": "ok+hf", "new": "NEW", "changed": "CHANGED",
                 "missing": "MISSING", "mismatch": "MISMATCH"}
        for r in sums.verify(folder, progress, online=online):
            bad += r.status in ("changed", "mismatch")
            print(f"\r  {marks.get(r.status, r.status):<9}{r.name}"
                  + (f"  ({r.note})" if r.note else "").ljust(20))
    return 1 if bad else 0


def import_models(source: str, mode: str, yes: bool, cfg: dict, frm: str = "",
                  to: str = "") -> int:
    """phosphor --import lmstudio|alpaca|ollama|all [--mode move|link|copy] [--yes]"""
    from . import importer, llamacpp, models
    source = source.lower()
    if source not in ("all", "lmstudio", "ollama", "alpaca"):
        print("--import takes lmstudio, alpaca (or ollama) or all")
        return 2
    folder = Path(os.path.expanduser(to)) if to else models.model_folders(cfg)[0]
    if folder == llamacpp.DEFAULT_FOLDER:
        llamacpp.ensure_default_folder()
    if frm:  # a folder you name: LM Studio-style .gguf files, or an Ollama store
        root = Path(os.path.expanduser(frm))
        found = (importer.find_ollama([root]) if (root / "manifests").is_dir()
                 else importer.find_lmstudio([root]))
    else:
        found = importer.find(source)
        if source in ("all", "lmstudio"):
            roots = importer.lmstudio_roots()
            print("LM Studio: " + (", ".join(map(str, roots)) if roots else "no models folder found"))
        if source in ("all", "ollama", "alpaca"):
            roots = importer.ollama_roots()
            print("Ollama/Alpaca: " + (", ".join(map(str, roots)) if roots else
                                       "no model store found (Alpaca keeps it in "
                                       "~/.var/app/com.jeffser.Alpaca/data/.ollama/models; "
                                       "use --from PATH for another place)"))
    if not found:
        print("no models found to import")
        return 0
    pl = importer.plan(found, folder, mode)
    print("\n".join(importer.describe(pl)))
    if pl.problems:
        return 1
    if not pl.count:
        print("nothing to do")
        return 0
    if not yes:
        print(f"\nThis was a dry run: nothing has been touched. Run it again with --yes to "
              f"{mode} them." + (" LM Studio and Alpaca will no longer have the moved models."
                                 if mode == "move" else ""))
        print("Afterwards, phosphor --import-undo puts everything back.")
        return 0
    res = importer.run(pl, progress=lambda m: print("  " + m))
    print(f"done: {res['done']} model(s) in {folder}")
    for f in res["failed"]:
        print(f"  failed: {f}")
    print("Undo with: phosphor --import-undo")
    return 0 if not res["failed"] else 1


def import_undo() -> int:
    from . import importer
    batch, rows = importer.last_batch()
    if not rows:
        print("no import to undo")
        return 0
    res = importer.undo(progress=lambda m: print("  " + m))
    print(f"restored {res['restored']} file(s) from import {res['batch']}")
    for f in res["failed"]:
        print(f"  could not restore: {f}")
    return 0 if not res["failed"] else 1


def get_voice(name: str, cfg: dict | None = None) -> int:
    """kokoro (or kokoro:VOICE), a Piper voice from Phosphor's list (both checked against
    Hugging Face's SHA-256), or any other Piper voice through Piper's own downloader."""
    from . import voices
    cfg = cfg or config.load()
    name = name.strip()
    if name.split(":")[0] == "kokoro":
        if ":" in name:
            cfg["tts"]["kokoro_voice"] = name.split(":", 1)[1]
        files = voices.needed(cfg, "kokoro")
        label = "Kokoro " + voices.kokoro_choice(cfg)[1]
    elif name in voices.PIPER_VOICES:
        cfg["tts"]["piper_voice"] = str(voices.VOICES_DIR / f"{name}.onnx")
        files = voices.needed(cfg, "piper")
        label = f"Piper {name}"
    else:
        lic = voices.piper_licence(Path(name + ".onnx"))
        print(f"{name} isn't on Phosphor's list of voices that are free to use; read its "
              f"MODEL_CARD first. {lic.note}")
        dest = voices.VOICES_DIR
        dest.mkdir(parents=True, exist_ok=True)
        return subprocess.call([sys.executable, "-m", "piper.download_voices", name,
                                "--download-dir", str(dest)])
    if not files:
        print(f"{label}: already here")
        return 0
    # (flushed: with the output going into a pipe or a log, an error printed after this
    # line used to arrive before it)
    print(f"{label}: {voices.size_mb(files)} MB from Hugging Face into {voices.VOICES_DIR}",
          flush=True)
    shown = {"pct": -10}

    def progress(done: int, total: int) -> None:
        pct = int(100 * done / total) if total else 0
        if pct >= shown["pct"] + 10:
            shown["pct"] = pct
            print(f"  {done / 1e6:,.0f} of {total / 1e6:,.0f} MB ({pct}%)", flush=True)
    try:
        for path in voices.fetch(files, progress):
            print(f"  {path.name}: checked")
    except OSError as exc:
        print(f"the voice didn't download: {exc}", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    from . import oscompat
    if oscompat.WINDOWS and not sys.flags.utf8_mode and not getattr(sys, "frozen", False):
        # Windows reads and writes text in its own code page unless told otherwise, and
        # Phosphor's files are UTF-8: start again in UTF-8 mode (the .exe is built in it)
        import subprocess
        return subprocess.call([sys.executable, "-X", "utf8", "-m", "phosphor",
                                *sys.argv[1:]])
    oscompat.quiet_consoles()  # Windows: no console window flashing for each helper
    ap = argparse.ArgumentParser(prog="phosphor", description=__doc__)
    ap.add_argument("--check", action="store_true", help="check dependencies and audio, then exit")
    ap.add_argument("--get-voice", metavar="NAME",
                    help="download a voice: kokoro (the default), kokoro:am_michael, "
                         "or a Piper voice such as en_US-libritts_r-medium")
    ap.add_argument("--get-model", metavar="NAME",
                    help="download a small starter model into your models folder: "
                         "auto (suits this machine), list, or a name from the list")
    ap.add_argument("--import", dest="import_from", metavar="SOURCE",
                    help="bring models into your Phosphor folder from lmstudio, alpaca "
                         "(ollama) or all; a dry run unless --yes")
    ap.add_argument("--mode", choices=("move", "link", "copy"), default="move",
                    help="with --import: move (the other app loses them, the default), link "
                         "(hard link, no extra space, both keep working) or copy")
    ap.add_argument("--yes", action="store_true", help="with --import: really do it")
    ap.add_argument("--from", dest="from_path", metavar="PATH", default="",
                    help="with --import: a folder to import from instead of the usual places")
    ap.add_argument("--to", dest="to_path", metavar="PATH", default="",
                    help="with --import: the folder to import into (default: your models folder)")
    ap.add_argument("--import-undo", action="store_true",
                    help="put the last --import back exactly as it was")
    ap.add_argument("--pick", metavar="TASK",
                    help="open models that suit this computer for chat, write, code, study "
                         "or story (then --get-model NAME downloads one)")
    ap.add_argument("--bench-all", action="store_true",
                    help="bench every model in your folders, one after another, and save the "
                         "table to Downloads as CSV and JSON (--full: the whole picture)")
    ap.add_argument("--full", action="store_true", help="with --bench-all: full benches")
    ap.add_argument("--manifest", action="store_true",
                    help="write SHA256SUMS in your models folder (sha256sum -c reads it)")
    ap.add_argument("--verify", action="store_true",
                    help="check every model against SHA256SUMS; exit 1 if any changed")
    ap.add_argument("--online", action="store_true",
                    help="with --verify: also compare with Hugging Face where the source is known")
    ap.add_argument("--config", type=Path, help="use this config file instead of the default")
    ap.add_argument("--launch", action="store_true", help="start Strata right away")
    ap.add_argument("--version", action="version", version=f"phosphor {__version__}")
    args = ap.parse_args()

    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    from . import voices
    cfg = voices.apply_saved(config.load(args.config))  # /voice's choice wins
    if args.check:
        return check(cfg)
    if args.get_voice:
        return get_voice(args.get_voice, cfg)
    if args.get_model:
        return get_model(args.get_model, cfg)
    if args.pick:
        return pick(args.pick.lower(), cfg)
    if args.bench_all:
        from . import benchall
        return benchall.run_headless(cfg, hardware.detect(), "full" if args.full else "quick")
    if args.manifest or args.verify:
        return sums_cli(cfg, args.verify, args.online)
    if args.import_undo:
        return import_undo()
    if args.import_from:
        return import_models(args.import_from, args.mode, args.yes, cfg, args.from_path,
                             args.to_path)

    from PySide6.QtWidgets import QApplication

    from .plugins import load_registry
    from .ui.window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("Phosphor")
    # the RPM's menu entry is named after the app ID, so GNOME matches the window to it
    from . import howinstalled
    # the name of the menu entry, so the desktop shows this window under its icon: the
    # Phosphor repository's launcher names it; a distribution's package has no launcher
    app.setDesktopFileName(os.environ.get("PHOSPHOR_DESKTOP_ID") or (
        howinstalled.DESKTOP_ID if howinstalled.kind() == howinstalled.RPM else "phosphor"))
    from . import journal
    journal.install_hooks()  # errors nothing caught go to crashes.log, for /bug
    win = MainWindow(cfg, load_registry(config.CONFIG_DIR / "plugins"), launch=args.launch)
    win.show()
    win.watch_for_stalls()  # freezes of a second or more go to stalls.log, for /bug
    code = app.exec()
    from . import updater
    if updater.RESTART_INTO is not None and code == 0:
        updater.restart(updater.RESTART_INTO)  # an update was installed: start it
    return code


if __name__ == "__main__":
    sys.exit(main())
