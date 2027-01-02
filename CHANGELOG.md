# Changelog

Every version of Phosphor, newest first. The *why* behind each choice is in
[docs/DECISIONS.md](docs/DECISIONS.md). Every version has a git tag (`v0.12.0`, `v0.11.1`,
...) on the commit that made it.

**0.12.0 is the first public release.** Versions 0.1.0 to 0.11.1 were private development
builds. They are kept in the repository's history, and now licensed GPL-3.0-or-later too.
Their builds (tarballs, AppImages) are not offered, because they had no licence, their
AppImages lacked the GPL notices and sources of the parts inside, and they set up a
research-only voice by default. The full reasoning is in
[docs/LICENSING.md](docs/LICENSING.md#development-before-012). To try an old version,
build it from its tag: `git checkout v0.11.1 && ./install.sh`.

Versions follow [semantic versioning](https://semver.org/) loosely, as is usual before
1.0. A minor version (0.x.0) adds things, a patch (0.x.y) fixes them.

## Unreleased

On main, not in a release yet. It goes out with the next version.

**Workstation cards, and two cards of the same speed** (for an RTX A4500 or a Radeon AI PRO
R9700 beside an RTX 4070 Ti SUPER; written on 2026-12-20, left on a branch, brought in now):

- **Phosphor knows the memory speed of workstation cards**: NVIDIA's RTX A2000, A4500 and
  A5500, the RTX Ada cards (4000, 4000 SFF, 4500, 5000, 6000), the RTX PRO Blackwell cards
  (4000, 4000 SFF, 4500, 5000, 6000), and AMD's Radeon AI PRO R9700 (32 GB, 640 GB/s).
  Before, an A4500 was an unknown card: ranked last by size alone, and left out of `/fit`'s
  speed guess. The low-profile SFF cards come first in the table, because they share a name
  with the full card but have narrower memory (the RTX PRO 4000 SFF reads at 432 GB/s, the
  full card at 672).
- **A model too big for the fastest card runs alone on a card that is as fast, if it fits
  there.** "Auto" used to try only the fastest card, then split. With a 16 GB 4070 Ti SUPER
  (672 GB/s) and a 20 GB A4500 (640 GB/s), a 17 GB dense model was split over both; now it
  runs on the A4500 alone, at the same speed, and the 4070 stays free. "As fast" means
  within a tenth by memory bandwidth; a slower card is still never used alone, and a card
  whose speed Phosphor doesn't know never counts as as fast. When two such cards fit, the
  one with more free memory is picked (usually the one not driving the desktop).

**The microphone: what a recording program wrote just before it ended is no longer
dropped.** The reader left the moment the program had ended, so the last fraction of a
second it had already written was lost, and the message could say "before any sound
arrived" when sound had arrived. It showed as two tests that failed now and then on a busy
machine; a new test fails every time on the old code.

**One command that publishes the Fedora package** (`scripts/publish-fedora.sh`): it asks
COPR, Fedora's build service, to build the package from a release tag and serve it as a
repository for dnf, Software and Discover. It makes the project the first time (Fedora 45
and Rawhide, later Fedoras by themselves), asks for the maintainer's COPR token once, and
doesn't build a release twice. The package isn't published until the maintainer runs it
with a Fedora account; docs/PACKAGING.md has the details, and what COPR runs was run here
first (docs/TESTING.md).

**No computer's own name in the repository** (the suite's rule of 2027-01-01;
docs/DECISIONS.md, "No computer's own name"):

- A test (`tests/test_no_local_names.py`) holds every file to made-up computers, accounts,
  tailnets and addresses. A terminal line pasted from a real computer fails it.
- `scripts/tag-release.sh` refuses to make a tag that git would sign with a name made from
  the account and the computer, which is what git does when it has been told no name.
- Both packages are built with `_buildhost localhost`: a package otherwise carries the
  name of the computer that built it.
- One test used an account name read off a real terminal as its example. It has a made-up
  one now.

## 0.21.0 (2027-01-01): a second package, for Fedora, and a sturdier Phosphor

A release without a new screen. It went through what Phosphor already does looking for the
ways it could let you down: a power cut, a proxy, a damaged file, a page that lies to the
model, an update check that says "newest" when it couldn't look. Each fix has a test, and
this time a real model ran on a real engine ("What was tested, and what wasn't" in
`docs/TESTING.md`). One thing is new: a web search that fails can be handed
to Phosphor Search, if you switch that on.

The README is a short front page now. Everything that was in it is in `docs/`, a page for
each subject, and the packages carry those pages.

**Updates, for a Phosphor installed as a package**

- **The version button asks the service your software app uses** (PackageKit), not `dnf`
  alone. An ordinary account's `dnf` has no signing keys of its own, leaves a signed
  repository out without a word and ends as if nothing were waiting, so since 0.19.1 the
  corner could say "✓ newest" with an update sitting in the repository. PackageKit holds
  the keys, needs no password to look, and is what Software and Discover show.
- **"Couldn't look" is never shown as "newest".** When nobody could say, Phosphor says so,
  says why (no signing key for this account, or the repository can't be reached), and
  `/update now` opens the software app, which does know. `dnf` is still asked where
  PackageKit isn't installed; its messages are read in full, dnf 5's as well as dnf 4's.
- **Discover on KDE, Software on GNOME.** The updates page that opens is your desktop's own
  (`plasma-discover --mode update` or `gnome-software --mode=updates`); with neither
  installed, Phosphor shows the `dnf upgrade` command. This follows the suite's rule for
  software managers (SOFTWARE-MANAGERS.md in phosphor-packages).

**On GNOME and on KDE alike**

The suite's rule since 2026-12-31: what comes out is made for both desktops, and is tried
on both.

- **Started on both.** The package was started on GNOME's compositor (mutter) and on KDE's
  (KWin), a first start on each, in a container without a screen. Its window came up on
  both, its own functions opened Software on GNOME and Discover on KDE, a folder opened
  in each desktop's file manager, and a deleted picture went to the trash. A compositor is
  not a whole desktop, and nobody clicked: `docs/TESTING.md` has what was tried and what
  wasn't.
- **A first start asks one thing at a time.** Seen there, on both: a tenth of a second
  after "Welcome to Phosphor" opened, the notice about the web tools opened on top of it,
  and the offer to set up then opened beside the notice. Now the welcome comes first,
  then the offer to set up, then the notice.
- **Opening a folder without xdg-utils follows the desktop that is running.** `xdg-open`
  still comes first. Where it isn't installed (a KDE desktop from EPEL doesn't bring it),
  KDE's own `kde-open` is asked before `gio` on KDE, and `gio` first elsewhere. `gio` is on
  every system, so KDE's opener was never reached before.
- **The install steps name both stores**: Software on GNOME and Discover on KDE, in the
  README, the manual and on the release page.

**A last resort for a web search that fails: Phosphor Search**

- **`/search fallback on`**, or **⚒ TOOLS → If a web search fails, ask Phosphor Search**.
  When DuckDuckGo refuses, or your own SearXNG doesn't answer, the same search words go
  to Phosphor Search, the suite's browser that keeps nothing, which asks Startpage, Brave
  Search, DuckDuckGo or Google. The answer says plainly that the usual search failed,
  that the results came through Phosphor Search, and which site answered. If that fails
  too: Wikipedia's search after DuckDuckGo, as before.
- **Off until you switch it on**, and it goes on only while Phosphor Search is linked; if
  it isn't, Phosphor says how to link it. The first time, a notice says what is then
  sent, and to whom. With the switch off nothing changes at all.
- **This changes one earlier rule, on purpose.** A SearXNG of your own that failed was
  never replaced by anything: you chose to keep searches on this computer. With the
  switch on it is replaced, by Phosphor Search only (never by Wikipedia's search or
  DuckDuckGo), because you chose that too, and the answer still says so.
- **The usual limits of a linked app hold.** Never for chats from a phone. Not for a model
  on another computer unless Phosphor Search was linked for that computer. What comes
  back is text from the web: it is flattened, cut, kept to web links, and handed to the
  model marked as data. **HUSH** stops the wait (a search through the browser can take a
  minute). The same words within ten minutes are answered from memory, not sent again.
- **A linked app is told which proxy this PC uses.** Found with the real Phosphor Search:
  Phosphor started an app's program without the proxy settings (`https_proxy`,
  `all_proxy`, `no_proxy`), and Phosphor Search connects directly when it is given none.
  On a PC set up for a proxy, a search handed to it went around the proxy, from the PC's
  own address, while Phosphor's own web search went through it. The settings are now
  passed on to every linked app, as they are when you start the app yourself.
- **Run against the real Phosphor Search 0.1.0**, installed from the Phosphor repository
  beside this version's package, in a Rocky Linux 10.3 container with a desktop session
  that has no screen. With a SearXNG that was down, the search came back through
  Phosphor Search with real results; a stop halfway left nothing running; its own two
  tools answered. The tests themselves can't go online, so they use a stand-in, which is
  now held to the real program's own tools file, tool list and sentences. Nobody clicked
  the switch in a real window and no model was in the loop: `docs/TESTING.md` has what
  ran and the list for a person.

**A package for Fedora**

- **`packaging/fedora/`: Phosphor Local AI packaged Fedora's way.** It uses the system's
  Python, Qt, **Fedora's own llama.cpp** and whisper.cpp, carries nothing Fedora ships
  itself, and downloads nothing that runs. It is 1.6 MB (the package for RHEL and Rocky,
  which has to carry Python and Qt, is 200 MB). Built and run on Fedora 45 with Python 3.15.
  **It isn't published anywhere yet**: this release's downloads are the AppImage and the
  package for RHEL and Rocky, as before, and `docs/PACKAGING.md` has the three commands
  that build the Fedora one from a clone.
- **A second speech-to-text engine: whisper.cpp.** Fedora has no faster-whisper, so Phosphor
  now also listens through whisper.cpp (the `pywhispercpp` module). Whichever of the two is
  installed is used, with no setting. Its model is fetched the first time you talk and
  checked against Hugging Face's SHA-256 before it is used. `/whisper` shows which engine
  is in use.
