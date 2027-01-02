# Packaging Phosphor

Phosphor's packaged targets are **Rocky Linux 10 and RHEL 10** (AlmaLinux 10 is the same
system), on GNOME first and on KDE too, and since 0.21.0 **Fedora**. They are two different
packages from one source, because the two systems offer different things:

| | RHEL and Rocky 10 (`packaging/rpm/`) | Fedora (`packaging/fedora/`) |
|---|---|---|
| Python and Qt | carried in the package (EL 10 has no PySide6) | Fedora's own |
| llama.cpp | fetched on the first start, checked against checksums in the package | Fedora's `llama-cpp` package |
| Speech to text | faster-whisper, carried | whisper.cpp (`python3-pywhispercpp`) |
| Downloads programs | yes: llama.cpp, the picture engine, each checked | no; models and voices only |
| Size | about 200 MB, x86_64 | 1.6 MB, noarch |
| Where it is | the Phosphor repository | not in a repository yet (see below) |

Everything here is built and checked against those. The AppImage and `install.sh` stay for
everything else; Windows waits until the RPMs are right
([DECISIONS.md, "The RPM"](DECISIONS.md#0190-the-rpm)). The suite's rule for update checks
and software managers, which both packages follow, is SOFTWARE-MANAGERS.md in
phosphor-packages.

## What a user does

```bash
sudo dnf install https://the-cate-tech.github.io/phosphor-packages/phosphor-repo.rpm
```

Then Software (GNOME) or Discover (KDE) lists **Phosphor Local AI** (search "Phosphor"), or:

```bash
sudo dnf install phosphor-local-ai
```

Updates come with the system's other updates. Phosphor's own update button (the version in
the corner) never asks GitHub when it's a package. It asks PackageKit, the service Software
and Discover themselves use (`pkcon -p get-updates`), and only where that can't be asked,
`dnf`. With an update ready, clicking again opens the desktop's software app on its updates
page: Discover on KDE, Software elsewhere (`phosphor/howinstalled.py`).

Why not `dnf` alone, as 0.19.1 to 0.20.0 did: an ordinary account's `dnf` keeps its own
cache without the repositories' signing keys. It leaves a signed repository out, prints a
line about it at most, and ends with 0, which reads as "nothing to update". So the corner
said "✓ newest" with an update waiting. What the two really say, measured on Rocky 10.3
and Fedora 45 as an ordinary account, is kept as test data in `tests/data/software/`:

| Asked | What happened | What it said | Phosphor now |
|---|---|---|---|
| `pkcon` | an update is waiting | `Available  phosphor-local-ai-0.21.0-1.el10.x86_64 (phosphor)`, exit 0 | shows ↑ and the version |
| `pkcon` | nothing is waiting | "There are no updates available at this time.", exit 5 | "the newest this PC's software service knows of" |
| `pkcon` | its service can't be reached | "Failed to contact PackageKit", **exit 0** | asks `dnf` |
| `pkcon` | a repository couldn't be read (Rocky) | "Fatal error: ...", **exit 5** or 7 | asks `dnf` |
| `dnf` 4 | signed repository, no key for this account | "Ignoring repositories: phosphor", **exit 0** (with `-q`: not even that line) | "couldn't check", and why |
| `dnf` 5 | the same, or the repository can't be reached | a line that starts with `>>>`, then "Repositories loaded.", **exit 0** | "couldn't check", and why |

So neither program's exit code is trusted by itself: their words are read too. One case
can't be seen from outside: on Fedora 45, PackageKit's dnf5 backend leaves a repository
whose key file is missing out without a word and answers "no updates". That is why the
sentence says "the newest this PC's software service knows of" and never "the newest there
is". Nothing Phosphor does to look asks for a password, accepts a key, refreshes anything
or installs anything.

| | |
|---|---|
| Name in Software and Discover | Phosphor Local AI |
| Package | `phosphor-local-ai` |
| Command | `phosphor` (`/usr/bin/phosphor`, a link into the bundle) |
| App ID (desktop file, metainfo, icon, window class) | `io.github.the_cate_tech.Phosphor` |
| Installed to | `/usr/lib64/phosphor-local-ai/` |
| Your settings, chats, models | `~/.config/phosphor`, `~/.local/share/phosphor`, `~/Phosphor`: the RPM never touches them, and removing it keeps them |

**Moving from `install.sh` or the AppImage to the RPM:** run `./install.sh --uninstall` in
the folder you installed from (or `/menu remove` in the AppImage) first. Otherwise
`~/.local/bin/phosphor` comes before `/usr/bin/phosphor` on your PATH, and there are two
Phosphors in the app grid. `--uninstall` takes out only what `install.sh` wrote; settings,
chats and models stay.

## What's in the RPM, and why it carries its own Python and Qt

PySide6 6.12, faster-whisper, CTranslate2, Piper and onnxruntime are not in BaseOS or
AppStream, and the Phosphor repository's rule is that a package may only *require* what is
(STANDARDS.md in phosphor-packages). So, like Phosphor Calculator, the RPM carries:

- CPython 3.12.16 from python-build-standalone (`scripts/pins.sh`, hash-checked)
- the Python packages in `packaging/bundle-requirements.txt`, every one pinned with its
  SHA-256 and installed with `pip --require-hashes`, offline
- Phosphor itself, `get-llama.sh`, the example config and the icons

It does **not** carry llama.cpp or the voice (the first start lists both and fetches them
only after you say yes, as the AppImage does), or Whisper's model, which downloads the first
time you press TALK, as with `install.sh` (75 to 500 MB once; `/whisper` picks the size).
That keeps the RPM at about 200 MB, against the AppImage's 1 GB.

Qt is cut down to what a widgets app uses: Core, Gui, Widgets, DBus, Network, OpenGL, Svg and
the X11 and Wayland platform parts (`KEEP_LIBS` in `scripts/build-bundle.sh`). The wheel's
QML, Quick, Designer, SQL drivers (Oracle, MySQL, Firebird…), PDF and virtual keyboard
plugins go, because each would add system libraries to the Requires for nothing. Qt
Multimedia isn't in PySide6-Essentials, so CH6 opens a finished video in your video player
instead of playing it inline (it says so).

## What the RPM needs from the system

The bundle's own libraries are hidden from rpm's dependency generator (`__provides_exclude_from`,
`__requires_exclude_from`), so nothing outside can link against them and they ask nothing of
the system by themselves. What the bundle does load from the system is listed by hand, by
soname, in the spec. Every one is in BaseOS or AppStream on Rocky 10. To check the list
again after changing the bundle:

1. Build the bundle in a Rocky 10 container (`scripts/build-bundle.sh /w/bundle`).
2. List every `NEEDED` entry of every ELF file in it that no file in the bundle provides
   (`readelf -d`).
3. `dnf install` each as `SONAME()(64bit)` in a clean Rocky 10, and `dnf list --installed`
   shows which repository each came from. Any that isn't `baseos` or `appstream` means a
   part of the bundle has to go, not a new repository.

Beyond the libraries it requires `pipewire-utils` (the mic and the speaker), `espeak-ng`
(the fallback voice; AppStream has it on 10), `libgomp` and `vulkan-loader` (llama.cpp
runs on them), `curl`, `tar`, `gzip`, `unzip`, `bash` and `hicolor-icon-theme`. It
recommends `poppler-utils` (reading PDFs you give it).

## Building it

On Rocky 10 (or in a `rockylinux/rockylinux:10` container):

```bash
make deps        # the build tools, all from BaseOS and AppStream; asks before installing
make tarballs    # fetches vendor/ (the only networked step), writes dist/phosphor-VERSION-vendored.tar
make rpm         # rpmbuild from that tarball, offline; the RPM lands in dist/
```

`rpmbuild -tb dist/phosphor-VERSION-vendored.tar` does the same as `make rpm`. The spec is in
`packaging/rpm/` (the one for Fedora, `packaging/fedora/`, is described below); its `%check` validates the desktop file and the metainfo and starts the
bundle. The build also imports every Phosphor module in the bundle with Qt offscreen, so a
missing library fails the build, not the user.

**Releases** build it in public: `.github/workflows/appimage.yml` has an `rpm` job that runs
in a Rocky 10 container on every `v*` tag, installs the RPM it built, starts it, validates
the metainfo, removes it, and hands it to the release step. The release then has the RPM,
the vendored tarball, the AppImage and its sources, all in one `SHA256SUMS`.

**The tag** is made on the maintainer's computer with `scripts/tag-release.sh`. Since
0.21.0 it refuses while GitHub's checks are red or still running on the commit, and for a
commit that names an AI tool as its author (`--anyway` skips the wait for the checks and
nothing else). It also refuses when git would sign the tag with a name made from the
account and the computer: a tag says who made it, in public, for good
(DECISIONS, "No computer's own name").

**Neither package names the computer that built it.** rpm writes the builder's host name
into every package (`rpm -qp --qf '%{BUILDHOST}\n' FILE.rpm`); both specs set
`%global _buildhost localhost`.

**The release notes** end with "How this release was made" (`scripts/how_made.py`, the
suite's rule since 2026-12-31): the commit, what the RPM and the AppImage were built on,
the RPM's SHA-256, which tests ran in the build and on the commit, and what wasn't
tested. The workflow stops if the RPM in `SHA256SUMS` isn't the file the RPM job built and
tried. No build log is quoted there.

**Into the Phosphor repository**, on the maintainer's computer, after the release is up:

```bash
python3 ~/Documents/phosphor-packages/phosphor-packages add phosphor
```

That downloads the RPM, checks it against the release's `SHA256SUMS`, audits it against
the store standards, signs it with the maintainer's key, uploads it to phosphor-packages'
releases and rebuilds the index that Software and Discover read.

## What is trusted, and when

| Step | What vouches for it |
|---|---|
| Adding the repository, the first time | HTTPS to `github.io`, and you comparing the key's fingerprint. The repository, the key and KEY-FINGERPRINT all sit in one GitHub account, so someone holding that account could show a matching set. This one step is trust on first use |
| Every install and update after that | the signing key you accepted: `dnf` refuses packages and an index it didn't sign. The key isn't on GitHub |
| Python, Qt and every package inside the RPM | SHA-256 pinned in this repository, checked when it's built |
| llama.cpp, the tested release | SHA-256 inside the RPM (`pinned_sums` in `get-llama.sh`), checked before anything is opened |
| llama.cpp, a release you choose | the SHA-256 GitHub publishes: it catches a damaged or swapped download, not a release its own project had tampered with |
| CH6's picture engine | SHA-256 pinned in `phosphor/pictures.py` |
| Models and voices | Hugging Face's SHA-256 |
| Whisper's model, with faster-whisper | HTTPS and faster-whisper's own downloader; Phosphor doesn't check it itself yet |
| Whisper's model, with whisper.cpp (Fedora) | Hugging Face's SHA-256, checked by Phosphor before the model is used |
| Fedora's package: Python, Qt, llama.cpp, whisper.cpp | Fedora, through `dnf`'s own signature checks |

## Updating what's inside

A new llama.cpp: change `PINNED` in `scripts/get-llama.sh`, then

```bash
scripts/pin-llama.sh          # downloads every file it can choose (2.7 GB) and writes their checksums
```

A test fails until that's done. Everything in the bundle:

```bash
bash scripts/lock-bundle.sh   # newest versions of everything, with hashes; also relocks the source packages
```

Read the licence of anything new before committing, and add it to `THIRD-PARTY.md` and the
spec's `License:`. A new Qt means changing `QT_VERSION` in `scripts/pins.sh` (the build stops
if the wheel brings a different one). A new Python means changing `PY_FULL`, `PBS_RELEASE`
and `PBS_SHA_INSTALL` together. Then build, and redo "What the RPM needs from the system".

## The GPL's source

`phosphor-VERSION-vendored.tar` on each release is the RPM's complete source: Phosphor, the
exact wheels inside, and in `vendor/sources/` the PyPI source packages of piper-tts (with
espeak-ng), pyte and PyAV (`packaging/bundle-sources.txt`, with hashes). Qt's and FFmpeg's
source are too large to repeat; `/usr/lib64/phosphor-local-ai/doc/SOURCES.txt` says exactly
which versions are inside and where their source is, and THIRD-PARTY.md has the written
offer.

## The Fedora package

`packaging/fedora/phosphor-local-ai.spec` follows Fedora's packaging guidelines, so that it
can live in a COPR project today and be offered to Fedora itself later without being taken
apart first:

- **Nothing Fedora ships is carried.** Python, PySide6, numpy, Piper, onnxruntime,
  cryptography and pyte come from Fedora's packages, through the dependencies the Python
  metadata generates. Inter, IBM Plex Mono and JetBrains Mono, three of the fonts `/font`
  offers, are Fedora's packages too: their files are left out and Qt finds them by name.
- **Nothing that runs is downloaded.** The package writes `build.json` beside the code
  (`{"flavour": "system", "engine_downloads": false, ...}`), and the app reads it
  (`phosphor/howinstalled.py`): the engine is Fedora's `llama-server`, and `/llama update`,
  `/llama install` and the picture engine's download say where programs come from instead
  of fetching one. The AppImage's self-update can't run in a package at all. Models,
  voices and Whisper's model are data, and are fetched as everywhere else, each checked.
- **Three Python modules Fedora doesn't have are done without**, by the code, not by a
  patch: speech uses whisper.cpp where faster-whisper isn't installed, the pairing code is
  made with `qrcode` where `segno` isn't, and model files are read without `gguf`. The
  spec only takes their three lines out of `pyproject.toml`'s list, so the package doesn't
  ask Fedora for what it doesn't have.
- **`Recommends: llama-cpp`, not `Requires`.** Phosphor also talks to LM Studio, to another
  PC's Phosphor and to any OpenAI-style server, and Fedora's llama-cpp is several GB (it
  brings AMD's ROCm libraries). Software, Discover and dnf install recommended packages by
  default; without it Phosphor says how to install it.
- **Its `%check` runs the whole test suite** on Fedora's Python with no network, validates
  the desktop file and the metainfo, and starts the installed copy.

**What it can't do, and what to decide.** Fedora builds llama.cpp for AMD cards (ROCm) and
the processor. It has no CUDA and no Vulkan build, so on an NVIDIA or Intel card this
package runs models on the processor, unless the person names a llama-server of their own
(`[llamacpp] command` in config.toml). `rpmbuild --with engine_downloads` builds a package
that fetches llama.cpp as the other packages do; that is for a repository of your own, not
for Fedora. Four fonts Fedora has no package for (VT323, Share Tech Mono, Creepster,
Nosifer) are carried under the OFL and declared as `bundled(font(...))`; Fedora itself
would want each as its own package first.

**Building it**, on Fedora:

```bash
sudo dnf install rpm-build make git-core python3-devel pyproject-rpm-macros \
  python3-pip python3-setuptools python3-wheel desktop-file-utils libappstream-glib \
  python3-pytest python3-qrcode python3-pyside6 python3-pyte python3-numpy \
  python3-piper-tts python3-cryptography
make -f .copr/Makefile srpm outdir=$PWD/out     # the source package, from this checkout
rpmbuild --rebuild out/*.src.rpm                 # runs the tests too: a few minutes
```

The long list is what the build needs, all from Fedora: the spec works most of it out from
`pyproject.toml` while it builds, which `dnf builddep` can't see beforehand.

`.github/workflows/check.yml` does exactly this in a Fedora container on every push, then
installs and starts the package.

`rpmlint -r packaging/fedora/phosphor-local-ai.rpmlintrc` on the spec and the two packages
reports no errors. The filter in that file is for one thing: rpmlint takes the "cpp" in
llama.cpp and whisper.cpp for a misspelling.

**Where people get it.** From a [COPR](https://copr.fedorainfracloud.org) project, Fedora's
build service for packages that aren't in Fedora itself, once the maintainer has published
it there ([docs/INSTALL.md](INSTALL.md) says whether that has happened).
`scripts/publish-fedora.sh` is the one command for it:

- It needs a Fedora account and `copr-cli` (Fedora has it; on RHEL and Rocky it comes from
  EPEL). The first time, it asks for the account's COPR token, says where the token is
  found, and saves it where `copr-cli` itself keeps it, readable by its owner only.
- It makes the project `phosphor` under that account if it isn't there: for Fedora 45 and
  Rawhide, with the catalogue that Software and Discover read switched on, and with each
  later Fedora added by COPR itself when it branches. One project is meant to hold every
  Phosphor app that gets a Fedora package, so that people enable it once.
- It asks COPR to build the newest release tag (or the tag it is given) with COPR's "make
  srpm" method, which runs `.copr/Makefile` from that tag. COPR builds on its own machines,
  signs and serves the result; nothing is built on the maintainer's computer. A release
  that is published there already isn't built again.
- Fedora 44 is left out: it has no piper-tts 1.3 or newer, which the package needs. Only
  x86_64 is built, the one processor the package was ever tried on.

What COPR runs was run here first (docs/TESTING.md, "The way COPR builds it"); COPR itself
can only be tried with the maintainer's account. The release page carries
**no** Fedora RPM on purpose: `phosphor-packages add` looks at every `.rpm` on a release,
and a Fedora package must never land in the repository for RHEL and Rocky (`dnf` would
take `fc45` for the newer build of the same version).

The spec is kept out of the release archives (`.gitattributes`, `export-ignore`):
`rpmbuild -ta` of the vendored tarball wants exactly one spec in it.

## The store listing

The metainfo (`data/io.github.the_cate_tech.Phosphor.metainfo.xml`) is what Software and
Discover show: the name, the summary, what "Local" means and who it suits, the screenshots
(`data/screenshots/`, made by `tests/shot_pages.py` from the real windows with stand-in
hardware readings), the release notes, and the content rating. `phosphor-packages audit
FILE.rpm` checks it against the repository's standards before anything goes in. Every new
version needs a `<release>` entry with its notes, or the audit stops it.
