# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""CH6 PICTURES / VIDEO: draw with a picture model, browse what you made.

The channel shows the picture (or plays the video) in the glass, a few lines about it
underneath, and a command line: type what to draw and press Enter. Lines starting with
/ change settings (/help lists them). Everything that downloads asks first.

The order of things when you press Enter, each step only when needed:
  1. stable-diffusion.cpp isn't installed: ask, then fetch the pinned release.
  2. The file was packed for ComfyUI (flattened tensors): ask, then fix its header.
  3. The model's text encoder or VAE isn't on disk: name the files, ask, then fetch.
  4. A chat model holds the graphics card: unload it (MODEL brings it back).
  5. sd-server isn't running this model: start it on the fastest card that is on.
  6. Draw, with progress on the command line; HUSH or Esc stops it.
"""

from __future__ import annotations

import os
import random
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QMessageBox, QPushButton

from .. import oscompat
from .. import cards, images, llamacpp, models, pictures
from .terminal import PIC_TEXT_ROWS

HELP = """\
Type what to draw and press Enter. With nothing typed: ← → browse, Delete deletes,
F5 draws the shown one again with a new seed, Ctrl+S saves a copy (⤓ SAVE AS),
Ctrl+O opens it, Ctrl+F its folder,
Esc stops a drawing. HUSH stops it too.
  /model N        use picture model N (the list above)
  /size WxH       e.g. /size 1024x768  (multiples of 64)
  /steps N        more steps: slower, often finer
  /cfg X          how strictly it follows the prompt
  /seed N         a fixed seed (/seed random goes back)
  /neg TEXT       what to keep out (/neg clears it)
  /frames N       video models: how many frames (/fps N too)
  /preview on     a rough picture every step while it draws (/preview off)
  /parts          what the model still needs, and where from
  /stop           stop the picture engine and free its memory
  /folder         open the pictures folder"""


class PictureChannel(QObject):
    _progress = Signal(object)  # a job status from the worker thread

    def __init__(self, win) -> None:
        super().__init__(win)
        self.win = win
        self.term = win.term
        self.model: Path | None = None
        self.arch = ""
        self.plan: pictures.Plan | None = None
        self.engine: pictures.Engine | None = None
        self.ask = pictures.Ask(prompt="")
        self.status = ""  # one line: what is happening now
        self.notes: list[str] = []  # the last few things said, newest last
        self.shown: Path | None = None
        self.items: list[Path] = []
        self.busy = False
        self._cancel: threading.Event | None = None
        self._want: str = ""  # a prompt waiting for the steps above
        self.reply = None  # for /image: callable(kind, *args) told what happens, inline
        self.hint = ""
        self._comfy_checked: Path | None = None
        self._player = None
        self._sink = None
        self._progress.connect(self._on_progress)
        self.term.picture_submit.connect(self.submit)
        self.term.picture_key.connect(self.key)
        cfg = self.cfg.get("pictures") or {}
        self.ask.preview = "proj" if cfg.get("preview") else "none"
        # two buttons in the glass's top-right corner, on CH6 only
        self.save_btn = QPushButton("⤓ SAVE AS…", self.term, objectName="glassButton")
        self.save_btn.setToolTip("Save a copy of the picture or video shown: Downloads to "
                                 "start with, then wherever you saved the last one. (Ctrl+S)")
        self.save_btn.clicked.connect(self.save_as)
        self.folder_btn = QPushButton("▤ FOLDER", self.term, objectName="glassButton")
        self.folder_btn.setToolTip("Open the folder where every picture and video is kept. "
                                   "(Ctrl+F)")
        self.folder_btn.clicked.connect(lambda: self._open(self.folder()))
        # 0.20.0: hand the shown picture to Phosphor Share, where it's installed. Nothing
        # is sent from here: Share opens with the file ready and the person chooses
        self.send_btn = QPushButton("SEND TO A DEVICE…", self.term, objectName="glassButton")
        self.send_btn.setToolTip("Open Phosphor Share with this picture or video ready. You "
                                 "choose the device and press Send there. (/send)")
        self.send_btn.clicked.connect(self.send_shown)
        self._share_here = None  # looked up when CH6 first shows
        for b in (self.save_btn, self.folder_btn, self.send_btn):
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.NoFocus)  # typing stays on the CRT's command line
            b.hide()
        self.term.installEventFilter(self)
        self.term.channel_changed.connect(lambda _n: self._place_buttons())

    def eventFilter(self, obj, event) -> bool:  # noqa: N802  (Qt's name)
        from PySide6.QtCore import QEvent
        if obj is self.term and event.type() == QEvent.Resize:
            self._place_buttons()
        return False

    def _place_buttons(self) -> None:
        on = self.term.channel == "pictures"
        area = self.term.picture_rect()
        x = int(area.right())
        if on and self._share_here is None:
            from .. import apps
            self._share_here = apps.share_installed()
        for b in (self.folder_btn, self.save_btn, self.send_btn):
            shown = on and (b is not self.send_btn or bool(self._share_here))
            if shown:
                b.adjustSize()
                x -= b.width()
                b.move(x, int(area.top()) + 2)
                x -= 6
            b.setVisible(shown)
            b.raise_()
        self.save_btn.setEnabled(self.shown is not None and self.shown.exists())

    def send_shown(self) -> bool:
        """Hand the shown picture or video to Phosphor Share (which sends nothing by
        itself). True when Share was opened."""
        from .. import apps
        src = self.shown
        if src is None or not src.exists():
            self.say("Nothing to send: draw something, or ← → to show one.")
            return False
        try:
            apps.hand_to_share([src])
        except apps.AppError as exc:
            self.say(f"Could not hand it to Phosphor Share: {exc}.")
            return False
        self.say(f"Phosphor Share is open with {src.name} ready. Choose the device and press "
                 "Send there; nothing has been sent yet.")
        return True

    def save_as(self) -> Path | None:
        """A copy of the shown picture or video (and its settings file) where you choose."""
        import shutil

        from . import card as card_mod
        src = self.shown
        if src is None or not src.exists():
            self.say("Nothing to save: draw something, or ← → to show one.")
            return None
        start = str(card_mod.card_dir() / src.name)
        target = self.ask_save_path(start, src.suffix)
        if not target:
            return None
        dest = Path(target)
        if dest.suffix.lower() != src.suffix.lower():
            dest = dest.with_name(dest.name + src.suffix)
        try:
            shutil.copy2(src, dest)
            side = src.with_suffix(src.suffix + ".json")
            if side.exists():
                shutil.copy2(side, dest.with_suffix(dest.suffix + ".json"))
        except OSError as exc:
            self.say(f"Could not save it: {exc}")
            return None
        card_mod.remember_dir(dest.parent)
        self.say(f"Saved a copy to {dest}.")
        return dest

    def ask_save_path(self, start: str, suffix: str) -> str:
        """The save dialog (tests replace this)."""
        from PySide6.QtWidgets import QFileDialog
        kind = "Video" if suffix.lower() in pictures.VIDEO else "Picture"
        got, _ = QFileDialog.getSaveFileName(self.win, f"Save {kind.lower()} as", start,
                                             f"{kind} (*{suffix})")
        return got

    # ------------------------------------------------------------ helpers
    @property
    def cfg(self) -> dict:
        return self.win.cfg

    def folder(self) -> Path:
        return images.folder(self.cfg)

    def model_folders(self) -> list[Path]:
        try:
            return models.model_folders(self.cfg)
        except Exception:
            return [llamacpp.DEFAULT_FOLDER]

    def ask_yes(self, title: str, text: str) -> bool:
        """A yes/no question (tests replace this)."""
        box = QMessageBox(QMessageBox.Question, title, text,
                          QMessageBox.Yes | QMessageBox.No, self.win)
        box.setDefaultButton(QMessageBox.Yes)
        return box.exec() == QMessageBox.Yes

    def say(self, text: str) -> None:
        self.notes.append(text)
        del self.notes[:-6]
        self.refresh()
        if self.reply is not None:  # a picture asked for in the chat: say it there too
            self.reply("note", text)

    def set_status(self, text: str) -> None:
        self.status = text
        self.term.set_picture_status(text)

    def refresh(self) -> None:
        if self.term.channel == "pictures":
            self.term.refresh_page("pictures")

    def picture_models(self) -> list:
        """Picture and video models in your folders (from the last scan)."""
        out = []
        for p in self.win.known_profiles():
            if p.is_folder and p.not_chat and pictures.family_of(
                    p.arch, p.path, getattr(p, "family_hint", "")):
                out.append(p)
        return out

    # ------------------------------------------------------------ the page
    def render(self, cols: int, rows: int) -> str:
        text_rows = min(rows, PIC_TEXT_ROWS) - 1  # the last row is the command line
        top = rows - text_rows - 1
        lines: list[str] = []
        if self.term.picture is None:
            lines = self._guide(cols)[:max(0, top)]
        lines += [""] * (top - len(lines))
        lines += self._info(cols)[-text_rows:] if text_rows > 0 else []
        while len(lines) < rows - 1:
            lines.insert(top, "")
        return "\x1b[2J\x1b[H" + "\n".join(ln[:cols] for ln in lines[:rows - 1])

    def _guide(self, cols: int) -> list[str]:
        out = ["CH6 PICTURES / VIDEO", ""]
        found = self.picture_models()
        if not self.win.models_scanned():
            out.append("Looking through your models folders...")
        elif not found:
            out += ["No picture or video models in your folders yet.",
                    "Phosphor runs Z-Image, Qwen Image (2.1 too) and Wan 2.2 TI2V 5B",
                    "as .gguf files with stable-diffusion.cpp. Drop one in your models folder."]
        else:
            out.append("Picture models in your folders (/model N picks one):")
            for i, p in enumerate(found, 1):
                fam = pictures.family_of(p.arch, p.path, getattr(p, "family_hint", ""))
                here = "●" if self.model and str(self.model) == p.path else " "
                out.append(f" {here}{i:2}  {Path(p.path).stem}  ({fam.title}, {p.size_gb:.1f} GB"
                           + ("" if fam.tested else ", untested") + ")")
                out.append(f"       {fam.does}")
        out += [""] + HELP.splitlines()
        return out

    def _info(self, cols: int) -> list[str]:
        out = []
        if self.shown is not None:
            s = pictures.settings_of(self.shown)
            pos = (f"{self.items.index(self.shown) + 1}/{len(self.items)}  "
                   if self.shown in self.items else "")
            out.append(f"{pos}{self.shown.name}")
            if s:
                bits = [s.get("model", ""), f"{s.get('width')}×{s.get('height')}",
                        f"{s.get('steps')} steps", f"cfg {s.get('cfg')}", f"seed {s.get('seed')}"]
                if s.get("frames"):
                    bits.append(f"{s['frames']} frames at {s.get('fps')} fps, {s.get('codec', '')}")
                if s.get("seconds"):
                    bits.append(f"{s['seconds']} s")
                out.append(" · ".join(str(b) for b in bits if b))
                out.append(f"“{s.get('prompt', '')}”")
        if self.model is not None and self.plan is not None:
            fam = self.plan.family
            run = "running" if self.engine is not None and self.engine.running() else "stopped"
            d = fam.defaults
            out.append(f"model: {self.model.stem} ({fam.title}) · engine {run} · "
                       f"{self.ask.width or d.get('width')}×{self.ask.height or d.get('height')}"
                       f" · {self.ask.steps or d.get('steps')} steps")
        out += self.notes[-3:]
        return out

    # ------------------------------------------------------------ choosing a model
    def open_model(self, path: str, arch: str, hint: str = "", show: bool = True) -> None:
        """Make this picture model the one Enter draws with, and show CH6 (show=False: the
        Simple view's picture menu chooses it without leaving the chat)."""
        new = Path(path)
        if self.engine is not None and self.model != new:
            self.stop_engine()
        self.model, self.arch, self.hint = new, arch, hint
        self.plan = pictures.plan_for(new, arch, self.model_folders(), hint)
        if show:
            self.term.show_channel("pictures")
        if self.plan is None:
            self.say(f"{new.name}: Phosphor doesn't know how to run this kind of picture model.")
            return
        fam = self.plan.family
        note = (f"{fam.title} ({fam.does}): {new.name}. Type what "
                f"{'happens' if fam.kind == 'video' else 'to draw'} and press Enter.")
        if self.plan.missing:
            note += f" It still needs {len(self.plan.missing)} file(s); Enter offers them."
        if fam.note:
            note += f" ({fam.note})"
        self.say(note)

    # ------------------------------------------------------------ typing
    def submit(self, line: str) -> None:
        if line.startswith("/"):
            self.command(line)
            return
        self.draw(line)

    def command(self, line: str) -> None:
        word, _, rest = line[1:].partition(" ")
        word, rest = word.lower(), rest.strip()
        try:
            if word == "help":
                self.notes = HELP.splitlines()[-6:]
                self.refresh()
            elif word == "model":
                found = self.picture_models()
                n = int(rest) - 1
                if not 0 <= n < len(found):
                    raise ValueError(f"there are {len(found)} picture models")
                self.open_model(found[n].path, found[n].arch,
                                getattr(found[n], "family_hint", ""))
            elif word == "size":
                w, h = (int(x) for x in rest.lower().replace("×", "x").split("x"))
                if not (64 <= w <= 4096 and 64 <= h <= 4096):
                    raise ValueError("64 to 4096 each")
                self.ask.width, self.ask.height = w // 64 * 64, h // 64 * 64
                self.say(f"Size {self.ask.width}×{self.ask.height}.")
            elif word == "steps":
                self.ask.steps = max(1, min(200, int(rest)))
                self.say(f"{self.ask.steps} steps.")
            elif word == "cfg":
                self.ask.cfg = max(0.0, min(30.0, float(rest)))
                self.say(f"cfg {self.ask.cfg}.")
            elif word == "seed":
                self.ask.seed = -1 if rest in ("", "random") else int(rest)
                self.say("A new seed each time." if self.ask.seed < 0 else f"Seed {self.ask.seed}.")
            elif word == "neg":
                self.ask.negative = rest
                self.say(f"Keeping out: {rest}." if rest else "Nothing kept out.")
            elif word == "frames":
                self.ask.frames = max(1, min(241, int(rest)))
                self.say(f"{self.ask.frames} frames.")
            elif word == "fps":
                self.ask.fps = max(1, min(60, int(rest)))
                self.say(f"{self.ask.fps} frames a second.")
            elif word == "preview":
                self.ask.preview = "proj" if rest in ("on", "") else "none"
                self.say("Preview while drawing: " + ("on." if self.ask.preview != "none"
                                                      else "off."))
            elif word == "stop":
                self.stop_engine()
                self.say("The picture engine is stopped; its memory is free.")
            elif word == "folder":
                self._open(self.folder())
            elif word == "parts":
                if self.plan is None:
                    raise ValueError("pick a picture model first (/model N)")
                self.notes = (self.plan.missing_text() or "Every part is here.").splitlines()
                for p in self.plan.missing:
                    if p.gated:
                        self.notes.append(f"  {p.page}/blob/main/{p.filename}")
                self.refresh()
            else:
                self.say(f"/{word}: not a CH6 command. /help lists them.")
        except ValueError as exc:
            self.say(f"/{word} {rest}: {exc}")

    def key(self, key: int, mods: int) -> None:
        ctrl = bool(mods & Qt.ControlModifier.value)
        if key == Qt.Key_Escape.value:
            self.cancel()
        elif key == Qt.Key_Left.value:
            self.browse(-1)
        elif key == Qt.Key_Right.value:
            self.browse(1)
        elif key == Qt.Key_Delete.value:
            self.delete_shown()
        elif key == Qt.Key_F5.value:
            s = pictures.settings_of(self.shown) if self.shown else {}
            if s.get("prompt"):
                self.ask.seed = -1
                self.draw(s["prompt"])
        elif ctrl and key == Qt.Key_O.value and self.shown is not None:
            self._open(self.shown)
        elif ctrl and key == Qt.Key_F.value:
            self._open(self.folder())
        elif ctrl and key == Qt.Key_S.value:
            self.save_as()

    @staticmethod
    def _open(path: Path) -> None:
        oscompat.open_path(path)

    # ------------------------------------------------------------ the gallery
    def shown_channel(self) -> None:
        """CH6 came up: list the folder; show the newest if nothing is shown."""
        self.items = pictures.gallery(self.folder())
        if self.shown is None and self.items:
            self.show(self.items[0])
        elif self.shown is not None and self._player is not None:
            self._player.play()
        self.refresh()

    def hidden_channel(self) -> None:
        if self._player is not None:
            self._player.pause()

    def browse(self, step: int) -> None:
        self.items = pictures.gallery(self.folder())
        if not self.items:
            self.say("Nothing in the pictures folder yet.")
            return
        i = self.items.index(self.shown) if self.shown in self.items else -step
        self.show(self.items[(i + step) % len(self.items)])

    def show(self, path: Path) -> None:
        self._stop_video()
        self.shown = path
        self.save_btn.setEnabled(True)
        if path.suffix.lower() in pictures.VIDEO:
            self._play(path)
        else:
            img = QImage(str(path))
            self.term.set_picture(None if img.isNull() else img)
        self.refresh()

    def _play(self, path: Path) -> None:
        try:
            from PySide6.QtMultimedia import QMediaPlayer, QVideoSink
        except ImportError:
            self.term.set_picture(None)
            self.say("Qt Multimedia is missing, so videos can't play here (Ctrl+O opens it).")
            return
        self._player = QMediaPlayer(self)
        self._sink = QVideoSink(self)
        self._sink.videoFrameChanged.connect(
            lambda frame: self.term.set_picture(frame.toImage()) if frame.isValid() else None)
        self._player.setVideoSink(self._sink)
        self._player.setLoops(QMediaPlayer.Infinite)
        self._player.setSource(QUrl.fromLocalFile(str(path)))
        if self.term.channel == "pictures":
            self._player.play()

    def _stop_video(self) -> None:
        if self._player is not None:
            self._player.stop()
            self._player.deleteLater()
            self._player = None
            self._sink = None

    def delete_shown(self) -> None:
        if self.shown is None:
            return
        gone = self.shown
        if not self.ask_yes("Delete", f"Move {gone.name} to the trash?"):
            return
        self._stop_video()
        pictures.delete(gone)
        self.items = pictures.gallery(self.folder())
        self.shown = None
        self.term.set_picture(None)
        if self.items:
            self.show(self.items[0])
        self.say(f"Deleted {gone.name}.")

    # ------------------------------------------------------------ drawing
    def _idle(self) -> None:
        """A picture drawn from CH6 itself is done: a picture asked for in the chat while
        it was drawing waits in the window's queue, and goes now."""
        later = getattr(self.win, "_draw_queued_picture", None)
        if later is not None and getattr(self.win, "_queued_pictures", None):
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, later)

    def draw(self, prompt: str, reply=None) -> None:
        """Draw `prompt` with the picture model chosen. reply (from /image): told each
        note and, at the end, ("media", path, seconds), so the chat shows the picture."""
        if self.busy:
            # checked before taking the new reply: the picture being drawn keeps its own
            # (a second /image used to take over the first one's "done")
            if reply is not None:
                reply("note", "Still drawing the last picture; Esc or HUSH stops it.")
            else:
                self.say("Still busy; Esc or HUSH stops it.")
            return
        self.reply = reply
        if self.model is None or self.plan is None:
            found = self.picture_models()
            if len(found) == 1:
                # asked for from the chat: choose it without leaving the chat's screen
                self.open_model(found[0].path, found[0].arch,
                                getattr(found[0], "family_hint", ""), show=reply is None)
            else:
                self.say("Pick a picture model first: /model N (the list shows with nothing "
                         "on the screen), or double-click one in MODEL.")
                self.term.set_picture(None)
                self.shown = None
                self.refresh()
                return
            if self.plan is None:
                return
        self._want = prompt
        self._go()

    def _go(self) -> None:
        """Do the next thing the waiting prompt needs (see the module docstring)."""
        if not self._want or self.plan is None:
            return
        exe = pictures.server_binary(self.cfg)
        if exe is None:
            self._offer_engine()
            return
        if self._comfy_checked != self.model:
            self._comfy_checked = self.model
            if pictures.comfy_folded(self.model):
                self._offer_unfold()
                return
        if self.plan.missing:
            self._offer_parts()
            return
        if self.engine is None or not self.engine.running():
            if self._chat_holds_card():
                self.say("Unloading the chat model to make room on the card "
                         "(MODEL or ↻ RELOAD brings it back).")
                self.win.unload_model(then=lambda _name: self._start_engine(exe))
                return
            self._start_engine(exe)
            return
        self._run_job()

    def _chat_holds_card(self) -> bool:
        if not bool((self.cfg.get("pictures") or {}).get("free_chat", True)):
            return False
        srv = llamacpp.current
        if srv is not None and getattr(srv, "running", False):
            return True
        prof = self.win.engine.profile
        return bool(prof is not None and prof.kind == "strata"
                    and getattr(self.win, "_server_model", None))

    def _offer_engine(self) -> None:
        if pictures.engine_refused():
            self._want = ""
            self.say(pictures.engine_refused())
            return
        name, size, _sha = pictures.SDCPP_ASSETS["vulkan"]
        text = ("Pictures need stable-diffusion.cpp (MIT licence), which isn't installed.\n\n"
                f"Download {name}\n({size / 1e6:.0f} MB, release {pictures.SDCPP_TAG}, from "
                f"{pictures.SDCPP_PAGE}) into {pictures.engines_root()}?\n\n"
                "It is checked against its SHA-256 before it is unpacked; its licence files "
                "are kept beside it.")
        if not self.ask_yes("Picture engine", text):
            self._want = ""
            self.say("Not downloaded. Enter asks again.")
            return
        self._background("Installing stable-diffusion.cpp", lambda prog, cancel:
                         pictures.install_engine("vulkan", prog, cancel),
                         self._engine_installed)

    def _engine_installed(self, exe) -> None:
        missing = pictures.missing_libraries(Path(exe))
        if missing:
            self._want = ""
            self.say(f"stable-diffusion.cpp is installed but needs {', '.join(missing)}: "
                     f"{pictures.install_missing_hint(missing)}")
            return
        self.say("stable-diffusion.cpp is installed.")
        self._go()

    def _offer_unfold(self) -> None:
        model = self.model
        n = pictures.comfy_folded(model)
        backup = pictures.comfy_backup_path(model)
        text = (f"{model.name} was packed for ComfyUI: {n} of its tensors are stored flat, "
                "with their real shape in notes only ComfyUI reads, so stable-diffusion.cpp "
                "would refuse it.\n\n"
                "Phosphor can write the real shapes into the file's header: only its first "
                "few kilobytes change, the weights don't, and ComfyUI still reads it after.\n\n"
                f"The original header is kept as {backup.name} beside it. To undo:\n"
                f"dd if=\"{backup}\" of=\"{model}\" conv=notrunc\n\nFix the header now?")
        if not self.ask_yes("Packed for ComfyUI", text):
            self._want = ""
            self._comfy_checked = None
            self.say("Header left as it is; stable-diffusion.cpp can't load it like that.")
            return
        if not os.access(model, os.W_OK):
            self._want = ""
            self._comfy_checked = None
            self.say(f"Phosphor can't write to {model.name}. As yourself: "
                     f"chmod u+w \"{model}\" (or copy it into your models folder).")
            return
        self._background("Fixing the header", lambda prog, cancel:
                         pictures.unfold_comfy(model, backup), self._unfolded)

    def _unfolded(self, n) -> None:
        self.say(f"Header fixed: {n} tensors have their real shape (backup: "
                 f"{pictures.comfy_backup_path(self.model).name}).")
        self._go()

    def _offer_parts(self) -> None:
        plan = self.plan
        gated = [p for p in plan.missing if p.gated]
        if gated:
            # Hugging Face wants an account for these, and Phosphor never signs in for you
            self._want = ""
            lines = [f"{plan.family.title} needs files Hugging Face only hands out after a "
                     "free sign-in and accepting their licence. Sign in, download these, and "
                     "put them in any of your models folders (names unchanged): Phosphor "
                     "finds them by name.", ""]
            for p in gated:
                lines.append(f"{p.local_name}  ({p.size_mb / 1000:.1f} GB, {p.license})")
                lines.append(f"  {p.page}/blob/main/{p.filename}")
            box = QMessageBox(QMessageBox.Information, f"{plan.family.title}: files to fetch",
                              "\n".join(lines), QMessageBox.Ok, self.win)
            box.setTextInteractionFlags(Qt.TextSelectableByMouse)
            if not getattr(self, "_quiet", False):
                box.exec()
            self.say(f"{plan.family.title} still needs: "
                     + ", ".join(p.local_name for p in gated) + " (sign-in files; see the "
                     "list, or /parts).")
            return
        lines = [plan.missing_text(), "",
                 f"They go in {pictures.parts_folder(self.model_folders())} and are checked "
                 "against Hugging Face's SHA-256. Download them now?"]
        if any(not p.open_licence for p in plan.missing):
            lines.insert(1, "\nNote: a file marked with a research licence may not be used "
                            "commercially.")
        if not self.ask_yes(f"{plan.family.title} needs more files", "\n".join(lines)):
            self._want = ""
            self.say("Not downloaded. Or put your own copies in your models folder: "
                     "Phosphor finds them by name.")
            return
        parts = list(plan.missing)
        folders = self.model_folders()

        def fetch(prog, cancel):
            for i, part in enumerate(parts, 1):
                pictures.download_part(
                    part, folders, cancel=cancel,
                    progress=lambda d, t, i=i, part=part: prog(
                        d, t, f"{i}/{len(parts)} {part.local_name}"))
            return True
        self._background("Downloading", fetch, lambda _ok: self._parts_done())

    def _parts_done(self) -> None:
        self.plan = pictures.plan_for(self.model, self.arch, self.model_folders(), self.hint)
        if self.plan is not None and self.plan.missing:
            self._want = ""
            self.say("Some files are still missing after the download; Enter tries again.")
            return
        self.say("Everything it needs is here.")
        self._go()

    def _start_engine(self, exe: Path) -> None:
        plan = self.plan
        gpus = getattr(self.win.hw, "gpus", []) or []
        env = cards.program_env(gpus, vulkan_ids=llamacpp.vulkan_numbers(gpus))
        threads = int(getattr(self.win.hw, "physical_cores", 0) or 0)
        port = int((self.cfg.get("pictures") or {}).get("port") or pictures.DEFAULT_PORT)

        def start(prog, cancel):
            devices = pictures.list_devices(exe, env=_merged(env))
            device, why = pictures.pick_device(devices, gpus)
            eng = pictures.Engine(exe, plan, port=port, env=env, device=device,
                                  threads=threads)
            prog(0, 0, f"loading {plan.model.name} on {why}")
            eng.start(cancel=cancel)
            return eng, why

        def started(result) -> None:
            self.engine, why = result
            self.say(f"Picture engine ready on {why}.")
            self._go()
        self._background("Starting the picture engine", start, started)

    def _run_job(self) -> None:
        eng = self.engine
        ask = pictures.Ask(**{**self.ask.__dict__, "prompt": self._want})
        if ask.seed < 0:
            ask.seed = random.randint(0, 2**31 - 1)
        self._want = ""
        where = self.folder()
        kind = "video" if self.plan.family.kind == "video" else "picture"

        def job(prog, cancel):
            return pictures.run(eng, ask, where, cancel=cancel,
                                progress=lambda st: self._progress.emit(st))

        def done(res) -> None:
            self.items = pictures.gallery(self.folder())
            self.show(res.path)
            reply, self.reply = self.reply, None
            self.say(f"Done in {res.seconds:.0f} s: {res.path.name}")
            if reply is not None:
                reply("media", res.path, res.seconds)
            else:
                self._idle()
        self._background(f"Drawing a {kind}", job, done)

    def _on_progress(self, st) -> None:
        if not isinstance(st, dict):
            return
        pr = st.get("progress") or {}
        stage = pr.get("stage") or st.get("status") or ""
        if pr.get("total"):
            self.set_status(f"{stage} {pr.get('completed', 0)}/{pr['total']}")
        elif stage:
            self.set_status(str(stage))
        pv = (st.get("preview") or {}).get("b64_json")
        if pv:
            import base64
            img = QImage.fromData(base64.b64decode(pv))
            if not img.isNull():
                self._stop_video()
                self.term.set_picture(img)

    # ------------------------------------------------------------ background work
    def _background(self, what: str, work, done) -> None:
        """Run work(progress, cancel) off the GUI thread; done(result) back on it."""
        self.busy = True
        cancel = threading.Event()
        self._cancel = cancel
        self.set_status(what.lower() + "...")

        def prog(d, t, label=""):
            text = label or what.lower()
            if t:
                text += f" {d * 100 // max(1, t)}%"
            self._progress.emit({"status": text})

        def finish(result) -> None:
            self.busy = False
            self._cancel = None
            self.set_status("")
            if isinstance(result, Exception):
                self._want = ""
                msg = str(result) or type(result).__name__
                self.say("Stopped." if msg == "stopped" else f"{what} failed: {msg}")
                reply, self.reply = self.reply, None
                if reply is not None:
                    reply("failed", msg)
                else:
                    self._idle()
                return
            done(result)
        self.win.run_bg(lambda: work(prog, cancel), finish)

    def cancel(self) -> bool:
        """HUSH or Esc: stop what is running. True if something was."""
        if self._cancel is not None:
            self._cancel.set()
            self._want = ""
            return True
        return False

    def stop_engine(self) -> None:
        eng, self.engine = self.engine, None
        if eng is not None:
            eng.stop()

    def shutdown(self) -> None:
        self.cancel()
        self._stop_video()
        self.stop_engine()


def _merged(env: dict) -> dict | None:
    if not env:
        return None
    import os
    out = dict(os.environ)
    out.update(env)
    return out

