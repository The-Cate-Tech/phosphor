# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""CHARACTER: the library of character cards, and the card being edited.

Left, every card in the library. Right, the card: who the model plays, how they talk,
the world and the scene, who you are in it, and the story so far. The cards are Markdown
files (story.py), so they can be edited here or in any text editor."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
                               QSplitter, QVBoxLayout, QWidget)

from .. import story

HINTS = {
    "who": "Who they are, in a few sentences: age, work, history, what shaped them.",
    "voice": "How they talk: rhythm, words they use, words they never use. A sample line "
             "or two helps more than any description.",
    "wants": "What they want, now and underneath.",
    "never": "What they would never do or say. Models keep to limits well.",
    "world": "The world: place, time, rules (magic, technology, politics), the mood.",
    "scene": "Where the story starts, or where it is now: place, time, who is there.",
    "you": "Who you are in the story (role-play), or what you want as the writer.",
    "opening": "Optional: the character's first line, shown when a new story starts.",
    "memory": "The story so far: events, what each character knows, open threads. "
              "Kept with the card; UPDATE asks the model to write it for you.",
}


class CharacterDialog(QDialog):
    def __init__(self, win) -> None:
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Characters")
        self.resize(980, 720)
        self.card: story.Card | None = None
        self.dirty = False

        split = QSplitter(self)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(QLabel("LIBRARY"))
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._picked)
        lv.addWidget(self.list, 1)
        row = QHBoxLayout()
        for label, fn, tip in (("+ NEW", self._new, "A new, empty card"),
                               ("IMPORT…", self._import, "A card or a story (.md) from a file"),
                               ("DELETE", self._delete, "Remove this card from the library")):
            b = QPushButton(label)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            row.addWidget(b)
        lv.addLayout(row)
        split.addWidget(left)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        self.name = QLineEdit()
        self.mode = QComboBox()
        for key, label in story.MODES.items():
            self.mode.addItem(label.capitalize(), key)
        self.mode.setToolTip("Role-play: it plays the character and never writes your part. "
                             "Co-write: prose, you direct. Screenplay: script format, you direct.")
        self.you_name = QLineEdit(placeholderText="the name you play (empty: you're the writer)")
        form.addRow("Name", self.name)
        form.addRow("Mode", self.mode)
        form.addRow("You play", self.you_name)
        rv.addLayout(form)
        boxes = QWidget(objectName="panel")  # transparent: the look shows through
        bv = QVBoxLayout(boxes)
        bv.setContentsMargins(0, 0, 0, 0)
        self.boxes: dict[str, QPlainTextEdit] = {}
        for field, heading in story.SECTIONS:
            bv.addWidget(QLabel(heading.upper(), objectName="cardHeading"))
            box = QPlainTextEdit(placeholderText=HINTS[field], objectName="cardText")
            box.setMinimumHeight(120 if field == "memory" else 70)
            box.textChanged.connect(self._changed)
            self.boxes[field] = box
            bv.addWidget(box)
        scroll = QScrollArea(objectName="panelScroll")
        scroll.setWidgetResizable(True)
        scroll.setWidget(boxes)
        rv.addWidget(scroll, 1)
        for w in (self.name, self.you_name):
            w.textChanged.connect(self._changed)
        self.mode.currentIndexChanged.connect(self._changed)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        rv.addWidget(self.status)
        acts = QHBoxLayout()
        self.save_btn = QPushButton("SAVE")
        self.save_btn.clicked.connect(self._save)
        self.use_btn = QPushButton("▶ USE IN THIS CHAT", objectName="accent")
        self.use_btn.setToolTip("Save the card and talk with it now. The conversation so far "
                                "is kept; NEW STORY starts clean.")
        self.use_btn.clicked.connect(lambda: self._use(new=False))
        self.new_story_btn = QPushButton("NEW STORY")
        self.new_story_btn.setToolTip("Save, forget the conversation, and start from the scene.")
        self.new_story_btn.clicked.connect(lambda: self._use(new=True))
        self.remember_btn = QPushButton("UPDATE THE STORY SO FAR")
        self.remember_btn.setToolTip("Ask the model to write what has happened into the "
                                     "story so far (you can edit it after).")
        self.remember_btn.clicked.connect(self._remember)
        self.handoff_btn = QPushButton("SAVE THE STORY…")
        self.handoff_btn.setToolTip("One Markdown file: this card, the story so far and the "
                                    "whole conversation. Readable anywhere; IMPORT loads it back. "
                                    "Or the script as a Fountain screenplay.")
        self.handoff_btn.clicked.connect(self._save_story)
        self.off_btn = QPushButton("PUT AWAY")
        self.off_btn.setToolTip("Back to the model's own personality (the conversation stays).")
        self.off_btn.clicked.connect(self._off)
        for b in (self.save_btn, self.use_btn, self.new_story_btn, self.remember_btn,
                  self.handoff_btn, self.off_btn):
            acts.addWidget(b)
        rv.addLayout(acts)
        split.addWidget(right)
        split.setSizes([260, 720])
        lay = QVBoxLayout(self)
        lay.addWidget(split)
        self.reload(select=win.character.slug if win.character else None)
        self._buttons()

    # ------------------------------------------------------------ the library
    def reload(self, select: str | None = None) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for card in story.library():
            it = QListWidgetItem(card.name + ("   ◀ in use" if self.win.character
                                              and self.win.character.slug == card.slug else ""))
            it.setData(256, card.slug)
            self.list.addItem(it)
            if card.slug == select:
                self.list.setCurrentItem(it)
        self.list.blockSignals(False)
        cur = self.list.currentItem()
        if cur is not None:
            self._show(story.find(cur.data(256)))
        elif self.win.character is not None:
            self._show(self.win.character)
        elif self.list.count():
            self.list.setCurrentRow(0)
        else:
            self._new()

    def _picked(self, item, _prev=None) -> None:
        if item is None or not self._leave_ok():
            return
        card = story.find(item.data(256))
        if card is not None:
            if self.win.character is not None and self.win.character.slug == card.slug:
                card = self.win.character  # the one in use: its memory may be newer
            self._show(card)

    def _show(self, card: story.Card | None) -> None:
        card = card or story.Card()
        self.card = card
        for w in (self.name, self.you_name, self.mode, *self.boxes.values()):
            w.blockSignals(True)
        self.name.setText(card.name)
        self.you_name.setText(card.you_name)
        self.mode.setCurrentIndex(max(0, self.mode.findData(card.mode)))
        for field, box in self.boxes.items():
            box.setPlainText(getattr(card, field))
        for w in (self.name, self.you_name, self.mode, *self.boxes.values()):
            w.blockSignals(False)
        self.dirty = False
        self._buttons()

    def _form(self) -> story.Card:
        card = story.Card(name=self.name.text().strip() or "New character",
                          mode=self.mode.currentData(), you_name=self.you_name.text().strip())
        for field, box in self.boxes.items():
            setattr(card, field, box.toPlainText().strip())
        return card

    def _changed(self, *_a) -> None:
        self.dirty = True
        self._buttons()

    def _buttons(self) -> None:
        active = self.win.character is not None
        self.remember_btn.setEnabled(active and bool(self.win.engine.history))
        self.handoff_btn.setEnabled(active)
        self.off_btn.setEnabled(active)
        self.save_btn.setText("SAVE *" if self.dirty else "SAVE")
        if active:
            self.status.setText(f"In use: {self.win.character.name} "
                                f"({story.MODES[self.win.character.mode]}).")
        else:
            self.status.setText("No character in use: the model is itself.")

    def _leave_ok(self) -> bool:
        if not self.dirty:
            return True
        r = QMessageBox.question(self, "Characters", "Save the changes to this card first?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Cancel:
            return False
        if r == QMessageBox.Save:
            self._save()
        return True

    def _new(self) -> None:
        if not self._leave_ok():
            return
        self.list.clearSelection()
        self._show(story.Card())
        self.name.setFocus()
        self.name.selectAll()

    def _save(self) -> story.Card:
        card = self._form()
        old = self.card
        story.save(card)
        if old is not None and old.slug != card.slug and old.name != story.Card.name:
            story.delete(old)  # renamed: the file follows the name
        if self.win.character is not None and old is not None \
                and self.win.character.slug == old.slug:
            self.win.use_character(card, say=False, opening=False)  # edits take effect now
        self.card = card
        self.dirty = False
        self.reload(select=card.slug)
        return card

    def _delete(self) -> None:
        if self.card is None:
            return
        if QMessageBox.question(self, "Characters", f"Delete {self.card.name} from the "
                                "library? (Saved stories are kept.)") != QMessageBox.Yes:
            return
        if self.win.character is not None and self.win.character.slug == self.card.slug:
            self.win.clear_character()
        story.delete(self.card)
        self.dirty = False
        self.reload()

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Load a character or a story",
                                              str(self.win.stories_dir()),
                                              "Markdown (*.md *.markdown *.txt)")
        if not path:
            return
        try:
            card, transcript = story.parse(Path(path).read_text(errors="replace"))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Characters", f"Couldn't read it: {exc}")
            return
        story.save(card)
        if transcript:
            if QMessageBox.question(
                    self, "Characters", f"This is a story with {len(transcript)} messages. "
                    "Continue it now? (The conversation on screen is replaced.)") == QMessageBox.Yes:
                self.win.load_story(Path(path))
        self.reload(select=card.slug)

    # ------------------------------------------------------------ in the chat
    def _use(self, new: bool) -> None:
        card = self._save()
        if new:
            self.win.engine.clear_history()
            self.win.term.clear_chat_screen()
            self.win.simple.clear()
        self.win.use_character(card, opening=new or not self.win.engine.history)
        self._buttons()
        self.reload(select=card.slug)

    def _off(self) -> None:
        self.win.clear_character()
        self._buttons()
        self.reload(select=self.card.slug if self.card else None)

    def _remember(self) -> None:
        self.remember_btn.setEnabled(False)
        self.status.setText("Asking the model for the story so far…")

        def done(note) -> None:
            if isinstance(note, Exception) or not note:
                self.status.setText(f"No note came back ({note or 'empty'}).")
            else:
                self.boxes["memory"].setPlainText(note)
                self.status.setText("The story so far is updated: read it, fix it, SAVE.")
            self._buttons()
        self.win.remember_story(done)

    def _save_story(self) -> None:
        """The story as Markdown (the handoff, loads back), or, 0.18.3, the script as
        Fountain: a screenplay app opens it and lays it out to the industry standard."""
        card = self.win.character
        if card is None:
            return
        md, fountain = "Story, Markdown (*.md)", "Screenplay, Fountain (*.fountain)"
        first = fountain if card.mode == "screenplay" else md
        name = story.fountain_name(card) if first == fountain else story.handoff_name(card)
        path, chosen = QFileDialog.getSaveFileName(
            self, "Save the story", str(self.win.stories_dir() / name),
            ";;".join([first, md if first == fountain else fountain]), first)
        if not path:
            return
        if path.lower().endswith(".fountain") or (chosen == fountain and not path.lower().endswith(".md")):
            saved = self.win.save_screenplay(Path(path))
            self.status.setText(f"Saved: {saved}. Open it in Beat, Highland, Fade In or "
                                "WriterSolo for the formatted script and a PDF.")
        else:
            saved = self.win.save_story(Path(path))
            self.status.setText(f"Saved: {saved}")

    def done(self, r: int) -> None:  # noqa: D401  (QDialog.done)
        if self.dirty and r != 1 and not self._leave_ok():
            return
        super().done(r)

