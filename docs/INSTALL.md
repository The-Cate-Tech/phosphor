# Installing Phosphor

Every way to install, update and remove it, offline too, and what it does on which hardware. Back to the [README](../README.md).

## Which download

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
How the RPM is built and checked: [docs/PACKAGING.md](PACKAGING.md).

**Fedora:** since 0.21.0 there is a package built Fedora's way, with Fedora's own Python, Qt,
llama.cpp and whisper.cpp (`packaging/fedora/`). It isn't in a repository yet; building it
takes a few minutes ([docs/PACKAGING.md](PACKAGING.md#the-fedora-package)). Until it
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
[this build](../.github/workflows/appimage.yml), each APK by its own repository's), and
listed in its release's `SHA256SUMS`. Until 0.18.5 the phone apps lived here, as
`android/` and `android-u/`; they moved to their own repositories with their whole
history ([why](DECISIONS.md#0186-the-phone-apps-move-out)).

**Desktop in one command** (downloads the newest AppImage, checks it, starts it):

```bash
mkdir -p ~/Applications && cd ~/Applications && curl -fLO https://github.com/The-Cate-Tech/phosphor/releases/latest/download/Phosphor-x86_64.AppImage && curl -fsSL https://github.com/The-Cate-Tech/phosphor/releases/latest/download/SHA256SUMS | grep " Phosphor-x86_64.AppImage$" | sha256sum -c - && chmod +x Phosphor-x86_64.AppImage && ./Phosphor-x86_64.AppImage
```

## Install

Five ways, the same Phosphor:

**The RPM, on Rocky Linux and RHEL 10** (the main target): see [Which download](#which-download). One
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

It carries Whisper small.en, so the mic works from the first start with nothing to download (`/whisper` fetches bigger ones). Every AppImage is built by GitHub from the tagged source, in public ([the build file](../.github/workflows/appimage.yml), and each build's log under Actions), and the release's `SHA256SUMS` checks it: `sha256sum -c SHA256SUMS --ignore-missing`.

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

## What's where in this repository

| Folder | What's in it |
|---|---|
| [`phosphor/`](../phosphor) | the desktop app (Python, Qt): the engine loop, tools, Link server, characters; `phosphor/ui/` is the window |
| [`scripts/`](../scripts) | install, release, AppImage and offline-pack builders |
| [`tests/`](../tests) | about 700 tests: `QT_QPA_PLATFORM=offscreen python -m pytest` |
| [`docs/`](.) | [why each choice was made](DECISIONS.md), [the Link API](LINK-API.md), [how to test by hand](TESTING.md), [history](HISTORY.md), [roadmap](ROADMAP.md) |
| [`data/`](../data) | the icon: `phosphor.svg` (the P) |
| [`CHANGELOG.md`](../CHANGELOG.md) | what changed in every version, and why |
