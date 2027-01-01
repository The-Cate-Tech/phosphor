# Phosphor Local AI

*by Cate-Tech* · free software, [GPL-3.0-or-later](LICENSE) · [Rocky and RHEL 10, and other Linux](#get-it)

**AI you can talk to, on your own computer.** Chat, speak, draw and write stories with models that run on your machine: no account, no cloud, no telemetry.

| **Simple view**: a plain chat window | **Full panel**: see what the engine is doing |
|---|---|
| ![Simple view](docs/screenshot-simple-modern.png) | ![Full panel](docs/screenshot-chat-modern.png) |

*Captured in the test setup, which has no graphics card: the readings are stand-ins.*

## What you can do

- **Talk or type.** It writes down what you say, and reads the answer back in an offline voice.
- **Make pictures and short videos** with picture models in your own folder.
- **Write stories and play characters**, and save them as Markdown or as a screenplay.
- **Ask about your own files** without them leaving the computer.
- **Find out what your hardware can run**, how fast, and what would make it faster.
- **Ask "what's wrong with my PC?"** by linking [Phosphor Doctor](https://github.com/The-Cate-Tech/phosphor-doctor) and the other Phosphor apps. Nothing changes without your yes in the app's own window.

It can look things up on the web. The first time, it tells you what that sends and lets you turn it off: [docs/PRIVACY.md](docs/PRIVACY.md).

## Get it

**Rocky Linux or RHEL 10, on GNOME or KDE.** This adds the Phosphor repository and installs the app. After that it updates with your system, through Software or Discover:

```bash
sudo dnf install https://the-cate-tech.github.io/phosphor-packages/phosphor-repo.rpm && sudo dnf install phosphor-local-ai
```

The first time, `dnf` shows the repository's signing key. Answer `y` if it matches [KEY-FINGERPRINT](https://github.com/The-Cate-Tech/phosphor-packages/blob/main/KEY-FINGERPRINT).

**Other Linux, 64-bit Intel or AMD.** Download [Phosphor-x86_64.AppImage](https://github.com/The-Cate-Tech/phosphor/releases/latest/download/Phosphor-x86_64.AppImage), then, in the folder you saved it to:

```bash
chmod +x Phosphor-x86_64.AppImage && ./Phosphor-x86_64.AppImage
```

**On your phone.** [Phosphor Link](https://github.com/The-Cate-Tech/phosphor-link) chats with the models on your computer. [Phosphor U](https://github.com/The-Cate-Tech/phosphor-u) runs small models on the phone itself.

From source, with no internet, on Fedora, or moving from an older install: [docs/INSTALL.md](docs/INSTALL.md).

## First steps

1. Open Phosphor and choose **Just chat**, or the full panel.
2. Get a model. `/start` walks you through it in seven small steps, `/get` fetches a small free one that suits your machine, and `/import` brings over what LM Studio or Alpaca already have.
3. Type a question, or press **TALK**.

Stuck on a word or a button? Press **Alt+7** for the manual, or ask the model: it answers from the same manual.

## Documentation

| | |
|---|---|
| [Installing](docs/INSTALL.md) | every way to install, offline packs, upgrading, which hardware does what |
| [Using it](docs/USING.md) | the two views, the channels, commands, looks, voices, your phone |
| [Models](docs/MODELS.md) | getting them, memory, benchmarks, why a model is slow |
| [Pictures and video](docs/PICTURES.md) | which models work, and what they need |
| [Characters and stories](docs/CHARACTERS.md) | the cast, role-play, screenplays |
| [Web lookups and tools](docs/WEB-TOOLS.md) | searching, your own search engine, the other Phosphor apps |
| [Privacy](docs/PRIVACY.md) · [Security](SECURITY.md) | what leaves your computer, and when |
| [Testing](docs/TESTING.md) | what was tested, and what wasn't |
| [Decisions](docs/DECISIONS.md) · [Roadmap](docs/ROADMAP.md) · [History](docs/HISTORY.md) · [Changelog](CHANGELOG.md) | why, what's next, how it got here |

Something broken? `/bug` writes a report you can read before you share it in an [issue](https://github.com/The-Cate-Tech/phosphor/issues).

## AI assistance

Written with AI assistance (Claude, by Anthropic). Dennis Godowsky decides what it does and answers for it. Details: [AI-POLICY.md](AI-POLICY.md).

## Licence and credits

Copyright (C) 2026 Dennis Godowsky. GPL-3.0-or-later, with no warranty: [LICENSE](LICENSE). "Phosphor by Cate-Tech" and the logo aren't covered by the GPL, so a fork you distribute needs its own name: [TRADEMARKS.md](TRADEMARKS.md). Why this licence, and how the tests keep it true: [docs/LICENSING.md](docs/LICENSING.md).

It stands on llama.cpp, stable-diffusion.cpp, Whisper, Kokoro, Piper and Qt, among others: [THIRD-PARTY.md](THIRD-PARTY.md). Search results come from DuckDuckGo, Wikipedia (CC BY-SA) and vatican.va, and belong to them.
