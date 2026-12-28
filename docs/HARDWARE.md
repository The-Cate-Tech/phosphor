# Hardware and distributions

What Phosphor 0.6 supports, what it reads from each kind of hardware, and the map of
machines and distributions it still has to be tried on. Nothing below the "tested"
line in a table has been run on real hardware yet; the sandbox Phosphor is built in
has no GPU.

## The aim

AMD and NVIDIA graphics cards, and AMD and Intel processors, from 2019 on. Intel
graphics are left out on purpose (see the Intel gate below). Everything still runs on
the CPU alone, just slower.

## Graphics cards

Phosphor's own engine is llama.cpp's `llama-server`. `scripts/get-llama.sh` (run by
`install.sh`) fetches the prebuilt build that suits the machine. `./install.sh
--llama=vulkan` (or `cuda`, `rocm`, `cpu`) picks one yourself; running the script
again switches.

| Cards | Year | llama.cpp build | Notes |
|---|---|---|---|
| NVIDIA RTX 50 (Blackwell) | 2025 | CUDA 13.4 | driver 580+ |
| NVIDIA RTX 40 (Ada) | 2022 | CUDA 13.4 | driver 580+; the 4060, 4060 Laptop and 4070 Ti Super are in the lab |
| NVIDIA RTX 30 (Ampere) | 2020 | CUDA 13.4 | driver 580+ |
| NVIDIA RTX 20, GTX 16 (Turing) | 2018–19 | CUDA 13.4 | Turing (compute 7.5) is the oldest CUDA 13 runs on |
| NVIDIA GTX 10 and older | before 2019 | CUDA 12.8, or Vulkan | CUDA 13 dropped Maxwell, Pascal and Volta; the script picks 12.8 for them (driver 570+) |
| NVIDIA with a driver older than 570 | | Vulkan | update the driver for CUDA |
| AMD RX 9000, Radeon AI PRO R9700 (RDNA 4) | 2025 | Vulkan; ROCm once installed | gfx1200/gfx1201: own rocBLAS kernels |
| AMD RX 7000 (RDNA 3) | 2022 | Vulkan; ROCm once installed | gfx1100–gfx1102: own kernels |
| AMD RX 6000 (RDNA 2) | 2020 | Vulkan; ROCm once installed | RX 6800/6900 (gfx1030), 6700 (gfx1031): own kernels. RX 6600 (gfx1032), 6400/6500 (gfx1033/1034): Phosphor sets HSA_OVERRIDE_GFX_VERSION=10.3.0 |
| AMD RX 5000 (RDNA 1) | 2019 | Vulkan; ROCm once installed | RX 5700 (gfx1010): own kernels; RX 5500 (gfx1011/1012): 10.1.0 override or own |
| AMD integrated: 680M, 780M, 880M/890M, Strix Halo 8060S | 2022–25 | Vulkan | shares system RAM, so it is only as fast as the RAM; the starter models are aimed at these |
| Intel Arc, Intel integrated | | not supported | the 12th/13th gen iGPU gate below decides whether starter models get listed |

**Vulkan is a native llama.cpp backend, not a translation layer.** It runs on every
card above from one small download (about 34 MB), and on NVIDIA it is usually close to
CUDA for generating text, with CUDA ahead on reading long prompts. It needs the Vulkan
loader (`vulkan-loader` on Fedora/Rocky, `libvulkan1` on Mint, `vulkan-icd-loader` on
Arch); `install.sh` installs it when a card has no other way in.

**ROCm, on Rocky Linux and RHEL 10.** llama.cpp's ROCm build carries its own code for
every AMD chip from the RX 5000 to the RX 9000, the R9700, the 780M/890M and Strix Halo
iGPUs and the Instinct cards, but not AMD's runtime: it loads `libamdhip64.so.7`,
`libhipblas.so.3` and `librocblas.so.5` (ROCm 7) from the system. Rocky's and RHEL's
BaseOS and AppStream don't have ROCm; EPEL 10 does (ROCm 7.2):

```bash
sudo dnf install epel-release && sudo dnf install --setopt=install_weak_deps=False rocm-hip hipblas rocblas
sudo usermod -aG render,video $USER      # then log out and back in
```

