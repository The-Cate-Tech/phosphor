# Testing a release on a machine

One pass of this list fills one cell of the matrix in `docs/HARDWARE.md`. It takes
about half an hour. Skip what the machine can't do (no second GPU, no LM Studio) and
say so in the `/testlog` note.

## Before

- [ ] `./install.sh` finishes without a red line. Note the llama.cpp build it picked.
- [ ] `phosphor --check`: every FAIL line explained or fixed. The GPUs, their PCIe links
      and `llama.cpp devices` match the machine.
- [ ] The app opens from the menu. The boot screen names the right CPU, RAM and GPU.

## The eight channels

- [ ] **CH1 ENGINE**: llama-server's log while a folder model loads; LAUNCH STRATA starts
      Strata (only shown where installed). $ SHELL gives a prompt.
- [ ] **CH2**: `/tour`, `/help`, Tab completion, Up/Down, Ctrl+L, Ctrl+C during an answer.
- [ ] **CH3** (Alt+3): machine, generation, distro, live load and memory for each GPU,
      the PCIe link. It redraws every 2 s and stops when hidden.
- [ ] **CH4** (Alt+4): the layout of the running model; `/experts off` and `on`.

## A fresh start (do this once per machine, on a new user or after moving
## ~/.local/share/phosphor and ~/Phosphor aside)

- [ ] No model anywhere: the boot screen says "none yet", CH2 shows `/start`, MODEL opens
      on an empty PHOSPHOR tab with the guide.
- [ ] Follow `/start` to the end. Every step should tick by itself as you do it.

## The phone apps

