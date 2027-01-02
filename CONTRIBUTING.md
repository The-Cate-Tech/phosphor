# Contributing to Phosphor

Thank you for looking. A few things keep Phosphor free and its history clean.

## Licence of what you send

Phosphor is GPL-3.0-or-later ([LICENSE](LICENSE)). Anything you contribute comes in under
the same licence. Add the two-line header to any new source file:

```
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
```

If the file is mostly your own work, add your own copyright line under it. You keep the
copyright in what you wrote. The GPL is what lets everyone else use it.

## Sign off your commits (DCO)

Each commit carries a `Signed-off-by:` line (`git commit -s`). It means you agree to the
[Developer Certificate of Origin](https://developercertificate.org/): you wrote the change,
or have the right to submit it under the project's licence. No separate agreement to sign.

## New dependencies, models and voices

Phosphor only takes things that keep it free to use for anything:

- **code**: a licence compatible with GPL-3.0 (MIT, BSD, ISC, Apache-2.0, MPL-2.0,
  LGPL-3.0, GPL-3.0...). `tests/test_licences.py` checks every installed package.
- **models**: Apache-2.0 (or as open) for the catalog. See `phosphor/catalog.py`.
- **voices**: the weights AND the recordings they were trained on under Apache-2.0, MIT,
  BSD, CC0 or CC BY. A repository's licence label isn't enough: read the dataset's.

Add each one to [THIRD-PARTY.md](THIRD-PARTY.md) and [docs/LICENSING.md](docs/LICENSING.md),
with where you read its licence.

## AI-assisted work

Phosphor itself is written with an AI programming assistant, and says so. If you use one,
that's fine. Say so in the commit (an `Assisted-by:` line), and make sure you
understand and have tested what you send. You answer for it, not the tool.

## Nothing from your own computer

No real host name, tailnet name or address, account name or home folder in anything you
send: not in a file, a test, a picture or a commit message, and not in the name and address
your commits and tags are signed with. Paste a terminal line or a log only after replacing
its names with the made-up ones in `tests/test_no_local_names.py`, which fails on any
other. Before your first commit, give git your GitHub no-reply address
(`git config user.email`): told nothing, git signs as your account at your computer.

## Before you send it

```
python -m pytest -q
ruff check --select F,E9 --ignore F811 phosphor scripts
```

Then add a line to [CHANGELOG.md](CHANGELOG.md) under "Unreleased", and an entry to
[docs/DECISIONS.md](docs/DECISIONS.md) if you chose between real alternatives.

## The name

Forks are welcome under the GPL. A fork you distribute needs its own name and icon
([TRADEMARKS.md](TRADEMARKS.md)).

AI-assisted work is welcome when it says so: see [AI-POLICY.md](AI-POLICY.md).