That is about 1.4 GB to download and 2.8 GB installed (90 packages: EPEL's `rocm-hip`
brings AMD's compiler, git and perl with it). Then `/llama install rocm` in Phosphor, or
`scripts/get-llama.sh rocm`. Once ROCm is installed and an AMD card is present, a fresh
install and `/llama update` pick the ROCm build by themselves; NVIDIA beside it still gets
CUDA. Measured on Rocky 10 (0.19.2): the ROCm build of llama.cpp b12977 loads against
EPEL's ROCm 7.2 with nothing missing.

`/gpu rocm` says whether ROCm is ready and what's missing: the runtime, permission to open
`/dev/kfd` (the `render` group on RHEL), and rocBLAS kernels for each card's chip. EPEL's
rocBLAS has kernels for gfx900, 906, 908, 90a, 942, 950, 1010, 1012, 1030, 1031, 1035,
1036, 1100–1103, 1150–1153, 1200 and 1201. A chip it lacks runs on its family's first
chip's kernels when `HSA_OVERRIDE_GFX_VERSION` says so (AMD's own workaround: 10.3.0 for
the RX 6600, 6500 and 6400); Phosphor sets it when it starts the engine, only when every
AMD card in the machine agrees on it, and never over a value you set yourself. The doctor
(`/why`) reports each of these too. A card switched off with `/gpu off` is hidden from
ROCm by its own id (`ROCR_VISIBLE_DEVICES`).

Vulkan needs none of this and runs on every AMD card from one small download, which is
why it stays the default until ROCm is installed. ROCm is usually ahead on reading long
prompts; generating text is close.

**NVIDIA and AMD in one machine:** the CUDA build sees only the NVIDIA cards and the ROCm
build only the AMD ones. The Vulkan build sees both and can split a model across them.

**CUDA builds are large** (about 600 MB with the CUDA runtime they need). The script
keeps only the build in use.

## Processors

| Processors | Year | Notes |
|---|---|---|
| AMD Zen 2: Ryzen 3000, Ryzen 4000/5000 APUs | 2019 | |
| AMD Zen 3 / 3+: Ryzen 5000, 6000, 7035 | 2020–22 | 5900X and 7735HS are in the lab |
| AMD Zen 4: Ryzen 7000, 7040, 8000G | 2022–24 | 8700G is in the lab |
| AMD Zen 5: Ryzen 9000, AI 300, AI Max | 2024–25 | AVX-512; 9900X is in the lab |
| Intel 10th gen (Comet Lake, Ice Lake) to Core Ultra 200 | 2019–25 | CPU only, no Intel graphics |

`hardware.py` names the generation from the CPU's family and model numbers (the STATS
page and `--check` show it). llama.cpp's release carries separate CPU libraries for
each instruction set (Zen 4, Alder Lake, Ice Lake...) and loads the best one for the
chip at run time. Strata itself needs AVX2, which every processor above has.

## What Phosphor reads from each

| | NVIDIA | AMD (amdgpu) | Intel (i915/xe) |
|---|---|---|---|
| name | nvidia-smi | the card's product name, or the distro's PCI id list | PCI id list |
| memory total / used | yes | VRAM, plus GTT (system RAM the GPU may use) | no |
| load | yes | `gpu_busy_percent` | no |
| temperature, power, power limit | yes (power often N/A on laptops) | hwmon | no |
| PCIe link now and maximum | yes | sysfs | sysfs |
| integrated? | no | worked out from memory sizes and the name | yes when there is no local memory |

**The PCIe link drops when a card idles**, often to Gen1, to save power. That is why
`/bench full` samples the link while the model works and records three things for each
card: the highest link seen during the run, the average generation over the run, and
the most the card and slot can do.

## The Intel gate

Intel graphics stay unsupported unless small models work on 12th and 13th gen
integrated graphics (UHD 770, Iris Xe). The test, on one machine of each generation:

1. `./install.sh --llama=vulkan`, then `/get qwen3-0.6b` and pick it.
2. `phosphor --check` lists a `Vulkan0` device for the Intel GPU.
3. A ten-question conversation with no crash and no garbled output.
4. `/bench full` finishes and reports at least 8 tokens per second generating.
5. `/testlog ok` (or `fail` with what went wrong) on each.

If both pass, Intel iGPUs get listed for the starter models only. Arc cards stay out of
scope for now.

## The test map

### Machines

