# Phosphor Search 0.1.0, as its package installs it

Two files from `phosphor-search-0.1.0-1.el10.x86_64.rpm`, the package in the Phosphor
repository (SHA-256 `2aa44b155fcd31bf407660b63ce2f90220ac380b5a20e592ca1ad7870625b352`),
taken on 2026-12-31 from a Rocky Linux 10.3 container it was installed in:

- `phosphor-search.tools.json`: `/usr/share/phosphor/tools/phosphor-search.json`, byte for
  byte (the same file as `data/phosphor-search.tools.json` in its repository).
- `tool-schema.json`: what `/usr/bin/phosphor-search --tool-schema` printed.

`tests/test_search_fallback.py` runs Phosphor Local AI's side of the link against them, so
the tests fail if this Phosphor stops accepting what that program really says. Phosphor
Search is Copyright (C) 2026 Dennis Godowsky, GPL-3.0-or-later, like this repository:
https://github.com/The-Cate-Tech/phosphor-search
