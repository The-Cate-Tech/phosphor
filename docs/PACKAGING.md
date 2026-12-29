# Packaging Phosphor

Phosphor's packaged targets are **Rocky Linux 10 and RHEL 10 with GNOME** (AlmaLinux 10 is the
same system). Everything here is built and checked against those first. The AppImage and
`install.sh` stay for everything else; Windows waits until the RPMs are right
([DECISIONS.md, "The RPM"](DECISIONS.md#0190-the-rpm)).

## What a user does

```bash
sudo dnf install https://the-cate-tech.github.io/phosphor-packages/phosphor-repo.rpm
```

Then GNOME Software lists **Phosphor Local AI** (search "Phosphor"), or:

```bash
sudo dnf install phosphor-local-ai
```

Updates come with the system's other updates. Phosphor's own update button (the version in
the corner) asks the Phosphor repository through `dnf check-update`, never GitHub, when it's
the RPM, so it says exactly what Software will offer; with an update ready, clicking again
opens Software's Updates (`phosphor/howinstalled.py`). Every app in the suite should do the
same.

| | |
|---|---|
| Name in GNOME Software | Phosphor Local AI |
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
`packaging/rpm/`; its `%check` validates the desktop file and the metainfo and starts the
bundle. The build also imports every Phosphor module in the bundle with Qt offscreen, so a
missing library fails the build, not the user.

**Releases** build it in public: `.github/workflows/appimage.yml` has an `rpm` job that runs
in a Rocky 10 container on every `v*` tag, installs the RPM it built, starts it, validates
the metainfo, removes it, and hands it to the release step. The release then has the RPM,
the vendored tarball, the AppImage and its sources, all in one `SHA256SUMS`.

**Into the Phosphor repository**, on the maintainer's computer, after the release is up:

```bash
python3 ~/Documents/phosphor-packages/phosphor-packages add phosphor
```

That downloads the RPM, checks it against the release's `SHA256SUMS`, audits it against
the store standards, signs it with the maintainer's key, uploads it to phosphor-packages'
releases and rebuilds the index GNOME Software reads.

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
| Whisper's model | HTTPS and faster-whisper's own downloader; Phosphor doesn't check it itself yet |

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

## The store listing

The metainfo (`data/io.github.the_cate_tech.Phosphor.metainfo.xml`) is what GNOME Software
shows: the name, the summary, what "Local" means and who it suits, the screenshots
(`data/screenshots/`, made by `tests/shot_pages.py` from the real windows with stand-in
hardware readings), the release notes, and the content rating. `phosphor-packages audit
FILE.rpm` checks it against the repository's standards before anything goes in. Every new
version needs a `<release>` entry with its notes, or the audit stops it.
