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

- [ ] **CH1**: LAUNCH STRATA starts Strata (where installed). $ SHELL gives a prompt.
- [ ] **CH2**: `/tour`, `/help`, Tab completion, Up/Down, Ctrl+L, Ctrl+C during an answer.
- [ ] **CH3** (Alt+3): machine, generation, distro, live load and memory for each GPU,
      the PCIe link. It redraws every 2 s and stops when hidden.
- [ ] **CH4** (Alt+4): the layout of the running model; `/experts off` and `on`.

## Models

- [ ] Strata answers a typed question and a spoken one (F9 and VOICE).
- [ ] `/get` suggests a starter; `/get` it; it appears under MODEL as [FOLDER].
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

## Benchmarks

- [ ] `/bench` on the starter model and on the main model.
- [ ] `/bench full` on the main model: three runs, reading speed, power, PCIe while busy.
      Compare the PCIe line with what the slot should do (the workstation's second slot: Gen3 x4).
- [ ] CH3's bench table shows both. `~/.local/share/phosphor/bench.csv` has the rows.

## After

- [ ] Close the app; `pgrep llama-server` shows nothing left running.
- [ ] `/testlog ok` (or `partial` / `fail` with a note) before closing, or next start.
- [ ] Anything odd: `/copy raw` for a model problem, `/copy stats` and `/copy log` for an
      engine problem, and keep them with the note.
