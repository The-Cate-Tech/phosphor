"""Colors and the retro control-panel stylesheet."""

from __future__ import annotations

from PySide6.QtGui import QColor

PHOSPHOR = {
    "green": QColor("#33ff8a"),
    "amber": QColor("#ffb84a"),
}

# xterm-ish palette, nudged warm/dim so it reads like an old monitor
ANSI = {
    "black": "#0b0f0c", "red": "#e05a4f", "green": "#3fd17a", "brown": "#d9b54a",
    "blue": "#5a8de0", "magenta": "#c66bd6", "cyan": "#4fc9c9", "white": "#c9d6cc",
    "brightblack": "#5c6b61", "brightred": "#ff7a6b", "brightgreen": "#6dffa4",
    "brightbrown": "#ffe07a", "brightyellow": "#ffe07a", "brightblue": "#86b0ff",
    "brightmagenta": "#ef95ff", "brightcyan": "#7ff5f5", "brightwhite": "#f2fff5",
    "yellow": "#d9b54a",
}

DEFAULT_FG = "#b8f5c8"
DEFAULT_BG = "#050d08"

PANEL_BG = "#15130f"
PANEL_FACE = "#24211b"
PANEL_EDGE = "#3a352b"
LABEL = "#c9b98f"
AMBER = "#ffb84a"
GREEN = "#33ff8a"
DIM = "#5f6b58"
RED = "#ff5a4a"

STYLESHEET = f"""
QMainWindow, QWidget#root {{ background: {PANEL_BG}; }}
QWidget {{ color: {LABEL}; font-family: "DejaVu Sans Mono", "Noto Sans Mono", monospace; }}
QLabel#plate {{
    color: {LABEL}; font-size: 10px; letter-spacing: 3px; font-weight: bold;
    padding: 2px 6px; background: {PANEL_FACE}; border: 1px solid {PANEL_EDGE};
    border-radius: 3px;
}}
QLabel#status {{ color: {DIM}; font-size: 11px; }}
QPushButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3b362c, stop:1 #26221b);
    color: {LABEL}; border: 1px solid #0c0b09; border-bottom: 3px solid #0c0b09;
    border-radius: 4px; padding: 7px 10px; font-weight: bold; letter-spacing: 1px;
}}
QPushButton:hover {{ color: #f0e2bb; }}
QPushButton:pressed, QPushButton:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1d1a15, stop:1 #2c281f);
    border-bottom: 1px solid #0c0b09; padding-top: 9px; color: {GREEN};
}}
QPushButton#danger:checked, QPushButton#danger:pressed {{ color: {RED}; }}
QPushButton:disabled {{ color: #5a5345; }}
QCheckBox {{ color: {LABEL}; spacing: 8px; font-size: 11px; }}
QCheckBox::indicator {{
    width: 12px; height: 12px; border: 1px solid {PANEL_EDGE}; background: #0c0b09;
    border-radius: 6px;
}}
QCheckBox::indicator:checked {{ background: {GREEN}; border: 1px solid #1d7a45; }}
QLineEdit {{
    background: #070b08; color: {GREEN}; border: 1px solid {PANEL_EDGE};
    border-radius: 3px; padding: 7px; selection-background-color: #1d7a45;
}}
QTextBrowser {{
    background: #060a07; border: 1px solid {PANEL_EDGE}; border-radius: 3px;
    padding: 6px; color: {GREEN};
}}
QDialog {{ background: {PANEL_BG}; }}
QListWidget {{
    background: #060a07; border: 1px solid {PANEL_EDGE}; border-radius: 3px;
    color: {LABEL}; padding: 4px; outline: 0;
}}
QListWidget::item {{ padding: 4px 6px; }}
QListWidget::item:selected {{ background: #1d3a2a; color: {GREEN}; }}
QComboBox, QDoubleSpinBox, QSpinBox {{
    background: #070b08; color: {GREEN}; border: 1px solid {PANEL_EDGE};
    border-radius: 3px; padding: 4px 6px;
}}
QComboBox:disabled, QDoubleSpinBox:disabled, QSpinBox:disabled, QCheckBox:disabled {{
    color: #5a5345;
}}
QComboBox QAbstractItemView {{ background: #070b08; color: {GREEN}; }}
QMenu {{
    background: {PANEL_FACE}; color: {LABEL}; border: 1px solid {PANEL_EDGE}; padding: 4px;
}}
QMenu::item {{ padding: 5px 22px 5px 14px; }}
QMenu::item:selected {{ background: #1d3a2a; color: {GREEN}; }}
QMenu::item:disabled {{ color: #5a5345; }}
QMenu::separator {{ height: 1px; background: {PANEL_EDGE}; margin: 4px 8px; }}
QScrollBar:vertical {{ background: #0c0b09; width: 10px; }}
QScrollBar::handle:vertical {{ background: {PANEL_EDGE}; border-radius: 4px; min-height: 20px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QSplitter::handle {{ background: {PANEL_BG}; width: 6px; }}
QTabBar::tab {{
    background: #1a1813; color: {DIM}; border: 1px solid {PANEL_EDGE}; border-bottom: none;
    padding: 6px 14px; margin-right: 2px; letter-spacing: 2px; font-weight: bold;
    border-top-left-radius: 4px; border-top-right-radius: 4px;
}}
QTabBar::tab:selected {{ background: #060a07; color: {GREEN}; }}
QTabBar::tab:hover {{ color: {LABEL}; }}
QLabel#guide {{ color: {GREEN}; font-size: 12px; }}
QStatusBar {{ background: #0d0c0a; color: {DIM}; border-top: 1px solid {PANEL_EDGE}; }}
"""