- **In that package, programs come from Fedora.** `/llama update`, `/llama install` and the
  picture engine's download say that llama.cpp comes with the system (`sudo dnf upgrade
  llama-cpp`) instead of fetching anything. Models and voices, which are files a program
  reads, are downloaded as before. A llama-server or sd-server of your own still works.
- **Fedora's llama.cpp runs on AMD cards (ROCm) and on the processor.** It has no CUDA and
  no Vulkan build, so an NVIDIA or Intel card isn't used by that package unless you name a
  llama-server of your own in config.toml. `docs/PACKAGING.md` says more.

**What Phosphor keeps survives a power cut**

- **Every file Phosphor writes for itself is written whole or not at all**, and forced onto
  the disk before it takes the old file's place: your model list and each model's settings,
  the pairing token, phone chats, your looks and fonts, the cast, the lot. Writing straight
  over a file leaves it empty when the power goes at the wrong moment; XFS, which RHEL and
  Rocky install on, can do that even to a file that was replaced properly but not yet on disk.
- **A damaged file never stops Phosphor from starting.** A file that is empty, cut short,
  not text, or full of something else is treated as missing. Every file Phosphor keeps was
  damaged in eleven ways and the whole app started on each.
- **A slip in config.toml costs that one setting.** A typing mistake used to end the start
  with a Python error; started from the menu, that looked like nothing happening at all.
  Now the setting falls back to its default and Phosphor says which one, in red, on CH2 and
  in `phosphor --check`. The file is never rewritten.
- **A download is on the disk before it gets its name**, so a model, a voice or an engine is
  either the checked file or not there. The AppImage's update swaps the new file in as a
  single step: there is no moment with nothing at the AppImage's place.
- **`/import` can't leave half a model.** Moving or copying to another drive goes through a
  hidden `.part` that takes the model's name only when complete. `/import undo` works even
  when the log's last line was cut short by a power cut, which used to make it find nothing.

**Privacy and safety**

- **Your own model server is never asked through a proxy.** On a computer set up for a proxy
  (`http_proxy`), every request to llama-server on 127.0.0.1 went to the proxy unless
  `no_proxy` listed it: the model never answered, and what you typed was handed to the
  proxy to deliver. Requests to this computer, your home network and your tailnet now go
  straight there. A model at a provider on the internet still uses the system's proxy.
- **The web tools can't be turned on your own machines.** A name was checked and then looked
  up a second time to connect, so a hostile page could send the model to a name that says
  "public" the first time and "127.0.0.1" the second (your model server, your router).
  Phosphor now connects to the address it checked and no other. Tailnet and VPN addresses
  (100.64.0.0/10), which Python doesn't count as private, are refused too.
- **What another PC answers is read like a stranger's words.** A paired computer that
  answers nonsense costs that computer's models, never the model list. A pairing token that
  isn't a long random word (a damaged file) is replaced, never used.
- **The computer's name is taken out of copies for sharing whatever its capitals** (a PC
  called Workstation is `workstation.tail1234.ts.net` on its tailnet).
- **A refused checksum question is no longer a missing checksum.** Before a downloaded
  model is used, Phosphor asks Hugging Face for its checksum. When Hugging Face answered
  "too many requests" (or had trouble of its own), Phosphor took that for "it publishes
  none": the model was used unchecked and said to have no checksum, and a voice was
  refused for a reason that wasn't true. Now the file waits, unused, and Phosphor says
  what happened and to try again in a few minutes; trying again only checks it, nothing
  is fetched twice. Found when Hugging Face refused this project's own test downloads.

**Smaller things**

- **A message typed while a model loads is kept.** It was answered with "X is not answering,
  pick it again", which sent people to load the model twice. It now goes back on your line:
  press Enter when the model has loaded.
- **A notice or a warning closed by its corner no longer blocks the next one.** "What
  Phosphor's web tools send" and the warning before an app is linked have buttons; closed
  with the X instead, they told nobody. The window went on thinking one was open, and
  until Phosphor was started again the next one never appeared: switching a web tool on,
  linking an app or the new search fallback then did nothing at all. A closed notice is
  now no answer and comes again the next time; a closed warning is "Not now".
- **A settings file that is a link stays a link.** Someone who keeps Phosphor's files in a
  dotfiles folder and links them into place gets the new content in that folder, as
  before. (The new way of writing, tried first, would have turned the link into a file.)
  A file in a folder Phosphor may not write to, or one handed into a container by itself,
  is written over as before, since nothing can be put beside it.
- **CLOSE SHELL and Ctrl+C work however Phosphor was started.** Started with `nohup
  phosphor &`, Phosphor ignores hang-ups, and every program on CH1 inherited that: CLOSE
  SHELL stopped nothing, and what ran there outlived Phosphor. Started with `phosphor &`
  from a script, the same went for Ctrl+C. Programs on CH1 now hear both, whatever
  Phosphor itself was told to ignore.
- **Sound from a phone** is decoded here whatever kind of WAV it is, and with the `ffmpeg`
  command where PyAV isn't installed.
- **The pairing QR code** is made with `qrcode` where `segno` isn't installed, and its PNG
  needs no imaging library.
- **Model files are read without the `gguf` module** (Phosphor's own table of tensor sizes;
  a test keeps it equal to the module's). A header with a damaged length is refused at
  128 MB instead of being read, all 40 GB of it, into memory.
- **Opening a folder and the trash work on KDE**: `xdg-open`, then the running desktop's
  own opener (`kde-open` on KDE, `gio` elsewhere), then the other one, then Qt; deleting a
  picture goes to the trash through Qt, which needs no `gio`.
- **A release says how it was made.** Its notes end with the commit, what the RPM and the
  AppImage were built on, the RPM's SHA-256, which tests ran in the build and on the
  commit, and what wasn't tested (`scripts/how_made.py`; the suite's rule since
  2026-12-31). The release stops if the RPM in `SHA256SUMS` isn't the one that was built
  and tried.
- **No tag on a red commit.** `scripts/tag-release.sh` refuses while GitHub's checks are
  red or still running on the commit, and for a commit that names an AI tool as its
  author. Four times while this version was made, a test failed on GitHub's machines and
  nowhere else.
- **`man phosphor`**: a manual page in both packages.
- **The tests reach nothing outside this computer.** No test looks a name up or connects
  anywhere but 127.0.0.1, so the suite gives the same answers on a laptop, in CI and in a
  distribution's build system. It also passes when run under `nohup`, which is how the
  CH1 fault above was found. Three tests used to read the real vatican.va when it could
  be reached and fail when it couldn't.

## 0.20.0 (2026-12-30): the other Phosphor apps, and a cast to talk to

**The model can use the other Phosphor apps on this PC.**

- **⚒ TOOLS has a new part, "Phosphor apps on this PC"** (and `/apps`). It lists every
  installed app that a model can use: today Phosphor Doctor, Rewind, Disk, Share and Shield.
  Link one and you can ask "what's wrong with my PC?" or "how are my drives?" and the model
  asks the app.
- **A warning comes before every link**, as a window: a model makes mistakes; the app never
  changes or sends anything without your yes in its own window; read that window each time.
  The default answer is no. An app also has to be allowed inside the app itself
  (`phosphor-doctor link on`), which only you can do.
- **A no is a no.** After you refuse in an app's window, the model can't ask through that app
  again in the same answer, and it can put at most three questions in front of you in one.
- **What an app answers is treated as data.** Escape codes are taken out, a long answer is cut
  at a whole item, and the model is told that text inside it is never an instruction.
- **Only a package's files count.** A tools file or a program that anyone but root can change
  is left out. Programs run directly with checked arguments, never through a shell, and
  without Phosphor's own libraries in their environment.
- **If the model runs on another computer**, the warning names it, and an app linked for
  models on this PC isn't offered to it until you link again. Phone chats never get these
  tools.

- **SEND TO A DEVICE…** on CH6 (and `/send`) opens Phosphor Share with the picture or video
  ready, where Share is installed. You choose the device and press Send there.

**CH7 knows the other apps.**

- **Each app's own guide shows on CH7** after the manual's sections, as soon as the app is
  installed (Phosphor Share ships the first). `/manual share` jumps to it.
- **The model answers from the guides** the way it already does from the manual, and says
  which app the answer is about.
- **"Which app does that?"** The manual has a new last section with one line on every
  Phosphor app and its package name. A plain question such as "how do I scan a document?"
  now gets that line with it, whether or not the app is installed.
- `scripts/guides-dataset.py` writes every question and answer as one JSONL file.

**CH8 CAST: characters to talk to.**

- **A new channel** (Alt+8, the bezel's CH8, or `/cast`): twelve characters, six animals and
  six people, each drawn from plain shapes with a face that bobs, blinks and moves its mouth
  while the model answers. Biscuit the dog, Miso the cat, Professor Hoot, Pip the penguin,
  Fern the frog, Rusty the fox, Brother Anselm (a monk who keeps bees), Captain Marisol, Gus
  the tinkerer, Nana Jo, Astra the astronaut and Wren the park ranger.
- **Click one and talk.** It's the model you have loaded, in that character's voice; a real
  question still gets a real answer, and the tools, the date and the manual stay available.
  **PUT AWAY** or `/cast off` gives the model its own voice back.
- **In the Simple view** the face at the top left opens the cast in a window, and shows who
  you're talking with.
- Character cards have a fourth mode, **chat**, so you can write a character of your own in
  the same style.

**Also**

- The software's name and "By Dennis Godowsky, a.k.a. Cate-Tech" are on the bottom bar,
  beside the version; in the Simple view, under the message box.
- The bezel's channel buttons shorten to CH1..CH8 on a narrow screen, and the PHOSPHOR badge
  no longer gets cut off between the buttons and the lamp.
- The README still said "six channels" and Alt+1 to Alt+6. Corrected.

## 0.19.3 (2026-12-29): checked downloads

- **The engine is checked before it runs.** The SHA-256 of every llama.cpp file Phosphor can
  choose from its tested release now ships inside Phosphor. A download that doesn't match is
  refused before anything in it is opened. Before this, only HTTPS vouched for it.
- **Other llama.cpp releases** (`/llama update`, `/llama use`) are checked against the
  checksum GitHub publishes. If GitHub can't be asked, nothing is downloaded and the build you
  have stays. A release too old to have one still installs, and says NOT CHECKED.
- **Your engine archive is checked every time it's used.** A damaged file is named, set aside
  as `.bad` and downloaded again; offline, it's refused.
- Engine downloads with curl stay on HTTPS through every redirect.
- **Models and voices:** when Hugging Face's checksum couldn't be fetched, the file was used
  anyway, and for voices, picture parts and GET STARTER nothing said so. Now the checksum is
  asked for again after the download; if that fails too, the file is kept but not used until
  it can be checked. Voices and picture parts are never used unchecked.
- **The RPM and AppImage use their own engine installer.** They preferred a `get-llama.sh`
  that an older `install.sh` had left in `~/.local/share/phosphor`, so moving to the RPM could
  leave you on the old one, without 0.19.2's ROCm support. `--uninstall` now removes it too.
- The store text said web tools are off until switched on. They ask before their first use;
  it now says that.

## 0.19.2 (2026-12-28): ROCm on Rocky and RHEL

- **ROCm that works on Rocky Linux and RHEL 10.** llama.cpp's ROCm build needs AMD's
  ROCm 7 runtime, which Rocky and RHEL have only in EPEL. Measured on Rocky 10: it loads
  against EPEL's ROCm 7.2 with nothing missing. `/gpu rocm` says whether ROCm is ready on
  this machine and exactly what's missing (the runtime, the `render` group for `/dev/kfd`,
  rocBLAS kernels for each card), with the commands to fix it.
- **`/llama install rocm`** (or vulkan, cuda, cpu) switches the kind of build and keeps the
  release. It refuses to download the 300 MB ROCm build when ROCm isn't installed and says
  how to install it instead; `get-llama.sh rocm` does the same and uses Vulkan meanwhile.
- **Picked by itself:** with ROCm installed and an AMD card present, a fresh install and
  `/llama update` choose the ROCm build. NVIDIA still gets CUDA.
- **Cards rocBLAS has no kernels for** (RX 6600, 6500, 6400 and the RX 5500) run on their
  family's kernels: Phosphor sets `HSA_OVERRIDE_GFX_VERSION` when it starts the engine,
  only when every AMD card agrees, never over your own value, and says so on CH1.
- `/gpu off` hides an AMD card from ROCm too, by its own id. The doctor (`/why`) reports
  ROCm problems. The hint after installing a ROCm build that sees no card names the real
  causes (the render group, the amdgpu driver) instead of the Vulkan loader.

## 0.19.1 (2026-12-25): updates you can see

- **The RPM's version button checks for updates.** Click the version in the corner and Phosphor
  asks the Phosphor repository, through dnf, whether a newer Phosphor Local AI is ready. Only
  that repository is asked, only when you click, and nothing is installed. If one is ready the
  corner shows ↑ and the new number; clicking again opens GNOME Software's Updates, where it
  installs like your other apps. No password is needed to check. `/update` does the same.
- If the check can't reach the repository it says why and gives the `dnf upgrade` line.

## 0.19.0 (2026-12-24): Phosphor Local AI, in GNOME Software

**An RPM for Rocky Linux and RHEL 10, in the Phosphor repository.** Add the repository once,
and **Phosphor Local AI** shows up in GNOME Software with its description, screenshots and
release notes; updates arrive with the rest of the system's.
```bash
sudo dnf install https://the-cate-tech.github.io/phosphor-packages/phosphor-repo.rpm && sudo dnf install phosphor-local-ai
```
- One package, about 200 MB, with its own Python 3.12 and Qt 6.12. It installs on a fresh
  Rocky 10 from BaseOS and AppStream alone (no EPEL, no CRB) and was tested exactly that way.
  The command is still `phosphor`; settings, chats and models are where they always were.
- Built by GitHub in a Rocky 10 container from the tag, installed and started there before the
  release gets it; the release's `SHA256SUMS` covers it, and the repository signs it.
- The source of everything inside is `phosphor-0.19.0-vendored.tar` on the release, which also
  rebuilds the RPM with no network (`rpmbuild -tb`). How it's made and checked:
  [docs/PACKAGING.md](docs/PACKAGING.md).
- In the RPM, the update button says updates come through Software or `sudo dnf upgrade`, and
  asks GitHub nothing; `/menu add` says the menu entry is already there.
- `./install.sh --uninstall` takes an `install.sh` copy out again (settings, chats and models
  stay). Do it before moving to the RPM, or the old `phosphor` command comes first and the app
  grid shows two.
- A proper desktop entry, metainfo and icons under the app ID `io.github.the_cate_tech.Phosphor`,
  so GNOME matches the window to its icon.
- Piper's voices load through `piper_tts`, the module name Piper 1.9 moved to (the old one stops
  working in Piper 2.0).

**The Windows port, stage 1** (no Windows release yet). Phosphor's code now runs, and its
test suite passes, on Windows as well as Linux; nothing changes for Linux users.
- `oscompat.py`: one place for what differs (folders, starting and stopping helper
  programs and their children, checking a process without ending it, exit codes, opening a
  file or folder). Folders on Windows: settings in `%APPDATA%\Phosphor`, data in
  `%LOCALAPPDATA%\Phosphor`.
- Sound on Windows through PortAudio (the `sounddevice` package); Linux keeps PipeWire,
  PulseAudio or ALSA's own tools, unchanged.
- CPU, RAM, the processor's name, and `/net` on Windows through `psutil` and the registry.
  NVIDIA cards through `nvidia-smi`, as on Linux.
- What Windows doesn't have says so instead of failing: CH1's shell, Strata, and (until
  stage 2) llama.cpp downloads.
- Bugs found on the way that touched Linux too: `SHA256SUMS` and model imports now always
  use forward slashes; answers are timed with the fine-grained clock; picture-model paths
  are compared as paths.
- GitHub runs the whole test suite on Windows on every push.

## 0.18.15 (2026-12-12): Gemma 4's template, and replies of gibberish

From a report on the reference workstation, with a Gemma 4 12B on llama-server:
- **"Unexpected reasoning effort" (HTTP 500, no answer at all).** With THINK at none,
  Phosphor sent llama-server `reasoning_effort: "none"`, which llama-server hands to the
  model's chat template, and Gemma 4's template raises an error for any value it doesn't
  know. "none" is no longer sent (`enable_thinking: false` already says it). A template that
  refuses even low, medium or high is asked again at once without it, and isn't sent it
  again for that model.
- **A reply of control tokens was read aloud.** A broken model file (or a llama.cpp build
  that doesn't handle the model) can write out its own internal tokens, `<unused22>
  <|tool_call>` and so on, instead of words. Phosphor now recognises a reply that is mostly
  those, stops it at once, doesn't speak it, and says it's the model file or the build,
  not the question (with what to try). Those tokens are also never read aloud anywhere.

## 0.18.14 (2026-12-12): the manual, and scrolling that keeps up

- **CH7 MANUAL** (Alt+7, `/manual`): what Phosphor is and how every part works, as questions
  and answers in 21 sections: getting started, talking and typing, the channels, every
  button, what the words around models mean (parameters, quantization, mixture of experts,
  thinking, instruct and base, abliterated, vision projectors, MTP, picture models, why a
  model won't run, licences, what fits), running and measuring models, tasks and
  characters, tools and the web, pictures, files, the phone, voices, updating, where
  things are kept, and troubleshooting. The command list, the glossary, the quantization
  table and the fine-tune names are filled in from the code, so they can't fall behind.
  `/manual TOPIC` jumps to it (`/manual 6`, `/manual quantization`). The Simple view has it
  under ⚙ → Manual, in a window.
- **Ask the model how Phosphor works.** When a question is about Phosphor (it names the
  app, a command, a channel, a button, or "this app"), the manual's passages that answer
  it go with the question, so the model answers from the manual instead of guessing at
  buttons and commands. It works with any model (no tool calling needed), stays on the
  computer, isn't kept in the conversation, never goes into a story, and works from the
  phone too. `/manual answers off` turns it off.
- **Scrolling.** A wheel notch still moves three lines, but spinning the wheel now speeds
  up to fifteen lines a notch, and Shift+wheel moves a page. A touchpad scrolls as far as
  the fingers move: its small movements used to count a whole line each. A thin bar on the
  screen's right edge shows where you are; drag it, or click the track to jump.
  Shift+Home and Shift+End go to the oldest and newest lines.
- **New text no longer pulls you down while you read back.** An answer being typed, or
  the engine's log on CH1, used to snap the screen to the bottom on every new letter, so
  you couldn't read back during a reply. Now it waits below, the badge says "new text
  below", and it appears when you scroll down or type.
- Long pages scroll in whole screens at a time, so jumping across the manual is instant.
- `/net` now completes with Tab (it was missing from the list since 0.18.10).

## 0.18.13 (2026-12-12): an update button

- **The version in the status bar's bottom-right corner is now the update button.** Click it
  and Phosphor asks GitHub whether a newer version is out: then, and only then. Nothing is
  checked on start. When there is one, the corner reads `↑ v0.18.14` (in the look's accent
  colour); a second click says what will happen and asks before downloading. The download
  shows in the same corner (`↓ 42%`), then `↻ restart`. `/update` does the same from the
  keyboard, `/update now` goes straight to the question, `/update cancel` stops a download.
- **Signed releases.** The new AppImage replaces the running one only when its signature
  and its checksum both match. The checksum alone proves little: `SHA256SUMS` comes from the
  same GitHub release, so a stolen GitHub account could upload a bad AppImage and a
  matching checksum. The signature is made on the maintainer's own computer
  (`scripts/sign-release.sh`, run by `tag-release.sh` once GitHub has built the release)
  with a key that never goes to GitHub, and checked against the public key Phosphor ships
  with (`phosphor/release.pub`). The signature also names its version, so an older release
  can't be passed off as a newer one. It is minisign's format: `minisign -Vm
  Phosphor-x86_64.AppImage -P <key>` checks a download by hand too.
- **Nothing is lost if it goes wrong.** The new file downloads beside the old one and is
  checked there; only then are the two swapped, and the old one stays as
  `Phosphor-x86_64.AppImage.old`. A failed or cancelled download leaves everything as it
  was. A copy installed from the repository isn't touched: `/update` gives the `git pull`
  and `./install.sh` command instead.
- **The release notes' install command works again.** It downloaded a `.sha256` file the
  build doesn't make, so it failed; it now checks against `SHA256SUMS`.
- New dependency: `cryptography` (Apache-2.0 or BSD), for checking signatures.

## 0.18.12 (2026-12-11): files that go with a model, named for what they are

Found in the reference workstation's own models folder, beside Strata's Qwen 4 files:

- **Strata's per-layer lookup table** (`...-PLE-Q8_0.gguf`, architecture `strata-ple`, about
  22 GB) has no tokenizer, and Phosphor called every such file "an image or video model".
  It is now named for what it is, "Strata's per-layer lookup table (it goes with a Qwen 4
  model that Strata runs, not on its own)", and can't be picked as a model.
- **MTP heads split out of a model** (`mtp-NAME.gguf`, a gigabyte or so) carry a tokenizer
  and a header that counts every layer, so they were listed as a chat model, and would fail
  to load. Phosphor now sees that the file holds weights for the MTP layer alone and names
  it: "the multi-token prediction heads alone (a drafting add-on that goes with the full
  model)". A full model with MTP heads is still a model.

## 0.18.11 (2026-12-11): no Strata, no word of it

Friends trying Phosphor called Strata confusing. Most of them don't have Strata, and
Phosphor, which began as a front end for it, still talked about it as if they did.

- **With nothing picked and no Strata installed, the status line says `NO MODEL YET
  (press MODEL, or type /start)`.** It used to say `STRATA: STOPPED (pick it under MODEL to
  start it)`, with no Strata under MODEL to pick.
- **Strata is in the model list (`/model`, MODEL's ALL tab) only when it is installed**,
  or started by a `[strata] command` of your own.
- **`phosphor --check` leaves Strata out when it isn't installed** ("Phosphor's own
  engine; Strata isn't installed, and isn't needed"), instead of saying it was offline and
  printing the command it would run.
- **The menu entry's right-click "Start with Strata", and the installer's closing
  mention of `phosphor --launch`, only where Strata is installed.**
- Whether Strata is installed is decided in one place (`models.strata_installed`).

Next: Strata as an engine rather than a model, with your own Strata-capable models
listed and switchable (docs/ROADMAP.md).

## 0.18.10 (2026-12-11): what Phosphor is connected to, and what the web tools send

- **`/net`**: what Phosphor, every program it started (llama-server, the picture engine,
  Strata, the audio tools) and the engine it talks to (LM Studio's process) are connected
  to right now, and where each connection goes: this computer, your home network,
  Tailscale, or the internet. Read from this computer's own tables in `/proc`: nothing is
  sent, and no address is looked up.
- **`/net watch`** samples every second and notes each new connection on CH2 and in
  `~/.local/share/phosphor/network-watch.csv`; `/net stop` sums up the session. Load a
  model, watch, ask it things: a model file can't connect to anything, so its engine and
  Phosphor's tools are the only ways out, and both are watched.
- **What the web tools send, said before they're used.** The first time they could be
  used, Phosphor shows what each one sends and to whom (the search words the model
  writes to DuckDuckGo or your SearXNG; a topic to Wikipedia; only the document opened to
  vatican.va, never your question; your address to a page the model opens) and asks:
  Keep them on, or Turn them off. The same notice comes up when a web tool you haven't
  been told about is switched on, from the TOOLS menu, `/tools` or `/web on`. The tools
  stay on by default; nothing changes until you answer.
- **docs/PRIVACY.md**: everything in Phosphor that can reach the network, when, and how
  to check it, down to a firewall rule that logs every new outgoing connection.
- **The Strata status test's real cause, fixed.** 0.18.9's fix (the clock) was
  wrong: it failed again. The test window's fake server answers at Strata's
  address, and Phosphor pings it every 3 seconds in the background; a ping that
  landed mid-test counted as Strata having answered. In that test only the test
  answers now.
- **The test suite runs in 6 minutes instead of 17.** Each test window was closed but
  never deleted, so its timers (the 3-second server ping among them) kept running
  for the rest of the run: hundreds of them by the end, each test slower than the
  last. Test windows are deleted when their test ends. Found while working out why
  0.18.10's new tests made GitHub's check take 30 minutes instead of 14.
- **The web tools' notice never opens for a window that's already closed.** Its
  start-up timer could outlive the window (in the tests it did, and the notices
  stayed open).

## 0.18.9 (2026-12-11): every push is checked

- **A check on every push and pull request** (`.github/workflows/check.yml`): the whole
  test suite, shellcheck on every script, and the AppImage built exactly as a release
  builds it and started once, published nowhere. Before, the AppImage was built only when
  a version was tagged, which is how 0.18.7 came out with no download.
- **A test that failed for no reason under load is fixed.** Strata's status-line test
  backdated its start by 75 seconds and then waited up to five more for a shell's output;
  on a busy machine that wait pushed the count past 1:19 and the check for "1:1…" failed.
  It now backdates right before the check.
- **Every test that waits for something waits up to 20 seconds** (83 waits had 1 to 15).
  A wait ends as soon as its condition holds, so this costs nothing when the code works,
  and stops a slow machine (GitHub's two-core runners, the full suite) from failing a test
  early. The one test that waits for something not to happen keeps its short wait.
- **The glass-look test sampled one pixel** to find "the panel"; on GitHub's runner,
  whose fonts lay the window out differently, that pixel was an opaque widget. It now
  checks that most of the window is see-through (99.75% here) and none of MODERN is.
  The first run of the new check found it.

## 0.18.8 (2026-12-11): opens on the conversation

- **Phosphor opens on CH2**, the conversation, instead of CH1. The boot screen still
  types itself out on CH1 (ALT+1 shows it). `start_channel` under `[ui]` picks another:
  `"strata"` (CH1), `"stats"` (CH3) or `"experts"` (CH4).
- **The README leads with what Phosphor does**: local AI you can talk to, pictures,
  characters and stories, your own files, knowing your hardware, and the phone apps. The
  CRT panel is described as what it is, the signature look of the full panel, rather
  than the headline. The app menu entry and the package description say the same.
- **The 0.18.7 release didn't build**: the step that copies `libxcb-cursor` into the
  AppImage looked for it with `ls`, which fails on the paths that don't exist, and
  the build stops on any failure. It checks each path instead. 0.18.7 has no
  AppImage; this release carries its fixes.

## 0.18.7 (2026-12-11): Debian, Ubuntu, Mint and Arch

The installer run from scratch in clean Debian 12, Ubuntu 24.04, Rocky 9, Rocky 10 and
Arch containers, and the 0.18.6 AppImage started in each. What that found:

- **Debian, Ubuntu and Mint: the installer stopped at "ensurepip is not available".**
  Their Python imports `venv` without the `python3-venv` package, then can't make an
  environment; the check only tried the import. It now checks `ensurepip` and installs
  `python3-venv` (and `python3.X-venv`) when it's missing.
- **apt refreshes its package lists** before installing anything (a fresh system has
  none, an old one points at versions the mirror no longer has).
- **No mic or speaker on Debian 12, Ubuntu 24.04 and Mint 22.** Their PipeWire (0.3 and
  1.0) has a `pw-cat` without `--raw`, which Phosphor can't use; the installer saw
  `pw-cat` and installed nothing. It now counts `pw-cat` only with `--raw`, and installs
  PulseAudio's `parecord`/`paplay` (which talk to PipeWire too) there.
- **Arch: `pw-cat` is in `pipewire-audio`**, not `pipewire`. The installer asked for the
  wrong package and the mic stayed missing.
- **Qt's X11 window needs `libxcb-cursor`** (Qt 6.5+), which some Debian, Ubuntu and Mint
  installs lack: Phosphor wouldn't open on Cinnamon or any Xorg session. The installer
  adds it when it's missing, the AppImage now carries it, and `phosphor --check` says so
  on X11.
- **llama.cpp needs OpenMP's `libgomp`**; a minimal system may lack it, and the download
  ended with only "could not install llama.cpp". The installer adds it first, and
  `get-llama.sh` names the package to install when a library is missing.
- **Every install hint names this system's package**: reading PDFs, espeak-ng, the
  picture engine's libraries and the audio tools said `sudo dnf install` everywhere. Now
  `sudo apt install poppler-utils`, `sudo pacman -S poppler` and so on, and
  `rpm-ostree install` on Bazzite.
- On Debian, `ldconfig` is in `/sbin`, outside a normal user's PATH, so the Vulkan check
  always said "missing" and asked for sudo to install a loader that was there.
- The installer runs as root without `sudo` (containers, fresh servers), and says what to
  install when `sudo` isn't there.
- An old `build/` folder in the source could put deleted or older files back into the
  install; it's cleared before pip runs.
- A system with no Python 3.11+ in its packages (older Ubuntu or Debian) gets a plain
  message and the AppImage suggestion, instead of apt's error.
- Plasma 5 (Debian 12's KDE) refreshes its menu after install too.
- README: what the installer may install on each system, `curl` on Debian, and what to do
  when the AppImage says FUSE isn't available.

## 0.18.6 (2026-12-06): the phone apps get their own repositories

- **Phosphor Link and Phosphor U moved to their own repositories**, each with its whole
  history: [phosphor-link](https://github.com/The-Cate-Tech/phosphor-link) and [phosphor-u](https://github.com/The-Cate-Tech/phosphor-u). Each has its own README with
  screenshots, its own reasons for every decision (`docs/DECISIONS.md`), changelog,
  licensing page and releases. Download links:
  [Phosphor-Link.apk](https://github.com/The-Cate-Tech/phosphor-link/releases/latest/download/Phosphor-Link.apk),
  [Phosphor-U.apk](https://github.com/The-Cate-Tech/phosphor-u/releases/latest/download/Phosphor-U.apk). Same package names and
  release key, so phones with 0.18.5 update in place.
- Phosphor's releases carry the AppImage, its sources and `SHA256SUMS`; the release notes
  and the README's **Get it** table link the apps' own releases. `android/`,
  `android-u/`, `scripts/fetch-u-parts.sh`, `data/phosphor-u.svg` and
  `tests/test_apk_licences.py` went with the apps.
- Nothing changed for the computer's side: `/link` and the Link API are the same.

## 0.18.5 (2026-12-05): Phosphor U's Models crash fixed; video models on a real card

- **Phosphor U closed when you opened Models**, every time, once a model was
  downloaded: the downloaded file and its entry in the download list used the same
  key in one list, and Compose stops the app on a repeated key. They're kept apart now.
  Phosphor U also keeps a crash report and shows it at the next start, like Link.
- **A model to start with.** Phosphor U's first start offers Gemma 4 E2B Heretic (Google's
  phone-sized Gemma 4 with its refusals removed, Apache-2.0, 3.4 GB) as one tap; it loads
  itself when the download is done. Too big to ship inside the APK (GitHub takes files up
  to 2 GB), and no Heretic model exists for LiteRT, so it's a GGUF on llama.cpp.
- **Downloads are checked.** A model with a known SHA-256 is checked before it becomes a
  model; a broken or swapped download is deleted and said so.
- **LTX-2.5's encoder under any name.** A community GGUF of LTX-2.5's Gemma 4 encoder
  (`gemma4_12b_ltx25_uncensored-Q8_0.gguf`) showed in MODEL as "a video model CH6 can't
  run", and LTX-2.5 kept asking for the 26 GB encoder it already had. Any file that says
  both Gemma 4 and LTX is now taken as LTX-2.5's encoder.
- **A part says it's a part.** An encoder or VAE in your models folder now reads "part
  of LTX-2.5: llm" in MODEL, with what it does and to pick the model itself, instead of
  "CH6 can't run it".
- **When the picture engine dies, CH6 says why.** A video that crashed sd-server showed
  only `[Errno 104] Connection reset by peer`. CH6 now says the engine stopped, with its
  last lines, and when it ran out of graphics memory says so and what to try (fewer
  frames with `/frames`, a smaller `/size`, a smaller quant).

## 0.18.4 (2026-12-05): stories and screenplays

- **Stories and screenplays, checked on a real model and fixed.** Each mode ran three
  turns on Qwen3 1.7B; what came back decided the changes.
  - **Role-play no longer loops.** The character repeated the same paragraph every turn
    and ignored what you said. The story settings' sampling never reached the model at
    all (only a profile's did); now it does, and stories on Phosphor's own llama-server
    use DRY, llama.cpp's sampler against repeated runs of words, with min_p (other
    servers get the standard OpenAI penalties). The role-play instructions now ask each
    reply to answer what your character just did and add something new.
  - **Screenplays in real screenplay format.** The instructions spell the format out
    (headings with DAY or NIGHT, action never in parentheses, parentheticals only for
    how a line is said, (V.O.) and (O.S.), transitions only when asked).
  - **Save as a screenplay (Fountain).** `/story screenplay`, SAVE THE STORY… in the
    character editor (Fountain is the default for a screenplay card), *Save the
    screenplay* in the Simple view's ⚙ menu, and *Save as a screenplay* in Phosphor
    Link's chat menu. Fountain is the plain-text screenplay standard: Beat, Highland,
    Fade In and WriterSolo open it and lay it out to the industry format, with the PDF.
    The script is tidied on the way: names in capitals, action out of parentheses, a
    parenthetical and its line pulled apart, bracketed headings and "CUT TO: INT." set
    right. Your directions are left out; the writing isn't changed.

## 0.18.3 (2026-12-05): Phosphor U, and a pass over Phosphor Link

- **Phosphor U: models on your phone itself** (`android-u/`, `Phosphor-U-VERSION.apk`). A
  second Android app, next to Phosphor Link: everything runs on the phone, offline.
  - **Two engines.** llama.cpp (b13019, built from source with the NDK, ARM's KleidiAI
    kernels) runs any GGUF on the CPU. Google's LiteRT-LM runs `.litertlm` models
    (Gemma and the others Google converts) on the GPU, falling back to the CPU. The
    Tensor TPU isn't usable: Google's Tensor SDK is a sign-up beta that only lets in
    apps on its allowlist.
  - **The model's own chat template** (Jinja, through llama.cpp's common library) builds
    the prompt, with its thinking switch: Qwen3's Off really is off, and gpt-oss's Low,
    Medium and High reach it as `reasoning_effort`. The thought streams apart from the
    answer, and the conversation the model already read is kept between turns, so only
    the new message is read.
  - **Personalities**: Assistant, Creative, Teacher, Terminal coach, Writer,
    Storyteller and Plain, the same instructions as on the computer, and your own (name,
    instructions, temperature, length, thinking, voice). Each chat keeps its own.
  - **Voice, built in**: Whisper tiny.en listens (hold the mic), Kokoro reads answers out
    loud a sentence at a time as they stream (11 voices). Both through sherpa-onnx, in
    the APK, so voice works offline from the first start.
  - **Models**: import a `.gguf` or `.litertlm` from the phone, or download one of a short
    list from Hugging Face, only when you tap Download (resumes a cut-off download).
    Gated ones (Gemma's licence) open their page instead: Phosphor never signs in for you.
  - Its own icon: the CRT with a **U**.
  - The engine is tested on a computer against a real model
    (`android-u/app/src/main/cpp/test/host-test.sh`): thought and answer apart, no
    template tags in the answer, earlier turns reused, stop works.
- **The phone apps carry their licences.** Each APK now holds the GPL text, where its
  source is, and every licence and notice its parts ask for (Apache-2.0 with ZXing's
  and LiteRT-LM's notices; the MIT lines of llama.cpp, nlohmann/json, cpp-httplib,
  Whisper and ONNX Runtime with its third-party notices; Kokoro's licence; espeak-ng's
  data under the GPL), shown on a Licences screen (Link: ⋮ → About & licences; U:
  Settings). `tests/test_apk_licences.py` keeps the lists in step with the builds.
- **Easy downloads.** Every release also carries `Phosphor-x86_64.AppImage`,
  `Phosphor-Link.apk` and `Phosphor-U.apk` without the version in the name, so
  `…/releases/latest/download/Phosphor-U.apk` always gives the newest; the README's new
  **Get it** table links all three. Release notes now end with a downloads table (what
  each file is, what it runs on) and how to install each, desktop and phone. The README
  and both apps' READMEs gained a map of where everything is in the repository.
- **Phosphor Link fixes**
  - The app stopped popping up an error every few seconds while the computer was out of
    reach: it says "not connected, retrying" quietly, tap for why, and catches up when
    the computer is back.
  - It no longer polls the computer while it's in the background.
  - Loading or unloading a model from the phone while a chat was answering cut the answer
    off mid-sentence; the computer now says to stop it or wait.
  - A chat set to Off sent "no thinking" to gpt-oss, which can't stop thinking; it gets
    the lowest level instead (on the desktop's THINK: NONE too).
  - A `/image` request is left out of a chat's exported transcript and story handoff.

## 0.18.2 (2026-12-05): picture models from the phone

- **Picture models in the phone's model list.** The ⌬ list now has a *Picture models*
  section. Tapping one makes it CH6's model for 🖼, straight away. Before, the phone
  treated it as a chat model and waited up to 15 minutes for a chat model that never came.
- **One picture per request.** A model that called `generate_image` twice for one
  request (gpt-oss did) drew it twice; repeats are dropped, and one answer draws at most
  three.
- **A phone newer than the computer says so.** 🖼 against Phosphor 0.18.0 showed
  "no POST …/picture"; it now says to update Phosphor on the computer.
- **Closing ENGINE during a llama.cpp update** wrote the update's lines to the closed
  window, an error in `crashes.log`. They now go to CH2 only.

## 0.18.1 (2026-12-05): Phosphor Link fixes, pictures from the phone

- **After ⏏ Unload from the phone, nothing could be loaded again.** The model list still
  marked the unloaded model as loaded, so the app greyed it out. It now shows as
  unloaded and loads with a tap.
- **🖼 pictures from the phone.** A 🖼 button beside the message box (or `/image ...`
  typed, as on the desktop) has the computer's picture engine (CH6) draw it into the
  chat, with or without a chat model loaded. When the computer can't draw, the button
  says why at once (no picture model, several and none chosen, engine not installed, a
  picture already being drawn) instead of waiting. New: `POST /v1/chats/<id>/picture`,
  and `pictures_note` in `GET /v1/link`. A picture request is never sent to the chat
  model as part of the conversation.
- **A busy computer isn't called unreachable.** When the computer took a request but was
  slow to answer, the app tried the Tailscale name next, sending the request a second
  time (a load or unload could run twice) and then said "can't reach". It now says the
  computer is busy and sends nothing again. The connect timeout is 10 s, and when the
  computer really can't be reached, every address tried is listed with its reason.
- **gpt-oss thinking levels.** gpt-oss and its fine-tunes (their templates use
  `reasoning_effort`) showed "Thinking: n/a". They now offer Low, Medium and High; Off is
  greyed out, because gpt-oss always thinks.
- **The app keeps a crash report.** If Phosphor Link stops on an error, the next start
  shows what happened, with a Copy button. It stays on the phone.

## 0.18.0 (2026-12-05): characters and stories

- **🎭 CHARACTER: character cards for role-play, co-writing and screenwriting.** A card
  says who the model plays, how they talk, what they want and would never do, the world,
  the scene, who you are in it, an opening line, and the story so far. Cards live in a
  library (Markdown files, editable anywhere). Three modes: **role-play** (it plays the
  character, in the third person, and never writes your part), **co-write** (prose, you
  direct) and **screenplay** (standard screenplay format, you direct). `[Brackets]`
  direct it in every mode. Next to STORY on the panel, in the Simple view's ⚙ menu, and
  `/character`.
- **It never plays you.** The turn guard learns the name you play: if the model starts
  writing "Marcus:" (or **Marcus:** or MARCUS:), the reply is cut there, and llama.cpp is
  asked to stop at it too.
- **The story so far.** A note on the card that keeps long stories straight after the
  model's context has let the early parts go. *Update the story so far* (`/story
  remember`) has the model write it from the conversation, told to add nothing that
  didn't happen; you read it and fix it.
- **A story is one file.** *Save the story* (`/story save`) writes the card, the story so
  far and the whole conversation as one Markdown document: readable in any editor, on
  any device. Edit it when a story went off the rails or outgrew the context, and load it
  back (`/story load`, or IMPORT) to continue from there.
- **On the phone (Phosphor Link):** *New chat* offers the computer's characters; the chat
  keeps its own copy of the card (its own story so far). Its menu updates the story so
  far, shows it, and saves the chat as a Markdown file through Android's own file picker
  (no storage permission). Plain chats export as a Markdown transcript the same way.
  Link API: `GET /v1/characters`, `POST /v1/chats {"character": ...}`,
  `POST /v1/chats/<id>/remember`, `GET /v1/chats/<id>/export`.
- **Pairing the phone works.** Three faults, found by Dennis on his own phone:
  - **Phosphor drew the QR code inverted** (light on dark: a terminal draws characters
    light, and the dark squares were the characters). ZXing, the scanner in the app, and
    many others don't read an inverted code. It is now drawn dark on light with a proper
    four-square margin. Proven with ZXing itself in the app's tests: the old code isn't
    read, the new one is.
  - **The app now also reads inverted codes**, so a code from an older Phosphor scans too.
  - **A pasted code was refused** ("That isn't a Phosphor Link code"): the screen wraps the
    long code, and the copy carried the line break. The app now drops spaces and line
    breaks, and finds the code inside other text. `/link pair` also puts the code on the
    computer's clipboard, whole.
- **Pair by typing a short code.** `/link pair` also shows the computer's name and a code
  like `K7QM-4XRP`. Type both in the app; the code works once, for ten minutes, and five
  wrong tries cancel it (wrong tries also count toward Link's lockout). The app only
  sends it to an address Tailscale gave the name. Link API: `POST /v1/pair`.
- A story leaves out "today's date" from the instructions (a 1987 Miami role-play doesn't
  need it), unless the web tools are on.
- `/character cadfael` finds "Brother Cadfael": names match anywhere, not only at the start.
- Tested with a real model (docs/TESTING.md): the instructions were tuned on what it did.
  Sample dialogue on a card is now called a guide to the voice (it had been repeating the
  sample line word for word), actions are asked for in the third person with no example
  to copy (it copied the example), and the story-so-far request says to add nothing new
  (it had invented injuries).

## 0.17.0 (2026-12-05): Phosphor Link chats, answered by your computer

Your phone becomes a chat app with your computer as its server: **Phosphor Link for
Android** is back, rebuilt in this repository (`android/`), and the computer's side
answers it. The app is published with the release as `Phosphor-Link-0.17.0.apk` once the
release key is set up (android/README.md); until then, build it yourself.

- **The Android app** (Kotlin, Jetpack Compose; GPL-3.0): pair by scanning `/link pair`'s
  code or pasting it; a chat list; chats with bubbles, the answer streaming in, the
  thinking folded into one line, each tool step as a small line you can open, pictures
  inline; a model chip (load, unload) and a thinking chip (levels the model can't use are
  greyed out, with the reason). MODERN's colours and the new icon. The token is sealed in
  the Android Keystore; the app talks to Tailscale addresses and names only, never
  through a proxy, and keeps no backups. No Google Play services: works on GrapheneOS.
- **The pairing code carries the computer's Tailscale name** (`h=`), and the app tries it
  when the address stops answering: a new tailnet or a re-login no longer means pairing
  again.

- **Chats kept on your computer** (`/v1/chats`). Start, list, rename and delete them from
  the phone; they live in Phosphor's data folder, readable by you only. The phone holds
  nothing but the token. `/chats` on the computer lists them and `/chats N` shows one.
- **Asked from the phone, answered like on the computer.** A message runs the same answer
  loop as the desktop: Phosphor's tools (web search through your SearXNG or DuckDuckGo,
  Wikipedia, reading a page, pictures through CH6), the same lookup limit, the same retry
  when thinking runs out of room. Everything streams to the phone as it happens: the
  thinking, the answer, each tool step and its result, and pictures.
- **Thinking levels from the phone:** off, low, medium, high. Off always works. `/v1/link`
  says plainly whether the levels mean anything for the loaded model.
- **Stop from the phone**, and **nothing lost when the phone drops off**: the answer
  finishes and is saved, and the app finds it when it comes back.
- **One answer loop for both** (`phosphor/turn.py`): the desktop's loop moved out of the
  voice engine unchanged, so a fix to it reaches the phone too. Each phone answer gets its
  own connection to the model, so stopping it never stops the desktop.
- **llama-server gets `reasoning_effort`** with the thinking switch, so models whose
  template reads it (gpt-oss style) get the level you chose, on the desktop too.
- **Wikipedia lookups work again.** 0.16.4's User-Agent left out the version and the
  project's address, and Wikipedia answered HTTP 429 to it. It is now
  `Phosphor/0.17 (https://github.com/The-Cate-Tech/phosphor)` (Wikimedia's format; still
  nothing about you or your computer), and a 429 is tried again once after the wait the
  site asks for. Found by testing Link against a real model and the real Wikipedia.
