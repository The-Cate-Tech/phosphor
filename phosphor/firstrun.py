# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""/start: the guided first run.

Seven small steps from a fresh install to a measured, understood model, each with one
sentence on why it matters and exactly what to type. Phosphor notices when a step is
done (a model appears, an answer comes back, CH3 is opened...) and says what is next,
so a newcomer is never left staring at a prompt. Progress is kept in a small file, so
the guide picks up where you left off.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import statefile
from .config import DATA_DIR

PATH = DATA_DIR / "firstrun.json"


@dataclass(frozen=True)
class Step:
    key: str
    title: str
    why: str
    how: str  # what to type or press
    event: str  # what marks it done


STEPS = [
    Step("model", "Get a model",
         "A model is the brain: one .gguf file that Phosphor's engine runs on this machine.",
         "/get downloads a small free one picked for this machine. Already have models in "
         "LM Studio or Alpaca? /import brings them over. Or drop any .gguf into your folder "
         "(/folder open).",
         "model_found"),
    Step("load", "Load it",
         "Loading copies the model into graphics memory, where it runs fastest. CH1 shows "
         "the engine's log while it happens.",
         "/model lists your models; /model 1 loads the first. (Or press MODEL and double-"
         "click one.)",
         "folder_model_ready"),
    Step("ask", "Ask it something",
         "Type a question and press Enter, or hold F9 and talk. The grey text is the model "
         "thinking; the bright text is its answer.",
         "Try: what can you help me with?",
         "answer"),
    Step("stats", "Look at the machine",
         "CH3 shows what your hardware is doing: graphics load, memory, power, and the "
         "PCIe link the card talks over.",
         "Press Alt+3 (or click CH3 STATS under the screen).",
         "stats_shown"),
    Step("experts", "See where the model lives",
         "CH4 shows where the model's bytes sit (graphics memory, system RAM, disk) and "
         "what each costs per word. This is why some models are fast and others crawl.",
         "Press Alt+4 (or click CH4 EXPERTS).",
         "experts_shown"),
    Step("bench", "Measure it",
         "A benchmark runs the same prompt the same way every time, so numbers compare "
         "across models and machines.",
         "/bench (one quick run) or /bench full (three runs, reading speed, hardware "
         "sampled).",
         "bench"),
    Step("doctor", "Ask why it is as fast as it is",
         "The doctor reads everything above and says what would make it faster, with an "
         "estimate you can check with /bench afterwards.",
         "/doctor",
         "doctor"),
]


def load(path: Path | None = None) -> dict:
    return statefile.read_json(path or PATH)


def save(state: dict, path: Path | None = None) -> None:
    statefile.save_json(path or PATH, state)


class Guide:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or PATH
        self.state = load(self.path)

    @property
    def done(self) -> set[str]:
        # only words: a damaged file, or one from another version of Phosphor, can hold
        # anything; a step this version doesn't know is kept and simply never asked for
        return set(statefile.words(self.state.get("done")))

    @property
    def active(self) -> bool:
        """Nudging is on until every step is done or the user says /start off."""
        return not self.state.get("off") and not self.finished

    @property
    def finished(self) -> bool:
        return all(s.key in self.done for s in STEPS)

    def current(self) -> Step | None:
        for s in STEPS:
            if s.key not in self.done:
                return s
        return None

    def mark(self, event: str) -> list[Step]:
        """Record that something happened; returns the steps it completed, in order.
        A step only completes when it is the current one or an earlier one, so finishing
        step 5 before step 2 still counts once you get there (done steps are kept)."""
        hit = [s for s in STEPS if s.event == event and s.key not in self.done]
        if not hit:
            return []
        order = {s.key: i for i, s in enumerate(STEPS)}
        done = sorted(self.done | {s.key for s in hit},
                      key=lambda k: (order.get(k, len(order)), k))
        self.state["done"] = done
        save(self.state, self.path)
        return hit

    def reset(self) -> None:
        self.state = {}
        save(self.state, self.path)

    def set_off(self, off: bool) -> None:
        self.state["off"] = off
        save(self.state, self.path)

    def checklist(self) -> list[str]:
        cur = self.current()
        lines = []
        for i, s in enumerate(STEPS, 1):
            mark = "✓" if s.key in self.done else ("▸" if s is cur else " ")
            lines.append(f" {mark} {i}. {s.title}")
        return lines

    def step_text(self, step: Step) -> tuple[str, str, str]:
        n = STEPS.index(step) + 1
        return (f"STEP {n} OF {len(STEPS)}: {step.title.upper()}", step.why, step.how)