| Machine | CPU | Graphics | RAM | What it proves |
|---|---|---|---|---|
| MSI A15 Thin (travel laptop) | Ryzen 7 7735HS, Zen 3+ | RTX 4060 Laptop, 8 GB | 32 GB DDR5 | the 8 GB card path (Strata's `--mtp off --context 8k`), laptop power reading N/A, 7–8B folder models fully on the card |
| Reference workstation: Rocky Linux 10.3 (RHEL 10 family), MSI MAG B550 Tomahawk | Ryzen 9 5900X, Zen 3 (12 cores) | RTX 4070 Ti SUPER 16 GB (PCIe 4.0 x16) + RTX 3050 6 GB (PCIe 3.0 x4, chipset slot), NVIDIA driver 620 | 128 GB DDR4 (125 GB usable) | two unequal cards: the fastest card first, `/gpu`, Whisper on the spare card, big MoE models split over both, the PCIe column (below), CH6 pictures |
| 8700G mini-ITX rig | Ryzen 7 8700G, Zen 4 | Radeon 780M (integrated) | | the AMD sysfs reader, integrated graphics, Vulkan on an APU, the starter models as the low-end proof of concept |
| 9900X rig | Ryzen 9 9900X, Zen 5 | RTX 4060 desktop | | AVX-512 and Zen 5 detection, CUDA on a desktop 4060 |

**The reference workstation's second card slot.** On the MSI MAG B550 Tomahawk the top full-length slot is
PCIe 4.0 x16 from the CPU, and the second is PCIe 3.0 x4 from the B550 chipset
(AnandTech's B550 overview). A card there should show `Gen3 x4` under load against
`Gen4 x16` for the top card. Loading a model to it takes longer and splitting one model
across both cards adds some traffic over the slower link. The `/bench full` numbers
should show it, which makes this machine the reference test for the PCIe column. Measured
on it (0.15.4, llama.cpp b12977): Qwen4-35B-A3B IQ4_NL split over both cards, all 42 layers
on the cards, 62 tok/s; Dolphin 3.0 8B Q4_K_M on the 4070 alone, about 117 tok/s.

**Not in the lab yet**, and needed for the 2019+ claim: an AMD discrete card (RX 6000 or
7000, or an R9700) for the amdgpu reader with real VRAM, ROCm on real hardware (0.19.2
tested the build, the runtime and every check on Rocky 10 without a card), and Vulkan
against ROCm; a 12th or 13th
gen Intel machine for the Intel gate; an RTX 20 or GTX 16 card for the oldest CUDA 13
generation.

### Distributions

| Distribution | Base | How Phosphor installs | What to watch |
|---|---|---|---|
| Rocky Linux 10.3 | RHEL 10 | dnf for missing tools | the reference: built for it |
| Fedora (current release) | | dnf | newer Python and Mesa than Rocky |
| Bazzite | Fedora Atomic (image-based) | everything in your home folder; a missing system tool needs `rpm-ostree install` and a reboot, or a Distrobox, and the installer says so | NVIDIA images ship the driver; check that Vulkan sees the card |
| CachyOS | Arch | pacman | the newest Python: PySide6, ctranslate2 (Whisper) and Piper need wheels for it. If one is missing, install python3.12 and run the installer again; it prefers 3.13 and 3.12 |
| Linux Mint 22 | Ubuntu 24.04 | apt (installs python3-venv when missing) | PipeWire 1.0's `pw-cat` has no `--raw`, so voice uses `parecord`/`paplay` (`pulseaudio-utils`); Qt on X11 (Cinnamon) needs `libxcb-cursor0`, which the installer adds; Vulkan loader is `libvulkan1` |
| Debian 12, Ubuntu 24.04 | | apt, as Mint | the same as Mint; Debian 12's KDE is Plasma 5. `install.sh` passes in a clean container (0.18.7) |
| Arch | | pacman | `pw-cat` is in `pipewire-audio`; Python is 3.14 and every wheel Phosphor needs exists for it. `install.sh` passes in a clean container (0.18.7) |

### The matrix

Fill a cell with the `/testlog` result: **ok**, **partial** (with a note) or **fail**.
`/testlog list` prints these rows from the test log, ready to paste.

| | Rocky 10.3 | Fedora | Bazzite | CachyOS | Mint 22 |
|---|---|---|---|---|---|
| A15 Thin (7735HS + 4060 Laptop) | not yet | not yet | not yet | not yet | not yet |
| Reference workstation (5900X + 4070 Ti SUPER + 3050) | partial: chat, two-card split, CH6 pictures (0.15.4), Whisper on the 3050 (0.16.1); offline packs not yet | not yet | not yet | not yet | not yet |
| 8700G (780M) | not yet | not yet | not yet | not yet | not yet |
| 9900X (+ 4060) | not yet | | | | |
| Intel 12th gen iGPU (gate) | | not yet | | | not yet |
| Intel 13th gen iGPU (gate) | | not yet | | | not yet |

Each cell runs `docs/TESTING.md`. Rocky on every machine comes first; the other
distributions can share one machine each to start (the laptop and the 8700G are the
easiest to reinstall).

**Reminders.** The STATS page (CH3) says "This version is not test-logged on this machine and OS yet"
until `/testlog` records a result for the running version, so every release and every new machine and
distribution reminds you by itself.