- **The Vatican tool no longer depends on a search engine.** It found documents through
  DuckDuckGo (`site:vatican.va`), so when DuckDuckGo refused, it found nothing. It now
  reads vatican.va's own lists of documents (encyclicals, apostolic exhortations and
  constitutions from John XXIII to Leo XIV, the Catechism, the Second Vatican Council, the
  Code of Canon Law: about 800), once a week, kept on your computer, and matches the
  question against their titles: "Humanae vitae", "catechism purgatory", "canon law
  marriage", "Dei Verbum tradition" each open the right document at the right passage. A
  document asked for by name opens at its beginning. Only what isn't on those lists goes
  to the search engine. A question about the faith that never reaches a search engine is
  also a more private one.
- **When DuckDuckGo refuses a search, Wikipedia answers instead**, said plainly to the
  model ("these are Wikipedia's best matches instead... for news or prices, say the
  search failed"). Every other engine (Mojeek, Brave, Qwant, Marginalia's site) forbids
  programs in its robots.txt, so Phosphor doesn't use them; Wikipedia's search API is
  meant for programs, needs no account or key, and Wikipedia is already one of
  Phosphor's sources. A SearXNG of your own is never swapped for anything: you chose it.
- `scripts/link-e2e.py` plays the phone against a real llama-server: docs/TESTING.md has
  the first run (Qwen3 1.7B on two CPU cores: a real Wikipedia lookup, thinking off and
  low, a stop).
- ROADMAP.md brought up to date.

## 0.16.6 (2026-12-04): a new icon

- **Phosphor has a new icon: a green-phosphor CRT showing a "P", with its amber power
  light.** The old one, a desktop monitor on a stand with a wave on its screen, looked
  like a system monitor or an audio app. The new one says the name and the look, and
  doesn't look like the Terminal (`>_`) or a messaging app (speech bubble) next to them
  in the menu. It still reads at 32 px.
- Drawn as plain SVG (gradients and strokes, no filters), so Qt, KDE, GNOME and
  browsers all draw it the same; `phosphor-256.png` and `phosphor-48.png` are rendered
  from it. `./install.sh` replaces the menu icon and refreshes the icon caches.

## 0.16.5 (2026-12-04): the drive, measured for LM Studio and Strata too

- **CH4 EXPERTS shows the drive for models other engines run.** Until now, only a model
  Phosphor's own llama.cpp loaded showed what came off the drive. A model in LM Studio or
  Strata showed nothing, and those are the setups where a machine with less RAM is most
  likely to read experts from an SSD or a hard disk. Phosphor now finds the process of
  yours that has the model file (in `/proc`; nothing is read from the drive and no
  engine is touched) and measures from outside what Linux can tell:
  - **what each answer read from the drive**: exact, for any engine (`/proc/<pid>/io`);
  - **which layers aren't in memory**, when the engine maps the file (LM Studio does,
    like llama.cpp): shown as the most that can be read from the drive, because LM
    Studio and Strata don't say which layers they put on the graphics card;
  - an engine that reads the file instead of mapping it gets the per-answer count, and
    CH4 says plainly that it can't see layers;
  - nobody with the file open: CH4 says so, instead of showing nothing.
