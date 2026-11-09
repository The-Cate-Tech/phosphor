# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Draws a Strata-style dashboard with ANSI codes, to test the CRT terminal."""

import shutil
import sys
import time

G, D, B, R, Y, C = "\x1b[32m", "\x1b[2m", "\x1b[1m", "\x1b[0m", "\x1b[33m", "\x1b[36m"
cols = shutil.get_terminal_size((80, 24)).columns


def box(title, value, sub, bar):
    w = 22
    top = f"┌─ {title} " + "─" * (w - len(title) - 5) + "┐"
    return [top, f"│ {B}{value:<{w - 3}}{R}│", f"│ {D}{sub:<{w - 3}}{R}│",
            f"│ {G}{bar:<{w - 3}}{R}│", "└" + "─" * (w - 2) + "┘"]


out = sys.stdout
out.write("\x1b[?1049h\x1b[2J\x1b[H")
out.write(f"{G}{B}STRATA  Overview{R}   {C}http://127.0.0.1:8081{R}   qwen3.6-35b-a3b-ud-q4_k_xl 8K\n")
out.write(f"{B}[1 Overview]{R}  2 Serving  3 Requests  4 Engine  5 Hardware  6 Logs\n")
out.write("─" * min(cols, 96) + "\n\n")
out.write(f"{G}Model state{R}  {B}[Generating]{R}  Reading  Queued  Error\n\n")
boxes = [box("Speed", "37.8 tok/s", "last request", "▁▂▃▅▆▇█▇▆▅▇█"),
         box("VRAM", "7.9 / 8 GB", "graphics memory", "████████████████▉"),
         box("GPU temp", "61 °C", "", "\x1b[33m▃▃▄▄▅▅▅▆▆▆▆▆\x1b[32m")]
for i in range(5):
    out.write("  ".join(b[i] for b in boxes) + "\n")
out.write(f"\n{G}Context fill{R}  221 / 8K  3%\n")
out.write(f"{G}{'█' * 3}{D}{'░' * 37}{R}\n")
out.write(f"System RAM  24.5 / 30 GB\n{G}{'█' * 32}{R}{D}{'░' * 8}{R}\n\n")
out.write(f"{Y}Recent requests{R}\n{D}TIME      STATUS  PROMPT  OUTPUT  TOK/S{R}\n")
out.write(f"01:20:14  {G}Done{R}    21      200     37.8\n")
out.write(f"\x1b[38;2;255;135;0mtruecolor ok{R}  \x1b[38;5;45m256-color ok{R}  \x1b[7m reverse \x1b[0m\n")
out.write(f"\n{D}1-7 views  / filter  r refresh  q quit{R}")
out.flush()
time.sleep(float(sys.argv[1]) if len(sys.argv) > 1 else 30)
