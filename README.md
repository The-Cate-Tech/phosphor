# Phosphor

*by Cate-Tech* · free software, [GPL-3.0-or-later](LICENSE) · [what it stands on](THIRD-PARTY.md) · [how it got here](docs/HISTORY.md)

**Local AI you can talk to, on your own computer.** Drop any `.gguf` model in `~/Phosphor/models` and Phosphor runs it itself with llama.cpp: no account, no cloud, no other app needed. Talk or type; Whisper writes down what you said, the model answers, and a natural-sounding offline voice (Kokoro, Apache-2.0) reads the answer back. When it needs to, it looks things up on the web (through your own SearXNG if you have one), Wikipedia or vatican.va. It can also drive the [Strata](https://github.com/Niko1221/Strata) engine or your LM Studio library.

**What it does:**

- **Chat and voice**, with the model's thinking shown apart from its answer, and a thinking level you choose.
- **Pictures and short videos** from picture models in your own folder (Z-Image, Qwen Image, Wan 2.2), using stable-diffusion.cpp.
- **Characters and stories**: role-play, co-writing and screenplays, saved as Markdown or Fountain.
- **A cast to talk to**: CH8 has twelve characters with little moving faces (a dog, an owl, a sea captain, a monk who keeps bees…). Pick one and chat; it's your own model in their voice.
- **The other Phosphor apps**: link Phosphor Doctor, Rewind, Disk, Shield, Share or Search and ask "what's wrong with my PC?". An app never changes or sends anything without your yes in its own window.
- **Your own files**: `/read` lets a model read them without them leaving the machine.
- **Knowing your hardware**: `/fit` says which models your graphics card can run and how fast, `/bench` measures them, `/doctor` says why a model is as fast as it is and what would help, and `/compare` puts two models' answers side by side.
- **Your phone**: [Phosphor Link](https://github.com/The-Cate-Tech/phosphor-link) chats with these models from anywhere on your Tailscale network; [Phosphor U](https://github.com/The-Cate-Tech/phosphor-u) runs small models on the phone itself.

**Built for newcomers.** `/start` walks a first-timer from nothing to a running, measured model in seven small steps. `/import` brings over the models LM Studio or Alpaca already have, `/get` fetches a starter model that suits the machine (integrated graphics included), and a built-in glossary explains the jargon.

**And for people who want to see underneath.** The full panel is an instrument panel styled after a CRT terminal, Phosphor's signature look: **CH2** is the conversation as a command line, with `/commands` and Tab completion (Phosphor opens here); **CH1** is the engine at work; **CH3 STATS** shows speed, memory, power and every card's PCIe link; **CH4 EXPERTS** shows where a model's experts live and what each costs per token; **CH5 VRAM** shows every megabyte of graphics memory and who holds it; **CH6 PICTURES** draws; **CH7 MANUAL** explains everything, the other Phosphor apps included; **CH8 CAST** is the characters. Live CPU, RAM and GPU gauges sit underneath.

**Two ways to use it.** Start simple, and open the full panel whenever you want to see what is going on underneath. Switching never unloads the model or loses the conversation.

| **Simple view**: a plain chat window, with a mic, pictures and settings | **Full instrument panel**: channels, gauges, experts, memory, benchmarks |
|---|---|
| ![Simple view](docs/screenshot-simple-modern.png) | ![Full panel](docs/screenshot-chat-modern.png) |

The welcome screen asks which you want ("Just chat" is picked to start with). Later, **⚙ → Open the full panel** in the Simple view, or **▭ SIMPLE VIEW** under SYSTEM in the panel, switches. The view is separate from the look: every look (CRT, MODERN, GLASS, SYNTHWAVE) works in both, and the Simple view uses its colours and font without the scanlines and glow.

| CH2: the conversation as a terminal session (Phosphor opens here) | CH1: the engine at work (llama-server loading a model) |
|---|---|
| ![CH2](docs/screenshot-chat.png) | ![CH1](docs/screenshot.png) |
| **`/doctor` on CH2**: why it is this fast | **The MODEL window**: your folder first, other engines on tabs |
| ![commands](docs/screenshot-commands.png) | ![picker](docs/screenshot-picker.png) |
| **CH3: stats and benchmarks** | **CH4: where the experts live** |
| ![stats](docs/screenshot-stats.png) | ![experts](docs/screenshot-experts.png) |

*All of these were captured in the test setup, which has no GPU: the readings are stand-ins shaped like a Ryzen 9 5900X with an RTX 4070 Ti Super and an RTX 4060 running a 30B mixture of experts. Your own numbers will differ.*

## Get it

**Rocky Linux or RHEL 10, on GNOME or KDE:** add the Phosphor repository once, then open
**Software** (GNOME) or **Discover** (KDE) and search for **Phosphor Local AI**. It updates
with the rest of your system.

```bash
sudo dnf install https://the-cate-tech.github.io/phosphor-packages/phosphor-repo.rpm && sudo dnf install phosphor-local-ai
```

The first time, `dnf` shows the repository's signing key and asks whether to trust it: answer
`y` if its fingerprint matches [KEY-FINGERPRINT](https://github.com/The-Cate-Tech/phosphor-packages/blob/main/KEY-FINGERPRINT).
Already using Phosphor from `install.sh`? Run `./install.sh --uninstall` first (your
settings, chats and models stay), so the old `phosphor` command doesn't shadow the new one.
How the RPM is built and checked: [docs/PACKAGING.md](docs/PACKAGING.md).

**Fedora:** since 0.21.0 there is a package built Fedora's way, with Fedora's own Python, Qt,
llama.cpp and whisper.cpp (`packaging/fedora/`). It isn't in a repository yet; building it
takes a few minutes ([docs/PACKAGING.md](docs/PACKAGING.md#the-fedora-package)). Until it
is, the AppImage below runs on Fedora too.

Every other Linux, and the phone apps: three apps, each in its own repository. Each download link always gives the newest release.

| | What it does | Runs on | Download |
|---|---|---|---|
| **Phosphor** (this repository) | the desktop app: local models, voice, the CRT instrument panel | 64-bit Linux | [Phosphor-x86_64.AppImage](https://github.com/The-Cate-Tech/phosphor/releases/latest/download/Phosphor-x86_64.AppImage) · or [install from source](#install) |
| **Phosphor Link** | your phone chats with your computer's models, over Tailscale | Android 10+, GrapheneOS | [Phosphor-Link.apk](https://github.com/The-Cate-Tech/phosphor-link/releases/latest/download/Phosphor-Link.apk) · [its repository](https://github.com/The-Cate-Tech/phosphor-link) |
| **Phosphor U** | models on the phone itself, offline, with voice | Android 12+, 64-bit ARM | [Phosphor-U.apk](https://github.com/The-Cate-Tech/phosphor-u/releases/latest/download/Phosphor-U.apk) · [its repository](https://github.com/The-Cate-Tech/phosphor-u) |

**Which phone app?** Link when your computer has the big models and you want them from
anywhere; U when there's no computer, no signal, or you want it all on the phone. They
install side by side.

**On the phone:** open the link in the phone's browser, tap the downloaded APK, and allow
the browser to install apps when Android asks (once). Updates install over the old version.
Every file is built by GitHub from the tagged source, in public (the AppImage by
[this build](.github/workflows/appimage.yml), each APK by its own repository's), and
listed in its release's `SHA256SUMS`. Until 0.18.5 the phone apps lived here, as
`android/` and `android-u/`; they moved to their own repositories with their whole
history ([why](docs/DECISIONS.md#0186-the-phone-apps-move-out)).

**Desktop in one command** (downloads the newest AppImage, checks it, starts it):

```bash
mkdir -p ~/Applications && cd ~/Applications && curl -fLO https://github.com/The-Cate-Tech/phosphor/releases/latest/download/Phosphor-x86_64.AppImage && curl -fsSL https://github.com/The-Cate-Tech/phosphor/releases/latest/download/SHA256SUMS | grep " Phosphor-x86_64.AppImage$" | sha256sum -c - && chmod +x Phosphor-x86_64.AppImage && ./Phosphor-x86_64.AppImage
```

### What's where in this repository

| Folder | What's in it |
|---|---|
| [`phosphor/`](phosphor) | the desktop app (Python, Qt): the engine loop, tools, Link server, characters; `phosphor/ui/` is the window |
| [`scripts/`](scripts) | install, release, AppImage and offline-pack builders |
| [`tests/`](tests) | about 700 tests: `QT_QPA_PLATFORM=offscreen python -m pytest` |
| [`docs/`](docs) | [why each choice was made](docs/DECISIONS.md), [the Link API](docs/LINK-API.md), [how to test by hand](docs/TESTING.md), [history](docs/HISTORY.md), [roadmap](docs/ROADMAP.md) |
| [`data/`](data) | the icon: `phosphor.svg` (the P) |
| [`CHANGELOG.md`](CHANGELOG.md) | what changed in every version, and why |

## Install

Five ways, the same Phosphor:

**The RPM, on Rocky Linux and RHEL 10** (the main target): see [Get it](#get-it). One
package with its own Python and Qt, installed to `/usr/lib64/phosphor-local-ai`, needing only
BaseOS and AppStream. On its first start it asks once to fetch the engine (llama.cpp) and
the voice; Whisper's model comes the first time you press TALK. Updates come through your
software app (Software on GNOME, Discover on KDE) or `sudo dnf upgrade phosphor-local-ai`;
the version in the corner asks the same service those apps use whether one is waiting, and
says so when it couldn't look. Remove it with `sudo dnf remove phosphor-local-ai` (your
settings, chats and models stay).

**The Fedora package** (0.21.0): `packaging/fedora/phosphor-local-ai.spec`, a small package
that uses what Fedora ships: its Python and Qt, `llama-cpp` for the engine and
`python3-pywhispercpp` for speech. It downloads no programs; models and voices are fetched
as everywhere else. Fedora's llama.cpp runs on AMD cards (ROCm) and on the processor, so an
NVIDIA card isn't used unless you name a llama-server of your own in `config.toml`.

Phosphor runs on **Linux, on 64-bit Intel and AMD processors** (x86_64): Rocky, Fedora, RHEL, Ubuntu, Mint, Debian, Arch and the rest. Not Windows or macOS.

**The AppImage** (nothing to install): download `Phosphor-<version>-x86_64.AppImage` from the [newest release](https://github.com/The-Cate-Tech/phosphor/releases/latest), then, in the folder you saved it to:

```bash
chmod +x Phosphor-*-x86_64.AppImage && ./Phosphor-*-x86_64.AppImage
```

**If it says FUSE isn't available:** the AppImage mounts itself with FUSE. Install `fuse3` (`sudo apt install fuse3`, `sudo dnf install fuse3`, `sudo pacman -S fuse3`), or start it with `./Phosphor-*-x86_64.AppImage --appimage-extract-and-run`, which needs nothing.

It carries Whisper small.en, so the mic works from the first start with nothing to download (`/whisper` fetches bigger ones). Every AppImage is built by GitHub from the tagged source, in public ([the build file](.github/workflows/appimage.yml), and each build's log under Actions), and the release's `SHA256SUMS` checks it: `sha256sum -c SHA256SUMS --ignore-missing`.

On its first start it asks where your models are (or uses `~/Phosphor/models` if you have none yet), and offers to add Phosphor to your app menu and a `phosphor` command. Both are unticked until you tick them; `/menu remove` takes them out again.

It carries its own Python and Qt, and the licences and notices of everything inside (`--appimage-extract`, then `usr/share/doc/phosphor`). On its first start it asks once to fetch the engine (llama.cpp: tens of MB for the processor or Vulkan build, up to about 1 GB with NVIDIA's CUDA runtime) and the voice (Kokoro, 326 MB). Whisper small.en is already inside. Whisper runs on the processor in the AppImage. For Whisper on the graphics card, use the installer instead. `scripts/build-appimage.sh` builds the AppImage from source.

**The manual:** CH7 (Alt+7, or `/manual`) explains what Phosphor is, every button and command, and what the words around models mean, as questions and answers. Ask the model about Phosphor and it answers from the manual. Since 0.20.0 it also shows the guide of each other Phosphor app you have installed, and lists the whole set of apps, so "how do I scan a document?" gets a real answer. In the Simple view it's under ⚙ → Manual.

**Updating the AppImage:** click the version number in the bottom-right corner (or type `/update`). Phosphor asks GitHub then, and only then; if there's a newer version it turns into `↑ v…`, and a second click asks before it downloads. The new AppImage replaces this one only after its signature and checksum match (the signature is made on the maintainer's own computer, so a stolen GitHub account can't forge one), and the old one is kept as `Phosphor-x86_64.AppImage.old`. Installed from source? `/update` tells you the `git pull` and `./install.sh` instead.

**From source, with git** (the full install: Whisper on the graphics card too):

```bash
git clone https://github.com/The-Cate-Tech/phosphor && cd phosphor && ./install.sh
```

At the end it offers, once, to set up a private search engine of your own (SearXNG, below); the answer is no unless you type y.

**One line** (it downloads the newest release, checks it against the release's `SHA256SUMS`, then runs `install.sh`; read it first if you like, as you should with any `curl | bash`):

```bash
curl -fsSL https://raw.githubusercontent.com/The-Cate-Tech/phosphor/main/scripts/get-phosphor.sh | bash
```

Debian doesn't install `curl` by default: `sudo apt install curl` first if it says `curl: command not found`.

**From a release's source archive** (`phosphor-<version>.tar.gz` under the release's Assets; it unpacks into `phosphor-<version>/`):

```bash
tar xzf phosphor-*.tar.gz && cd "$(tar tzf phosphor-*.tar.gz | head -1 | cut -d/ -f1)" && ./install.sh
```

**With no internet at all: the offline packs.** Make them once on any computer that is online, from Phosphor's own folder (a clone or an unpacked release; about 40 GB for all of them; name packs to make fewer):

```bash
scripts/make-offline-packs.sh ~/Phosphor/offline-packs
```

It fetches every file from its publisher, checks each against the publisher's SHA-256, and cuts the result into `phosphor-<version>-offline-*.tar` parts under 2 GB each (for USB sticks, FAT32 disks and GitHub's limit), with a `SHA256SUMS-offline-<version>` for the parts. Stopped halfway, it picks up where it was. Keep that folder: it's your whole Phosphor, intact, for any computer.

On the computer without internet, put the parts beside the same version's `phosphor-<version>.tar.gz`, unpack them all there, and install. Nothing is downloaded. In that folder (`V` is the version on the parts' names, for example `V=0.18.0`):

```bash
V=0.18.0; sha256sum -c SHA256SUMS-offline-$V && tar xzf phosphor-$V.tar.gz && for f in phosphor-$V-offline-*.tar; do tar xf "$f"; done && cd phosphor-$V && ./install.sh
```

| Pack | What it holds | Size |
|---|---|---|
| wheels | every Python package, for Python 3.12 and 3.13, and Whisper's GPU libraries (`--gpu-whisper`) | 1.9 GB |
| core | Kokoro (every variant, every voice), the Piper voice, Whisper tiny.en, base.en, small.en | 2.2 GB |
| whisper | every other Whisper model: tiny, base, small, medium, medium.en, large-v3, large-v3-turbo, distil-large-v3 | 10 GB |
| engines | llama.cpp b12774 (v1.1.0): CUDA 13.5 and 12.8 with NVIDIA's runtime, Vulkan, ROCm, CPU, and its source; stable-diffusion.cpp: Vulkan, CPU, and its source | 2.1 GB |
| starter | a first chat model: Gemma 4 E4B heretic (refusals removed), Q4_K_M (5.3 GB), with its vision file (1 GB) | 6.3 GB |
| pictures | the text encoders and VAEs for Z-Image, Qwen Image 2.1 and MiniMax-H3 | 16 GB |

Any subset works: what a pack doesn't bring is simply left for later (Phosphor asks before it downloads anything). Files bigger than a part come in pieces and are joined and checked against each pack's `MANIFEST-*.tsv` (SHA-256) by `install.sh`; `scripts/offline-join.sh` checks a set by hand. Packs install by moving their files into place, so the space isn't used twice; keep the `.tar` parts to install again on another computer.

`scripts/make-offline-packs.sh` runs `scripts/offline_packs.py` (`fetch PACK DEST`, then `parts DEST OUT PACK VERSION`) for each pack; `offline_packs.py list` says what each holds.

Licences in the packs: everything may be shared except as noted. NVIDIA's CUDA runtime (engines) comes from llama.cpp's own release and may be passed on with the software that uses it, under NVIDIA's terms. Qwen Image 2.1's VAE is research-only (non-commercial), and MiniMax-H3's VAEs carry MiniMax's community licence (pictures pack). Keep the pictures pack to your own computers unless you have read those terms.

The installer works in your home folder, with no root needed. It:

- finds Python 3.11 or newer
- creates a private environment in `~/.local/share/phosphor/venv`
- writes the `phosphor` launcher in `~/.local/bin`
- downloads the Kokoro voice (326 MB) and Whisper `small.en` (once), each checked against Hugging Face's SHA-256
- fetches llama.cpp's `llama-server` for your models folder: the CUDA build for NVIDIA, Vulkan for AMD and everything else (`scripts/get-llama.sh`, below)
- creates `~/Phosphor/models`, the folder for `.gguf` files you download
- adds **Phosphor** to your app menu with its icon (with Strata installed, right-click it for **Start with Strata**).
- finishes with `phosphor --check`

It asks for sudo only when something the system should provide is missing, and installs it with dnf, apt, pacman or zypper: a mic and speaker tool (PipeWire's `pw-cat`, or PulseAudio's `parecord`/`paplay` where PipeWire is older than 1.2, as on Debian 12, Ubuntu 24.04 and Mint 22), `python3-venv` on Debian, Ubuntu and Mint, `libxcb-cursor` when Qt needs it for an X11 desktop, OpenMP's `libgomp` and the Vulkan loader for llama.cpp. As root it needs no sudo. Running it again upgrades in place and keeps your settings.

Options:

- `./install.sh --gpu-whisper` adds the CUDA libraries (about 1.5 GB) so Whisper can run on a spare NVIDIA card. Only worth it on two-GPU machines (see below).
- `./install.sh --llama=vulkan` (or `cuda`, `rocm`, `cpu`, `none`) picks the llama.cpp build yourself. `scripts/get-llama.sh BUILD` switches later; `PHOSPHOR_LLAMA_DRYRUN=1 scripts/get-llama.sh` only says what it would fetch.
- `./install.sh --starter` also downloads the starter model that suits the machine.
- `PHOSPHOR_SKIP_DOWNLOADS=1 ./install.sh` skips the voice, Whisper and llama.cpp downloads.
- `./install.sh --uninstall` takes this install out again (the app, its menu entry, icons and
  command) and keeps your settings, chats and models. Use it before moving to the RPM.

On Bazzite (and other image-based Fedoras) everything still installs in your home folder. If a system tool is missing, the installer tells you the `rpm-ostree install` line instead of trying dnf. Rocky is where Phosphor is built and used every day. The installer also passes in clean Rocky 9, Debian 12, Ubuntu 24.04 and Arch containers; Fedora, Bazzite, CachyOS and Mint on real hardware are next (`docs/HARDWARE.md`).

### Upgrading

If you never edited `config.toml`, it's replaced with the new one and the old file is kept as `config.toml.old.bak`. If you edited it, your file is kept (backup: `config.toml.bak`) and the installer only adds what is new, such as the `[models]` and `[llamacpp]` sections. Anything missing from your file uses its default.

## Machines

`phosphor --check` shows everything it detected and the exact Strata command it will run.

| Hardware | What Phosphor does |
|---|---|
| **Any Ryzen** (or other x86-64 with AVX2) | Whisper uses every physical core between turns. Piper is limited to 2 threads so it doesn't slow Strata while it talks. The CPU temperature comes from the Ryzen sensor (`k10temp` Tctl). |
| **AVX-512 Ryzen** (Zen 4 / Zen 5, e.g. 9900X) | Shown in the readout. Whisper's CPU engine uses it automatically. |
| **NVIDIA card under 12 GB** (4060 laptop or desktop) | Starting Strata uses the laptop-proven flags: `--mtp off --context 8k`. |
| **NVIDIA card 12 GB or more** (4070 Ti Super) | Starting Strata lets it pick context and keep its draft layer, which Strata measures as faster. |
| **Two NVIDIA cards** (4070 Ti Super + 4060) | With `--gpu-whisper`, Whisper moves to whichever card Strata isn't using, if it has 3 GB free. |
| **AMD Radeon** (RX 5000 to 9000, and the 680M/780M/890M built into Ryzen chips) | Gauges read the card through the kernel (load, memory, temperature, power, PCIe link). Folder models run on it through llama.cpp's Vulkan build. |
| **Intel graphics** | Not supported yet; models run on the CPU. Small models on 12th/13th gen integrated graphics are the test that decides (`docs/HARDWARE.md`). |
| **No graphics card** | Everything still works on the CPU. `/get` picks a starter model small enough for it. |
| **RAM** | Strata is started capped at total RAM minus 4 GB, so a model that doesn't fit gets stopped instead of freezing the desktop. |

Gauges show load, memory, temperature and power for every NVIDIA and AMD card. On laptops, power often reads N/A from the driver. `docs/HARDWARE.md` lists every supported generation since 2019, what is read from each, and the machines and distributions still to test.

Strata itself needs NVIDIA driver 580+ for its CUDA 13 build. `--check` warns if the driver is older.

## The eight CRT channels

Switch with the buttons on the bezel or **Alt+1** to **Alt+8**. A blinking amber light on the bezel means a hidden channel has something new.

- **CH1 ENGINE** shows the engine at work: llama-server's log while Phosphor loads a model from your folder, Strata's monitor when you pick Strata under MODEL, or a bash prompt from **$ SHELL**. Click it and type; your keys go straight to the program.
- **CH2 CHAT** is the conversation laid out like a terminal session:

```
> what does laudato si say about creation?        what you said
  · the user wants a summary…                     the model thinking (dim)
$ vatican_documents "laudato si creation"         a lookup, written as a shell command
  ↳ 5 results · Laudato si' (24 May 2015)         what came back
Laudato si is Pope Francis's 2015 encyclical…     the answer, typed out teletype-style
  [35.5 tok/s · first word 3.0s]
```

The bottom line of CH2 is a **command line**. Type a question and press Enter, the same as the text box, or a `/command` (next section). It also supports:

- **Tab** to complete commands, their arguments and file paths
- **Up / Down** to recall earlier lines
- **Esc** to clear the line, **Ctrl+L** to clear the screen
- **Ctrl+V** to paste
- **Ctrl+C** to hush the current answer

On both channels, like a real terminal:

- **drag** to select, **double-click** a word, **triple-click** a line. On Linux the selection is also ready for **middle-click** paste.
- **Ctrl+Shift+C** copies, **Ctrl+Shift+V** pastes. On CH1 a paste goes to the program, wrapped as a bracketed paste when bash asks for one.
- **mouse wheel** or **Shift+PgUp / Shift+PgDn** scrolls back through 1,000 lines. A badge shows how far back you are, and typing returns to the live screen.
- **right-click** for the menu: copy the selection, everything on the channel, the last answer, the whole conversation, or the last exchange raw.

The right end of that line shows what the AI is doing (thinking…, searching…, speaking).

- **CH3 STATS** is the machine at a glance, redrawn every two seconds while it shows: CPU and its generation, RAM, the distribution, each GPU with its PCIe link (now and at most), live load, memory, temperature and power, the model and engine in use, the last answer's numbers (generation and reading speed, exact token counts from Phosphor's own engine), the session, the benchmark table for this machine and the last benchmark in full.
- **CH4 EXPERTS** shows where the current model's bytes live (below).
- **CH5 VRAM** (`/vram`) is a task manager for graphics memory (below).
- **CH6 PICTURES** (▣ PICTURES / VIDEO) draws with a picture or video model from your folder, and shows what you made inside the glass, videos playing (below).
- **CH7 MANUAL** (`/manual`) is the manual, and after it the guide of every other Phosphor app installed on this PC.
- **CH8 CAST** (`/cast`) is twelve characters to pick and talk to (below).

The pages are text: select and copy them like anything else, or `/copy stats`. Nothing on them runs while they are hidden. PgUp/PgDn scroll a long page, R redraws.

When you ask something, the CRT jumps to CH2 on its own (`ui.crt_follow`). Press Alt+1 to watch Strata's tok/s while it answers. The teletype speeds up when the model gets ahead of it, so it never lags behind the voice.

## Commands, and learning as you go

Type these on CH2 (or in the text box). Tab completes them.

| Command | What it does |
|---|---|
| `/help`, `/tour` | the command list; the two-minute explanation of the parts |
| `/start [reset, off]` | the guided first run (shown on the first start): get a model, load it, ask it, look at CH3 and CH4, benchmark it, ask the doctor. Phosphor notices each step as you do it and says what is next |
| `/model [n or name]` | lists your folder models first, then LM Studio's and Strata, with fit badges, or switches to one |
| `/import [move, link, copy, undo]` | finds the models LM Studio and Alpaca have; with a mode, brings them into your folder (below) |
| `/engines [names]` | which engines MODEL shows: `/engines phosphor` for only your own folder, `/engines all` for everything |
| `/doctor` | why the model runs as fast as it does, and what would help, with rough numbers (below) |
| `/compare 1 2 [-- question]` | the same question to two (or three) models, speeds and answers side by side (below) |
| `/card` | a 1200×630 picture of your last benchmark, saved to `~/Pictures/Phosphor` and put on the clipboard |
| `/character [name\|off\|list]` | role-play, co-writing and screenwriting with a character card (no name: the library) |
| `/story save\|load\|remember` | the whole story as one Markdown file; continue one; have the model update the story so far |
| `/persona [name]` | swaps the personality and keeps the conversation: *plain* (no hidden instructions at all), *assistant*, *creative*, *teacher* (one idea at a time, checks you followed), *coach* (a Linux terminal coach for bash on Rocky) |
| `/temp`, `/think`, `/web` | temperature, Strata's thinking, web lookups, each with a one-line explanation |
| `/net [watch, stop]` | what Phosphor and the programs it started are connected to right now, read from `/proc` (nothing sent); `watch` notes each new connection, `stop` sums it up |
| `/read FILE` | gives the model a text, Markdown, code, PDF (needs `pdftotext` from `poppler-utils`), Word `.docx` or LibreOffice `.odt` file. It goes with your next question and never leaves the machine. Dropping a file on the window does the same. Long files are cut to fit the model's context. |
| `/fit [name]` | which of your models fit in graphics memory, and roughly how fast they'll run (below) |
| `/bench`, `/bench full`, `/bench list` | measures the current model (below) and keeps a speed board of your models in `~/.local/share/phosphor/bench.csv` |
| `/gpu [n, all, cpu]` | lists your graphics cards with their PCIe links and what llama.cpp sees, or moves a folder model to another card |
| `/gpu off n`, `/gpu on n` | switches a card off for Phosphor: its own engine, Strata and Whisper leave it alone (a slow second card, say) until you switch it back on |
| `/mtp [on, off, 1-4]` | multi-token prediction: a model with MTP heads drafts its next tokens and checks them in one pass, often 25-65% faster; for Strata, its own `--mtp` switch |
| `/font [screen, ui] name`, `/font size n` | the screen's font and the interface's, chosen separately; `/font` lists them |
| `/context [n]`, `/moe [n, all]` | context size, and how many layers keep their experts in system RAM, for a folder model |
| `/folder [add, remove, open, scan]` | your models folders and what is in them |
| `/welcome` | the first-start screen again: where your models are, and (AppImage) the app menu |
| `/menu [add, remove]` | the AppImage's menu entry and `phosphor` command: what is there and whose, add them, take them out |
| `/get [name]` | a small starter model, downloaded into your folder |
| `/experts [on, off]` | shows CH4, or switches the experts tracking off |
| `/testlog [ok, partial, fail, list]` | records that this version works (or not) on this machine and distribution |
| `/decode [name]` | explains a model name: `Qwen3.6-35B-A3B-UD-Q4_K_XL` is Qwen 3.6, 35 billion parameters with 3 billion active per token, 4-bit Unsloth Dynamic quantization… |
| `/explain [term]` | an offline glossary of 31 terms: token, context, quantization, MoE, VRAM, offload, PCIe, bandwidth, CUDA/ROCm/Vulkan, prompt processing, integrated graphics, abliterated and more |
| `/system` | shows the hidden instructions the model gets before your first message |
| `/stats` | this session: questions, average speed, tokens, lookups, how full the context is |
| `/save` | the conversation as Markdown in `~/Documents/Phosphor/` |
| `/copy [all, screen, raw, log, stats]` | copies the last answer, the whole conversation, everything on the CRT channel, the last exchange raw, llama-server's command line and log, or the STATS page as text |
| `/raw [n]` | shows what was really sent and streamed in the last (or nth last) exchange |
| `/tokens` | the last reply in alternating colours, one colour change per streamed token |
| `/forget`, `/clear` | clear the model's memory; clear the screen |

Each answer's stats line now shows how full the context is (`ctx 1.2K/8.0K`), and so does the status bar. It turns amber near the limit, which is when a long chat starts forgetting its beginning.

**How `/fit` estimates.** A model needs about its file size in memory, plus room for the conversation (the KV cache, about 0.015 GB per thousand tokens per billion parameters) and half a gigabyte of working space. Speed is mostly memory bandwidth: every token reads the active weights once, so tok/s ≈ 0.7 × the card's bandwidth ÷ the bytes read. Phosphor knows the bandwidth of the RTX 20, 30, 40 and 50 series (laptop and desktop), the GTX 16 series, Radeon RX 5000 to 9000, and the common Ryzen integrated graphics. These are rules of thumb, labelled as such. On the laptop's RTX 4060 an 8B model at Q4 comes out at about 37 tok/s, and a 12B spills into RAM at about 10.

## Using it

The buttons are grouped by job, top to bottom:

| Group | Control | What it does |
|---|---|---|
| **TALK** | **◎ VOICE** | Hands-free mode. It listens, ends your turn after a pause, answers, then listens again. |
| | **● TALK [F9]** / hold **F9** | Push-to-talk: hold it while you speak |
| | **✕ HUSH** | Cuts off the answer (generation, lookups, speech) and stops a picture being drawn |
| | SPEAK / BARGE-IN | Read answers aloud; interrupt the AI by talking over it |
| | **◐ THINK** | How long the model reasons before answering: none, low, medium, high. Default is *none*, which answers right away and is best for voice. Strata's own default is *high*. |
| | **⟲ FORGET** | Clears conversation memory |
| **MODEL** | **⌬ MODEL** | Switch models. The LLAMA.CPP tab is your models folder; LM Studio and Strata get their own tabs when installed. Picking Strata starts it in the CRT (CH1). A picture model opens in CH6. GET STARTER and IMPORT are here too (below). |
| | **⏏ UNLOAD** / **↻ RELOAD** | Takes the model out of memory, so its graphics memory and RAM are free for a game, Resolve or another program, and brings it back. Also `/unload`, `/reload`, and `POST /v1/models/unload` over Phosphor Link. |
| | **GPU ● RTX 4070 Ti SUPER 16G ○ RTX 3050 8G** | One button per graphics card. Lit (●) means Phosphor may use it; click to switch a card off (○) or on for Phosphor's engine, Strata, Whisper and the picture engine. The model reloads on the cards that are on. Same as `/gpu off N`. |
| | **⚙ ENGINE** | Phosphor's llama.cpp builds: update, switch, keep copies (`/llama`) |
| | **▶ BENCH** | Measure the loaded model (`/bench`) |
| | **⤓ STATS IMAGE** | Your last benchmark as a picture to share (below) |
| **MAKE** | **▣ PICTURES / VIDEO** | CH6: draw with a picture model, browse what you made |
| | **⚒ TOOLS** | What the model may use: AUTO, ON or OFF per tool |
| **SYSTEM** | **◑ LOOK** | CRT, MODERN, GLASS, SYNTHWAVE |
| | **Aa FONT** | The screen's font, the buttons' font, and the size (`/font`) |
| | **$ SHELL** | A normal bash prompt in the CRT |
| | **⚑ BUG REPORT** | Something went wrong? Saves a report to `~/Phosphor/bug-reports` and copies it, for you to pass on. Phosphor sends it nowhere (below). Also `/bug what happened`. |

Above the groups: CHAT · WRITE · CODE · STUDY · STORY, the job at hand (instructions, temperature, length and thinking in one press).

### When something goes wrong: `/bug`

**⚑ BUG REPORT** (or `/bug the engine window froze when I pressed USE`) writes one text file to `~/Phosphor/bug-reports` and copies it to the clipboard. **Phosphor sends it nowhere**: you paste it or attach it yourself, to whoever is helping. `/bug open` shows the folder.

What is in it: Phosphor's version and how it was installed, your hardware, the engine and model, your settings, every time the window stopped responding for a second or more (with the exact line of code it was stuck on), errors nothing caught, Phosphor's own messages and command names, and the last lines of the engine's log.

What is never in it: your conversation. No question, no answer, nothing you dictated. Where one of Phosphor's own messages repeats words you typed (a personality's name, a picture's description), they are struck out as `[your words]`. Your home folder, user name, computer name, other accounts' folder names, the addresses of other computers and anything shaped like a key are removed too. Read it before you share it all the same.

Freezes and crashes are written to `stalls.log` and `crashes.log` in `~/.local/share/phosphor` the moment they happen, so a freeze you had to end by force is still there for the next `/bug`.

On a short screen (a 1080p laptop at 125% or 150%, or 1366×768) the scopes and the transcript give way first; buttons keep their size and shorten their labels ("◑ LOOK: SYNTHWAVE" becomes "◑ SYNTHWAVE") rather than being cut off, and on a screen shorter still the panel scrolls.

The lamps follow each turn: LISTEN → HEAR → STT → THINK → WEB → SPEAK. **MIC** is your microphone and **VOICE** is the model's voice as it speaks.

Only the **answer** is spoken. The model's reasoning shows in grey in the transcript but isn't read aloud. If you want it read too, set `speak_thoughts = true`.

Thinking gets its own token budget on top of the answer's (`max_tokens`). Qwen can still think until the budget runs out, and before 0.2.2 that meant no answer at all. Now Phosphor notices, says so in the transcript, and asks again with thinking off, so you always get an answer.

Requests with instructions (any personality but *plain*, or when tools are offered) include today's date as a plain fact. Without it, Strata's model assumed it was still 2024 and insisted Pope Leo XIV didn't exist. Phosphor also keeps the findings from your most recent lookup, so "read me what you found" works on the next turn.

## Your models folder (start here)

A model is one `.gguf` file. Phosphor runs every `.gguf` in `~/Phosphor/models` (and in folders below it) with llama.cpp's `llama-server` on a local port (8083), and stops it again when you switch away or quit. No other app is needed. Three ways to fill the folder, all shown in the MODEL window when it is empty:

1. **⇩ GET STARTER** (or `/get`): a small free model picked for this machine, downloaded from the publisher's Hugging Face page.
2. **⇄ IMPORT** (or `/import`): the models you already have in LM Studio or Alpaca (below).
3. **▤ OPEN FOLDER**: drop any `.gguf` you downloaded in (or onto Phosphor's window). It shows up by itself once it has finished copying. On Hugging Face, search for a model's name plus "GGUF"; pick a file a little smaller than your graphics memory. `~/Phosphor/models/README.txt` says the same, for whoever opens the folder first.

**The MODEL window** opens on the **PHOSPHOR** tab: your folder's models, run by Phosphor itself. **LM STUDIO** and **STRATA** tabs appear only when you have them; **ALL** shows everything. `/engines phosphor` (or `[models] sources` in config.toml) hides the others entirely. Phosphor remembers the last model; a folder model loads by itself when Phosphor opens (`[llamacpp] autostart`), while LM Studio and Strata wait for you, since they are other programs. A fresh install with no model shows the guide on the boot screen and in `/start`.

**+ ADD FOLDER** (or `/folder add ~/Downloads`) adds more folders; `[models] folders` in config.toml does the same.

Each file's header is read when the folder is scanned, so the list shows what is really inside: the architecture, layers, how many experts a mixture of experts has and how many fire per token, the trained context, the quantization. Split models (`-00001-of-00003.gguf`) are listed once, with all their parts counted.

For a folder model the MODEL window has three more settings, also on CH2:

- **Run on** (`/gpu`): auto (the fastest card alone when the model fits there, every card fastest first when it doesn't), one card, all cards split by layers, or the CPU only. Phosphor matches your choice to llama.cpp's own device names (`CUDA1`, `Vulkan0`) by name and memory when it starts the server, and says which card it chose. A card switched off with `/gpu off n` is never used, whatever is picked.
- **MTP** (`/mtp`): on by itself when the model's file has multi-token prediction heads (often published with `-MTP` in the name) and your llama.cpp build knows `draft-mtp`. Benchmarks and the stats image say when it was on, since it changes the speed.
- **Context** (`/context`): 0 keeps the model's default, trimmed by llama.cpp to what fits.
- **Experts in RAM** (`/moe`): for a mixture of experts bigger than the card, keep the first N layers' experts in system RAM, or all of them (Strata's approach).

**Starter models.** `/get` lists three small Apache-2.0 models and marks the one that suits the machine: Qwen3 0.6B (runs on anything, even integrated graphics or a plain CPU), Qwen3 1.7B (fits a 4 GB card), and Nuro AI's Avalon 2B. The download resumes if interrupted, and nothing else is sent. Models are files you run: only use publishers you trust.

A model that fails to load, or crashes llama-server outright (some files are made for another engine, or use an architecture this llama.cpp doesn't know), is marked **✗ crashed on b12017** (or *failed*) in the MODEL window and in `/model`, with the reason when you select it. The mark lasts only while the same llama.cpp build and the same file are in place: a newer llama.cpp, or a replaced file, gets a fresh try, and a load that works clears it. You can still double-click a marked model to try again.

**Just drop it in.** Copy or drag any `.gguf` into `~/Phosphor/models` (sub-folders are fine), or drop it straight onto Phosphor's window. Phosphor notices it as soon as it has finished copying, with no RESCAN and no restart, and lists it under MODEL. It also says on CH2 whether it can run it. Dropped on the window, a file on the same drive is hard-linked (instant, no extra space), else copied. If no model was loaded yet, the first one that can run loads by itself.

**What can and can't run.** GGUF is llama.cpp's own format, and Phosphor checks each file against the llama.cpp you have before loading it:
- **Not a chat model:** image and video models packed as GGUF (Flux, Qwen-Image, Wan…) and vision projectors have no text tokenizer, so they're marked and not loaded.
- **Needs a newer llama.cpp:** the header names an architecture your llama.cpp build has never heard of. Phosphor reads that from the build's own library, and only says so when it's sure.
- **Crashed or failed on this build:** remembered from an earlier try, as above.

**`/llama`** shows the llama.cpp build in use and the release this Phosphor was tested with. **`/llama update`** fetches the newest llama.cpp release, of the same kind (CUDA stays CUDA, Vulkan stays Vulkan). The model is unloaded first, so nothing runs on files being swapped and the new build's checks see the whole card, and it loads again when the update is done (on the build you had, if the update fails). The build in use stays until the new one starts. The one before it stays installed, and every older build is moved whole to `~/Phosphor/engines/builds`, never deleted, so **`/llama use pinned`** (or `/llama use b12017`) goes back in seconds with no download. Your choice survives reinstalling Phosphor. Support for new model types lands in llama.cpp first, often within days of a model's release.

### PICK FOR ME

**MODEL > ✦ PICK FOR ME** (or `/pick code`) asks what you want to do and suggests three models that suit this computer: the best it runs well, the fastest good one, and a small one. Every one is Apache-2.0 (no "publisher's own terms"), a single `.gguf` from its publisher or a well-known packager on Hugging Face. One click downloads it into your folder and loads it.

How it matches the machine: a model that fits in graphics memory with room to talk is **fast**; a mixture-of-experts model (Qwen3.6 35B-A3B, Qwen3 Coder 30B-A3B, gpt-oss 20B) whose experts fit in system RAM while the card does the rest is **quick**, because only about 3B of its weights are read per token; a dense model bigger than the card runs **slowly**, part on the processor. On an 8 GB laptop with 32 GB of RAM that makes Qwen3.6 35B-A3B the pick for most jobs and Qwen3.5 9B the fast one; on a 16 GB card with 128 GB of RAM, Mistral Small 3.2 24B leads for writing and Mistral Nemo 12B for stories.

### Checksums: `/manifest` and `/verify`

Every download through Phosphor (`/get`, PICK FOR ME, `phosphor --get-model`) is checked against Hugging Face's SHA-256 as it arrives; a file that doesn't match is deleted, not kept, and one whose checksum can't be fetched isn't used until it can. It is then added to `SHA256SUMS` in your models folder, in the format `sha256sum` reads, so you can check them without Phosphor:

```bash
cd ~/Phosphor/models && sha256sum -c SHA256SUMS
```

`/manifest` (or `phosphor --manifest`) adds every other `.gguf` in the folder. `/verify` (or `phosphor --verify`, which exits 1 if anything changed) reads every file again and compares: ✓ unchanged, + new, ✗ changed or damaged, − missing. `/verify online` also asks Hugging Face for the checksum of files whose source Phosphor knows, and nothing else. Hashes are remembered by size and date, so `/manifest` only reads new or changed files; `/verify` always reads everything, which is its point.

### Importing from LM Studio and Alpaca

LM Studio keeps plain `.gguf` files in `~/.lmstudio/models` (or its moved downloads folder); they keep their `publisher/model/` layout in your folder. Alpaca runs its own copy of Ollama, which keeps models in `~/.var/app/com.jeffser.Alpaca/data/.ollama/models` as checksum-named "blobs" plus a small manifest per tag. The model blob is a `.gguf` already, so it only needs a name: `ollama/qwen3-8b/qwen3-8b.gguf`, with a vision model's projector beside it as `mmproj-…`. Ollama's own install (`~/.ollama/models`, `$OLLAMA_MODELS`, or the system service's folder) is found the same way. A blob that is not a `.gguf` (a format only Ollama runs) is listed and left alone.

Three ways to bring them over:

- **move**: the files leave LM Studio and Alpaca, which no longer have them. Instant on the same drive. For Ollama the tags' manifests go into `~/Phosphor/models/.imported-manifests`, so Alpaca doesn't list a model whose file is gone.
- **link**: a hard link; the same file appears in both places, using no extra space, and both apps keep working. Same drive only.
- **copy**: a second full copy.

Nothing is ever overwritten, every file is logged before it is touched, and **undo** puts the last import back exactly as it was. From a terminal:

```bash
phosphor --import all                 # a dry run: what would happen, nothing touched
phosphor --import all --yes           # move them (add --mode link or --mode copy)
phosphor --import alpaca --yes        # only Alpaca (or lmstudio)
phosphor --import all --from /mnt/big/models --yes   # another folder or Ollama store
phosphor --import-undo                # put the last import back
```

In the app: `/import` shows the dry run, `/import move` (or `link`, `copy`) does it, `/import undo` reverses it, and **MODEL → ⇄ IMPORT** lets you tick which ones. If the last model you used came from LM Studio and was imported since, Phosphor finds it in your folder at the next start.

## Keeping it yours: self-hosting for the long run

Everything Phosphor needs to run a model lives on your own drives, and keeps working with no internet:

- **Your models** are plain `.gguf` files in `~/Phosphor/models`. Each one is complete in itself: the weights, the tokenizer and the chat template.
- **Your engine archive** is `~/Phosphor/engines`. Every llama.cpp release Phosphor downloads is kept there exactly as published, with the source code of the same release and checksums (`sha256sum -c SHA256SUMS`). Every file is checked again each time it is used. Nothing in it is ever deleted by Phosphor; a damaged file is set aside as `.bad`.
  - `/llama use b12017` switches to an archived release with no internet.
  - If the prebuilt files ever stop working on your system, `README.txt` in the archive gives the three commands that build `llama-server` from the kept source.
  - `/llama archive` keeps a copy of the build you have now. Builds installed before 0.10 aren't in the archive until you do this.
  - **Installed builds are kept too**, ready to run, in `~/Phosphor/engines/builds`: the build in use and the one before it stay installed, and every older one is moved there instead of being deleted (since 0.12.1). `/llama` lists them with their sizes. Delete one there yourself when you want the space; `PHOSPHOR_LLAMA_NOARCHIVE=1` keeps nothing, for a small disk.
- **Copy both folders** to another drive or your NAS now and then. To keep the archive on the NAS permanently, make `~/Phosphor/engines` a link to a folder there.

**Updates are yours to choose.** Phosphor ships pinned to the llama.cpp release it was tested with and never updates by itself.
- `/llama check on` (or the box in ⚙ ENGINE) asks github.com once a day whether a newer release is out, and only tells you.
- `/llama update` installs the newest release, unloading the model first and loading it again after. The build you had stays installed, so `/llama use pinned` goes back.
- With the check off, Phosphor never contacts the internet by itself.

**If llama.cpp itself went away.** It is MIT-licensed, so your archived copy, its source included, is yours to keep, build and share. The project has thousands of forks, and distributions such as Fedora package it, so `command = "/path/to/llama-server"` under `[llamacpp]` runs any compatible build, including forks. Beyond llama.cpp, Phosphor talks to any server with the common OpenAI-style API: LM Studio, Ollama, koboldcpp, vLLM, llamafile and others. Add one as a `[[profiles]]` entry in the config and it appears under MODEL's OTHER tab.

**Models with open licences.** MODEL shows each model's licence from its file. **Open** (Apache-2.0, MIT and the like) means yours to use, change and share for any purpose. **The publisher's own terms** (Llama, Gemma and others) are often fine for personal use but come with conditions. The `/get` starters are all Apache-2.0.

## Benchmarks: `/bench` and `/bench full`

`/bench` is one run: the same prompt every time, temperature 0, thinking off where it can be, 300 tokens. `/bench full` is what a review would do:

- three generation runs; the median counts, and each run is shown
- one run with a 1,500-token prompt, for **reading speed** (prompt processing): how fast the model takes in what it is given, which decides how long a long chat or a file takes before the first word
- the hardware sampled twice a second throughout: every GPU's load and power (average and peak), memory used, temperature, and its **PCIe link while busy** (the highest link seen and the average generation, next to the most the slot can do), plus the CPU's load

Token counts come from the server when it reports them (Phosphor's own engine does, exactly); otherwise they are estimated from the streamed pieces, and the result says which. Every run is a row in `bench.csv` with the machine, distribution, engine, device and context. CH3 shows the best run per model on this machine.

### Every model at once: `/bench all`

`/bench all` loads each model in your folders in turn (smallest first), benches it, and puts back the model you had. Models Phosphor knows won't run on this llama.cpp (image models, architectures newer than the build, ones that crashed on it) are skipped with the reason. The table is printed on CH2 and saved to Downloads as `phosphor-bench-all-DATE.csv` and `.json`, with no user name, home folder or computer name in either. `/bench all full` does full benches. HUSH stops after the model being benched.

Without a window (over SSH, from cron): `phosphor --bench-all` (`--full` for full benches).

## `/doctor`: why is it this fast?

Generating text is mostly limited by how fast the model's bytes can be read, so the doctor starts there and puts a rough number on each fix:

- **spilling out of graphics memory**: how much lives in system RAM, the speed-up if it all fit, and the options: a smaller quantization of the same model that would fit (named, with its size), a shorter context, or for a mixture of experts `/moe all` instead of splitting whole layers. Experts in RAM on purpose (`/moe`) are called normal, not a fault.
- **part of the model on the disk**, **the card not used at all** (the CPU build, or the CPU picked), **the integrated GPU getting a share** under Vulkan's `auto`
- **the PCIe link** from the last `/bench full`: below the slot's maximum, or stuck at its idle speed under load
- **heat** (85°C and up), **battery power** on a laptop, **other programs holding graphics memory**, LM Studio or Strata still loaded
- **the answer itself**: thinking several times longer than the answer, a slow first word on a short prompt, speed well under what the memory allows

The estimates come from memory bandwidth; `/bench` before and after is the proof.

## Looks: CRT, MODERN, GLASS, SYNTHWAVE

The **LOOK** button (beside BARGE-IN) steps through four looks, live; `/theme` lists them and `/theme modern` picks one. Your choice is remembered. A new install starts in **MODERN**; anyone who used Phosphor before keeps **CRT**. `[ui] theme` in the config sets the first look instead.

| CRT: the original tube and control panel | MODERN: flat, no screen effects, calm colours |
|---|---|
| ![CRT](docs/looks/chat-crt.png) | ![MODERN](docs/looks/chat-modern.png) |
| **GLASS**: modern and slightly see-through | **SYNTHWAVE**: 80s neon, glow and soft scanlines |
| ![GLASS](docs/looks/chat-glass.png) | ![SYNTHWAVE](docs/looks/chat-synthwave.png) |

Each look covers everything: the panel, the screen's colours (the CH2 to CH4 pages included), the monitor case, the scopes, the gauges and the stat card. GLASS needs a see-through window, which has to be set before the window first opens: switch to it and it fully takes effect the next time Phosphor starts. It relies on your desktop's compositor (GNOME and KDE have one); without one the see-through parts show black. The CRT look still follows `scanlines`, `bloom` and `phosphor` (color, green or amber) in `[ui]`.

*The GLASS picture is laid over a made-up desktop so the effect shows.*

### Fonts: `/font`

The screen (the chat, logs and pages) and the interface (buttons, labels) each take a
font of their own, in every look: `/font` lists them, `/font screen vt323` and
`/font ui inter` pick one, `/font size 14` sets the screen's size, `/font reset` goes back.
They all ship with Phosphor under the SIL Open Font License, so nothing is downloaded:

- **Modern:** JetBrains Mono, IBM Plex Mono, Share Tech Mono, and Inter for the interface.
- **Retro:** VT323, the dot-matrix letters of a 1980s DEC terminal.
- **Bleeding:** Creepster and Nosifer, letters that drip. They aren't monospaced, so the
  screen's columns run a little ragged; Nosifer is wide, best at a smaller size.

| VT323 | Creepster, screen and buttons |
|---|---|
| ![VT323](docs/looks/font-vt323.png) | ![Creepster](docs/looks/font-creepster.png) |

## `/compare` and `/card`

`/compare 1 2` (the numbers from `/model`; `this` means the model in use) asks two or three models the same question, one after the other: each loads on its own with graphics memory freed in between, temperature 0, thinking off where it can be. The speeds go in a table and the answers side by side; which is better is yours to judge. `/compare 1 2 -- your own question` asks something else. Results go to `~/.local/share/phosphor/compare.csv`, and Phosphor goes back to the model you were using.

**⤓ STATS IMAGE** (the button under MODEL, also on the screen's right-click menu) turns your last benchmark into a 1200×630 picture in the look you use, the size social sites preview, and asks where to save it: your Downloads folder to start with (the desktop's own Downloads, whatever its name in your language), then wherever you saved the last one. It goes on the clipboard too. No benchmark yet? It offers to run a quick one and asks where to save when that ends. `/card` saves straight to that same folder without asking, `/card pick` opens the dialog, and `/card ~/somewhere` saves there. It prints everything that decides the number (model and quantization, engine and llama.cpp build, context, how many runs, the card and its PCIe link, power, temperature, CPU, RAM and OS) so a number can be compared like with like. No user or computer name goes on it.

![an example /card](docs/card-example.png)

*An example card, with the stand-in readings from the test setup.*

## CH4: where the experts live

A mixture-of-experts model reads only a few of its experts for each token. Where those bytes sit decides the speed: graphics memory reads at hundreds of GB/s, system RAM at tens, and a model bigger than both is paged from the drive. CH4 shows, for the current model:

- **the file**: total size, routed experts, shared experts, and the rest (attention, embeddings), from its header
- **where the bytes are**: per GPU, system RAM and disk, from the launch settings, and, once llama-server has loaded, what its log says it put on each device, with its cache and working buffers
- **per token**: the bytes each level has to read, that level's bandwidth, and the time it costs, giving a memory-bound ceiling next to the speed `/bench` measured
- **a layer map**: which device holds each layer, and which layers keep their experts in RAM
- **the drive, measured**: the drive's name and kind (NVMe, SATA SSD, hard disk), how much the last answer really read from it, and which layers aren't in memory (marked **D** on the map). When a model is bigger than the RAM there is to spare, this is where it slows down. Linux says what is in memory (`mincore`) and what a program has read (`/proc/<pid>/io`); asking reads nothing from the drive.

The per-token figures are estimates for understanding; the engine's numbers, the drive counts and `/bench` are the measurements. Strata and LM Studio decide their own placement, so for them CH4 shows the file's layout and says so; it still measures the drive from outside: Phosphor finds the process of yours that has the model file, counts what each answer reads (exact, for any engine), and, when the engine maps the file as LM Studio does, which layers aren't in memory (an upper limit, since they don't say which layers they put on the card). `/experts off` (or `ui.experts_screen = false`) stops reading headers and following the engine's log, should it ever get in the way under load.

## CH5: every MB of graphics memory

**Alt+5** or `/vram`. For each card: one bar (Phosphor, other programs, the driver and what can't be seen, free), then every process holding memory, biggest first, with its megabytes. Phosphor's own llama-server is broken down from its load log: **weights** (the model), **KV cache** (the context), **compute buffers**, and the CUDA or Vulkan runtime that makes up the rest. It answers "why won't this model fit?" at a glance: often a browser, a game or DaVinci Resolve is holding a few GB.

It reads NVIDIA's own management library (`libnvidia-ml`, installed with the driver) through Python's ctypes: nothing new to install, nothing sent. Without it, `nvidia-smi` lists compute programs (the desktop then counts as unseen). AMD and Intel cards show the totals from the kernel, not who holds them. A `?` means the driver won't say for that process (some containers do this).

**PICK FOR ME uses it:** a new model is sized for the memory other programs leave free (beyond the desktop's usual share), and the line at the top says who holds the rest. Phosphor's own engine counts as free, because it unloads for the new model.

Process names stay on CH5. They never go into the stats image, `/copy bench` or Phosphor Link.

## CH6: pictures and video

**Alt+6** or **▣ PICTURES / VIDEO**. Pick a picture model under MODEL (it is marked *▣ picture model: opens in CH6*), or type `/model N` on CH6, then type what to draw and press **Enter**. The picture appears in the glass, under the scanlines; a video plays there on a loop.

Phosphor runs these with [stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp) (MIT), the picture-model sibling of llama.cpp:

| Family | Example file | It also needs | Licence of those parts |
|---|---|---|---|
| Z-Image (and Turbo) | `z-anime-base-q8_0.gguf` | Qwen3 4B text encoder (4.3 GB), FLUX VAE (0.3 GB) | Apache-2.0 |
| Qwen Image 2.1 | `qwen-image-2.1-…-BF16.gguf` | Qwen3-VL 8B text encoder (5.0 GB), Qwen Image 2.1 VAE (0.7 GB) | Apache-2.0; the VAE is Qwen's **research licence: non-commercial only** |
| Qwen Image | `Qwen_Image-Q4_K_M.gguf` | Qwen2.5-VL 7B text encoder (4.7 GB), Qwen Image VAE (0.3 GB) | Apache-2.0 |
| Wan 2.2 TI2V 5B (video) | `Wan2.2-TI2V-5B-Q8_0.gguf` | UMT5-XXL encoder (6.0 GB), Wan 2.2 VAE (1.4 GB) | Apache-2.0 |
| MiniMax-H3, e.g. Sulphur-3 (video with sound) | `Sulphur-3-Q5_K_M.gguf` | Qwen3-VL 8B (5.0 GB) with the ClipProj bridge (42 MB), or MiniMax's 32B encoder if you have it; video VAE (5.2 GB), audio VAE (0.6 GB) | encoder Apache-2.0, ClipProj MIT; the VAEs (and the model) **MiniMax-H3 Community License**: free use with restrictions |

A picture model file is only the drawing part. The first time you press Enter, Phosphor checks what else it needs, one step at a time, and **asks before every download**:

1. **stable-diffusion.cpp itself** (37 MB, a pinned release, checked against its SHA-256 and unpacked into `~/Phosphor/engines/stable-diffusion.cpp` with its licence files). It is the Vulkan build: the project publishes no Linux CUDA build, and Vulkan runs on NVIDIA, AMD and Intel cards alike.
2. **The text encoder and VAE.** Copies already anywhere in your models folders are found by name and used. Missing ones are listed with size, source and licence, and go into `picture-parts/` in your models folder, checked against Hugging Face's SHA-256.
3. **Room on the card.** A chat model holding the card is unloaded first, and Phosphor says so (MODEL or ↻ RELOAD brings it back). `free_chat = false` under `[pictures]` keeps it.
4. **The engine** starts on 127.0.0.1 only, on the fastest card that is switched on. Whatever doesn't fit in graphics memory goes to system RAM by itself.

MODEL says what each model makes: *text → text* for chat models, *text → image*, *text → video*, *text → video with sound*. A picture or video model CH6 can't run yet says so and why (Wan's 14B models, which come as a pair, for one), instead of a bare "not a chat model". Looped models (Inkling's `inkling2_loop`) are marked *↻ looped*: they run their layers several times per token, so they think more than their size suggests and are slower per token.

**Files packed for ComfyUI.** Some GGUFs made for ComfyUI (Sulphur-3 is one) store a few tensors flat and keep their real shape in notes only ComfyUI reads, so stable-diffusion.cpp refuses them. CH6 offers to write the real shapes into the file's header: only the first few kilobytes change, the weights don't, ComfyUI still reads it, and the old header is kept beside the file as `NAME.gguf.comfy-header` (the question shows the one `dd` line that puts it back).

Every picture is saved to `~/Pictures/Phosphor` as a PNG with the prompt inside it, and a `.json` beside it with everything that made it (model, size, steps, cfg, seed, seconds), so any picture can be made again. Videos are saved as **WebM** (VP8 video: open and royalty-free, as stable-diffusion.cpp writes it), and play in any browser, VLC or mpv. Videos with sound come from stable-diffusion.cpp as AVI (MJPEG and PCM); with `ffmpeg` installed Phosphor turns them into WebM with VP9 and Opus, and without it keeps the AVI. In the glass they play silently, on a loop; Ctrl+O plays one with sound. To convert one for an editor, `ffmpeg -i in.webm -c:v libvpx-vp9 -crf 30 -b:v 0 out.webm` (VP9) or `-c:v libsvtav1` (AV1).

On CH6, **⤓ SAVE AS…** (top right of the glass, or **Ctrl+S**) saves a copy of the picture or video shown wherever you choose, with its settings file; **▤ FOLDER** opens the folder they're all kept in. With nothing typed: **← →** browse, **Delete** moves the shown one to the trash (after asking), **F5** draws it again with a new seed, **Ctrl+O** opens it, **Ctrl+F** opens the folder, **Esc** or **HUSH** stops a drawing. Commands typed on CH6: `/size 1024x768`, `/steps 30`, `/cfg 4`, `/seed 42` (`/seed random`), `/neg blurry`, `/frames 49` and `/fps 16` for video, `/preview on` (a rough picture every step while it draws), `/stop` (stop the engine and free its memory), `/folder`, `/help`.

Settings, all optional, under `[pictures]` in `config.toml`: `free_chat = false` (don't unload the chat model first), `port = 8199`, `preview = true` (preview while drawing, from the start), `command = "/path/to/sd-server"` (your own build, e.g. a CUDA one you compiled). Pictures go where `[images] folder` says.

stable-diffusion.cpp adds no content filter and no watermark, and Phosphor adds neither, as with any model you bring.

## Phosphor Link: your phone, your other computers, over Tailscale

`/link on` lets your phone ([Phosphor Link](https://github.com/The-Cate-Tech/phosphor-link), for Android and GrapheneOS) or another computer use this Phosphor: chat with its models, switch between them, talk through its Whisper and hear its voice, run a benchmark and get the stats image. `/link pair` shows a QR code to scan.

It listens on this computer's **Tailscale** address only (`100.x.y.z`): not on your home network, not on localhost, not on the internet. Requests from anywhere but a Tailscale address are refused, every request needs the link's token, and ten wrong tokens lock an address out for five minutes. Traffic goes over your tailnet, encrypted by WireGuard. The token lives in `~/.local/share/phosphor/link.json`, readable by you only; `/link new-token` unpairs every device. `/link off` stops it; it's off until you switch it on, and remembered.

**Chats from your phone, answered by your computer (0.17.0).** The phone app is a chat app; your computer is its server. Chats are kept on the computer (`/chats` lists them there too), and a message from the phone is answered exactly as one typed here: the same tools (your SearXNG or DuckDuckGo, Wikipedia, reading a page, pictures through CH6), with the thinking level you pick (off, low, medium, high), streamed live with each tool step. Stop it from the phone; lose signal and the answer is still there when you come back.

**Pictures from the phone (0.18.1).** The app's **🖼** button (or `/image ...` typed in a chat) has CH6 draw it on the computer and send it back into the chat, with or without a chat model loaded. When the computer can't draw right now, 🖼 says why straight away.

The API is the OpenAI one for chat plus Phosphor's own endpoints, chats included: `docs/LINK-API.md` has everything an app needs.

### Phosphor U: models on the phone itself (0.18.3)

Phosphor Link borrows your computer's models. **[Phosphor U](https://github.com/The-Cate-Tech/phosphor-u)** (its own app,
with a **U** on the CRT) runs models on the phone, offline: llama.cpp for any `.gguf`,
Google's LiteRT-LM for `.litertlm` on the GPU, the model's own thinking switch,
personalities (the same ones as here, plus your own), and voice built in: Whisper
listens, Kokoro speaks. Nothing leaves the phone. [Its README](https://github.com/The-Cate-Tech/phosphor-u#readme) has the
details, and why the Tensor TPU isn't usable yet.

### Using another Phosphor's models: `/remote`

On the workstation: `/link on`, then `/link pair`. On the laptop: `/remote add` and the code the workstation showed (`phosphor+link://...`). The workstation's models appear on MODEL's **REMOTE** tab; pick one and the workstation loads it and answers, while speech to text and the voice stay on the laptop. A laptop with an 8 GB card can talk to a 35B model on a 16 GB desktop this way, from anywhere on your tailnet.

## Other models (LM Studio and friends)

Besides your folder, **⌬ MODEL** (or `/model`) has a tab for each engine you have:

- **STRATA**: set up by `[strata]` in config.toml
- **LM STUDIO**: every chat model in your LM Studio library. Phosphor asks LM Studio's server API (`/api/v1/models`) when the server is running, which also says what's loaded. Otherwise it uses the `lms ls` command, or scans `~/.lmstudio/models` (and a moved downloads folder) for `.gguf` files. Vision projectors, embedding models and extra file shards are skipped. **★** marks names that look uncensored (abliterated, Dolphin, Josiefied, Lexi, uncensored…). That is only a guess from the file name.
- saved profiles sit under their engine's tab, marked **[SAVED]**; **OTHER** holds `[[profiles]]` from config.toml

Selecting a model shows **what it is** beside the list: the name decoded (family, size, fine-tune, quantization), its context length and abilities, and the fit estimate for this machine.

For each model you pick a **personality**, a temperature, and whether it may search the web. LM Studio models start on **plain**: no system prompt at all, so they behave exactly as they do in LM Studio's own chat. *Assistant*, *creative*, *teacher* and *coach* add short instructions. *Creative* runs at temperature 1.0 and says strong language and insults are fine when you ask for them. **★ SAVE PROFILE** keeps those settings for that model, and `/system` shows exactly what is sent.

When you pick an LM Studio model, Phosphor:

1. stops Strata if it's running, and unloads any other LM Studio model, so the GPU memory is free (untick "free GPU memory first" to skip this)
2. starts LM Studio's server with `lms server start` if it isn't up and `lms` is installed
3. loads the model through LM Studio's API (`POST /api/v1/models/load`), falling back to `lms load`
4. clears the conversation, so the new model doesn't inherit the last one's replies

Switching back to Strata unloads LM Studio's models the same way. If you switched on authentication in LM Studio, put the token in `[lmstudio] api_key`. Phosphor remembers your last model and selects it at startup, but doesn't start or load anything until you pick it again. API keys are never written to the saved profiles.

Things to know:

- **Uncensored comes from the model, not from Phosphor.** An abliterated model answers what Qwen refused. Phosphor adds no filter of its own, and the *creative* prompt only stops the model from softening language you asked for.
- **Why models acted up in 0.5.0.** Every model got hidden instructions written for Strata's Qwen: "you are a voice partner speaking through text to speech… stay in character", "if the user says they did not hear an answer…", "your training data ends before today…". Smaller and uncensored models took the hypothetical as something you had said and argued about it, and acted out the "voice trapped in an app" story. 0.5.1 removes all of that. The instructions now only say how to reply. Saved profiles holding the old texts are updated automatically.
- **Models that keep talking.** Some models don't stop at the end of their turn and start writing yours ("User: …"), then answer it. Phosphor asks the server to stop there, and cuts the reply itself if a model carries on anyway. The transcript says when that happened.
- **Thinking out loud.** Some models' templates open their thinking block for them, so only a closing `</think>` shows up. Before, that thinking was read out as the answer. Phosphor now spots it, stops the speech, keeps the thinking out of the answer from then on, and expects it from the start for models LM Studio marks as reasoning models. `<thinking>`, `<reasoning>` and `[THINK]` blocks are recognised too.
- **Web search is off by default for LM Studio models.** Small models often fumble tool calls. If the server rejects tools, Phosphor turns them off and keeps going.
- **THINK shows n/a** for these models. Reasoning switches are only sent to Strata, or to profiles with `reasoning = true`. Models LM Studio marks as thinking models get extra token room so the thinking doesn't eat the answer.
- **Speed on 8 GB.** A 7–8B model at Q4 (about 5 GB) fits entirely in the laptop's VRAM, usually beating Strata's 35B in tokens per second. It is noticeably less knowledgeable. `/fit` and `/bench` show the difference.
- Any OpenAI-compatible server works through a `[[profiles]]` entry: llama.cpp's `llama-server`, Ollama on port 11434, or LM Studio on another machine on your tailnet. A profile can carry an `api_key`. See the end of `config.example.toml`.

## Troubleshooting a model: `/raw` and `/copy raw`

When a model does something odd, the visible answer doesn't tell you why. Phosphor records each exchange (the last 20, in memory only, gone when you close it):

- **what was sent:** the URL, sampling, stop list, tools, and every message including the system prompt, or "(no system prompt)" for *plain*
- **what came back,** exactly as streamed: thinking the server sent separately, the raw answer text with any stray `</think>` or `User:` still in it, tool-call pieces, and the tokens with `│` between streamed pieces
- **what Phosphor did about it:** the turn guard cutting a reply, thinking that leaked, retries without tools, stops or thinking, the length limit, transcripts it ignored and why
- **the answer it kept** in the conversation

`/raw` shows this on CH2. `/copy raw` (or right-click → *Copy the last exchange, raw*) puts all of it, tokens included, on the clipboard, ready to paste into a bug report or a chat. This record would have shown the 0.5.0 system prompt problem at a glance.

## When it hears itself

With speakers instead of headphones, the end of an answer can come back through the mic, and Whisper is known to invent phrases like "Thanks for watching!" from background noise. Either one turns into a "question" you never asked. Phosphor now waits a little longer after speaking before it listens again. It also ignores Whisper's well-known phantom phrases, and anything that matches what it just said, and notes each one in the transcript. Headphones remove the problem completely.

## Light on the CPU

Strata uses the CPU to run a mixture-of-experts model's experts, so every bit of CPU the GUI takes can cost tokens per second. In 0.5 the CRT only redraws the rows that changed. The case, glass and scanlines are drawn once per window size. The glow is rebuilt at most ten times a second. The mic scope and voice wave draw at half resolution and rest when there's no sound. HUSH now closes the connection, so the model stops generating at once, even while it's still reading a long prompt.

Measured offscreen on the build machine, as share of one CPU core (the measuring loop itself accounts for about 2.5%):

| Situation | 0.4 | 0.5 |
|---|---|---|
| idle | 20.6% | 3.6% |
| Strata's monitor updating | 27.7% | 7.2% |
| an answer streaming onto CH2 | 82.8% | 12.2% |
| the voice wave while speaking | 63.5% | 12.0% |
| the mic scope (VOICE on) | more than a full core | about 5% |

## Tools: web lookups and pictures

The **⚒ TOOLS** button (beside SPEAK) sets what the model may use. Each tool is **AUTO**, **ON** or **OFF**, and every one starts on AUTO:

| Tool | Source | AUTO offers it when | Used for |
|---|---|---|---|
| `web_search` | DuckDuckGo, or your own SearXNG (`/search`) | this computer is online | current events, anything that may have changed |
| `wikipedia` | English Wikipedia | online | background facts |
| `vatican_documents` | vatican.va, English pages only | online | encyclicals, exhortations and constitutions (John XXIII to Leo XIV), the Catechism, Vatican II, Canon Law: found from vatican.va's own lists, the search engine only for anything else |
| `read_page` | any public link | online | opening a result |
| `generate_image` | your own image server | an image server answers | drawing a picture when you ask for one |

"Online" is read from the kernel's routing table, so nothing is sent to find out. The top of the menu, **Use tools with this model**, switches them all off for the model in use (some small models get confused by tools): then nothing leaves the machine. `/tools` lists them with what each is doing right now; `/tools image on`, `/tools web off`, `/tools off` and `/tools auto` change them. Your choices are remembered.

**What they send, said before they're used.** The web tools are the one part of Phosphor that sends anything off your computer, so the first time they could be used, Phosphor shows what each one sends and to whom, and asks: **Keep them on** or **Turn them off**. The same notice comes up when you switch on a web tool you haven't been told about. In short: the search words the model writes go to DuckDuckGo (or your own SearXNG), a topic to Wikipedia, the document it opens to vatican.va (vatican.va never sees your question: its lists are matched on this computer), and a page the model picks sees your internet address. Every lookup is shown in the conversation as it happens.

### The other Phosphor apps (0.20.0)

**⚒ TOOLS → Phosphor apps on this PC** (or `/apps`) lists the installed Phosphor apps a model can use: today [Doctor](https://github.com/The-Cate-Tech/phosphor-doctor) (what's wrong with the PC), [Rewind](https://github.com/The-Cate-Tech/phosphor-rewind) (what updates changed, how the backup stands), [Disk](https://github.com/The-Cate-Tech/phosphor-disk) (how the drives are doing), [Shield](https://github.com/The-Cate-Tech/phosphor-shield) (how safe the PC is) and [Share](https://github.com/The-Cate-Tech/phosphor-share) (send files to your own devices).

An app is off until you do two things: link it here, after a warning that says what the model can read and what it can ask for, and allow it in the app itself (`phosphor-doctor link on`, or its settings). Then:

- **A model makes mistakes, so an app never acts on a model's word.** It shows you what it's about to do in its own window and does it only after your yes there. Read that window every time.
- **After a no, the model can't ask through that app again** in the same answer.
- **What an app answers is data**, cut to size and handed to the model marked as such. If the model runs on another computer, it's sent there with the conversation; Phosphor names that computer in the warning and won't offer an app linked for local models to a remote one.
- **Phone chats never get these tools.**

`/send` (and **SEND TO A DEVICE…** on CH6) opens Phosphor Share with a picture or file ready; you send it there. How it all works, and what is checked before a file is trusted: [docs/APPS.md](docs/APPS.md).

### What is Phosphor connected to? `/net`

`/net` lists what Phosphor, every program it started (llama-server, the picture engine, Strata, the audio tools) and the engine it talks to (LM Studio's process) are connected to right now, and whether each connection stays on this computer, goes to your home network or Tailscale, or leaves for the internet. It reads this computer's own tables (`/proc`): nothing is sent, and no address is looked up.

`/net watch` samples every second and notes each new connection on CH2 and in `~/.local/share/phosphor/network-watch.csv`; `/net stop` sums it up. Load a model, start the watch, ask it things: a model file is weights, not a program, so the only ways it can reach the internet are its engine and Phosphor's tools, and both are watched. [docs/PRIVACY.md](docs/PRIVACY.md) lists everything that can reach the network and how to check it down to the packet.

### Search on your own computer: SearXNG

`web_search` asks DuckDuckGo, which needs no account but limits how often one computer may search: a model that searches a lot gets refused for a while (Phosphor then pauses searching for two minutes rather than making it worse). The way around it that keeps everything private is a search engine of your own: [SearXNG](https://docs.searxng.org/) (AGPL-3.0) runs on your computer, asks Brave, Mojeek, Bing, Wikipedia and others, and merges what they find, so no single engine sees all your searches. It needs no account and no key. Phosphor only ever talks to it on `127.0.0.1`, and never starts, stops or installs it.

Set it up once: `scripts/setup-searxng.sh` does it (install.sh offers to run it), or by hand in a terminal (Podman is in Rocky, Fedora and RHEL, and `docker` works the same way):

```bash
mkdir -p ~/.config/searxng ~/.cache/searxng && printf 'use_default_settings: true\nserver:\n  secret_key: "%s"\n  limiter: false\nsearch:\n  formats: [html, json]\n' "$(openssl rand -hex 32)" > ~/.config/searxng/settings.yml && podman run -d --name searxng -p 127.0.0.1:8888:8080 -v ~/.config/searxng:/etc/searxng:Z -v ~/.cache/searxng:/var/cache/searxng:Z docker.io/searxng/searxng:latest
```

`formats: [html, json]` lets programs like Phosphor read its answers; `127.0.0.1:8888` keeps it reachable from this computer only. The next time Phosphor starts it notices SearXNG and says so once; `/search searxng` switches to it (or **⚒ TOOLS → Web search goes to**), `/search duckduckgo` goes back, and `/search` alone says which is in use. While SearXNG is chosen and not running, a search fails with "SearXNG isn't answering" instead of quietly going to DuckDuckGo: you chose to keep your searches here. After a reboot, `podman start searxng` starts it again.

**When a search fails: Phosphor Search (0.21.0).** `/search fallback on`, or **⚒ TOOLS → If a web search fails, ask Phosphor Search**, hands a search that failed to [Phosphor Search](https://github.com/The-Cate-Tech/phosphor-search), the suite's browser that keeps nothing: it asks Startpage, Brave Search, DuckDuckGo or Google, and the answer says that the usual search failed and which site answered. It is off until you switch it on, needs Phosphor Search installed and linked (**⚒ TOOLS**, then `phosphor-search link on` in a terminal), and is the one case where a search goes to a site you didn't pick, your own SearXNG included: with it off, a SearXNG that fails is replaced by nothing. After DuckDuckGo and Phosphor Search, Wikipedia's search is still the last resort. Chats from a phone never use it.

While a lookup runs, the WEB lamp lights and it says "Searching the web.", "Checking Wikipedia." and so on. **What leaves your machine:** only those queries, to DuckDuckGo (or, through your SearXNG, the engines it asks), Wikipedia and vatican.va, and every one is printed in the transcript (`WEB › …`). With the fallback switched on, the words of a search that failed also go to Phosphor Search on this PC, and through it to one of its four search sites.

Safety limits for the web tools:

- read-only GET requests
- 12-second timeouts and a size cap
- they refuse your own machine and home network, including through redirects (127.x, 192.168.x, 10.x and so on)
- results are trimmed hard, because the model re-reads the whole prompt every turn

Web pages can contain text aimed at manipulating AI. Since these tools can only read, the worst case is a misleading answer, so treat web answers like any web source. DuckDuckGo has no official API: Phosphor reads its plain HTML page, so DuckDuckGo may sometimes refuse automated requests. When it does, Phosphor answers from Wikipedia's search instead and tells the model so (since 0.17.0). Other engines (Mojeek, Brave, Qwant) forbid programs from searching them, so Phosphor doesn't. For searches that don't get refused, run SearXNG on your computer: `/search` explains. The Vatican tool doesn't need it: since 0.17.0 it finds documents in vatican.va's own lists (read once a week and kept on your computer), so a question about the faith usually never reaches a search engine; only what isn't on those lists is searched for, with `site:vatican.va`.

### Pictures

Phosphor doesn't draw pictures itself: it uses an image generator already running on your computer. It looks for **ComfyUI** (port 8188) and **Automatic1111 / Forge / SD.Next** started with `--api` (port 7860), and for any server with the OpenAI images API you list yourself (stable-diffusion.cpp's `sd-server`, LocalAI):

```toml
[images]
servers = ["comfyui http://127.0.0.1:8188", "a1111 http://127.0.0.1:7860",
           "openai http://127.0.0.1:7861"]
```

When one answers, the model can draw ("draw me a lighthouse at dusk"). `/image a lighthouse at dusk, oil painting` draws one directly: with a picture model in your own folder it uses CH6's engine (below) and shows the picture right in the chat, in both views (the Simple view's 🖼 button does the same); with none, it asks your image server. The picture appears on CH2 in half-block characters, is saved to `~/Pictures/Phosphor` with the prompt inside the PNG, and `/image` alone opens the last one. The prompt goes only to the server you listed, never through a proxy. HUSH stops a picture and tells the server to stop too.

ComfyUI needs a workflow. Without one of yours, Phosphor builds the standard text-to-image graph around the first checkpoint in ComfyUI's `models/checkpoints` (SD 1.5, SDXL, Pony, Illustrious...), sizing it for the model (1024 for SDXL-class, 512 for SD 1.5, fewer steps for turbo and lightning models). Flux, Qwen-Image and other GGUF image models need loaders that graph doesn't have: build the workflow in ComfyUI, save it with **Workflow > Export (API)**, and set `comfy_workflow` under `[images]`. Phosphor puts the prompt into the text node wired to the sampler (or wherever you typed `{{prompt}}`) and a fresh seed into every sampler.

On a laptop with one 8 GB card, a chat model and an image model compete for the same memory: ComfyUI may run slowly or fail with "out of memory" while a big chat model is loaded. A small chat model (or a bigger computer's, through `/remote`) leaves room.

## Task buttons

The row under the input, **CHAT · WRITE · CODE · STUDY · STORY**, sets the job instead of the dials: each sets the instructions, the temperature, how long the answer may be, and how long a thinking model thinks.

| Task | For | Temperature | Thinking |
|---|---|---|---|
| CHAT | talking: short answers that sound right read out loud | 0.7 | none |
| WRITE | emails, posts, letters, documents: the finished text first | 0.7 | low |
| CODE | programs, scripts and commands, in code blocks, with how to run them | 0.2 | medium |
| STUDY | one idea at a time, then a question that checks you got it | 0.5 | low |
| STORY | fiction, role-play, games, told out loud | 1.0 | none |

The task carries over when you switch models; press it again (or `/task off`) for the model's own personality and settings. `/persona` and `/temp` are still there for fine control.

### The cast: CH8 (0.20.0)

**CH8 CAST** (Alt+8, or `/cast`; in the Simple view, the face at the top left) is twelve characters to talk to, six animals and six people: Biscuit the dog, Miso the cat, Professor Hoot the owl, Pip the penguin, Fern the frog, Rusty the fox, Brother Anselm (a monk who keeps bees), Captain Marisol, Gus the tinkerer, Nana Jo, Astra the astronaut and Wren the park ranger. Each is drawn from plain shapes, and bobs, blinks and moves its mouth while the model answers.

Click one, or move with the arrows and press Enter. You're back on CH2 and they say hello. It's the model you have loaded, playing a character: a real question still gets a real answer, the tools and the manual stay available, and they say they're a character played by an AI model if you ask. `/cast hoot` picks by name, `/cast list` says what each is good for, **PUT AWAY** or `/cast off` gives the model its own voice back. `cast_motion = false` under `[ui]` keeps the faces still.

They are Phosphor's own characters: nobody from a book, a film or a game, no real person, and no clergy of any faith. A card of your own can use the same style: choose the **chat** mode in **🎭 CHARACTER**.

### Characters and stories (0.18.0)

For role-play, co-writing and screenwriting, **🎭 CHARACTER** (beside STORY, or *Character…* in the Simple view's ⚙ menu, or `/character`) opens a library of **character cards**.

![A role-play on the full panel: the task row's last button shows the character in use, lit](docs/screenshot-story-panel.png)

*A role-play in progress (MODERN look). Picking a character turns the task row's last button into **🎭 ANA RUIZ**, lit while she's in use; the card's opening line starts the scene, and the model's thinking shows dimmed above her answer. Tap the button to open the card; tap CHAT, WRITE or any other task to put her away. (Captured in the test setup: the model is a stand-in that answers with fixed lines, hence the speed.)*

![The character editor: the library on the left, the card on the right, the story buttons along the bottom](docs/screenshot-character-editor.png)

*The editor stays open beside the chat while you write. **The library** (left) lists your cards; ◀ marks the one in use. **The card** (right) is one box per part. Along the bottom:*

| button | what it does |
|---|---|
| **+ NEW** · **IMPORT…** · **DELETE** | start a blank card, load a card or a saved story from a file, remove a card from the library |
| **SAVE** | keeps your changes to the card (it shows **SAVE \*** while there are some) |
| **▶ USE IN THIS CHAT** | the model becomes this character and the conversation so far carries on |
| **NEW STORY** | forgets the conversation and starts again from the scene and the opening line |
| **UPDATE THE STORY SO FAR** | the model writes a short note of what has happened, into the card |
| **SAVE THE STORY…** | the card plus the whole conversation, as one Markdown file |
| **PUT AWAY** | back to the model's own personality |

![The Simple view with the ⚙ menu open: Character… and Save the story…](docs/screenshot-story-simple.png)

*The same story in the Simple view. Its **⚙** menu has **Character: Ana Ruiz…** (opens the editor) and **Save the story…**; the thinking folds away under ▸ Thinking.*

A card holds:

- **who they are**, **how they talk** (a line or two of sample dialogue works best), **what they want** and **what they never do**;
- the **world** and the **scene**;
- **you**: the character you play (role-play), or nothing if you're the writer directing;
- an **opening line**, if the character speaks first;
- **the story so far**: a running note that keeps a long story straight after the model's memory (its context) has let the early parts go. **UPDATE THE STORY SO FAR** has the model write it from the conversation; read it and fix it, the model can get things wrong.

Three modes, because they ask different things of a model:

| mode | the model | you |
|---|---|---|
| role-play | plays the character, in the third person, and never writes your lines or actions (Phosphor also stops it if it starts to) | play your character; `[text in brackets]` directs it |
| co-write | writes the story in prose | are the author and direct it |
| screenplay | writes in standard screenplay format: scene headings, action, names over dialogue | direct it |

**USE IN THIS CHAT** keeps the conversation; **NEW STORY** starts from the scene; **PUT AWAY** (or any task button) gives the model back its own personality. The character stays in use across model changes and restarts.

**Screenplays come out as real scripts.** In screenplay mode, **SAVE THE STORY…** (or `/story screenplay`, or *Save as a screenplay* on the phone) writes a **Fountain** file: the plain-text screenplay standard. Open it in Beat, Highland, Fade In or WriterSolo and you get the industry layout and a PDF. The script is tidied on the way (names in capitals, action out of parentheses, headings set right) without changing a word of the writing, and your bracketed directions are left out.

**A story is one file.** **SAVE THE STORY…** (`/story save`) writes the card, the story so far and the whole conversation into one Markdown document, in `Documents/Phosphor/stories`. It opens in any text editor or on your phone. When a story ran out of room or went somewhere you didn't want, edit the file and load it back (**IMPORT…** or `/story load FILE`): the story continues from what the file says. Cards themselves are Markdown files in Phosphor's data folder (`characters/`), so you can write them in any editor too.

On the phone, **New chat** offers your characters; a chat started with one keeps its own copy of the card, so its story so far is its own. Its menu has *Update the story so far*, *The story so far*, and *Save as a file*, which saves the same Markdown document to wherever you choose.

## How "done speaking" works

Phosphor reads your mic in 30 ms slices and learns how loud the room is while you're quiet:

- **Your turn starts** when sound stays well above the room level (`sensitivity`) for about 90 ms.
- **Your turn ends** after `end_silence_ms` of quiet (900 ms by default).
- **Too short:** anything shorter than `min_speech_ms` is ignored.

If it cuts you off, raise `end_silence_ms` to 1200–1500. If it triggers on background noise, raise `sensitivity`.

The mic is ignored while the AI is thinking, searching or talking, so it can't hear itself. **BARGE-IN** lets you interrupt by talking. Use headphones for that.

## Config

`~/.config/phosphor/config.toml`. Every option is commented in `config.example.toml`. Most settings say `auto` and adapt to the machine. `phosphor --check` shows what each one became.

## Voices: `/voice`

| voice | what it is | size | weights | trained on |
|---|---|---|---|---|
| **Kokoro** (the default) | 82M parameters, natural, 28 English voices (`/voice list`) | 326 MB once (92 MB 8-bit: `/voice small`) | Apache-2.0 | public domain, Apache/MIT, CC BY and synthetic audio |
| **Piper** LibriTTS-R | light and quick, for older processors | 79 MB | MIT | LibriTTS-R, CC BY 4.0 |
| **espeak-ng** | the retro robot, instant | comes with Piper | GPL-3.0 | rules, not recordings |

`/voice kokoro am_michael` switches (fetching what's missing, checked against Hugging Face's SHA-256) and is remembered. `/voice test` says a line and times it: a real-time factor under 1 means it keeps up with speech. `/voice` alone shows what speaks now and its licence. Kokoro runs on the processor with half its cores (at most 4, `kokoro_threads`), and needs nothing beyond what Piper already installs: onnxruntime runs it, and espeak-ng (through Piper) gives it its phonemes. If a voice isn't downloaded yet, the next one that is speaks instead, and Phosphor says so.

**Every voice Phosphor offers is free to use for anything, recordings included.** A Piper voice's "MIT" label covers its repository, not always the recordings it learned from. **Lessac, Phosphor's default before 0.12, was trained on recordings licensed for research only.** If an older install still speaks with it, Phosphor says so once, and `/voice kokoro` switches. Other Piper voices (`phosphor --get-voice de_DE-thorsten-medium`, then `tts.piper_voice`) are your choice: read the voice's MODEL_CARD first. Phosphor flags the ones it knows are restricted (Lessac, Ryan, HFC). The whole check is in [docs/LICENSING.md](docs/LICENSING.md).

## Plugins

Drop a `.py` file in `~/.config/phosphor/plugins/` that defines `register(reg)`:

```python
def register(reg):
    reg.add_tts("mine", MyTTS)        # synthesize(text, thought=False) -> (pcm, rate)
    reg.add_stt("mine", MySTT)        # transcribe(int16_audio) -> str
    reg.add_tool("dictionary", "Look up a word's meaning.",
                 {"type": "object", "properties": {"word": {"type": "string"}},
                  "required": ["word"]},
                 lambda word: f"...definition of {word}...",
                 cue="Looking it up.")
```

Plugins run as your user with full access, so only use code you trust. A broken plugin shows an error in the transcript and doesn't stop the app.

## What was tested, and what wasn't

Tested in a Linux sandbox (`python -m pytest`, about 1,100 tests, plus offscreen screenshots and CPU measurements):

- turn detection on synthetic speech, pauses, blips and over-long speech
- the streaming client against a mock Strata, for both reasoning formats and both tool-call formats (native `tool_calls` and raw `<tool_call>` text), cancelling, and a server that refuses tools
- the full loop: tool call → lookup → result back to the model → spoken answer, with thoughts never spoken and history kept to plain Q&A
- the web tools against mock DuckDuckGo (both page layouts), Wikipedia and vatican.va pages. That covers Windows-1252 encoding, English-only filtering, passage picking, captcha/refusal handling, and blocking of local addresses and redirects.
- hardware parsing for the Ryzen 9 9900X, Ryzen 9 5900X, Ryzen 7 7735HS, RTX 4060 (laptop and desktop) and RTX 4070 Ti Super + 4060. Covers the per-machine Strata command and where Whisper goes.
- the MODEL picker against a stand-in LM Studio server built from LM Studio's documented API (listing, what's loaded, loading, unloading the others, API keys, the older v0 API), a stand-in `lms`, a disk scan (skipping vision projectors and extra shards, following a moved downloads folder), saved profiles, the last model coming back at startup, and a full switch in the GUI
- every `/command` through a real (offscreen) window: Tab completion including file paths, `/read` then a question then `/save`, `/bench` then the board, `/stats`, `/fit`, `/model`, the personalities, and the first-run tour
- the name decoder, the glossary, the fit estimates, and reading text, Word and LibreOffice files
- that HUSH frees the app at once while a slow server is still reading the prompt (this test fails on 0.4)
- copy and paste with real mouse and keyboard events: drag, double- and triple-click selection, Ctrl+Shift+C into the clipboard, paste into the prompt and into a program (bracketed when asked), wheel and Shift+PgUp scrollback, the right-click menu, and every `/copy` variant. The raw record of a reply that wrote the user's turn shows the exact text up to the cut, and the note saying why.
- what models are told: no personality prompt contains a hypothetical about what you might say or a story about being a voice, *plain* sends no system message, and old saved profiles are upgraded. Mock servers cover a model that writes your next turn, one whose thinking has no opening tag, and a server that refuses a stop list. The echo and phantom-phrase filters are tested too.
- the CRT terminal and both channels: word-wrapping that never splits a streamed word, notes that wait until an answer pauses, the teletype pacing, the CH2 prompt and its keys, re-layout on resize, and that redrawing only the changed rows gives exactly the same pixels as redrawing everything
- the voice display timing, the audio plumbing (with stand-in commands), and the installer's config upgrade over untouched and edited configs
- 0.7: importing from stand-in LM Studio folders and Ollama stores (two tags on one blob, a vision projector, a blob that is not a .gguf), move, link and copy, refusing to overwrite or to copy without room, and undo putting everything back; the import command line in a scratch home folder; the MODEL window's tabs and empty-folder guide; a fresh start loading the folder model by itself and a start with no model at all; `/start` completing all seven steps as they happen; `/doctor` on made-up machines (spill to RAM with the quantization that would fit, a mixture of experts, the CPU build, battery, heat, a stuck PCIe link, other programs in graphics memory); `/compare` between a folder model and Strata; `/card` producing a real PNG
- 0.6: the real llama.cpp `llama-server` (build b12017, CPU and Vulkan builds fetched by `scripts/get-llama.sh`) loading a tiny generated model, answering through Phosphor's client with exact token counts, and its load log parsed; a stand-in llama-server for two-GPU device choice, failures and restarts; reading GGUF headers (dense, mixture of experts, split files); the placement estimates; the build choice for every driver and card case (stand-in `nvidia-smi`); AMD and Intel cards read from stand-in sysfs trees; CPU generations; Rocky, Fedora, Bazzite, CachyOS and Mint recognised; the benchmark monitor; the starter download with resume (local stand-in server); CH3, CH4 and every new command in a real offscreen window; and a full `install.sh` run in a scratch home folder upgrading an edited 0.5.2 config

- 0.12: the licence checks (`tests/test_licences.py`: the GPL text, every file's header, every installed dependency's licence and licence text, every past config recognised on upgrade); Kokoro through a real onnxruntime session on a generated graph with the published inputs, its phonemes from Piper's espeak-ng, chunking, the style row per length, older exports; the voice fallback chain; `/voice` and `--get-voice` with checked downloads (git-object ids for small files); CH5 from a stand-in NVML (processes in both lists, unknown sizes, a list that grows between calls), the `nvidia-smi` fallback, the engine's split from its load log, the page, and PICK FOR ME leaving room

- 0.14: the picture engine against a stand-in `sd-server` that speaks stable-diffusion.cpp's job API (a picture and a video end to end, the request body, progress, the saved file and its settings), the real `sd-server` (CPU build of the pinned release) accepting Phosphor's exact command line, the engine download (checksum, unpacking, a damaged file refused), finding parts by name and offering the missing ones (yes and no), which family a file is, the card choice with a card switched off, CH6 in a real offscreen window (drawing, settings, browsing, deleting), the GPU buttons, the grouped panel, a GGUF header with a quant type newer than gguf-py (Q2_0), and the engine window opened from the model picker

- 0.20.0: the connector against a stand-in app (20 cases: what is offered before and after linking, arguments that try to reach a shell, a tool that hangs, HUSH, a long answer, a model on another computer, files that aren't a package's), and against the real Phosphor Doctor 0.2.0, Rewind 0.1.0, Disk 0.1.0, Share 0.1.0 and Shield 0.1.0 installed from their packages on Rocky Linux 10.3, as an ordinary user with the owner checks on: every tool that only looks, Shield's explain and fix with a real finding, and every app switched off. The guides with Share's real one. CH8: every face at three sizes, still and moving, the picker's keys and mouse at five sizes, and the whole flow in a real (offscreen) window in both views. A sweep of 42 commands with 17 odd arguments each in both views, every page at 40 sizes, and every look, view and channel at four window sizes raised nothing.

- 0.21.0: for the first time, a real model on a real engine, in both packages as installed. On Rocky Linux 10.3 (the package for RHEL and Rocky, upgraded from the public 0.20.0): llama.cpp b12977 fetched and checked by the package's own script, Qwen3 0.6B loaded, answered, benchmarked, unloaded and reloaded; Kokoro's real weights spoke a sentence and faster-whisper heard it back word for word. On Fedora 45 (the package for Fedora, installed with dnf): the same through Fedora's own llama.cpp, heard back by whisper.cpp. The update check against the real PackageKit and dnf on both, as an ordinary account, in seven situations each, and against the real Phosphor repository. Every file Phosphor keeps damaged in eleven ways with the app starting on each. The whole suite also runs inside the Fedora package's build on Python 3.15 with no network. The search fallback against the real Phosphor Search 0.1.0 from the Phosphor repository, on Rocky Linux 10.3 in a desktop session that has no screen: a search that a dead SearXNG left unanswered came back through it with real results, and a stop in the middle left nothing running. `docs/TESTING.md` has the details and the list of what still needs a person

**Not tested**, because the sandbox has no sound hardware, no graphics card and no screen:

- **A real picture or video from a real model.** Z-Image, Qwen Image 2.1 and Wan never ran here; the first Enter on CH6 on your machine is the real test. Wan video is marked *untested* on CH6 until it has run once
- **stable-diffusion.cpp's Vulkan build on an NVIDIA card**, and video playing in the glass (Qt's FFmpeg backend)

- **How Kokoro sounds.** Its real weights ran for 0.21.0 and a speech recogniser understood every word, but nobody listened to it. `/voice test` on your machine is the first time it is heard
- **CH5 against a real NVIDIA driver.** The NVML structures follow NVIDIA's own Python bindings (nvidia-ml-py 13.615); the numbers should match `nvidia-smi`

- any GPU at all: CUDA, Vulkan on a real card, ROCm, two cards, and the PCIe readings under load
- downloading the two bigger starter models (the smallest, Qwen3 0.6B, was downloaded and checked against Hugging Face's SHA-256 for 0.21.0)
- AMD and Intel cards on real sysfs, and the other distributions
- real DuckDuckGo, Wikipedia and vatican.va responses
- Strata's real tool calling with Qwen3.6
- the real LM Studio. The API calls follow LM Studio's documentation, but haven't been run against the app itself. If loading fails, the transcript shows LM Studio's own error message.
- importing from a real Alpaca or Ollama install (the layout follows Ollama's documented manifest format; `phosphor --import all` without `--yes` shows what it would do first), and whether every Ollama model runs in llama.cpp (a few newer ones use formats only Ollama runs; `--import-undo` puts them back)
- PDF reading with a real `pdftotext`
- Whisper on a GPU
- the real hardware gauges on your machines
- 0.21.0: the search fallback in a real window. It ran against the real Phosphor Search by its functions, in a container: nobody switched it on in TOOLS, no model asked for the search, and the search sites saw a data centre's address, not a home's
- 0.21.0: no real desktop, GNOME or KDE. The package was started on GNOME's compositor and on KDE's in a container without a screen, and its own functions opened Software, Discover, Files and Dolphin there; nobody clicked anything in a real window. GNOME Software and KDE Discover showed the new version and the update from 0.20.0 only in a container, on a virtual display, from a test copy of the repository; Fedora Workstation's own Software wasn't tried. The Fedora package wasn't built in `mock` or COPR and no AMD card ran Fedora's llama.cpp. Nobody pulled a plug
- 0.20.0: no model ran with the other apps or the cast, so whether a small model uses an app's tools well, keeps a character's voice, or answers rightly from a guide is not measured. No desktop either: a yes and a no in Doctor's, Shield's and Share's own windows weren't clicked (without a desktop the apps answer with the command to type, which was tested). Not seen on a real screen: the moving faces, the warning window under GNOME, and the bezel at your window size

The first run on each machine is the real test. `phosphor --check` is the place to start.

## AI assistance

Written with AI assistance (Claude, by Anthropic). Dennis Godowsky decides what it does and answers for it. Details: [AI-POLICY.md](AI-POLICY.md).

## Licence

Phosphor is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version. It is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See [LICENSE](LICENSE).

Copyright (C) 2026 Dennis Godowsky. "Phosphor by Cate-Tech" and the logo are not covered by the GPL: a fork you distribute needs its own name ([TRADEMARKS.md](TRADEMARKS.md)). Why GPL-3.0, what every part is licensed under, and how the tests keep that true: [docs/LICENSING.md](docs/LICENSING.md). `/licence` says the short version. Contributing: [CONTRIBUTING.md](CONTRIBUTING.md).

Phosphor Link and Phosphor U are GPL-3.0-or-later too; each APK carries its own licence texts and notices, shown on its Licences screen (how: [Link's](https://github.com/The-Cate-Tech/phosphor-link/blob/main/docs/LICENSING.md), [U's](https://github.com/The-Cate-Tech/phosphor-u/blob/main/docs/LICENSING.md)). The AppImage's release page carries `Phosphor-<version>-sources.tar`, the source of the GPL and LGPL parts inside it, and [THIRD-PARTY.md](THIRD-PARTY.md) has the written offer. Releases before 0.12 were private development builds and aren't offered ([why](docs/LICENSING.md#development-before-012)). The source history is all public, and every version is in [CHANGELOG.md](CHANGELOG.md).

Phosphor is written by Dennis Godowsky with Claude (Anthropic) as a programming assistant. Commits say so.

## Credits

Everything Phosphor uses, with versions, licences and sources: [THIRD-PARTY.md](THIRD-PARTY.md). The main parts:

- [PySide6](https://pypi.org/project/PySide6/) (LGPL-3.0)
- [pyte](https://github.com/selectel/pyte) (LGPL-3.0)
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (MIT), which runs OpenAI Whisper models (MIT)
- [Piper](https://github.com/OHF-Voice/piper1-gpl) (GPL-3.0), with [espeak-ng](https://github.com/espeak-ng/espeak-ng) (GPL-3.0) inside
- [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) (Apache-2.0), the default voice, as [exported to ONNX](https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX)
- The light voice was trained on LibriTTS-R (Koizumi et al., 2023, CC BY 4.0)
- [Strata](https://github.com/Niko1221/Strata) (MIT) is a separate project. Phosphor talks only to its local API.
- [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT): `llama-server` is downloaded from its releases and run as a separate program; the `gguf` Python package (MIT) reads model headers.
- Starter models keep their own licenses (all Apache-2.0): [Qwen3 0.6B](https://huggingface.co/Qwen/Qwen3-0.6B-GGUF), [Qwen3 1.7B](https://huggingface.co/Qwen/Qwen3-1.7B-GGUF), [Avalon 2B](https://huggingface.co/nuroai/Avalon-2B-GGUF).

Search results come from DuckDuckGo, Wikipedia (CC BY-SA) and vatican.va. Their content belongs to them.

Why things are built the way they are, release by release: `docs/DECISIONS.md`. Testing a release on a machine: `docs/TESTING.md`.