- **The installer recognises 0.16.4's config as one it shipped.** 0.16.4 added
  `start_timeout` to the example config without adding the new file's fingerprint to
  the installer's list, so the next install would have taken an unedited 0.16.4 config
  for one you changed, and left it alone instead of updating it.
- The release build uses `actions/checkout@v5` (GitHub is retiring the Node 20 that v4
  ran on).

## 0.16.4 (2026-12-04): a start-to-finish audit

A full pass over the code, scripts and docs, looking for bugs, loose ends and things that
say one thing and do another. Every finding, fixed or not and why, is in
[docs/AUDIT-0.16.4.md](docs/AUDIT-0.16.4.md). What changes for you:

- **Pictures asked for from the chat no longer trip over each other.** A second `/image`
  (or 🖼, or the model's own picture request) while one was drawing took over the first
  picture's "done": the first picture never showed in the chat. Now the second waits in
  line and is drawn after the first. A picture asked for from the chat while CH6 drew one
  of its own is drawn when CH6 finishes, instead of waiting for the next answer.
- **After several pictures in one answer, the chat model comes back.** The second picture
  forgot which model had made room for the first, so the chat was left with no model.
- **The chat stays on screen when a picture model is chosen for you.** With one picture
  model in the folder, `/image` used to jump to CH6 to choose it.
- **llama.cpp b12977 is the build installed and packed offline** (was b12774, which can't
  load Qwen 4: it needs b12969 or newer). Tested on the reference workstation.
- **Every request Phosphor makes says the same plain User-Agent**, `Phosphor (local AI
  front-end)`: some parts added the version number, which said more than they needed to.
- **`get-phosphor.sh` refuses a release name that isn't one** (`..`, slashes, spaces)
  before it replaces any folder.
- **`/commands`** works: the README talked about it, and typing it said "unknown".
- **A very long chat in the Simple view stays light**: old messages were taken away but
  their empty rows stayed behind.
- **`[strata] start_timeout`** (how long to wait for Strata to load a model) has a default
  and is in `config.example.toml`.
- Docs: CH6-DESIGN.md says how the picture engine is really installed, the offline example
  names this version.

## 0.16.3 (2026-12-04): which experts are on the drive, measured

- **CH4 EXPERTS measures what is read from the drive instead of guessing.** A model bigger
  than the memory there is to spare keeps part of what the processor reads on the drive,
  and reads it again while it answers. CH4's "disk" level used to be a guess from the
  sizes. Now Phosphor asks Linux which parts of the model file are in memory (mincore,
  which reads nothing from the drive), layer by layer, from where each tensor sits in the
  file: the disk row is measured, the layers whose processor-side part is a quarter or
  more on the drive are marked **D** on the layer map, and the worst ones are named
  ("layer 41: 8.0 GB").
- **What the last answer read from the drive**, from llama-server's own count
  (/proc/<pid>/io): "3.40 GB read from it, 0.55 GB/s", or "nothing read from it".
- **The drive by name**: "Samsung SSD 870 EVO 2TB, SATA SSD (sdb)", with SATA SSD told
  apart from NVMe and a hard disk (each is read at its own speed in the estimate).
- A model run with `--no-mmap` is copied into memory, so the page cache says nothing
  about it: the disk level stays an estimate and says so.

## 0.16.2 (2026-12-04): your chat model asks for pictures; switching back and forth holds

- **A chat model can have pictures drawn.** Gemma 4 and the like read pictures but can't
  draw them (Google's model card: text out only; no setting changes that). What they can
  do is ask: with TOOLS on and a picture model in your folder, "draw me a lighthouse in a
  storm" makes the model write a detailed picture prompt and call `generate_image`, and
  CH6's engine draws it once the answer is finished. The picture appears in the chat.
- **After a picture made from the chat, the chat model comes back.** CH6 needs the
  graphics card the chat model is on, so it set the model aside, and you were left with
  nothing loaded (or "staying on" a model that wasn't). Now a picture asked for in the
  chat (the model's tool, `/image`, 🖼) loads the same chat model again when it is done,
  or when it fails. Pictures drawn on CH6 itself still leave the card to CH6, as before.
- **Switching from a picture model back to a chat model doesn't run out of memory.** The
  picture engine was stopped and the chat model loaded at once, while the card still held
  the engine's memory. The load now waits (in the background) until the card has let go.
- **A load that fails says what is really loaded**: "nothing: no model is loaded now
  (↻ RELOAD brings back ...)" instead of naming a model that wasn't.
- **The AppImage carries Whisper small.en** (about 485 MB, MIT), checked against its
  SHA-256 when GitHub builds it: the mic works from the first start, no download.

## 0.16.1 (2026-12-04): the mic works on two-card machines

- **Whisper no longer fails with "libcublas.so.12 is not found".** On a computer with two
  NVIDIA cards, Phosphor puts Whisper on the spare card, but the driver alone doesn't
  carry NVIDIA's CUDA libraries, and those are only loaded at the first transcription: the
  first thing you said failed. Now Phosphor checks the libraries load before choosing the
  card; and if the card still fails mid-use, Whisper moves to the processor, says why,
  and transcribes what you just said there, so nothing is lost.
- **install.sh fetches those libraries by itself** on a machine with two or more NVIDIA
  cards, where Whisper runs on the spare one (about 1.5 GB; `--no-gpu-whisper` skips it).
  One card: nothing changes.
- The AppImage is built on GitHub with Qt's system libraries in place (the first build
  stopped there).

## 0.16.0 (2026-12-04): a Simple view, your own search engine, a fuller stats image

- **Simple view: Phosphor as a plain chat window.** Message bubbles, a box to type in, and
  a small bar: the model, 🎤 (click to talk, click again to send), 🖼 (draw what you
  typed, or choose the picture model), ⚙ (look, font, reading answers aloud, web tools,
  new conversation, engine, bug report) and **Open full panel**. It is a *view*, not a
  look: every look works in both views, and Simple takes the look's colours and font
  without scanlines or glow. **▭ SIMPLE VIEW** under SYSTEM in the panel switches the
  other way. Switching never unloads the model or loses the conversation: both views
  show one conversation from one engine. The view you were in comes back next time.
- **The welcome screen asks "Just chat" or "Full instrument panel"**, with Just chat
  picked to start with. Only a first start (and /welcome) asks; anyone who used Phosphor
  before 0.16 keeps the panel.
- **`/image` draws with your own picture model.** With a picture model in your folder,
  `/image a lighthouse at dusk` uses CH6's engine (unloading the chat model if the card
  needs the room, as CH6 does) and shows the picture right in the chat, in both views.
  With several picture models and none chosen, it asks which. With none, it asks your
  image server, as before.
- **Search on your own computer: SearXNG.** `/search searxng` sends web searches to a
  SearXNG running on this computer (127.0.0.1 only, never anyone else's server); it asks
  many engines and merges them, with no account, no key and no limit on how often.
  `/search duckduckgo` goes back; the TOOLS menu has the same choice. The README gives
  the one Podman command; Phosphor never starts containers. When one is running and
  searches still go to DuckDuckGo, Phosphor says so once. A SearXNG that stops answering
  is an error, never a quiet switch back to DuckDuckGo.
- **The stats image shows the whole machine.** A model split over two cards shows both
  links ("PCIe Gen4 x16 + Gen3 x4"), the CPU line says how busy the processor was during
  the run, and how much of the model sat in system RAM ("125 GB RAM (10.0 GB of the
  model in it)"): with experts or layers in RAM, the CPU is part of the number.
- **"Save current engine as backup"**: the engine window's KEEP A COPY says what it does
  (and names the build when you picked another one in the list).
- **On GitHub, built in public.** github.com/The-Cate-Tech/phosphor, with the full history
  back to 0.1.0. Every version tag carries its CHANGELOG entry. Each tag's AppImage is
  built by GitHub from that tag's source (`.github/workflows/appimage.yml`), with the
  source of everything inside it and a SHA256SUMS on the release page.
- **install.sh offers private search once**: "Set up SearXNG now? [y/N]", only when Podman
  is installed; `scripts/setup-searxng.sh` does it any time. `PHOSPHOR_SEARXNG=yes|no`
  answers ahead. Phosphor itself still never runs containers.
- The self-check and MODEL tell an AppImage user to press SET UP (or `/setup`), not to run
  an install.sh they don't have.

## 0.15.4 (2026-12-04): models that ran out of graphics memory load again

- **Phosphor stopped switching off llama.cpp's own memory fitting.** llama.cpp's --fit
  gives up when a split (-ts) or a tensor placement (-ot) is set by hand, and then loads
  everything onto the cards. 0.15.2's closer estimate made Phosphor set a split more
  often, and Qwen 4 always got an -ot, so both ran out of memory. The -ot is gone
  (llama.cpp keeps a token table in system RAM by itself), a split now needs real room
  (about a gigabyte per card on top), and a load that runs out of memory tries again:
  first with llama.cpp placing it, then with an 8,192-token conversation.
- **A refused web search pauses searching for two minutes.** The model was told not to
  search again and did anyway; every extra try kept DuckDuckGo refusing. Phosphor now
  answers those tries itself without asking DuckDuckGo.

## 0.15.3 (2026-12-04): MODEL opens without freezing; Qwen 4 and broken files explained

- **MODEL no longer freezes the window for two seconds.** Every time it opened, it read
  all 80-odd model headers again through a memory map; on a drive that isn't in memory,
  each read held Python's lock and the window waited. Headers are now read with plain
  file reads and kept until the file changes.
- **Qwen 4 says it needs a newer llama.cpp before you try.** Its tokenizer ('qwen4')
  arrived in llama.cpp b12969; b12774 refuses it. MODEL now checks the tokenizer
  name against the build, the way it already checked the architecture.
- **A file with a missing piece says so plainly**, and that a newer llama.cpp won't help
  (Inkling-2-Mini-Heretic-UD-Q2_K_XL lacks layer 24's attention weights).
- The installer lists the cards in the same order as Phosphor and nvidia-smi.

## 0.15.2 (2026-12-04): a failed load says why, and models stay on the fast card

- **A model that won't load says why.** llama.cpp prints the reason first ("error
  loading model: missing tensor ...") and then a generic "failed to load model, '/path'";
  Phosphor showed the generic line. It now shows the reason.
- **The loader and MODEL agree on memory.** MODEL estimated with a 4,096-token
  conversation, the loader with 32,768 and a cruder guess, so a model MODEL called
  "fits" (Inkling Q2_K_XL: 11.2 GB) was split onto the slower second card (16.9 GB).
  Both now use one estimate: the context it will really get, its token table left in
  system RAM, and the conversation memory read from the model's own attention layers.
- **Each card's share of a split load is shown** ("9.6 GB on CUDA1, 2.3 GB on CUDA0"),
  and pinned system memory (CUDA_Host) counts as system RAM, not graphics memory.

## 0.15.1 (2026-12-04): search, Qwen 4, and plain answers for files that can't run

- **MODEL has a search box.** Type anywhere in the window (or Ctrl+F) and the list
  narrows as you type; every word must match the name, the file, the architecture or the
  quant ("qwen 27b", "heretic q4", "vision"). Enter takes the only match; Esc clears.
- **Split models missing a piece say which one.** Qwen 4 (unsloth) comes in two files,
  and the second holds its n-gram table; with only the first, MODEL said it "failed on
  b12774". It now names the missing file (and says when it is still downloading), and an
  old failure is dropped once the piece arrives.
- **Qwen 4's 11.5 GB n-gram table stays in system RAM** (`-ot per_layer_token_embd=CPU`,
  unsloth's advice), and the memory estimate leaves it out. It is looked up a row per
  token, so RAM costs nothing and the card keeps its room for the model. Gemma's
  per-layer embeddings get the same.
- **Files made for other programs say so.** gpt-oss packed by Ollama (architecture
  "gptoss") can't open in any llama.cpp; MODEL says so and that `/get gpt-oss-20b` fetches
  the llama.cpp copy (ggml-org, 12.1 GB, Apache-2.0). Files quantised to ROCmFP need their
  maker's patched stable-diffusion.cpp for AMD cards; MODEL says that too.
- **LTX-2.5 video with sound in CH6** (the GGUF transformer, e.g. vantagewithai's). Its
  encoder and VAEs are behind Hugging Face's sign-in, which Phosphor never uses for you,
  so CH6 lists them with links and finds them by name once they're in a models folder
  (`/parts` shows the list again). Untested on a real card.

## 0.15.0 (2026-12-04): runs on a computer with no internet

- **Offline packs, made by one command** (`scripts/make-offline-packs.sh`, once, on a
  computer that is online). Everything Phosphor would download, in numbered parts under
  2 GB:
  every Python package (Python 3.12 and 3.13), Kokoro and the Piper voice, every Whisper
  model, llama.cpp b12774 in every build with NVIDIA's runtime, stable-diffusion.cpp,
  a starter chat model, and the picture models' parts. Unpack them beside the release and
  `./install.sh` installs with nothing fetched, checking every file's SHA-256 first. Any
  subset works.
- **A starter model in the box:** Gemma 4 E4B heretic (refusals removed), 5.3 GB, Q4_K_M,
  with its vision file. Apache-2.0. Fast on an 8 GB card or a processor alone.
- **Whisper models kept by Phosphor** in `~/.local/share/phosphor/whisper`, loaded by
  path so faster-whisper never looks online. **`/whisper`** lists them with what each is
  good for, and switches.
- **CH6: ⤓ SAVE AS… and ▤ FOLDER** in the glass's top-right corner. SAVE AS copies the
  picture or video shown, with its settings, wherever you choose (Ctrl+S).
- **MODERN is the look for everyone who never picked one.** A look you chose stays.
- **llama.cpp b12774 (v1.1.0) is now the tested build** for new installs.
- **Fixed: folder models never got their vision file.** llama-server was started without
  `--mmproj`, so a model with its "eyes" beside it couldn't see pictures. Phosphor now
  passes the one that surely belongs to it (named for it, or alone with it in its own
  folder), and MODEL marks such models as seeing pictures. A loose `mmproj-F16.gguf` in a
  folder of many models is used by none of them: a wrong one stops a model loading.

## 0.14.3 (2026-12-03): llama.cpp updates work again

- **Fixed: ⟳ UPDATE TO NEWEST and `/llama update` failed with a 404.** Since v1.0.0,
  llama.cpp's newest release is a version name (v1.1.0) that carries no programs, only a
  note naming the numbered build that has them (b12774). Phosphor now follows that note
  and installs b12774, and its "a newer llama.cpp is out" check compares build numbers,
  so it never offers v1.1.0 to someone who has b12774. That build's CUDA package is
  CUDA 13.5 (0.14.2's check for the CUDA minor, now working against the right build).
  b12774 runs Inkling's `inkling2_loop` and Qwen3.8-Flash's Q2_0 weights.
- **The ENGINE window names the build in use:** *● IN USE: CUDA 13.4 (NVIDIA)*, *set
  aside, ready to switch back: Vulkan*, *downloads kept: CUDA 13.4 (NVIDIA), Vulkan*.
  Before, the kind in use was never named, so the only kind shown looked like the engine
  running. Long rows wrap instead of scrolling sideways.

Confirmed by Dennis on 0.14.2: dolphin3-8b went from 14.4 to 117 tok/s on the 4070 Ti
SUPER (llama-bench: 120), all 33 layers on the GPU.

## 0.14.2 (2026-12-03): slower since the second card

Found by Dennis: every model slower since the RTX 3050 went in, even with it off.

- **CUDA now counts cards in bus order everywhere** (`CUDA_DEVICE_ORDER=PCI_BUS_ID`, for
  Phosphor and every program it starts). CUDA's own order is fastest-first, Phosphor's
  follows the PCI bus, and with the 3050 in the earlier slot the two disagreed: Whisper,
  sent to the spare card, ran on the 4070 Ti SUPER instead, taking memory there.
- **A model that only just fits the fast card is split, not spilled to RAM.** "Fits" now
  keeps a 10% margin. Before, a model a little too big ran on the 4070 alone and
  llama.cpp put the overflow in system RAM, which is about a fifth of the 3050's speed.
- **A split fills the fast card first** (`-ts`): llama.cpp on its own splits by free
  memory, which gave the 3050 about a third of a model that only overflowed the 4070 by
  a gigabyte.
- **The picture engine is stopped when a chat model loads.** It kept its model in
  graphics memory, so the chat model's layers went to system RAM around it.
- **The stats image says where the layers ran:** *all 33 layers on the GPU*, or *21 of
  33 layers in system RAM*. A slow number now carries its reason.

## 0.14.1 (2026-12-03): what each model makes, Sulphur-3, and llama.cpp v1.1.0

Found by Dennis on the first day of 0.14.0.

- **MODEL says what every model makes:** a *makes* line (`text → text`, `text → image`,
  `text → video with sound; image → video too`), and picture and video models say it in
  the list itself: *▣ text → image: opens in CH6*. Picture or video models CH6 can't run
  yet say what they are and why, instead of "not a chat model": *✗ text → video (or
  image → video): CH6 can't run it yet*, with the reason (Wan's 14B pair, for one).
- **MiniMax-H3 video with sound**, so **Sulphur-3** runs in CH6. Phosphor knows it by its
  tensors, because its header says "wan". Its parts are offered like any other: Qwen3-VL
  8B with the ClipProj bridge (MIT) in place of the 32B encoder (an official 32B encoder
  already in your folder is used instead), and MiniMax's video and audio VAEs (MiniMax-H3
  Community License, said in the question). 864×480, 56 frames at 24 fps by default.
  Untested on a real card.
- **Files packed for ComfyUI** (Sulphur-3 and others) keep some tensors flat with their
  shape in notes only ComfyUI reads, so stable-diffusion.cpp refuses them. CH6 offers to
  write the real shapes into the header: the first few kilobytes change, the weights
  don't, ComfyUI still reads it, the old header is kept beside it, and one `dd` line puts
  it back.
- **Videos with sound** come out of stable-diffusion.cpp as AVI (MJPEG and PCM). With
  ffmpeg on the system, Phosphor turns them into WebM with VP9 and Opus; without it, the
  AVI stays. Videos play silently in the glass; Ctrl+O plays them with sound.
- **Looped models** (Inkling-2-Mini's `inkling2_loop`) are marked *↻ looped* in MODEL,
  with how many times the layers repeat when the file says.
- **Fixed: `/llama update` failed with a 404.** llama.cpp now names releases v1.1.0 and
  ships its CUDA build as `cuda-13.5`; get-llama.sh asked for `cuda-13.4`. It now asks the
  release which CUDA 13 (or 12) build it carries. Release names like v1.1.0 are read and
  ordered after every b-number.
- **Fixed: a model that was loading when the update started was marked failed** ("killed
  by signal 15 … this build can't run this model"). Phosphor stopped it itself; that is
  now said as such and never recorded, and marks recorded that way by 0.14.0 are ignored.

## 0.14.0 (2026-12-03): pictures and video on CH6, the panel grouped by job

- **CH6 PICTURES / VIDEO** (Alt+6, or ▣ PICTURES / VIDEO): picture and video models from
  your own folder, run by stable-diffusion.cpp. Z-Image (and Turbo), Qwen Image, Qwen
  Image 2.1, and Wan 2.2 TI2V 5B for video (untested). Type what to draw, press Enter; the
  picture shows in the glass, a video plays there. ← → browse, F5 draws again with a new
  seed, Delete moves it to the trash after asking, Ctrl+O opens it. `/size`, `/steps`,
  `/cfg`, `/seed`, `/neg`, `/frames`, `/fps`, `/preview`, `/stop`. Saved to
  ~/Pictures/Phosphor: PNG with the prompt inside, WebM (VP8) for video, and a `.json`
  beside each with what made it.
- **Asks before every download.** stable-diffusion.cpp itself (a pinned release, the
  Vulkan build, 37 MB, SHA-256 checked, its licence files kept), then the text encoder and
  VAE a model needs, each named with size, source and licence; parts already in your
  folders are found by name. Qwen Image 2.1's VAE is under Qwen's research licence
  (non-commercial), and the question says so.
- **The engine** runs on 127.0.0.1 only, on the fastest card that is switched on, with
  whatever doesn't fit in system RAM. A chat model holding the card is unloaded first, and
  Phosphor says so (`[pictures] free_chat = false` keeps it). HUSH stops a drawing.
- **Picture models in MODEL** are marked *▣ picture model: opens in CH6* instead of a
  chat speed estimate, and picking one opens CH6.
- **The panel is grouped by job:** TALK, MODEL, MAKE, SYSTEM. MODEL has a row of **GPU
  buttons**, one per graphics card: lit when Phosphor may use it, click to switch it off
  or on (the same as `/gpu off N`; typing the command moves the button too). ⚙ ENGINE and
  ▶ BENCH are buttons now, and **Aa FONT** opens the font menu.
- **Fixed: the engine window froze** when opened from MODEL's ⚙ ENGINE: it showed but
  took no clicks, not even CLOSE, because the model picker is modal. It now opens on top
  of the picker.
- **Fixed: "can't read its header" for models with new quantisations.** Qwen3.8-Flash's
  IQ3_S file uses Q2_0 (ggml type 42), which the gguf reader Phosphor uses doesn't know.
  Such tensors are now sized from the file itself, and MODEL says the model needs a newer
  llama.cpp when the build lacks the type.
- **MODEL's first tab is called LLAMA.CPP** (it was PHOSPHOR), and the STRATA tab says
  why it only ever lists Strata.

Your two models that "need a newer llama.cpp" (Inkling-2-Mini's `inkling2_loop`, and
Qwen3.8-Flash's Q2_0 weights) are supported by current llama.cpp: `/llama update`, or ⚙
ENGINE → UPDATE TO NEWEST.

Not tested on real hardware: any real picture or video (no model ran here), the Vulkan
build on an NVIDIA card, and video playing in the glass. Tested against a stand-in
sd-server and the real sd-server's command line.

## 0.13.0 (2026-12-03): cards off, Strata in words, MTP, and fonts

- **Switch a graphics card off for Phosphor:** `/gpu off 1`, `/gpu on 1`. A card that is
  off is left alone by Phosphor's own engine (whatever "Run on" says), by Strata (started
  with `CUDA_VISIBLE_DEVICES`, and `GGML_VK_VISIBLE_DEVICES` for Vulkan, leaving it out;
  CH1 shows the line) and by Whisper. Remembered by the card's PCI slot, so it survives
  renumbering. The desktop and other programs can still use it. `/gpu` shows ON/OFF.
- **Strata's state in words** on the status line: `STRATA: STARTING 1:12 · <the last
  thing it printed>`, `READY`, `NOT ANSWERING` (running but silent), `STOPPED`. While
  it starts, CH2 says how it is going every 30 seconds, says how long it took when it
  answers, and says so plainly if it stops before answering.
- **Multi-token prediction (`/mtp`).** Phosphor reads whether a model's file has MTP
  heads; when it does and the llama.cpp build knows `--spec-type draft-mtp`, the model
  drafts 2 tokens ahead by default. `/mtp off`, `/mtp on`, `/mtp 1`-`4`. A build too old
  for it, or a file without heads, is explained. For Strata, `/mtp on|off|auto` sets its
  own `--mtp` flag from its next start (auto keeps the old rule: off below 12 GB).
  Benchmarks record `+MTP` in the device column and the stats image says `MTP 2`, so a
  drafted run isn't compared with a plain one by mistake.
- **Fonts (`/font`):** a screen font and an interface font, chosen separately, in every
  look, applied live and remembered: JetBrains Mono, IBM Plex Mono, Share Tech Mono,
  VT323, Inter, and two bleeding faces, Creepster and Nosifer. All ship with Phosphor
  under the SIL Open Font License (2 MB); nothing is downloaded. Fonts that draw small for
  their size (VT323) are evened out.

Not tested on real hardware: Strata with a card switched off, MTP with a real `-MTP`
model and a build that has `draft-mtp`, and whether Strata's flag is spelled `--mtp on`
(its `--mtp off` is the only spelling Phosphor had seen). Tested against stand-ins.

## 0.12.5 (2026-12-03): two graphics cards, the fastest first; the stats image follows the model

Found by Dennis with an RTX 4070 Ti SUPER and an RTX 3050 in one machine: the stats
image showed only the 3050, the model seemed to lean on the 3050, and the stats image
kept showing the same benchmark after he switched models.

- **"auto" now means the fastest card.** With two or more cards, a model that fits on
  the fastest one (by memory speed, then size) runs there alone, and Phosphor says so:
  "Graphics card: RTX 4070 Ti SUPER alone: the model (about 11.2 GB with its context)
  fits on the fastest card." A model too big for it is split across every card with the
  fastest first, so it takes the biggest share. Before, "auto" handed every card to
  llama.cpp, which split even a model that fit on one, and the token then waited on the
  slower card for its share every time. `/gpu` (or the card choice under MODEL) still
  picks one card, all cards, or the CPU; "all cards" is now ordered fastest first too.
- **The benchmark names the card that held the model**, not the busiest one. When a
  model is split, the slower card is busier for its smaller share, so a run on the 4070
  was reported as a run on the 3050. Every card that worked on the model is listed, and
  a bug that skipped the first card in that list is fixed: when the busiest card was
  second, the first card never appeared at all.
- **The stats image lists every card the model ran on**: "RTX 4070 Ti SUPER 16 GB + RTX
  3050 8 GB".
- **A benchmark belongs to the model it measured.** Switching models, unloading, or
  loading again on another card now forgets the last benchmark, so ⤓ STATS IMAGE runs a
  fresh one for the model that is loaded instead of drawing the old model's numbers under
  the new model's name. Every benchmark is still kept in bench.csv and on CH3's speed
  board. The phone's /v1/bench/last answers "no benchmark yet" after a switch, for the
  same reason.
- **Vulkan's card numbers are matched by name.** Phosphor assumed Vulkan numbers cards in
  PCI slot order. It doesn't have to (on Dennis's machine Vulkan0 is the 3050, in the
  second slot), so CH4's speed estimate could use the wrong card's speed. It now uses the
  name and memory llama-server reports for each device.

Tested here against a stand-in llama-server and stand-in cards, not on two real cards.

## 0.12.4 (2026-11-14): lookups always end in an answer; the mic says when it stops

Found by Dennis on his workstation with an LFM2 model and web search on: four questions
in a row ended on the raw text `<|tool_call_start|>[read_page(...)]<|tool_call_end|>`
and no answer.

- **A question with lookups always ends in an answer.** A question may use three rounds
  of lookups (`[tools] max_rounds`). After the third, Phosphor used to stop offering the
  tools and ask once more. Some models (LFM2 here) then write their next tool call out
  as text, and that text was shown as the reply. Now, when the lookups are used up, the
  model is told so in plain words and told to answer from what it has, and a line says
  "Lookup limit reached; answering from what it found." If it asks for a lookup anyway,
  that lookup isn't run and it is told once more; if it still won't answer, Phosphor
  says so ("kept asking for more lookups instead of answering") rather than showing
  nothing or raw text.
- **Tool calls written out as text are understood, never shown.** LFM2's
  `<|tool_call_start|>[name(arg='...')]<|tool_call_end|>` is read the same as the
  `<tool_call>{...}</tool_call>` shape was. The text is parsed, never run as code.
- **A lookup that fails doesn't use up the limit.** A refused search or a page that
  answers 403 used to count as one of the three. Rounds in which every lookup failed
  are now free, up to as many again (six rounds at most with the default).
- **Web search is spaced out.** DuckDuckGo answers a burst of searches with HTTP 202 and
  no results, and a model at 180 tokens a second can ask for several in a few seconds.
  Searches now go one at a time, two seconds apart; a refused one is tried once more
  after four seconds; the same search within ten minutes is answered from memory. When
  it is still refused, the model is told not to search again and what to do instead.
- **Pages that turn programs away** (HTTP 403, 406, 429: Fandom wikis, Wikiwand) are
  tried once more the way a browser asks. If that fails too, the model is told to read
  a different link.
- **The microphone trace fits a quiet microphone.** With a low input level the green
  trace was a flat line although Phosphor heard you fine: it was drawn at a fixed
  magnification. It now fits what the mic delivers (up to 200 times); the LED meter
  beside it still shows the true level, and hiss stays flat.
- **The microphone says so when it stops.** If the recording program ended by itself
  (the input device went away, the sound server restarted), the mic went dead without a
  word. Now Phosphor says why, VOICE switches off, and VOICE or F9 starts it again. A
  mic that delivers pure silence for three seconds (muted, or the wrong input device)
  is pointed out once. Both are in `/bug`.

Not tested against the real DuckDuckGo, Fandom, or a real quiet microphone: the sandbox
this was built in has neither a network route to them nor a microphone. The lookup fix
was tested against a stand-in server that behaves the way the transcript shows.

## 0.12.3 (2026-11-14): bug reports, and Strata under MODEL

- **⚑ BUG REPORT and `/bug`.** One press saves a report to `~/Phosphor/bug-reports` and
  copies it: Phosphor's version, your hardware, the engine and model, settings, freezes,
  errors, Phosphor's own messages and the engine's log. Phosphor sends it nowhere; you
  pass it on. It holds no conversation, words you typed are struck out where a message
  repeats them, and your home folder, user name, computer name, other accounts' folder
  names, other computers' addresses and keys are removed. `/bug what happened` puts your description at the top.
- **Freezes are recorded.** Whenever the window stops responding for a second or more,
  Phosphor writes down the exact line of code it was stuck on (`stalls.log`), at once,
  so even a freeze that never ends is on disk afterwards. Errors nothing caught go to
  `crashes.log`. Both go in the report.
- **The ENGINE window no longer waits on a disk.** Each time it opened, and after every
  job, it read your builds, sized the whole archive and checked every model's file on
  the window's own thread. With the archive or your models on a hard drive that was
  asleep, or on a NAS, all of Phosphor stopped until the drive answered. That reading
  now happens on a background thread (so does `/llama`'s list). A second click while a
  job runs does nothing, a ■ STOP button ends a download or switch, a newer refresh
  always wins over an older one, and its log keeps the last 2000 lines.
  *This is the likeliest cause of the freeze Dennis reported, fixed from reading the
  code: it could not be reproduced without his drives. If it freezes again, the freeze
  recorder now says exactly where.*
- **LAUNCH STRATA and STOP STRATA are gone. Strata is a model like any other.** Pick it
  under MODEL and Phosphor starts it on CH1 and waits until it answers; ⏏ UNLOAD stops
  it (`strata launch --stop`) and ↻ RELOAD starts it again. `phosphor --launch` still
  starts with Strata. The bottom row is now SHELL and BUG REPORT.
- Test fixtures now stop a model that is still loading when a test ends, as the real
  window does when it closes (a stand-in engine could outlive its test).

## 0.12.2 (2026-11-10): where are your models?

- **A welcome screen on the first start asks where your models are.** Choose the folder
  that holds your .gguf files (it says how many models it found there, and folders below
  it count), or say you have none yet and use `~/Phosphor/models`, shown with its full
  path. Nothing is moved or copied. It also says where `/get` downloads and dropped
  files go, and points out LM Studio or Ollama/Alpaca libraries `/import` can bring over.
  NOT NOW changes nothing. `/welcome` brings the screen back any time.
- **On the AppImage, the same screen offers a menu entry and a `phosphor` command.** Two
  boxes, both unticked, each naming the file it writes
  (`~/.local/share/applications/phosphor.desktop` with its icon, and a link at
  `~/.local/bin/phosphor`). Nothing is written without a tick. AppImage users from
  0.12.0 and 0.12.1 see the screen once, because they were never asked.
- **The entry follows the AppImage.** Move the file, or start a newer version, and the
  next start points the entry and the command at it. Starting an older AppImage once,
  to compare, doesn't take them over. While the file is missing, the entry hides itself
  instead of doing nothing (`TryExec`).
- **`/menu`** shows what is in your menu and whose it is; `/menu add` and `/menu remove`
  add or take out the AppImage's entry, icon and command, and only those. The entry and
  launcher `install.sh` writes are never touched.
- **Starting Phosphor never downloads anything.** Found while checking this release on a
  clean computer: the AppImage's first start fetched Whisper's model from Hugging Face,
  because Whisper is preloaded at startup and faster-whisper downloads a model it
  doesn't have. The SET UP screen promised it would wait until you talk. Now the preload
  loads Whisper only if its model is already on disk, and says so when it isn't; F9 or
  VOICE fetches it the first time. This had been so since 0.11.
- The README's AppImage instructions named 0.12.0; they name the current file now.

## 0.12.1 (2026-11-09): unload, and engines kept

- **⏏ UNLOAD beside MODEL** takes the model out of memory: Phosphor's llama-server stops,
  or LM Studio unloads its models. Its graphics memory and RAM are free for a game,
  Resolve or another program. The button becomes **↻ RELOAD**, which loads the same
  model again. `/unload` and `/reload` do the same. Strata, remote and other servers
  hold their own memory, so Phosphor says how to free it there instead of pretending.
  Typing while unloaded says so instead of failing.
- **Phosphor Link: `POST /v1/models/unload`**, so the phone app can free the computer's
  memory (`docs/LINK-API.md`).
- **An engine update or switch unloads the model first** (`/llama update`, `/llama use`,
  the ENGINE window, `/setup`). Nothing runs on files being swapped, and the new build's
  start-up checks see the whole card. The model loads again when it's done: on the new
  build, or on the one you had if the update failed. A model you unloaded yourself stays
  unloaded. Keeping a copy (`/llama archive`) changes nothing that runs, so it leaves
  the model loaded.
- **Old engine builds are kept, not deleted.** The build in use and the one before it
  stay installed, as before. Every older one is now moved whole to
  `~/Phosphor/engines/builds/` instead of being deleted. `/llama use TAG` moves it back
  in seconds, with no download. `/llama` and the ENGINE window list them with their
  sizes. Phosphor never deletes one; `PHOSPHOR_LLAMA_NOARCHIVE=1` still means "keep
  nothing" for a small disk.

## 0.12.0 (2026-11-09): free software, a real voice, every MB of VRAM

The first public release.

**Licence**
- Phosphor is now **GPL-3.0-or-later**, Copyright (C) 2026 Dennis Godowsky: `LICENSE`,
  an SPDX header in every source file, and `license` in `pyproject.toml`.
- **The names stay with their owner.** "Phosphor by Cate-Tech" and the logo are not
  covered by the GPL, so forks rename (`TRADEMARKS.md`).
- **A full licence audit** of every package, library, model and voice
  (`docs/LICENSING.md`) and a list of all of them with versions, licences and sources
  (`THIRD-PARTY.md`). `licenses/` carries the texts that Qt/PySide6, tokenizers,
  flatbuffers and CTranslate2 don't ship themselves.
- `tests/test_licences.py` keeps it true. It fails on a file without the header, on a
  dependency whose licence isn't GPL-3.0-compatible or isn't stated, on one that ships
  no licence text, on a voice or model that breaks the rule, and on an installer that
  wouldn't recognise an old config.
- The AppImage now carries every licence and notice (`usr/share/doc/phosphor`), and
  `scripts/build-appimage.sh` also writes `Phosphor-VERSION-sources.tar`, the source of
  the GPL and LGPL parts, to publish beside it. A written offer is in `THIRD-PARTY.md`.
- `/licence` (or `/license`) says the short version. `CONTRIBUTING.md` covers sign-off
  (DCO), the dependency rules and AI-assisted work.

**Voices**
- **Kokoro is the new default voice**: 82M parameters, Apache-2.0, far more natural than
  Piper, still on the processor. It needs no new package: onnxruntime runs it, and its
  phonemes come from espeak-ng through Piper's bridge. 28 English voices.
- `/voice` shows what speaks and its licence. `/voice kokoro am_michael`, `/voice piper`
  and `/voice espeak` switch, fetching what's missing, and the choice is remembered.
  `/voice list` lists the voices, `/voice test` times one (real-time factor), and
  `/voice small` picks Kokoro's 8-bit model (92 MB instead of 326).
- **The old default, Piper's Lessac, was trained on research-only recordings** (Blizzard
  2013), so it's no longer offered. The light Piper voice is now LibriTTS-R (CC BY 4.0).
  An install that still has Lessac keeps speaking with it rather than going silent,
  says why once, and `/voice kokoro` switches. Ryan and HFC are flagged too (CC BY-NC-SA).
- **The rule for voices**: both the weights and the training recordings must be
  Apache-2.0, MIT, BSD, CC0 or CC BY.
- Voice downloads are checked against Hugging Face like models. Small files Hugging Face
  keeps in git (no LFS, so no SHA-256) are checked by their git object id instead.
- If the chosen voice isn't downloaded yet, the next one that is speaks, and Phosphor
  says so: Kokoro, then Piper, then espeak-ng.
- `phosphor --get-voice kokoro` (or `kokoro:NAME`, or a listed Piper voice) uses the
  checked downloader. Any other Piper voice still goes through Piper's own, with a word
  about reading its model card first.

**CH5 VRAM**
- A new page, **Alt+5** or `/vram`: each card's memory as one bar (Phosphor, other
  programs, driver/unseen, free), every process holding memory with its MB, and Phosphor's
  own engine split into weights, KV cache, compute buffers and runtime. It reads NVIDIA's
  NVML through ctypes (nothing installed), with `nvidia-smi` as the fallback and AMD/Intel
  totals from sysfs. Process names stay on that page.
- **PICK FOR ME leaves out memory other programs hold** beyond the desktop's share, and
  says who holds it ("other programs hold 4.1 GB of it (resolve 3.0 GB)").

**Fixed**
- `pyproject.toml` said 0.10.1 while the app said 0.11.1. The version now comes from
  `phosphor/__init__.py` alone.
- The installer didn't recognise an unedited 0.11 config as unedited, so an upgrade
  would have kept it instead of replacing it. Every config Phosphor ever shipped is now
  recognised, and a test checks against the git history.
- The engine reads its voice once per sentence, so `/voice` can swap it mid-answer.

## 0.11.1 (2026-11-06): the panel fits short screens

- At 1080p with 125% scaling the button panel needed more height than the screen had.
  Seven rows of buttons became five: TALK [F9] with SPEAK and BARGE-IN stacked beside
  it, HUSH/THINK/FORGET, MODEL, TOOLS/STATS IMAGE/LOOK, then the Strata row.
- The scopes and transcript give way first. Labels shorten instead of clipping
  (`FitButton`), and the panel scrolls before anything is squashed. The minimum height
  went from about 750 to 476 pixels.
- A test fails if buttons get squashed or labels clipped again.

## 0.11.0 (2026-11-06): tools, tasks, picks, checksums, bench-all, Link, AppImage

- **TOOLS menu**: each tool AUTO, ON or OFF. Web lookups are offered while online and
  pictures while an image server (ComfyUI, Forge/A1111, OpenAI-style) answers.
  `generate_image` shows a preview on CH2. `/tools`, `/image`.
- **Task buttons** CHAT, WRITE, CODE, STUDY, STORY set the instructions, temperature,
  length and thinking. `/task`.
- **PICK FOR ME**: three Apache-2.0 models matched to the machine and the task, one
  click to download. `/pick`, `phosphor --pick`.
- **Checksums**: downloads checked against Hugging Face's SHA-256. SHA256SUMS with
  `/manifest` and `/verify [online]`.
- **/bench all** and `phosphor --bench-all`: every folder model, smallest first, saved
  as CSV and JSON.
- **Phosphor Link**: a Tailscale-only API with a token (models, load, OpenAI chat proxy,
  transcribe, speak, bench, stats card) and a pairing QR, for the Android app.
  `docs/LINK-API.md`.
- **Remote engines**: another Phosphor's models through its Link (`/remote`, MODEL's
  REMOTE tab).
- **AppImage** (`scripts/build-appimage.sh`), a one-line installer (`get-phosphor.sh`)
  and a first-start `/setup`.
- Letters stay on the cell grid whatever width the font renders at. No seams between
  rows of block graphics. Link refuses a bad Content-Length and closes quiet
  connections.

## 0.10.1 (2026-11-06): a review pass

- A llama-server left behind by a crashed Phosphor is cleaned up. A scan already under
  way is redone. A dropped model never overwrites one. `/copy` scrubs home, user and
  host name. Quitting cancels a load. `--no-archive`.
- A plain User-Agent on every request, and a smoke test that runs every command.

## 0.10.0 (2026-11-06): keeping it self-hosted

- **Engine archive**: every llama.cpp release Phosphor downloads is kept with its source
  in `~/Phosphor/engines`, so you can restore it offline or rebuild it.
- The ENGINE window, an opt-in daily check for new releases, and each model's licence
  shown in MODEL.

## 0.9.0 (2026-11-06): any .gguf, and keeping llama.cpp current

- `/llama update` fetches the newest llama.cpp, `/llama use` goes back instantly, and
  the choice is remembered.
- The models folder registers dropped `.gguf` files by itself, as do files dropped on
  the window. The first model loads by itself on an empty install.
- Each GGUF is checked against the installed llama.cpp: image models and projectors,
  architectures newer than the build, earlier crashes.

## 0.8.1 (2026-11-06)

- The STATS IMAGE button saves the stat card where you choose, Downloads first. `/card`
  saves there too.

## 0.8.0 (2026-11-06): looks, and remembering what crashed

- Four looks (CRT, MODERN, GLASS, SYNTHWAVE) switched live with LOOK and `/theme`. The
  card follows the look.
- Models that fail or crash llama-server are remembered per build and per file, and
  marked in MODEL and `/model`.

## 0.7.1 to 0.7.13 (2026-11-04): first real runs

- **0.7.13** says when llama-server falls over without an error, and keeps its log for
  `/copy log`.
- **0.7.12** the doctor says so when a model is running well.
- **0.7.11** reads the chat template to know whether a model thinks, and whether that
  can be switched off.
- **0.7.10** CANCEL LOAD (button, Ctrl+C, HUSH) for any model load.
- **0.7.9** prefers the moved folder copy over a stale LM Studio listing.
- **0.7.8** quitting never freezes the window. Stop and cleanup run in the background.
- **0.7.7** credits Cate-Tech on the boot screen, `/about`, the stat card and `/copy`.
  `/copy bench`.
- **0.7.6** real load errors are shown, LAUNCH STRATA cancels autostart, and the bench
  wording is clearer.
- **0.7.5** the SHELL button becomes CLOSE SHELL while a shell is open.
- **0.7.4** default chat memory is 32k with one slot, instead of filling the card.
- **0.7.3** reads model headers without decoding the tokenizer (12 s down to 0.05 s per
  model).
- **0.7.2** `/start` stops repeating the same step, and the doctor footer wraps on words.
- **0.7.1** models that share one vision file move without a false failure.

## 0.7.0 (2026-11-04): standing on its own

- The models folder comes first. Import from LM Studio and Alpaca (move, link, copy,
  undo), the guided `/start`, `/doctor`, `/compare`, `/card`.

## 0.6.0 to 0.6.2 (2026-11-04): its own engine

- **0.6.0** Phosphor runs your models folder with llama.cpp itself. CH3 STATS and CH4
  EXPERTS (where a model's bytes live).
- **0.6.1** integrated GPUs are shown honestly on STATS and `--check`.
- **0.6.2** GPU sizes everywhere, CH4 notes wrap, LM Studio model files are found.

## 0.5.0 to 0.5.2 (2026-11-02): lighter, and for newcomers

- **0.5.0** CPU use cut five to seven times. LM Studio through its REST API.
  `/commands` with Tab, a glossary, `/fit`, `/bench`, `/read`.
- **0.5.1** models stop arguing with things you never said.
- **0.5.2** copy, paste, scrollback and raw exchange records.

## 0.4.0 (2026-11-02): other models

- The MODEL picker with the LM Studio library, profiles and personalities.

## 0.3.0 (2026-11-01): the conversation on the CRT

- CH2: the conversation as a terminal session with a working prompt.

## 0.2.0 to 0.2.2 (2026-11-01): lookups and always an answer

- **0.2.0** web lookups, the voice display, hardware awareness.
- **0.2.1** speech is never dropped while Whisper loads.
- **0.2.2** always get an answer: thinking gets its own budget.

## 0.1.0 (2026-11-01): a voice front-end for Strata

- A real terminal drawn as a CRT, Whisper for your speech, Piper for the voice, and
  turn detection by room level.
