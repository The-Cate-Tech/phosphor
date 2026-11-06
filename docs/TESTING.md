# Testing a release on a machine

One pass of this list fills one cell of the matrix in `docs/HARDWARE.md`. It takes
about half an hour. Skip what the machine can't do (no second GPU, no LM Studio) and
say so in the `/testlog` note.

## Before

- [ ] `./install.sh` finishes without a red line. Note the llama.cpp build it picked.
- [ ] `phosphor --check`: every FAIL line explained or fixed. The GPUs, their PCIe links
      and `llama.cpp devices` match the machine.
- [ ] The app opens from the menu. The boot screen names the right CPU, RAM and GPU.

## The four channels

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
      Compare the PCIe line with what the slot should do (the workstation's second slot: Gen3 x4).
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

## After

- [ ] Close the app; `pgrep llama-server` shows nothing left running.
- [ ] `/testlog ok` (or `partial` / `fail` with a note) before closing, or next start.
- [ ] Anything odd: `/copy raw` for a model problem, `/copy stats` and `/copy log` for an
      engine problem, and keep them with the note.