Phosphor Link and Phosphor U are tested in their own repositories since 0.18.6
([Link](https://github.com/The-Cate-Tech/phosphor-link), [U](https://github.com/The-Cate-Tech/phosphor-u)). On the computer's side, `scripts/link-e2e.py` (under 0.17.0 below) plays the
phone against a real model.

## New in 0.13.0

1. **Card off.** `/gpu off N` for the 3050. Load a folder model: CH1 names the 4070 alone,
   and `nvidia-smi` shows nothing of Phosphor's on the 3050. Pick Strata: CH1's command
   starts with `env CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=...`, and Strata
   stays off the 3050. `/gpu on N` and reload: it can be used again.
2. **Strata's status line.** Pick Strata from stopped: the status line counts up with its
   last line, then says READY. Stop it from a terminal: STOPPED.
3. **MTP.** With an `-MTP` GGUF: CH1 says "MTP on"; `/bench` with and without (`/mtp off`)
   and compare. Strata: `/mtp on`, UNLOAD, RELOAD; check CH1's command and whether Strata
   accepts `--mtp on`.
4. **Fonts.** `/font screen vt323`, `/font ui creepster`, `/font screen nosifer`,
   `/font reset`; restart Phosphor and check the choice is kept.

## New in 0.12.5

1. **The card choice.** Load a model that fits on the 4070 Ti SUPER: CH1 says
   "Graphics card: RTX 4070 Ti SUPER alone". `nvidia-smi` should show llama-server on
   the 4070 only. Load one bigger than 16 GB: it is split, the 4070 first.
2. **The benchmark.** /bench names the 4070 first, and lists the 3050 only if it worked.
3. **The stats image after a switch.** Benchmark model A, switch to model B, press
   ⤓ STATS IMAGE: it must offer a new benchmark, and the picture must show model B's
   numbers and both cards if B was split.
4. **/gpu 1** (or whichever is the 3050) still forces the 3050 when you ask for it.

## New in 0.12.4

1. **Lookups end in an answer.** With web search on and an LFM2 model, ask three things
   that need a search (yesterday's news, a wiki fact, a list). Each must end in an
   answer. If the model uses all its lookups you see "Lookup limit reached; answering
   from what it found." You must never see `<|tool_call_start|>` on screen.
2. **Search refusals.** Ask several search questions quickly. Searches are two seconds
   apart now. If "web search is being refused" still appears, note how many searches
   came before it: that is the number DuckDuckGo tolerates from your address.
3. **The mic trace.** Hold F9 and talk: the green trace (top left) must move, also with
   the input level turned low in Settings > Sound. Mute the input: after three seconds
   Phosphor says the mic is delivering pure silence.
4. **A mic that stops.** With VOICE on, run `pkill pw-cat` in a terminal: Phosphor says
   the recorder stopped, VOICE switches off, and pressing VOICE starts it again.

## New in 0.12.3

- [ ] ENGINE window (`/llama settings`) with the archive on a drive that is asleep (or
      the NAS): it opens at once and says "Reading your builds and archive...", then
      fills in. USE, SAVE … AS BACKUP and UPDATE a few times in a row: the window keeps
      answering, and ■ STOP ends a download.
- [ ] If anything still freezes for a second or more: CH2 says so afterwards. Press
      ⚑ BUG REPORT and send the file. The FREEZES section names the line.
- [ ] `/bug the thing that happened`: the file is in `~/Phosphor/bug-reports`, it is on
      the clipboard, and reading it you find no conversation, no user name, no computer
      name and no tailnet address.
- [ ] No LAUNCH STRATA or STOP STRATA button. MODEL > STRATA > pick it: CH1 shows Strata
      starting, and the model answers when it is up. ⏏ UNLOAD stops it; ↻ RELOAD starts
      it again. `phosphor --launch` starts with Strata.
- [ ] Bottom row: SHELL (two columns) and ⚑ BUG REPORT, readable at your window size.

## New in 0.12.2

- [ ] First start of the AppImage with `~/.local/share/phosphor` moved aside: the welcome
      screen asks where your models are. CONTINUE stays grey until you answer.
- [ ] Choose a folder of models (one with spaces in its name too): it counts them, and
      after CONTINUE MODEL lists them.
- [ ] Tick "Add Phosphor to the app menu": Phosphor appears in the menu (GNOME or KDE),
      with its icon, and starts.
- [ ] Move the AppImage to another folder and start it from there: CH2 says the menu
      entry now starts the new place, and the menu entry works again.
- [ ] `/menu remove`: the entry, icon and link are gone. On a computer with `install.sh`'s
      Phosphor, `/menu` says the entry is install.sh's and `/menu remove` leaves it.
- [ ] Upgrade from the 0.12.1 AppImage: the screen appears once, then not again.
- [ ] Clean home folder, network watched (`ss -tp` or your firewall log): starting the
      AppImage and answering the welcome screen reaches nothing. CH1 says Whisper's model
      isn't downloaded yet; holding F9 fetches it then.

## New in 0.12.1

- [ ] With a model loaded, ⏏ UNLOAD: CH5 (or `nvidia-smi`) shows llama-server gone and
      the memory free. The button reads ↻ RELOAD; typing a question says the model is
      unloaded. RELOAD brings the same model back.
- [ ] LM Studio model loaded: UNLOAD empties LM Studio's memory too.
- [ ] `/llama update` with a model loaded: "Unloading ... first", CH5 empty during the
      download, then the model loads again on the new build.
- [ ] After three updates, `~/Phosphor/engines/builds` holds the oldest build; `/llama`
      lists it; `/llama use` on it says "bringing back ... from your kept builds" and
      downloads nothing.

## New in 0.12

- [ ] `./install.sh` over 0.11: it says your config was unedited and replaced it (or,
      if you edited it, says Lessac is in it). It fetches Kokoro (326 MB) and prints
      "checked" for both files.
- [ ] First start: CH2 says "NEW IN PHOSPHOR 0.12". An old install still on Lessac gets
      the one-line licence note, once.
- [ ] `/voice`: Kokoro af_heart, its licence and where it was read.
- [ ] `/voice test`: write down the real-time factor on this machine. Under 0.5 is
      comfortable. Does it sound natural? Any clipped starts or ends of sentences?
- [ ] Ask something with a long answer: does speech keep up between sentences?
- [ ] `/voice kokoro am_michael`, then `/voice kokoro bf_emma`: each fetches 0.5 MB once,
      then switches. `/voice small`, `/voice full`, `/voice piper`, `/voice espeak`,
      `/voice kokoro` again. Restart: the last choice comes back.
- [ ] Numbers and abbreviations ("3:45 pm", "RTX 4070", "Dr. Smith"): espeak-ng's
      reading of them is what Kokoro says. Note any that come out wrong.
- [ ] Alt+5 / `/vram` with a model loaded: llama-server's MB match `nvidia-smi`'s for its
      pid; weights + KV + compute + the rest add up to it; the bar's free matches
      `nvidia-smi`'s.
- [ ] Open Resolve or a game, then MODEL > PICK FOR ME: the line at the top names it
      and the picks get smaller. Close it: they come back.
- [ ] The reference workstation with two cards (4070 Ti SUPER + 3050): both cards listed, the engine's split
      on the right one (`/gpu 1`, then CH5).
- [ ] `/licence` reads right. `phosphor --check` shows the voice and its licence.
- [ ] `scripts/build-appimage.sh`: the AppImage and `Phosphor-0.12.0-sources.tar` both
      appear. `--appimage-extract` shows `usr/share/doc/phosphor/` with LICENSE,
      THIRD-PARTY.md, SOURCES.txt and the licences.

## New in 0.11

- [ ] **Task buttons**: CODE gives code blocks and THINK shows MEDIUM; STORY tells a story;
      pressing it again returns to the model's settings. Switch models: the task stays.
- [ ] **TOOLS**: the menu shows each tool AUTO and why; unplug the network: the web tools
      show "offline". `/tools` lists the same.
- [ ] **Pictures** (with ComfyUI or Forge --api running): "draw a lighthouse at dusk"
      draws, the preview appears on CH2, the file is in ~/Pictures/Phosphor, `/image`
      opens it, HUSH during a picture stops it (and ComfyUI's queue).
- [ ] **PICK FOR ME**: each task suggests models that make sense for this machine; one
      downloads, says its SHA-256 matched, and loads.
- [ ] `/manifest`, then `cd ~/Phosphor/models && sha256sum -c SHA256SUMS`: all OK.
      `/verify`: ✓ everywhere; `/verify online`: ✓✓ for downloaded models.
- [ ] `/bench all`: every runnable model benched, the old model back, CSV and JSON in
      Downloads. `phosphor --bench-all` over SSH does the same.
- [ ] **Link** (Tailscale up): `/link on`, `/link pair`, scan with the app or run
      `curl -H "Authorization: Bearer TOKEN" http://100.x.y.z:8765/v1/link` from another
      tailnet device. From a LAN address it must fail (connection refused).
- [ ] **Remote**: on the workstation `/link on`; on the laptop `/remote add CODE`; a REMOTE tab
      lists the workstation's models; one loads and answers.
- [ ] **AppImage** on a user without Phosphor: it opens, asks to SET UP, fetches the
      engine and voice, then PICK FOR ME works.

## Models

- [ ] Strata answers a typed question and a spoken one (F9 and VOICE).
- [ ] `/get` suggests a starter; `/get` it; it appears under MODEL's PHOSPHOR tab.
- [ ] `phosphor --import all` (dry run) lists LM Studio and Alpaca models correctly;
      `--yes` moves them; they load from the PHOSPHOR tab; `--import-undo` puts them back
      and LM Studio and Alpaca see them again. Note any Ollama model llama.cpp can't load.
- [ ] Restart Phosphor: the last folder model loads by itself.
- [ ] Pick the starter: CH1 shows llama-server loading, the status bar says ONLINE,
      it answers. `/copy log` holds the command line.
- [ ] A bigger model from the folder (and from LM Studio, if installed). The MODEL window
      decodes it and the fit estimate looks sane.
- [ ] A thinking model (Qwen3): THINK switches between none and high and the answer
      changes accordingly.
- [ ] Two GPUs only: `/gpu 0`, `/gpu 1`, `/gpu all` each restart on the right card(s)
      (CH4 and `nvidia-smi`/`radeontop` agree).
- [ ] A mixture of experts bigger than the card: `/moe all` loads it, CH4 shows the
      experts in RAM, `/bench` gives a number.

- [ ] Drag a .gguf into ~/Phosphor/models with the file manager while Phosphor runs: it
      is announced on CH2 once copied, and listed under MODEL, with no RESCAN.
- [ ] Drop a .gguf onto Phosphor's window: it lands in the folder (instant on the same
      drive) and is announced.
- [ ] The Qwen-Image file shows ✗ not a chat model; the mtp- files ✗ crashed on b12017
      once tried.
- [ ] `/llama` shows the build; `/llama update` (needs the internet) then `/llama use
      pinned` back; the folder model restarts on each.

- [ ] `/llama archive`: the build in use lands in ~/Phosphor/engines with its source and
      SHA256SUMS (`sha256sum -c SHA256SUMS` passes). ⚙ ENGINE lists it.
- [ ] Unplug the network: `/llama use` an archived release works; `/llama update` says it
      can't reach GitHub and changes nothing.
- [ ] MODEL shows a licence for MiniCPM (apache-2.0, open).

## Benchmarks

- [ ] `/bench` on the starter model and on the main model.
- [ ] `/bench full` on the main model: three runs, reading speed, power, PCIe while busy.
      Compare the PCIe line with what the slot should do (the reference workstation's second slot: Gen3 x4).
- [ ] CH3's bench table shows both. `~/.local/share/phosphor/bench.csv` has the rows.
- [ ] `/doctor` after `/bench full`: its findings make sense for this machine (try a model
      that spills into RAM, and the laptop on battery).
- [ ] `/compare 1 2` between two folder models, and between a folder model and LM Studio.
- [ ] `/card`: the picture in ~/Pictures/Phosphor reads right and names nothing private.

## Looks

- [ ] LOOK steps CRT → MODERN → GLASS → SYNTHWAVE, live: the screen, panel, scopes and
      gauges all change; CH3 and CH4 headings and values follow the look.
- [ ] `/theme` lists them; `/theme synth` picks one; restart: the same look comes back.
- [ ] Restart in GLASS: the desktop shows faintly through the panel and the screen. If it
      shows black instead, note the desktop (GNOME/KDE, Wayland/X11) and the GPU.
- [ ] `/card` in each look reads right.
- [ ] ⤓ STATS IMAGE before any benchmark: it offers a quick one, then the save dialog
      opens in Downloads; save; the next time it opens where that one went.
- [ ] A model that crashes llama-server shows ✗ in MODEL and `/model`, with the reason.

## Pictures and video (0.14.0)

- [ ] The panel: TALK, MODEL with one GPU button per card (● 4070 Ti SUPER, ● 3050), MAKE,
      SYSTEM. Click the 3050's button: it shows ○, CH2 says it is off, a folder model
      reloads on the 4070 alone. Click again: ●. `/gpu off 1` moves the button too.
- [ ] MODEL → ⚙ ENGINE: the engine window takes clicks, and CLOSE closes it.
- [ ] MODEL lists z-anime-base and qwen-image-2.1 as *▣ picture model: opens in CH6*,
      with no tok/s estimate. Double-click z-anime-base: CH6 opens with it.
- [ ] Type a prompt on CH6, Enter: Phosphor asks to download stable-diffusion.cpp
      (37 MB). Yes. If it then names missing system libraries, install what it says.
- [ ] It asks for Z-Image's parts (Qwen3 4B, ae.safetensors) unless they're already in a
      models folder. Yes. Then the chat model unloads, the engine starts ("on NVIDIA
      GeForce RTX 4070 Ti SUPER"), progress shows on the command line, the picture
      appears. Note the seconds, and CH5's memory while it draws.
- [ ] ← → browse, F5 draws again, Ctrl+O opens the PNG, Delete asks then trashes it.
      The `.json` beside the PNG has the prompt and seed.
- [ ] `/model 2` (Qwen Image 2.1): the question names the research-licence VAE.
- [ ] HUSH while it draws: it stops, and CH6 says so.
- [ ] A Wan 2.2 TI2V 5B file, if you get one: `/frames 33`, a prompt; the WebM plays in
      the glass and in a browser.
- [ ] `/llama update` (0.14.1): it fetches v1.1.0's `cuda-13.5` build. Then Inkling-2-Mini
      (marked ↻ looped) and Qwen3.8-Flash load.
- [ ] MODEL: every model has a *makes* line; Sulphur-3 says *text → video with sound*.
- [ ] Sulphur-3 on CH6: it offers to fix the ComfyUI header (yes), then the parts (Qwen3-VL
      8B, ClipProj, two MiniMax VAEs, licence named). A short prompt: note the seconds and
      memory, and whether the WebM has sound (needs ffmpeg; else an AVI).
- [ ] The DeepSeek model that was loading during the failed update has no ✗ in MODEL.
- [ ] Close Phosphor: `pgrep sd-server` shows nothing left running.

## Simple view and search (0.16.0)

- [ ] A fresh user (`mv ~/.local/share/phosphor ~/.local/share/phosphor.bak`, then start):
      the welcome screen asks "Just chat" / "Full instrument panel", Just chat picked.
      CONTINUE opens the Simple view. (Move the folder back afterwards.)
- [ ] Simple view: type a question; the answer streams into a bubble, thoughts fold into
      "▸ Thinking", the speed shows under it. `/help` works from its box.
- [ ] 🎤: click, talk, click again: what you said is sent. The button shows ■ while it
      listens.
- [ ] 🖼 with a description typed: the picture appears in the chat (the chat model unloads
      first if the card needs the room, as on CH6). `/image a lighthouse` does the same.
- [ ] ⚙ → Look → each look: colours change, no scanlines. ⚙ → Open the full panel, then
      ▭ SIMPLE VIEW, several times in the middle of an answer: the answer carries on,
      nothing reloads, no message lost. Close and start again: the same view comes back.
- [ ] SearXNG: run the Podman command in docs/WEB-TOOLS.md, restart Phosphor: it says once that
      SearXNG is running. `/search searxng`, ask something current with web tools on:
      results come back; `podman stop searxng` and ask again: "SearXNG isn't answering"
      (not DuckDuckGo). `/search duckduckgo` goes back.
- [ ] ⤓ STATS on a model split over both cards: "PCIe Gen4 x16 + Gen3 x4", "% busy" and
      the model's share of RAM on the CPU line.

## Phosphor Link chats (0.17.0)

Run in the development workspace before release, with no phone: `scripts/link-e2e.py`
against a real llama-server b12774 (CPU, 2 cores) and Qwen3 1.7B Q4_K_M, the real Link
server, the real toolbox and the real answer loop; only the phone was played by the script.

| | result |
|---|---|
| Thinking **off**, "look it up on Wikipedia: when was the Cyrix 6x86 released?" | the model called `wikipedia` through llama-server's native tool calls; the step streamed (`tool`, then `tool_done` with the article); answer "1995", naming its source; no thinking sent |
| Thinking **low**, follow-up "which company made it?" | the conversation was carried; 731 characters of thinking streamed live, then the answer |
| Thinking **high**, stopped from the phone after three pieces | stopped in 1.1 s; kept, marked `stopped` |
| The chat | saved on the computer, titled from the first message, listed with its preview |

Found by this run and fixed: Wikipedia answered HTTP 429 to 0.16.4's version-less
User-Agent; it now follows Wikimedia's format (`Phosphor/0.17 (project address)`), and a
429 is retried once after the wait the site asks for.

Every web tool, called live from the development workspace (a cloud server) the way
the model calls it, before release:

| tool | result |
|---|---|
| `wikipedia` "Cyrix 6x86" | the article's introduction, 0.5 s |
| `read_page` vatican.va's home page; a Wikipedia article with a focus | both read, 0.2 to 0.4 s |
| `vatican_documents` "Laudato Si care for our common home", "Vatican II Dei Verbum", "catechism purgatory" | the right document from vatican.va's own lists, without a search engine, opened at the right passage |
| `web_search` (DuckDuckGo) | refused, HTTP 202: DuckDuckGo turns away cloud servers. Phosphor backed off as designed and told the model to use another tool. Checked on the reference workstation instead (below) |

On the reference workstation, with the installed Phosphor:

```bash
~/.local/share/phosphor/venv/bin/python -c 'from phosphor import tools; print(tools.web_search("Rocky Linux 10 release")[:600])'
```

On a phone (needs the app):

1. `/link on`, `/link pair`; pair the app by scanning.
2. New chat: ask something that needs a lookup. The step shows while it runs, then the
   answer. Change thinking to Off and High: the thinking section appears or doesn't.
3. Ask for a picture (with a picture model in CH6): it appears in the chat on the phone
   and on the computer, and the chat model is back afterwards.
4. Lose signal mid-answer (aeroplane mode for a few seconds): open the chat again, the
   answer is there. `/chats` on the computer shows the same chat.
5. Load another model from the app; unload it.

## Characters and stories (0.18.0)

Before release, with Qwen3 1.7B on llama-server (CPU) in the development workspace: the
Ana Ruiz card from tests/test_story.py (role-play, the user plays Marcus Hale), three turns
on the desktop's answer loop, then the same through Phosphor Link as the phone would:

| | first run | after tuning |
|---|---|---|
| stays in character, never writes Marcus's lines | yes | yes |
| `[Make her lose patience.]` followed as a direction | yes | yes |
| new lines in the character's voice | repeated the card's sample line twice | new lines each time |
| actions in the third person | once "I say" | always |
| story so far | invented an injury and a missed meal | only what happened |
| export, loaded back as a card | 5 messages and the memory | same |

By hand on the computer: make a card (CHARACTER, + NEW), USE IN THIS CHAT, a few turns,
UPDATE THE STORY SO FAR, SAVE THE STORY…, edit the file, IMPORT… it, and check the story
continues from the edit.

## The other Phosphor apps (0.20.0)

Needs Phosphor Doctor installed (`sudo dnf install phosphor-doctor`); Share, Rewind, Disk and
Shield the same way if you have them.

- [ ] **⚒ TOOLS** shows "Phosphor apps on this PC" with Doctor, not linked. `/apps` lists
      its tools.
- [ ] Click Doctor. The warning opens, **Not now** is the default button. Press Enter:
      nothing is linked.
- [ ] Click Doctor again, **Open the manual**: CH7 opens, nothing is linked.
- [ ] Click Doctor again, **Link Doctor**. The note names the tools and says
      `phosphor-doctor link on`.
- [ ] Ask "what's wrong with my PC?" before allowing it in Doctor. The model says Doctor is
      switched off and how to switch it on, and doesn't pretend to have scanned.
- [ ] `phosphor-doctor link on` in a terminal, ask again. CH2 shows `$ doctor_scan`, the
      result, and an answer that matches what Doctor's own window shows.
- [ ] Ask it to repair something. Doctor's window asks you. Say **no**: the model says so
      and doesn't ask again in that answer. Ask again in a new message and say **yes**.
- [ ] With Share: "send my last picture to my phone". Share's window shows the device and
      the file. Nothing goes until you press Send.
- [ ] **⚒ TOOLS**, click Doctor: unlinked. Ask again: the model has no such tool.
- [ ] From the phone (Phosphor Link): the tool list has no `doctor_` tools.
- [ ] CH6 with Share installed: **SEND TO A DEVICE…** opens Share with the picture ready.
- [ ] CH7 lists "The Phosphor apps on this PC" with Share's guide. `/manual share` jumps
      there. Ask "how do I get files from my phone with Share?": the answer follows the guide.
- [ ] Ask "how do I scan a document?": the answer names Phosphor Scan.

What ran before release, and where: against a stand-in app in the test suite, and against
the real Doctor 0.2.0, Rewind 0.1.0, Disk 0.1.0, Share 0.1.0 and Shield 0.1.0 from their
packages on Rocky Linux 10.3 in a container, as an ordinary user, with Local AI's own
toolbox and no model: each app listed and checked as root's files; nothing offered before
linking; every tool that only looks; `rewind_timeline` with "3" for 3 and with 1000 (refused
here: at most 100); `doctor_explain` with an id made to look like a shell command (one
argument, refused by Doctor as unknown); Shield's `explain` and `fix` on a real finding
(no desktop: Shield answered with the command to type); every app switched off (the model
is told who can switch it on). **Not run:** any of the list above by hand, anything with a
model, a yes or a no in an app's window, a model on another computer for real.

## The cast: CH8 (0.20.0)

- [ ] **Alt+8** or the bezel's CH8: twelve faces, all moving a little, none cut off. Names
      and lines readable at your window size, and at the smallest the window allows.
- [ ] Arrows move the frame, Enter picks; a click picks; Esc goes back to CH2.
- [ ] Pick Professor Hoot. CH2 shows his hello; his face is beside the task buttons with
      **PUT AWAY**; the mouth moves while an answer arrives and stops after.
- [ ] Ask him a real question (what is 17 × 23?). The answer is right, in his voice.
- [ ] Ask "are you real?". He says he's a character played by an AI model on your computer.
- [ ] Try each of the twelve for two or three messages on your smallest model. Note which
      ones it can't hold.
- [ ] **PUT AWAY**: the model is itself again and the conversation is still there.
- [ ] Simple view: the face at the top left opens the cast in a window; pick one; the face
      changes to theirs.
- [ ] Close Phosphor with a character in use and start it again: they're still in use.
- [ ] All four looks (◑ LOOK): the faces keep their colours and the text stays readable.
- [ ] The bottom bar shows "Phosphor Local AI · By Dennis Godowsky, a.k.a. Cate-Tech"
      beside the version; the Simple view shows it under the message box.

What ran before release: the automated tests (drawing every face at three sizes, the picker
at five, the flow in an offscreen window) and screenshots at 1280×800 and 900×640 in the
MODERN and CRT looks, looked at by Claude. **Not run:** any model in a character's voice, a
real screen, GLASS and SYNTHWAVE by eye.

## Packages and updates (0.21.0)

On RHEL or Rocky 10, with Phosphor Local AI installed from the Phosphor repository:

- [ ] After the release is in the repository: **Software > Updates** lists Phosphor Local AI
      0.21.0 (press its refresh button if not). Update it there and start Phosphor again:
      the corner says v0.21.0.
- [ ] Click the version in the corner. It says "✓ newest", and CH2 says who was asked
      ("the newest this PC's software service knows of") and, when that answer is hours
      old, how old it is.
- [ ] Network off (`nmcli networking off`), click the version again. The answer is the
      service's from its last look, and CH2 says so; it never claims to have just looked.
      `nmcli networking on`.
- [ ] With an older Phosphor installed (`sudo dnf downgrade phosphor-local-ai`): the click
      shows "↑ v0.21.0" (press Software's refresh button first if it says newest), and the
      next click opens Software on its Updates page. On KDE the same click opens Discover.
- [ ] **Software** and **Discover** (`plasma-discover`, from EPEL, is enough): search
      "phosphor". Phosphor Local AI is there with its own icon, its three pictures, and
      version 0.21.0.
- [ ] `man phosphor` shows the manual page.
- [ ] In `~/.config/phosphor/config.toml` change `temperature = 0.7` to
      `temperature = "hot"`. Phosphor starts, a red line on CH2 names the setting and says
      0.7 is used, and `phosphor --check` names it too. Put the number back.
- [ ] `http_proxy=http://127.0.0.1:9 phosphor` in a terminal, load a model, ask something:
      it answers. (Before 0.21.0 it said the model wasn't answering.)
- [ ] Pick a big model and type a message while it loads. The message is back on your line
      with a note; Enter sends it once the model has loaded.
- [ ] `/tools wikipedia off`, delete `~/.local/share/phosphor/privacy.json`, then `/tools
      wikipedia on`: the notice "What Phosphor's web tools send" opens. Close it with the X
      in its corner. `/tools wikipedia on` again: the notice opens again (up to 0.20.0
      nothing happened until Phosphor was restarted). **Turn it on** this time.
- [ ] With another Phosphor app installed: **⚒ TOOLS**, its name, and close the warning
      with the X in its corner. CH2 says it stays unlinked. Click its name again: the
      warning opens again.
- [ ] `nohup phosphor &` in a terminal, then close that terminal. On CH1 open **$ SHELL**,
      run `sleep 300`, press Ctrl+C (it stops), then **CLOSE SHELL** (the shell closes).
- [ ] A first start, without touching your own files: `HOME=$(mktemp -d) phosphor`. Three
      questions come one after the other, never one on top of another: **Welcome to
      Phosphor**, then **Set up Phosphor**, then **What Phosphor's web tools send**.
      Answer each with its "later" or "keep" button and close Phosphor.
- [ ] On KDE, if you have one: the same first start; the click on the version opens
      **Discover**; **▤ OPEN FOLDER** in the MODEL window and **▤ FOLDER** on CH6 open
      Dolphin; a picture deleted on CH6 is in the trash.
- [ ] On KDE, with an update waiting: Discover's **Updates** list names Phosphor Local AI
      with the new version (in the test container that list never finished loading).

The search fallback, with Phosphor Search installed (`sudo dnf install phosphor-search`).
It ran against the real Phosphor Search 0.1.0 by its functions, in a container ("What
ran" below). **Nobody has gone through this list in a real window, with a model:**

- [ ] `/apps find`, then `/apps`: Phosphor Search is listed with `browser_search` and
      `browser_read`. If it says "left out" or "can't be used", copy that line.
- [ ] `/search fallback on` before linking: it stays off and says the two steps.
- [ ] **⚒ TOOLS**, Phosphor Search, read the warning, **Link**. In a terminal:
      `phosphor-search link on`. Then `/search fallback on`: a notice says what is sent,
      once; **Switch it on**.
- [ ] Make the usual search fail on purpose: `/search searxng http://127.0.0.1:9` (nothing
      listens there). Ask the model something that needs a search ("what is the newest
      Rocky Linux release?"). A grey note says Phosphor Search is being asked; under the
      `WEB ›` line it then says "Through Phosphor Search, from Startpage: your SearXNG
      didn't answer this search." (or another of its four sites), and the model answers
      from those results.
- [ ] Ask the same thing again within ten minutes: the results come at once, from memory.
- [ ] Switch Phosphor Search's own link off again (in its window), then ask something new:
      the model says Phosphor Search is switched off and how you switch it on. With SearXNG
      chosen, nothing else was asked.
- [ ] `/search duckduckgo`, `/search fallback off`, and a search works as it always did.
- [ ] HUSH while it says Phosphor Search is being asked: the wait ends at once.
- [ ] From a phone through Phosphor Link, with the fallback on and SearXNG pointed at
      nothing: the search fails as before; Phosphor Search isn't asked.
- [ ] If you use a proxy: start Phosphor from a terminal with it named
      (`https_proxy=... phosphor`), make the usual search fail as above, and look at the
      proxy's log: the search sites were asked through it.

On Fedora, when there is a Fedora to try (the package is not published anywhere yet):

- [ ] `make -f .copr/Makefile srpm outdir=/tmp/srpm` in a clone, then
      `rpmbuild --rebuild /tmp/srpm/*.src.rpm` and
      `sudo dnf install ~/rpmbuild/RPMS/noarch/phosphor-local-ai-*.rpm`.
- [ ] `phosphor --check`: "the RPM built for Fedora" and `/usr/bin/llama-server` as the
      engine. With an AMD card: the engine line says ROCm and a model loads onto the card.
- [ ] Once `scripts/publish-fedora.sh` has published it: on a Fedora computer, the two
      lines the script prints (`sudo dnf copr enable ...`, `sudo dnf install
      phosphor-local-ai`), then find the app in Software and in Discover by "phosphor",
      with its own icon, and start it.
- [ ] `/llama update` and SET UP say that llama.cpp comes with the system and fetch nothing.
- [ ] Hold F9 and talk: the first time, a whisper.cpp model is fetched and checked; after
      that it hears you with the network off. `/whisper` names whisper.cpp.
- [ ] Fedora Workstation's **Software** and Fedora KDE's **Discover**: the click on the
      version opens the right one.

What ran before release, and where. By Claude, in a cloud container with no screen, no
sound hardware and no graphics card. Dennis has not tested any of it. The checks of the
two packages, of the stores, of both compositors and of the real Phosphor Search were
run again, with the same results, on packages built from the last commit that changed
the program; what a list below says was "found there" was found on an earlier build.

- **The tests**: about 1,100 on Python 3.12 with PyPI's PySide6, and the same suite inside
  the Fedora package's own build on Fedora 45 with Python 3.15 and Fedora's PySide6, with
  no network (the tests that need the `gguf` module, a fetched engine or onnxruntime skip
  there). No test looks a name up or connects anywhere but 127.0.0.1; a test fails if one
  tries. GitHub runs them on Linux and Windows on every push.
- **Which software managers were really asked.** PackageKit 1.2.8 (`pkcon`) and dnf 4.20 on
  Rocky Linux 10.3; PackageKit 1.4.1 with its dnf5 backend and dnf5 5.4.10 on Fedora 45.
  Each as an ordinary account, in a container, against a signed test repository served
  over http, with Phosphor's own check: an update waiting; no PackageKit and a signed
  repository (dnf must not say "newest", and doesn't); no PackageKit and an unsigned
  repository (dnf answers); nothing newer; the repository unreachable; PackageKit's service
  gone; a second, broken repository beside ours. Their raw answers are kept in
  `tests/data/software/` and replayed by `tests/test_howinstalled.py`. Before that, on
  2026-12-30 with Phosphor Mic on Rocky 10.3: `pkcon -p get-updates` reported a waiting
  update where `dnf -q --assumeno check-update` ended with 0 and reported nothing.
- **The real Phosphor repository**, on Rocky 10.3: 0.20.0 installed from it, upgraded to the
  0.21.0 built here. Asked as an ordinary account: PackageKit said nothing newer (right:
  the repository has 0.20.0); dnf left the repository out, and Phosphor said "dnf left out
  the repository phosphor: this account doesn't have its signing key" where 0.19.1 to
  0.20.0 said "newest".
- **The package for RHEL and Rocky**: built with no network in a Rocky 10 container from the
  vendored tarball; installed over the public 0.20.0; `rpm -V` clean; its Requires are the
  same list as 0.20.0's (BaseOS and AppStream); the desktop file and the store listing
  validate, and `phosphor-packages audit` passes. In that install: llama.cpp b12977 fetched by the package's own script and
  checked against the list it carries, Qwen3 0.6B (Q8) loaded and answered, `/stats`,
  `/context`, `/vram`, `/llama`, `/model`, `/doctor`, `/bench`, `/unload`, a message typed
  during the reload, `/reload`, and no engine left running on close. Kokoro's real weights
  spoke a sentence and faster-whisper (tiny.en) heard it back word for word. The search
  fallback ran in that install with a stand-in for Phosphor Search put where a package
  puts it (root's files in `/usr/bin` and `/usr/share/phosphor/tools`, the owner checks
  on, an ordinary account): found, linked, asked, and its program was given the session's
  `WAYLAND_DISPLAY` and `XDG_RUNTIME_DIR` and none of Phosphor's own library paths.
- **The published package**: after the tag, the RPM on the release page (SHA-256
  `c027882f79e3bb8e808569ca508db201b0961042a0f07ca63560e428d9b863d1`, the one its release
  notes and SHA256SUMS name) was downloaded and put through the same list as the package
  built here: installed over the public 0.20.0 on a clean Rocky Linux 10.3, `rpm -V`
  clean, the same Requires, the store audit, the update check, the engine fetched and a
  real model answering, every command in the list, CH1 under nohup, the stand-in search
  fallback. The first time, Hugging Face answered "too many requests" to the voice's
  download, and the package said so in this version's new words ("Hugging Face answered
  HTTP 429: too many requests from this address right now. Wait a few minutes", and that
  what had arrived is kept). A few minutes later the voice arrived, was checked, spoke,
  and was heard back word for word. Not repeated on the published package: the stores,
  the compositors and the real Phosphor Search, which ran on the package built here
  from the same commit.
- **From the live repository** (2027-01-01, the evening the package was added to it; a
  clean Rocky Linux 10.3 container): the repository added the way its page says
  (`phosphor-repo` 2, with its signature checks on), 0.20.0 installed from it with dnf,
  and PackageKit then told an ordinary account "Available
  phosphor-local-ai-0.21.0-1.el10.x86_64 (phosphor)". `pkcon update` installed 0.21.0 and
  `rpm -V` was clean. The installed package's header and payload checksums are those of
  the file on the release page, so the repository's signed copy is the package GitHub
  built. 0.21.0's own check then answered that nothing newer is waiting (it asked
  PackageKit). The suite's catalogue check (`tests/store/catalogue.py` in
  phosphor-packages) found all 38 apps complete, with every icon and picture opening.
- **Both stores, from the live repository** (the same evening; a Rocky Linux 10.3
  container with GNOME Software 47.5 and KDE Discover 6.7.5 on a virtual display, the app
  not installed): GNOME Software lists it first for "phosphor local", with its icon and
  summary, and its page shows the name, the maker, the icon, the three pictures,
  **Install** and the source "phosphor". Discover's page shows the same, and "Version:
  0.20.0-1.el10": the older version. Nothing was installed through either window.
- **Found there: KDE Discover offers the older of two versions.** The repository keeps two
  versions of an app, and its index lists the older one first (for all 16 apps that had
  two when it was read). PackageKit answers with both, in that order, and Discover 6.7.5 takes
  the first one as the version to show and to install (read in its source:
  `PackageKitResource::availablePackageId` and `PKTransaction::trigger`). So on KDE,
  someone who installs Phosphor Local AI for the first time is offered 0.20.0, and gets
  0.21.0 as an update afterwards. Seen: the version on the page. Not seen: the install. A made-up click on
  Discover's install button did nothing in the container (no request reached PackageKit,
  though the same kind of click opened the Installed page), so which version the button
  installs is read from Discover's code, not watched. dnf, `pkcon` and the update path
  take the newest. The look at a test copy (further down) showed 0.21.0 in Discover, so a
  copy doesn't stand in for the live index here. This is for the repository to settle
  (The-Cate-Tech/phosphor-packages: the newest first in its index, or one version each);
  nothing in this package changes it. One more thing learned there: GNOME Software's
  `--details=` with this app's id opened another Phosphor app's page, presumably because
  every other app's id begins with this one's; `--details-pkg=phosphor-local-ai` opens the
  right one.
  Phosphor itself opens Software's Updates page, never a details page, so it isn't touched.
- **The real Phosphor Search**: 0.1.0, installed with dnf from the live Phosphor repository
  with the signature checks on (its engine, WebKitGTK 2.54.5, came along from EPEL),
  beside the 0.21.0 package built here. A Rocky Linux 10.3 container, an ordinary account,
  a desktop session that has no screen (mutter, headless). Phosphor's own functions were
  called the way the engine calls them for a model:
  - its tools file (root's, with the owner checks on) and its tool list were taken as
    they are: `browser_search` and `browser_read`, every argument checkable; its guide
    was read into the manual on CH7 (17 questions);
  - with its own half off, the model is told "Phosphor Link is switched off. Only the
    user can switch it on, in a terminal: phosphor-search link on", then, on a line of
    its own, that it can't do that for the person;
  - with its own half on (`phosphor-search link on`, answered at a pseudo-terminal: it
    refuses without one) and SearXNG pointed at nothing, `web_search` came back after 12
    seconds as "Through Phosphor Search, from DuckDuckGo: your SearXNG didn't answer this
    search.", said that Startpage and Brave Search had been asked before it, and held six
    real results. Another time Startpage answered, in 3 seconds;
  - stopped after a second and a half, which is what HUSH does: the wait ended at once,
    and half a second later nothing of Phosphor Search, its box or its engine was running;
  - `browser_read` returned a public page's text and refused `http://127.0.0.1:8080/`;
    `browser_search` with Google chosen returned results with where each sealed link leads;
  - with a proxy named in the session (one that writes down who was asked for, on
    127.0.0.1): as first built, the search succeeded and the proxy was asked 0 times;
    with the proxy settings passed on, 23 times, for the three search sites (24 times in
    a later run);
  - in a container that allows no user namespaces, where Phosphor Search can't open its
    box: it answered within a tenth of a second that every site "couldn't be reached (the
    engine stopped)", and the model was told that Phosphor Search was asked next and
    didn't help either, with that sentence. The sentence doesn't say why;
    `phosphor-search --selftest` in a terminal does ("the box didn't open").
- **The package for Fedora**: built on Fedora 45 as an ordinary account with no network
  (rpmbuild, not mock), `rpmlint`, installed with dnf from Fedora's own repositories,
  `rpm -V` clean, `phosphor --check`. In that install: the same model through **Fedora's
  own llama.cpp** (b9840, on the processor) with the same list of commands; Kokoro's real
  weights heard back word for word by **whisper.cpp** (tiny.en), whose model was fetched
  and checked against Hugging Face's SHA-256. The same stand-in check of the search
  fallback as on Rocky. `rpmlint` with the filter beside the spec (two program names it
  takes for misspellings) reports no errors. GitHub builds, installs and starts this
  package in a Fedora container on every push (the `fedora` job). On an earlier build of
  this version Hugging Face once answered "too many requests" (HTTP 429) to the voice
  check and the voice didn't arrive; it passed when repeated. Reading why led to a fault
  that is fixed in this version: a refused checksum question was taken for a missing
  checksum (CHANGELOG, "Privacy and safety"). On the build that carries the fix the voice
  arrived and was heard back the first time.
- **Both stores, before release** (the suite's store check, `tests/store` in
  phosphor-packages): a Rocky Linux 10.3 container with GNOME Software 47.5 and KDE Discover
  6.7.5 on a virtual display, and a throwaway copy of the Phosphor repository made with the
  repository tool's own code (its audit, signing with a throwaway key, catalogue and index)
  that held the public 0.20.0 and the 0.21.0 built here. With 0.20.0 installed: PackageKit
  listed 0.21.0; 0.21.0's own check, as an ordinary account, answered "0.21.0, asked
  PackageKit"; GNOME Software found it by "phosphor" with its own icon, its page showed the
  pictures, and its Updates page, opened with the command Phosphor uses, showed "Phosphor
  Local AI 0.20.0 → 0.21.0"; Discover found it with its own icon and its page showed the
  pictures; `plasma-discover --mode update` opened Discover's Updates page and counted the
  updates, but its list never finished loading there (still "Fetching updates…" after 200
  seconds), so the update was not seen in Discover's own list: PackageKit, which Discover
  asks, listed it. Then `pkcon update` installed 0.21.0 from that copy with the signature
  checks on, `rpm -V` was clean, and the installed 0.21.0's check said nothing newer. With
  the app removed again, each store's page offered it: GNOME Software with **Install**
  from the source "phosphor", Discover with "Version: 0.21.0-1.el10" and its install
  button. The pictures of the windows were looked at; nobody clicked. The store pictures
  came from the test copy, not from GitHub.
- **On both desktops' compositors** (the suite's rule since 2026-12-31: GNOME and KDE
  count the same, and this page says what was tried on each). A Rocky Linux 10.3
  container, an ordinary account, no screen: GNOME's compositor (mutter 49.4, headless)
  with `XDG_CURRENT_DESKTOP=GNOME`, then KDE's (KWin 6.7.5, its virtual screen) with
  `XDG_CURRENT_DESKTOP=KDE`. Installed beside the package: GNOME Software 47.5 and Files
  47.6, Discover 6.7.5, Dolphin 26.08 and KDE's own opener (`kde-open`), PackageKit
  running, no xdg-utils. The package was started the way its launcher starts it, a first
  start each time, and after nine seconds it looked at its own windows and used its own
  functions. The same on both unless said:
  - Qt chose Wayland and the window was shown on the compositor's screen (1440 by 900);
    the window's picture was looked at: the Modern look, every panel, no missing letters;
  - **found there:** "Welcome to Phosphor" and "What Phosphor's web tools send" were
    open at once, and after the welcome "Set up Phosphor" opened with the notice still
    there. With the fix the three came one after the other, each alone;
  - the notice, closed by its corner, left the window free for the next one;
  - a second start of the same account, on KDE's: no welcome, "Set up Phosphor" alone,
    then the notice that was closed by its corner the first time, asked again;
  - `open_software_updates()` started Software on GNOME and Discover on KDE, and each was
    still running nine seconds later;
  - the models folder opened in Files on GNOME. On KDE it opened in Dolphin once KDE's
    list of default programs was there (the one file `kde-mimeapps.list` from the
    plasma-desktop package; a real KDE desktop has it). Without that file, KDE's own
    opener chose Files, in a container that had both file managers;
  - a picture went to the trash (`~/.local/share/Trash`) through Qt;
  - the search fallback against the real Phosphor Search under KDE's compositor as under
    GNOME's: results from Startpage in 3 seconds, `browser_read`, and a stop halfway that
    left nothing running.
  On both, Qt printed one line about the desktop's portal ("Failed to register with host
  portal ... Connection already associated with an application ID"); nothing followed
  from it. A compositor is not a desktop: there was no GNOME Shell and no Plasma, no
  panel, no real screen, and nobody clicked. The Fedora package was not started on a
  compositor.
- **The search fallback's tests**: against a stand-in program, because the tests can't go
  online. It is held to the real one: the tools file and the tool list are Phosphor Search
  0.1.0's own, taken from its package (`tests/data/phosphor-search-0.1.0`), and its
  sentences are copied from its source. With it: the switch off changes nothing;
  DuckDuckGo refuses and Search is asked once; Search fails and Wikipedia answers; a
  SearXNG that is down is replaced by Search and by nothing else; not linked, linked for
  another computer, offline and a phone's toolbox never start it; hostile answers are
  flattened and cut; HUSH stops it; the proxy settings reach its program; the notice
  shows once and the switch can't go on while Search isn't linked (in the window and in
  the TOOLS menu).
- **Damaged files**: every file Phosphor keeps, damaged in eleven ways each (empty, cut
  short, not text, the wrong kind of thing, strangers' keys), and the whole app started on
  each (`tests/damaged_state.py`).
- **The way COPR builds it** (2027-01-01 and 02; what `scripts/publish-fedora.sh` asks
  COPR to do, done here by hand): in a bare Fedora 45 container with nothing but `make`,
  a fresh clone of the tag v0.21.0 and `make -f .copr/Makefile srpm` gave the source
  package. `mock`, the program COPR builds with, then built it for fedora-45-x86_64 and
  for fedora-rawhide-x86_64 (Python 3.15): `%check` 671 passed, 54 skipped, in each. For
  fedora-44-x86_64 it can't be built: nothing there provides piper-tts 1.3 or newer. The
  source package was also rebuilt in a Fedora 45 container with no network at all
  (`--network none`): 675 passed, 50 skipped, so the build and its tests need nothing from
  outside, which COPR's builders require. The script itself runs against stand-ins for
  `copr-cli`, git and COPR's library (`tests/test_publish_fedora.py`, 17 tests); what the
  stand-ins answer was read from `copr-cli` 2.9 and from COPR's real service, which
  refused a made-up token in the words the script looks for, and which lists
  fedora-45-x86_64 and fedora-rawhide-x86_64 among what it builds for.

**Not run:**

- **The search fallback in a real window, with a model.** It ran against the real
  Phosphor Search by Phosphor's own functions, in a container (above). Nobody switched it
  on in TOOLS or read the notice on a screen, no model asked for the search, and Phosphor
  Search's own window was never opened, on GNOME or on KDE. The search sites saw a data
  centre's address: Startpage refused it once (error 403) and Brave Search showed no
  results, which a home address may not see.
- **A real desktop, GNOME or KDE.** Everything above ran in containers: on each desktop's
  compositor, without its shell, its panel or a screen. No button was clicked in a real
  window against a real service (the window is tested with the recorded answers).
  Software, Discover, Files and Dolphin were started by Phosphor's own functions, not by
  a click on the version or on **▤ OPEN FOLDER**. Phosphor's look beside each desktop's
  own (window frame, file picker, dark and light) was not looked at.
- **An install by a click in either store.** The listing in the live repository was
  looked at in both (above); nobody pressed Install in a store's window, on a real
  desktop or in a container.
- **The update in Discover's own list.** Discover found the app, showed its page and
  opened its Updates page, but the list didn't load in the container (above). Whether
  "Phosphor Local AI" stands in that list with its new version is for a real KDE desktop.
- Fedora Workstation's own Software (it uses a dnf5 plugin, not PackageKit), a Fedora with
  no PackageKit at all, Fedora 43, and a Fedora package review. **COPR itself**: what it
  runs was run here (above), and the script ran against stand-ins; a real project and a
  real build need the maintainer's Fedora account. Nothing was installed from COPR.
- A graphics card of any make, so ROCm through Fedora's llama.cpp is untried; sound
  hardware; a real phone sending sound; Windows by hand.
- A real power cut. The order of the writes is tested (beside, to disk, then swapped in);
  nobody pulled a plug.

## Workstation cards (after 0.21.0, not released yet)

- [ ] With a second card as fast as the first (an RTX A4500 or a Radeon AI PRO R9700 beside
      the 4070 Ti SUPER): load a model too big for the 4070 that fits the other. The log
      says "... alone: the model ... is too big for the RTX 4070 Ti SUPER but fits on this
      card, which is as fast", `/vram` shows the 4070 free, and `/bench` is no slower than
      the same model with `/gpu all`.
- [ ] `/fit` gives the new card a speed guess, not a blank.
- [ ] With the 3050 as the second card nothing changes: a model too big for the 4070 is
      split, the fastest first.

What ran: 25 tests with lists of cards as llama.cpp prints them
(`tests/test_workstation_cards.py`): each new name's bandwidth, that the new names take
nothing from the GeForce names, and each branch of the choice. **Not run: any real second
card.** The bandwidths are the makers' figures, not measurements.

## The microphone's last frames (after 0.21.0, not released yet)

What ran, on Linux, with a small program standing in for the recorder: it writes ten
frames and ends at once while the listener is slow, and all ten arrive and are counted in
the message (`tests/test_core.py`; the same test fails every time on the code before); it
ends in the middle of a frame, and only that piece is dropped; a recorder that stops by
itself still says why, and one stopped on purpose still says nothing
(`tests/test_lookups.py`). **Not run:** a real recording program dying (pw-cat losing its
microphone), a pipe that something else holds open (the reader then waits one second and
goes on, by the code), and anything on Windows: these tests are kept off Windows, as the
recorder test beside them always was, because the recording programs are Linux's. The
first push of them forgot that, and GitHub's Windows check failed on it (the two tests
could not start their stand-in program there); the next commit put it right.

## Privacy checks of what is pushed (the suite's fourth rule, since 2027-01-01)

After each push: names of people, a computer's own names and addresses, home folders,
personal e-mail, keys. Found details are never written here.

- **2027-01-01, evening.** Looked at: every version of every file in every branch and tag
  (text only), every commit and tag message, and the name and address on every commit and
  tag, in this repository and, for names and addresses on commits and tags, in the suite's
  other 47 public repositories. Found here: a computer's own names in old versions and in
  the signatures of older tags; nothing in today's files but one account name in a test,
  replaced in this change. No keys (a test holds one that is plainly invented), no e-mail
  address of ours (the licence texts of the parts inside name their authors'), and no name of
  a person who didn't choose to be here. Done: the rule
  and the three checks in docs/DECISIONS.md ("No computer's own name"), and the old
  versions are being taken out of the history. Not looked at: the text inside pictures,
  and files over 300 kB in the other repositories.
- **2027-01-02.** Looked at, before and after the push: every line this change adds (a
  script, its tests, the recorder's fix, and documents), its commit message, and the name
  and address on the commit. Found: nothing. The tests use a made-up account and a made-up token, and
  `tests/test_no_local_names.py` passes on the new files. No picture was added.

## Offline (0.15.0)

- [ ] Unplug the network (or `nmcli networking off`). Unpack the release and every
      `phosphor-0.15.0-offline-*.tar` in one folder; `./install.sh`. It says "Offline
      packs found", joins the big files, checks every file, and finishes with no error.
- [ ] `phosphor`: MODERN look. `/whisper` lists all eleven models; `/whisper medium.en`,
      then talk: it hears you, with no network.
- [ ] MODEL lists gemma-4-E4B-heretic; it loads and answers; ▶ BENCH.
- [ ] ⚙ ENGINE shows b12774 IN USE: CUDA 13.5 (NVIDIA).
- [ ] CH6: a picture with Z-Image (the parts are already there: no download question);
      ⤓ SAVE AS… saves a copy into Downloads.
- [ ] `nmcli networking on` again.

## After

- [ ] Close the app; `pgrep llama-server` shows nothing left running.
- [ ] `/testlog ok` (or `partial` / `fail` with a note) before closing, or next start.
- [ ] Anything odd: `/copy raw` for a model problem, `/copy stats` and `/copy log` for an
      engine problem, and keep them with the note.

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
