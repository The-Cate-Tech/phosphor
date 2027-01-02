# Models

Getting models, running them, and finding out why one is as fast as it is. Back to the [README](../README.md).

## Your models folder (start here)

A model is one `.gguf` file. Phosphor runs every `.gguf` in `~/Phosphor/models` (and in folders below it) with llama.cpp's `llama-server` on a local port (8083), and stops it again when you switch away or quit. No other app is needed. Three ways to fill the folder, all shown in the MODEL window when it is empty:

1. **⇩ GET STARTER** (or `/get`): a small free model picked for this machine, downloaded from the publisher's Hugging Face page.
2. **⇄ IMPORT** (or `/import`): the models you already have in LM Studio or Alpaca (below).
3. **▤ OPEN FOLDER**: drop any `.gguf` you downloaded in (or onto Phosphor's window). It shows up by itself once it has finished copying. On Hugging Face, search for a model's name plus "GGUF"; pick a file a little smaller than your graphics memory. `~/Phosphor/models/README.txt` says the same, for whoever opens the folder first.

**The MODEL window** opens on the **PHOSPHOR** tab: your folder's models, run by Phosphor itself. **LM STUDIO** and **STRATA** tabs appear only when you have them; **ALL** shows everything. `/engines phosphor` (or `[models] sources` in config.toml) hides the others entirely. Phosphor remembers the last model; a folder model loads by itself when Phosphor opens (`[llamacpp] autostart`), while LM Studio and Strata wait for you, since they are other programs. A fresh install with no model shows the guide on the boot screen and in `/start`.

**+ ADD FOLDER** (or `/folder add ~/Downloads`) adds more folders; `[models] folders` in config.toml does the same.

Each file's header is read when the folder is scanned, so the list shows what is really inside: the architecture, layers, how many experts a mixture of experts has and how many fire per token, the trained context, the quantization. Split models (`-00001-of-00003.gguf`) are listed once, with all their parts counted.

For a folder model the MODEL window has three more settings, also on CH2:

- **Run on** (`/gpu`): auto (the fastest card alone when the model fits there; when it doesn't, a second card that is about as fast, alone, if the model fits that one; otherwise every card, fastest first), one card, all cards split by layers, or the CPU only. Phosphor matches your choice to llama.cpp's own device names (`CUDA1`, `Vulkan0`) by name and memory when it starts the server, and says which card it chose. A card switched off with `/gpu off n` is never used, whatever is picked.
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
