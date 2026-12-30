# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Colors, effects and the control-panel stylesheet, as switchable looks.

A look is a complete set of tokens: the panel, the CRT screen's palette, the monitor
case, the scopes, the stat card, and which effects the screen uses (scanlines, glow,
vignette). Code reads them as module attributes at paint time (theme.GREEN,
theme.CASE_TOP...), so apply() switches the whole interface live.

  crt        the original: a green phosphor tube in a wood-and-metal control panel
  modern     clean and flat, no effects, a calm dark palette: the familiar one
  glass      modern, slightly see-through, so the desktop shows behind the panel
  synthwave  80s neon: pink, purple and cyan, with glow and soft scanlines

Each token is a string QColor understands: "#RRGGBB", or "#AARRGGBB" for see-through.
"""

from __future__ import annotations

import json
import os

from PySide6.QtGui import QColor

PHOSPHOR = {
    "green": QColor("#33ff8a"),
    "amber": QColor("#ffb84a"),
}

# --------------------------------------------------------------------------- the looks
_CRT = {
    "label": "CRT",
    "about": "the original: green phosphor tube, wood-and-metal panel",
    # the screen
    "DEFAULT_FG": "#b8f5c8", "DEFAULT_BG": "#050d08",
    "ANSI": {
        "black": "#0b0f0c", "red": "#e05a4f", "green": "#3fd17a", "brown": "#d9b54a",
        "blue": "#5a8de0", "magenta": "#c66bd6", "cyan": "#4fc9c9", "white": "#c9d6cc",
        "brightblack": "#5c6b61", "brightred": "#ff7a6b", "brightgreen": "#6dffa4",
        "brightbrown": "#ffe07a", "brightyellow": "#ffe07a", "brightblue": "#86b0ff",
        "brightmagenta": "#ef95ff", "brightcyan": "#7ff5f5", "brightwhite": "#f2fff5",
        "yellow": "#d9b54a",
    },
    # the panel
    "PANEL_BG": "#15130f", "PANEL_SOLID": "#15130f", "PANEL_FACE": "#24211b",
    "PANEL_EDGE": "#3a352b", "LABEL": "#c9b98f", "AMBER": "#ffb84a", "GREEN": "#33ff8a",
    "ACCENT": "#33ff8a", "DIM": "#5f6b58", "RED": "#ff5a4a",
    "INPUT_BG": "#070b08", "INPUT_FG": "#33ff8a", "VIEW_BG": "#060a07",
    "SELECT_BG": "#1d3a2a", "DISABLED": "#5a5345", "SCROLL_BG": "#0c0b09",
    "TAB_BG": "#1a1813", "STATUS_BG": "#0d0c0a", "HOVER_FG": "#f0e2bb",
    "BTN_TOP": "#3b362c", "BTN_BOT": "#26221b", "BTN_DOWN_TOP": "#1d1a15",
    "BTN_DOWN_BOT": "#2c281f", "BTN_EDGE": "#0c0b09", "CHECK_EDGE": "#1d7a45",
    # the monitor case, its buttons and lamps
    "SHADOW": "#0b0a08", "CASE_TOP": "#4a4437", "CASE_MID": "#35302a", "CASE_BOT": "#221f1a",
    "BADGE": "#8c8068", "CH_ON": "#1b1915", "CH_OFF": "#2e2a23", "LED_OFF": "#3a352b",
    "LAMP_OFF": "#3a2a20", "RIM": "#0b0a08",
    # the scopes
    "SCOPE_BG": "#040805", "TRACE": "#33ff8a", "TRACE_CORE": "#96ffbe",
    "THINK": "#7fb8ff", "SEARCH": "#7fd8ff",
    # the transcript
    "LOG_YOU": "#ffd89a", "LOG_THOUGHT": "#6f8f76", "LOG_AI": "#c8ffd8",
    "LOG_WEB": "#7fd8ff", "LOG_WEB_DETAIL": "#9fdcf5",
    # the stat card
    "CARD_FRAME": "#14120e", "CARD_RIM": "#322e26", "CARD_GLOW": "#0a1e12",
    "CARD_DARK": "#020604", "CARD_TEXT": "#50ff8c", "CARD_DIM": "#46a064",
    "CARD_HOT": "#ffbe50", "CARD_BLOOM": "#5a288c50",
    # effects (CRT reads these from [ui] in the config instead, see fx())
    "FX": {"scanlines": True, "bloom": True, "vignette": 170, "shine": 22},
    "CASE": "crt",  # crt (bevelled case, badge), flat, glass, neon
    "BUTTONS": "hardware",  # hardware (raised, clicky), flat, neon
    "UI_FONT": '"DejaVu Sans Mono", "Noto Sans Mono", monospace',
    "PLATE_SPACING": 3,
    "TRANSLUCENT": False,
}

_MODERN = dict(_CRT)
_MODERN.update({
    "label": "MODERN",
    "about": "clean and flat, no screen effects, calm colors",
    "DEFAULT_FG": "#e3e6ec", "DEFAULT_BG": "#111318",
    "ANSI": {
        "black": "#1e2127", "red": "#e06c75", "green": "#98c379", "brown": "#e5c07b",
        "blue": "#61afef", "magenta": "#c678dd", "cyan": "#56b6c2", "white": "#d7dae0",
        "brightblack": "#7a8291", "brightred": "#ff7b86", "brightgreen": "#b5e890",
        "brightbrown": "#f0d58c", "brightyellow": "#f0d58c", "brightblue": "#8cc4ff",
        "brightmagenta": "#d99bec", "brightcyan": "#86d9e2", "brightwhite": "#ffffff",
        "yellow": "#e5c07b",
    },
    "PANEL_BG": "#0d0f13", "PANEL_SOLID": "#0d0f13", "PANEL_FACE": "#171a21",
    "PANEL_EDGE": "#262b35", "LABEL": "#c4c9d4", "AMBER": "#f2b25c", "GREEN": "#4ade80",
    "ACCENT": "#8ab4ff", "DIM": "#737b8a", "RED": "#f26b6b",
    "INPUT_BG": "#14171d", "INPUT_FG": "#e3e6ec", "VIEW_BG": "#111318",
    "SELECT_BG": "#24314a", "DISABLED": "#4b515d", "SCROLL_BG": "#0d0f13",
    "TAB_BG": "#14171d", "STATUS_BG": "#0b0d10", "HOVER_FG": "#ffffff",
    "BTN_TOP": "#1b1f27", "BTN_BOT": "#1b1f27", "BTN_DOWN_TOP": "#24314a",
    "BTN_DOWN_BOT": "#24314a", "BTN_EDGE": "#2a303b", "CHECK_EDGE": "#8ab4ff",
    "SHADOW": "#07080a", "CASE_TOP": "#15181e", "CASE_MID": "#15181e", "CASE_BOT": "#15181e",
    "BADGE": "#4b515d", "CH_ON": "#24314a", "CH_OFF": "#1b1f27", "LED_OFF": "#2c313c",
    "LAMP_OFF": "#2c313c", "RIM": "#262b35",
    "SCOPE_BG": "#0f1116", "TRACE": "#8ab4ff", "TRACE_CORE": "#d6e4ff",
    "THINK": "#8ab4ff", "SEARCH": "#56b6c2",
    "LOG_YOU": "#f2c98a", "LOG_THOUGHT": "#7a8291", "LOG_AI": "#e3e6ec",
    "LOG_WEB": "#56b6c2", "LOG_WEB_DETAIL": "#9cc9d0",
    "CARD_FRAME": "#0b0d10", "CARD_RIM": "#262b35", "CARD_GLOW": "#161a22",
    "CARD_DARK": "#0f1116", "CARD_TEXT": "#f2f4f8", "CARD_DIM": "#8a92a2",
    "CARD_HOT": "#8ab4ff", "CARD_BLOOM": "#00000000",
    "FX": {"scanlines": False, "bloom": False, "vignette": 0, "shine": 0},
    "CASE": "flat", "BUTTONS": "flat",
    "UI_FONT": '"Inter", "Noto Sans", "Cantarell", "DejaVu Sans", sans-serif',
    "PLATE_SPACING": 1,
})

_GLASS = dict(_MODERN)
_GLASS.update({
    "label": "GLASS",
    "about": "modern and slightly see-through: your desktop shows behind it",
    "DEFAULT_FG": "#f0f3f8", "DEFAULT_BG": "#990b0d12",
    "PANEL_BG": "#940e1118", "PANEL_SOLID": "#12151c", "PANEL_FACE": "#801c2130",
    "PANEL_EDGE": "#33ffffff", "LABEL": "#dde2ea", "ACCENT": "#a5d8ff",
    "INPUT_BG": "#80141820", "INPUT_FG": "#f0f3f8", "VIEW_BG": "#800f1218",
    "SELECT_BG": "#663b5578", "SCROLL_BG": "#00000000", "TAB_BG": "#8c161a22",
    "STATUS_BG": "#940b0d12", "BTN_TOP": "#801f2533", "BTN_BOT": "#801f2533",
    "BTN_DOWN_TOP": "#a03b5578", "BTN_DOWN_BOT": "#a03b5578", "BTN_EDGE": "#2effffff",
    "CHECK_EDGE": "#a5d8ff",
    "CASE_TOP": "#59181c26", "CASE_MID": "#59181c26", "CASE_BOT": "#59181c26",
    "BADGE": "#8cffffff", "CH_ON": "#a03b5578", "CH_OFF": "#801f2533",
    "LED_OFF": "#4dffffff", "LAMP_OFF": "#4dffffff", "RIM": "#38ffffff",
    "SCOPE_BG": "#800b0d12", "TRACE": "#a5d8ff", "TRACE_CORE": "#ffffff",
    "CARD_FRAME": "#1a2030", "CARD_RIM": "#3a4660", "CARD_GLOW": "#2a3550",
    "CARD_DARK": "#121725", "CARD_TEXT": "#f4f7fc", "CARD_DIM": "#a9b4c8",
    "CARD_HOT": "#a5d8ff",
    "CASE": "glass", "TRANSLUCENT": True,
})

_SYNTHWAVE = dict(_CRT)
_SYNTHWAVE.update({
    "label": "SYNTHWAVE",
    "about": "80s neon: pink, purple and cyan, with glow",
    "DEFAULT_FG": "#f4eeff", "DEFAULT_BG": "#140a22",
    "ANSI": {
        "black": "#1b1028", "red": "#fe4450", "green": "#72f1b8", "brown": "#fede5d",
        "blue": "#6d77ff", "magenta": "#ff7edb", "cyan": "#36f9f6", "white": "#e6dcff",
        "brightblack": "#8f80b0", "brightred": "#ff6e78", "brightgreen": "#9bffd3",
        "brightbrown": "#fff08a", "brightyellow": "#fff08a", "brightblue": "#9aa2ff",
        "brightmagenta": "#ffa6ea", "brightcyan": "#8afcfa", "brightwhite": "#ffffff",
        "yellow": "#fede5d",
    },
    "PANEL_BG": "#170d26", "PANEL_SOLID": "#170d26", "PANEL_FACE": "#241539",
    "PANEL_EDGE": "#4a2a6e", "LABEL": "#e2c6ff", "AMBER": "#fede5d", "GREEN": "#72f1b8",
    "ACCENT": "#ff7edb", "DIM": "#8a74ad", "RED": "#fe4450",
    "INPUT_BG": "#0f0719", "INPUT_FG": "#36f9f6", "VIEW_BG": "#0f0719",
    "SELECT_BG": "#4a1f5c", "DISABLED": "#5b4a75", "SCROLL_BG": "#0f0719",
    "TAB_BG": "#1d1130", "STATUS_BG": "#10081b", "HOVER_FG": "#ffffff",
    "BTN_TOP": "#2c1a45", "BTN_BOT": "#1c1030", "BTN_DOWN_TOP": "#140a22",
    "BTN_DOWN_BOT": "#24143a", "BTN_EDGE": "#ff7edb", "CHECK_EDGE": "#ff7edb",
    "SHADOW": "#07030d", "CASE_TOP": "#3a1f5c", "CASE_MID": "#24143a", "CASE_BOT": "#140a22",
    "BADGE": "#ff7edb", "CH_ON": "#3a1747", "CH_OFF": "#22143a", "LED_OFF": "#3a2a55",
    "LAMP_OFF": "#3a2a55", "RIM": "#ff7edb",
    "SCOPE_BG": "#0c0616", "TRACE": "#36f9f6", "TRACE_CORE": "#c8fffe",
    "THINK": "#9aa2ff", "SEARCH": "#36f9f6",
    "LOG_YOU": "#fede5d", "LOG_THOUGHT": "#8f80b0", "LOG_AI": "#f4eeff",
    "LOG_WEB": "#36f9f6", "LOG_WEB_DETAIL": "#a6f6f5",
    "CARD_FRAME": "#0d0618", "CARD_RIM": "#ff7edb", "CARD_GLOW": "#2a1046",
    "CARD_DARK": "#0b0514", "CARD_TEXT": "#ff7edb", "CARD_DIM": "#a58ad0",
    "CARD_HOT": "#36f9f6", "CARD_BLOOM": "#5aff7edb",
    "FX": {"scanlines": True, "bloom": True, "vignette": 120, "shine": 16},
    "CASE": "neon", "BUTTONS": "neon",
})

# The CH2-CH4 pages colour their text with exact CRT colours (24-bit escapes). In the
# other looks each of those colours stands for a role, and the role gets the look's own.
SEMANTIC = {
    "ffb84a": "T_HEAD", "ffd89a": "T_USER", "6f8f76": "T_THOUGHT", "7fd8ff": "T_CYAN",
    "9fc8b4": "T_RESULT", "c8ffd8": "T_VALUE", "788c7d": "T_STATS", "96a096": "T_NOTE",
    "ff6e5f": "T_ERROR", "aaebbe": "T_HELP", "c9b98f": "T_KEY", "33ff8a": "T_GOOD",
    "ffd28c": "T_TOKEN_HI", "5aaa73": "T_TOKEN_LO", "ffb94a": "T_WARN",
}
_MODERN.update({
    "T_HEAD": "#8ab4ff", "T_USER": "#f2c98a", "T_THOUGHT": "#7a8291", "T_CYAN": "#56b6c2",
    "T_RESULT": "#9aa3b2", "T_VALUE": "#e3e6ec", "T_STATS": "#737b8a", "T_NOTE": "#8a92a2",
    "T_ERROR": "#f26b6b", "T_HELP": "#c4c9d4", "T_KEY": "#9aa3b2", "T_GOOD": "#4ade80",
    "T_TOKEN_HI": "#f2c98a", "T_TOKEN_LO": "#5a6170", "T_WARN": "#f2b25c",
})
_GLASS.update({k: v for k, v in _MODERN.items() if k.startswith("T_")})
_GLASS.update({"T_HEAD": "#a5d8ff", "T_VALUE": "#f0f3f8", "T_KEY": "#b4bdcc"})
_SYNTHWAVE.update({
    "T_HEAD": "#ff7edb", "T_USER": "#fede5d", "T_THOUGHT": "#8f80b0", "T_CYAN": "#36f9f6",
    "T_RESULT": "#b4a6d6", "T_VALUE": "#f4eeff", "T_STATS": "#8a74ad", "T_NOTE": "#a58ad0",
    "T_ERROR": "#fe4450", "T_HELP": "#e2c6ff", "T_KEY": "#c9a8ff", "T_GOOD": "#72f1b8",
    "T_TOKEN_HI": "#fede5d", "T_TOKEN_LO": "#6d5a90", "T_WARN": "#fede5d",
})

THEMES = {"crt": _CRT, "modern": _MODERN, "glass": _GLASS, "synthwave": _SYNTHWAVE}
ORDER = ["crt", "modern", "glass", "synthwave"]
DEFAULT_NEW = "modern"  # what a brand-new user sees first
DEFAULT_UPGRADE = "modern"  # 0.15: MODERN for everyone who never chose (a saved choice stays)

CURRENT = "crt"

# The tokens as module attributes (filled by apply below); listed for readers and linters.
ANSI: dict = {}
DEFAULT_FG = DEFAULT_BG = PANEL_BG = PANEL_SOLID = PANEL_FACE = PANEL_EDGE = ""
LABEL = AMBER = GREEN = ACCENT = DIM = RED = ""
SHADOW = CASE_TOP = CASE_MID = CASE_BOT = BADGE = CH_ON = CH_OFF = LED_OFF = LAMP_OFF = RIM = ""
SCOPE_BG = TRACE = TRACE_CORE = THINK = SEARCH = ""
LOG_YOU = LOG_THOUGHT = LOG_AI = LOG_WEB = LOG_WEB_DETAIL = ""
CARD_FRAME = CARD_RIM = CARD_GLOW = CARD_DARK = CARD_TEXT = CARD_DIM = CARD_HOT = CARD_BLOOM = ""
INPUT_BG = INPUT_FG = VIEW_BG = SELECT_BG = DISABLED = SCROLL_BG = TAB_BG = STATUS_BG = ""
HOVER_FG = BTN_TOP = BTN_BOT = BTN_DOWN_TOP = BTN_DOWN_BOT = BTN_EDGE = CHECK_EDGE = ""
T_HEAD = T_USER = T_THOUGHT = T_CYAN = T_RESULT = T_VALUE = T_STATS = T_NOTE = ""
T_ERROR = T_HELP = T_KEY = T_GOOD = T_TOKEN_HI = T_TOKEN_LO = T_WARN = ""
FX: dict = {}
CASE = BUTTONS = UI_FONT = ""
TRANSLUCENT = False
STYLESHEET = ""


FLATTEN = False  # GLASS in a window that isn't see-through yet: draw it solid


def css(color: str) -> str:
    """A token as a stylesheet colour: rgba() when it is see-through (or, with FLATTEN,
    the same colour laid over the solid panel, so nothing shows black behind it)."""
    c = QColor(color)
    if c.alpha() < 255 and FLATTEN:
        under = QColor(globals().get("PANEL_SOLID") or "#000000")
        a = c.alphaF()
        c = QColor(round(c.red() * a + under.red() * (1 - a)),
                   round(c.green() * a + under.green() * (1 - a)),
                   round(c.blue() * a + under.blue() * (1 - a)))
    if c.alpha() == 255:
        return c.name()
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {c.alpha()})"


def color(token: str, alpha: int | None = None) -> QColor:
    """A token as a QColor (a fresh copy), optionally with a different alpha."""
    c = QColor(token)
    if alpha is not None:
        c.setAlpha(alpha)
    return c


def fx(key: str, ui: dict | None = None):
    """An effect setting. The CRT look follows [ui] in the config (scanlines = false
    there still means none); the others bring their own."""
    if CURRENT == "crt" and ui is not None and key in ("scanlines", "bloom"):
        return bool(ui.get(key, True))
    return FX.get(key)


def semantic(hexname: str) -> str | None:
    """The current look's colour for one of the pages' fixed CRT colours, or None (CRT
    keeps its own, and colours that aren't roles pass through)."""
    if CURRENT == "crt":
        return None
    token = SEMANTIC.get(hexname.lower())
    return THEMES[CURRENT].get(token) if token else None


def label(name: str | None = None) -> str:
    return THEMES.get(name or CURRENT, _CRT)["label"]


def next_name(name: str | None = None) -> str:
    i = ORDER.index(name or CURRENT) if (name or CURRENT) in ORDER else -1
    return ORDER[(i + 1) % len(ORDER)]


UI_FONT_OVERRIDE = ""  # an interface font chosen with /font (typefaces.py): wins over the look's


def set_ui_font(family: str) -> None:
    """Use `family` for buttons and labels in every look ('' = each look's own)."""
    global UI_FONT_OVERRIDE, UI_FONT, STYLESHEET
    UI_FONT_OVERRIDE = family
    UI_FONT = f'"{family}", ' + THEMES[CURRENT]["UI_FONT"] if family else THEMES[CURRENT]["UI_FONT"]
    STYLESHEET = stylesheet()


def apply(name: str) -> str:
    """Make `name` the current look (unknown names fall back to CRT). Returns the name."""
    global CURRENT, STYLESHEET, UI_FONT
    name = name if name in THEMES else "crt"
    for key, value in THEMES[name].items():
        if key.isupper():
            globals()[key] = dict(value) if isinstance(value, dict) else value
    if UI_FONT_OVERRIDE:
        UI_FONT = f'"{UI_FONT_OVERRIDE}", ' + THEMES[name]["UI_FONT"]
    CURRENT = name
    STYLESHEET = stylesheet()
    return name


# --------------------------------------------------------------------------- remembering
def _state_path():
    from ..config import DATA_DIR
    return DATA_DIR / "look.json"


def saved(path=None) -> str:
    try:
        with open(path or _state_path()) as fh:
            name = json.load(fh).get("theme", "")
        return name if name in THEMES else ""
    except (OSError, ValueError, AttributeError):
        return ""


def save(name: str, path=None) -> None:
    path = path or _state_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = str(path) + ".tmp"
        with open(tmp, "w") as fh:
            json.dump({"theme": name}, fh)
        os.replace(tmp, path)
    except OSError:
        pass


def resolve(cfg: dict | None, path=None, data_dir=None) -> str:
    """Which look to open with: the one picked last (LOOK or /theme), else [ui] theme in
    the config, else MODERN for someone new and CRT for someone who used Phosphor
    before looks existed. The answer is remembered, so it doesn't change by itself."""
    have = saved(path)
    if have:
        return have
    want = str(((cfg or {}).get("ui") or {}).get("theme") or "").strip().lower()
    if want not in THEMES:
        from ..config import DATA_DIR
        d = data_dir or DATA_DIR
        used_before = any(os.path.exists(os.path.join(d, f)) for f in (
            "models.json", "bench.csv", "firstrun.json", "testlog.csv", "history.jsonl"))
        want = DEFAULT_UPGRADE if used_before else DEFAULT_NEW
    save(want, path)
    return want


# --------------------------------------------------------------------------- stylesheet
def _buttons() -> str:
    if BUTTONS == "hardware":
        return f"""
QPushButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {css(BTN_TOP)}, stop:1 {css(BTN_BOT)});
    color: {css(LABEL)}; border: 1px solid {css(BTN_EDGE)}; border-bottom: 3px solid {css(BTN_EDGE)};
    border-radius: 4px; padding: 5px 8px; font-weight: bold; letter-spacing: 1px;
}}
QPushButton:hover {{ color: {css(HOVER_FG)}; }}
QPushButton:pressed, QPushButton:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {css(BTN_DOWN_TOP)}, stop:1 {css(BTN_DOWN_BOT)});
    border-bottom: 1px solid {css(BTN_EDGE)}; padding-top: 7px; color: {css(ACCENT)};
}}"""
    if BUTTONS == "neon":
        return f"""
QPushButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {css(BTN_TOP)}, stop:1 {css(BTN_BOT)});
    color: {css(LABEL)}; border: 1px solid {css(PANEL_EDGE)}; border-bottom: 2px solid {css(BTN_EDGE)};
    border-radius: 6px; padding: 5px 8px; font-weight: bold; letter-spacing: 1px;
}}
QPushButton:hover {{ color: {css(HOVER_FG)}; border-color: {css(BTN_EDGE)}; }}
QPushButton:pressed, QPushButton:checked {{
    background: {css(BTN_DOWN_TOP)}; color: {css(GREEN)}; border: 1px solid {css(GREEN)};
}}"""
    return f"""
QPushButton {{
    background: {css(BTN_TOP)}; color: {css(LABEL)}; border: 1px solid {css(BTN_EDGE)};
    border-radius: 8px; padding: 6px 10px; font-weight: 600;
}}
QPushButton:hover {{ color: {css(HOVER_FG)}; border-color: {css(ACCENT)}; }}
QPushButton:pressed, QPushButton:checked {{
    background: {css(BTN_DOWN_TOP)}; color: {css(ACCENT)}; border-color: {css(ACCENT)};
}}"""


def stylesheet() -> str:
    flat = BUTTONS == "flat"
    radius = 8 if flat else 3
    return f"""
QMainWindow {{ background: {css(PANEL_BG)}; }}
QWidget#root {{ background: {css(PANEL_BG)}; }}
QWidget {{ color: {css(LABEL)}; font-family: {UI_FONT}; }}
QLabel#plate {{
    color: {css(LABEL)}; font-size: 10px; letter-spacing: {PLATE_SPACING}px; font-weight: bold;
    padding: 2px 6px; background: {css(PANEL_FACE)}; border: 1px solid {css(PANEL_EDGE)};
    border-radius: {radius if flat else 3}px;
}}
QLabel#status {{ color: {css(DIM)}; font-size: 11px; }}
QLabel#credit {{ color: {css(DIM)}; font-size: 11px; padding: 0 4px; }}
QToolButton#version {{ color: {css(DIM)}; font-size: 11px; border: none; background: transparent;
    padding: 0px 4px; }}
QToolButton#version:hover {{ color: {css(HOVER_FG)}; text-decoration: underline; }}
QToolButton#version[fresh="true"] {{ color: {css(ACCENT)}; }}{_buttons()}
QPushButton#danger:checked, QPushButton#danger:pressed {{ color: {css(RED)}; }}
QPushButton#taskButton {{ padding-left: 2px; padding-right: 2px; }}
QPushButton#glassButton {{
    font-size: 11px; padding: 3px 9px; min-height: 0px; background: {css(PANEL_FACE)};
    border: 1px solid {css(PANEL_EDGE)}; border-radius: {radius if flat else 3}px;
}}
QScrollArea#panelScroll, QWidget#panel {{ background: transparent; border: none; }}
QPushButton:disabled {{ color: {css(DISABLED)}; }}
QCheckBox {{ color: {css(LABEL)}; spacing: 8px; font-size: 11px; }}
QCheckBox::indicator {{
    width: 12px; height: 12px; border: 1px solid {css(PANEL_EDGE)}; background: {css(INPUT_BG)};
    border-radius: 6px;
}}
QCheckBox::indicator:checked {{ background: {css(GREEN if not flat else ACCENT)}; border: 1px solid {css(CHECK_EDGE)}; }}
QLineEdit {{
    background: {css(INPUT_BG)}; color: {css(INPUT_FG)}; border: 1px solid {css(PANEL_EDGE)};
    border-radius: {radius}px; padding: 7px; selection-background-color: {css(SELECT_BG)};
}}
QPlainTextEdit#cardText {{
    background: {css(INPUT_BG)}; color: {css(INPUT_FG)}; border: 1px solid {css(PANEL_EDGE)};
    border-radius: {radius}px; padding: 4px; selection-background-color: {css(SELECT_BG)};
}}
QLabel#cardHeading {{ color: {css(ACCENT)}; font-size: 11px; padding-top: 6px; }}
QTextBrowser {{
    background: {css(VIEW_BG)}; border: 1px solid {css(PANEL_EDGE)}; border-radius: {radius}px;
    padding: 6px; color: {css(INPUT_FG)};
}}
QDialog {{ background: {css(PANEL_SOLID)}; }}
QListWidget {{
    background: {css(VIEW_BG)}; border: 1px solid {css(PANEL_EDGE)}; border-radius: {radius}px;
    color: {css(LABEL)}; padding: 4px; outline: 0;
}}
QListWidget::item {{ padding: 4px 6px; }}
QListWidget::item:selected {{ background: {css(SELECT_BG)}; color: {css(ACCENT)}; }}
QComboBox, QDoubleSpinBox, QSpinBox {{
    background: {css(INPUT_BG)}; color: {css(INPUT_FG)}; border: 1px solid {css(PANEL_EDGE)};
    border-radius: {radius}px; padding: 4px 6px;
}}
QComboBox:disabled, QDoubleSpinBox:disabled, QSpinBox:disabled, QCheckBox:disabled {{
    color: {css(DISABLED)};
}}
QComboBox QAbstractItemView {{ background: {css(PANEL_SOLID if TRANSLUCENT else INPUT_BG)}; color: {css(INPUT_FG)}; }}
QMenu {{
    background: {css(PANEL_SOLID if TRANSLUCENT else PANEL_FACE)}; color: {css(LABEL)}; border: 1px solid {css(PANEL_EDGE)}; padding: 4px;
}}
QMenu::item {{ padding: 5px 22px 5px 14px; }}
QMenu::item:selected {{ background: {css(SELECT_BG)}; color: {css(ACCENT)}; }}
QMenu::item:disabled {{ color: {css(DISABLED)}; }}
QMenu::separator {{ height: 1px; background: {css(PANEL_EDGE)}; margin: 4px 8px; }}
QScrollBar:vertical {{ background: {css(SCROLL_BG)}; width: 10px; }}
QScrollBar::handle:vertical {{ background: {css(PANEL_EDGE)}; border-radius: 4px; min-height: 20px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QSplitter::handle {{ background: transparent; width: 6px; }}
QTabBar::tab {{
    background: {css(TAB_BG)}; color: {css(DIM)}; border: 1px solid {css(PANEL_EDGE)}; border-bottom: none;
    padding: 6px 14px; margin-right: 2px; letter-spacing: {PLATE_SPACING if not flat else 0}px; font-weight: bold;
    border-top-left-radius: {radius if flat else 4}px; border-top-right-radius: {radius if flat else 4}px;
}}
QTabBar::tab:selected {{ background: {css(VIEW_BG)}; color: {css(ACCENT)}; }}
QTabBar::tab:hover {{ color: {css(LABEL)}; }}
QLabel#guide {{ color: {css(INPUT_FG)}; font-size: 12px; }}
QStatusBar {{ background: {css(STATUS_BG)}; color: {css(DIM)}; border-top: 1px solid {css(PANEL_EDGE)}; }}
QToolTip {{ background: {css(PANEL_SOLID)}; color: {css(LABEL)}; border: 1px solid {css(PANEL_EDGE)}; }}
"""


PLATE_SPACING = 3
apply("crt")
