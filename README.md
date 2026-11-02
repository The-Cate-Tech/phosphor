# Phosphor

A retro voice front-end for the [Strata](https://github.com/Niko1221/Strata) local LLM engine. Strata's monitor runs in a real terminal drawn as a glowing CRT, with live CPU, RAM and GPU gauges underneath. Next to it is a comms panel. You talk, it works out when you've finished, Whisper writes down what you said, and the model answers. It can look things up on the web, Wikipedia or vatican.va when it needs to, and a free offline voice reads the answer to you while a green soundwave moves with it.

It's also built to pull newcomers in: the chat screen is a real command line with `/commands` and Tab completion, a built-in glossary explains the jargon, `/fit` tells you which models your GPU can run and how fast, `/bench` measures them, and `/read` lets a model read your own files without them leaving the machine.

| CH1: Strata's monitor | CH2: the conversation as a terminal session |
|---|---|
| ![CH1](docs/screenshot.png) | ![CH2](docs/screenshot-chat.png) |
| **Commands on CH2** (`/fit` shown) | **The MODEL picker** explains each model |
| ![commands](docs/screenshot-commands.png) | ![picker](docs/screenshot-picker.png) |

## Install

```bash
tar xzf phosphor.tar.gz && cd phosphor && ./install.sh
```

The installer works in your home folder, with no root needed. It:

- finds Python 3.11 or newer
- creates a private environment in `~/.local/share/phosphor/venv`
- writes the `phosphor` launcher in `~/.local/bin`
- downloads the Piper voice and Whisper `small.en` (once)
- adds **Phosphor** to your app menu with its icon. Right-click it for **Start with Strata**.
- finishes with `phosphor --check`

It asks for sudo only if no mic or speaker tool is found. Then it installs PipeWire's tools with dnf, apt, pacman or zypper. Running it again upgrades in place and keeps your settings.

Options:

- `./install.sh --gpu-whisper` adds the CUDA libraries (about 1.5 GB) so Whisper can run on a spare NVIDIA card. Only worth it on two-GPU machines (see below).
- `PHOSPHOR_SKIP_DOWNLOADS=1 ./install.sh` skips the voice and Whisper downloads.

### Upgrading

If you never edited `config.toml`, it's replaced with the new one and the old file is kept as `config.toml.old.bak`. If you edited it, your file is kept (backup: `config.toml.bak`) and the installer only adds what is new, such as the `[lmstudio]` section. Anything missing from your file uses its default.

## Machines

`phosphor --check` shows everything it detected and the exact Strata command it will run.

| Hardware | What Phosphor does |
|---|---|
| **Any Ryzen** (or other x86-64 with AVX2) | Whisper uses every physical core between turns. Piper is limited to 2 threads so it doesn't slow Strata while it talks. The CPU temperature comes from the Ryzen sensor (`k10temp` Tctl). |
| **AVX-512 Ryzen** (Zen 4 / Zen 5, e.g. 9900X) | Shown in the readout. Whisper's CPU engine uses it automatically. |
| **NVIDIA card under 12 GB** (4060 laptop or desktop) | LAUNCH uses the laptop-proven flags: `--mtp off --context 8k`. |
| **NVIDIA card 12 GB or more** (4070 Ti Super) | LAUNCH lets Strata pick context and keep its draft layer, which Strata measures as faster. |
| **Two NVIDIA cards** (4070 Ti Super + 4060) | With `--gpu-whisper`, Whisper moves to whichever card Strata isn't using, if it has 3 GB free. |
| **No NVIDIA card** | Everything still works. Gauges show CPU and RAM only. |
| **RAM** | LAUNCH caps Strata at total RAM minus 4 GB, so a model that doesn't fit gets stopped instead of freezing the desktop. |

Gauges show load, VRAM, temperature and power for every NVIDIA card. On laptops, power often reads N/A from the driver.

Strata itself needs NVIDIA driver 580+ for its CUDA 13 build. `--check` warns if the driver is older.

## The two CRT channels

The monitor has two channels. Switch with the **CH1 / CH2** buttons on the bezel or **Alt+1 / Alt+2**. A blinking amber light on the bezel means the hidden channel has something new.

- **CH1 STRATA** is a real terminal running Strata's monitor, or a bash prompt from **$ SHELL**. Click it and type; your keys go straight to the program.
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

When you ask something, the CRT jumps to CH2 on its own (`ui.crt_follow`). Press Alt+1 to watch Strata's tok/s while it answers. The teletype speeds up when the model gets ahead of it, so it never lags behind the voice.

## Commands, and learning as you go

Type these on CH2 (or in the text box). Tab completes them.

| Command | What it does |
|---|---|
| `/help`, `/tour` | the command list; the two-minute welcome (shown once on the first run) |
| `/model [n or name]` | lists Strata and your LM Studio models with fit badges, or switches to one |
| `/persona [name]` | swaps the personality and keeps the conversation: *plain* (no hidden instructions at all), *assistant*, *creative*, *teacher* (one idea at a time, checks you followed), *coach* (a Linux terminal coach for bash on Rocky) |
| `/temp`, `/think`, `/web` | temperature, Strata's thinking, web lookups, each with a one-line explanation |
| `/read FILE` | gives the model a text, Markdown, code, PDF (needs `pdftotext` from `poppler-utils`), Word `.docx` or LibreOffice `.odt` file. It goes with your next question and never leaves the machine. Dropping a file on the window does the same. Long files are cut to fit the model's context. |
| `/fit [name]` | which of your models fit in graphics memory, and roughly how fast they'll run (below) |
| `/bench`, `/bench list` | measures the current model (same prompt, temperature 0, thinking off where it can be, so runs compare) and keeps a speed board of your models in `~/.local/share/phosphor/bench.csv` |
| `/decode [name]` | explains a model name: `Qwen3.6-35B-A3B-UD-Q4_K_XL` is Qwen 3.6, 35 billion parameters with 3 billion active per token, 4-bit Unsloth Dynamic quantization… |
| `/explain [term]` | an offline glossary of 26 terms: token, context, quantization, MoE, VRAM, offload, temperature, top-p, KV cache, abliterated and more |
| `/system` | shows the hidden instructions the model gets before your first message |
| `/stats` | this session: questions, average speed, tokens, lookups, how full the context is |
| `/save` | the conversation as Markdown in `~/Documents/Phosphor/` |
| `/copy [all, screen, raw]` | copies the last answer, the whole conversation, everything on the CRT channel, or the last exchange raw |
| `/raw [n]` | shows what was really sent and streamed in the last (or nth last) exchange |
| `/tokens` | the last reply in alternating colours, one colour change per streamed token |
| `/forget`, `/clear` | clear the model's memory; clear the screen |

Each answer's stats line now shows how full the context is (`ctx 1.2K/8.0K`), and so does the status bar. It turns amber near the limit, which is when a long chat starts forgetting its beginning.

**How `/fit` estimates.** A model needs about its file size in memory, plus room for the conversation (the KV cache, about 0.015 GB per thousand tokens per billion parameters) and half a gigabyte of working space. Speed is mostly memory bandwidth: every token reads the active weights once, so tok/s ≈ 0.7 × the card's bandwidth ÷ the bytes read. Phosphor knows the bandwidth of the RTX 30, 40 and 50 series (laptop and desktop). These are rules of thumb, labelled as such. On the laptop's RTX 4060 an 8B model at Q4 comes out at about 37 tok/s, and a 12B spills into RAM at about 10.

## Using it

| Control | What it does |
|---|---|
| **▶ LAUNCH STRATA** | Starts Strata in the CRT with the command built for this machine. Click the screen to type into it. |
| **$ SHELL** | A normal bash prompt in the CRT |
| **■ STOP STRATA** | `strata launch --stop` |
| **◎ VOICE** | Hands-free mode. It listens, ends your turn after a pause, answers, then listens again. |
| **● HOLD TO TALK** / hold **F9** | Push-to-talk |
| **✕ HUSH** | Cuts off the answer, including generation, lookups and speech |
| **◐ THINK** | How long the model reasons before answering: none, low, medium, high. Default is *none*, which answers right away and is best for voice. Strata's own default is *high*. |
| **⟲ FORGET** | Clears conversation memory |
| **⌬ MODEL** | Switch models: Strata, anything in your LM Studio library, or your own profiles (see below). LAUNCH STRATA also switches back to Strata. |
| SPEAK / WEB / BARGE-IN | Voice output, web lookups, interrupting by talking |

The lamps follow each turn: LISTEN → HEAR → STT → THINK → WEB → SPEAK. **MIC** is your microphone and **VOICE** is the model's voice as it speaks.

Only the **answer** is spoken. The model's reasoning shows in grey in the transcript but isn't read aloud. If you want it read too, set `speak_thoughts = true`.

Thinking gets its own token budget on top of the answer's (`max_tokens`). Qwen can still think until the budget runs out, and before 0.2.2 that meant no answer at all. Now Phosphor notices, says so in the transcript, and asks again with thinking off, so you always get an answer.

Requests with instructions (any personality but *plain*, or when WEB is on) include today's date as a plain fact. Without it, Strata's model assumed it was still 2024 and insisted Pope Leo XIV didn't exist. Phosphor also keeps the findings from your most recent lookup, so "read me what you found" works on the next turn.

## Other models (LM Studio and friends)

Strata runs one model family. **⌬ MODEL** (or `/model`) opens a list with:

- **[STRATA]**: the default, set up by `[strata]` in config.toml
- **[LM STUDIO]**: every chat model in your LM Studio library. Phosphor asks LM Studio's server API (`/api/v1/models`) when the server is running, which also says what's loaded. Otherwise it uses the `lms ls` command, or scans `~/.lmstudio/models` (and a moved downloads folder) for `.gguf` files. Vision projectors, embedding models and extra file shards are skipped. **★** marks names that look uncensored (abliterated, Dolphin, Josiefied, Lexi, uncensored…). That is only a guess from the file name.
- **[SAVED]** and **[CONFIG]**: your own profiles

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

## Web lookups

The model decides when it needs to look something up, using Strata's tool calling:

| Tool | Source | Used for |
|---|---|---|
| `web_search` | DuckDuckGo | current events, anything that may have changed |
| `wikipedia` | English Wikipedia | background facts |
| `vatican_documents` | vatican.va, English pages only | encyclicals, the Catechism, council documents. Returns the best matches and the most relevant passages. |
| `read_page` | any public link | opening a result |

While a lookup runs, the WEB lamp lights and it says "Searching the web.", "Checking Wikipedia." and so on.

**What leaves your machine:** only those queries, to DuckDuckGo, Wikipedia and vatican.va. Every query is printed in the transcript (`WEB › …`). Untick **WEB**, or set `tools.enabled = false`, and nothing leaves the machine.

Safety limits:

- read-only GET requests
- 12-second timeouts and a size cap
- it refuses your own machine and home network, including through redirects (127.x, 192.168.x, 10.x and so on)
- results are trimmed hard, because Strata re-reads the whole prompt every turn

Web pages can contain text aimed at manipulating AI. Since these tools can only read, the worst case is a misleading answer, so treat web answers like any web source.

DuckDuckGo has no official API. Phosphor reads its plain HTML page, so DuckDuckGo may sometimes refuse automated requests. When that happens the transcript says so, and the model answers without it. The Vatican search runs through DuckDuckGo with `site:vatican.va`.

## How "done speaking" works

Phosphor reads your mic in 30 ms slices and learns how loud the room is while you're quiet:

- **Your turn starts** when sound stays well above the room level (`sensitivity`) for about 90 ms.
- **Your turn ends** after `end_silence_ms` of quiet (900 ms by default).
- **Too short:** anything shorter than `min_speech_ms` is ignored.

If it cuts you off, raise `end_silence_ms` to 1200–1500. If it triggers on background noise, raise `sensitivity`.

The mic is ignored while the AI is thinking, searching or talking, so it can't hear itself. **BARGE-IN** lets you interrupt by talking. Use headphones for that.

## Config

`~/.config/phosphor/config.toml`. Every option is commented in `config.example.toml`. Most settings say `auto` and adapt to the machine. `phosphor --check` shows what each one became.

Other Piper voices: `phosphor --get-voice en_GB-alan-medium`, then set `tts.piper_voice` to the new `.onnx` file in `~/.local/share/phosphor/voices/`.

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

Tested in a Linux sandbox (`python -m pytest`, 182 tests, plus offscreen screenshots and CPU measurements):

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

**Not tested**, because the sandbox has no sound hardware, GPU or real web access:

- real DuckDuckGo, Wikipedia and vatican.va responses
- Strata's real tool calling with Qwen3.6
- the real LM Studio. The API calls follow LM Studio's documentation, but haven't been run against the app itself. If loading fails, the transcript shows LM Studio's own error message.
- PDF reading with a real `pdftotext`
- Whisper on a GPU
- the real hardware gauges on your machines

The first run on each machine is the real test. `phosphor --check` is the place to start.

## Credits and licenses

- [PySide6](https://pypi.org/project/PySide6/) (LGPL-3.0)
- [pyte](https://github.com/selectel/pyte) (LGPL-3.0)
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (MIT), which runs OpenAI Whisper models (MIT)
- [Piper](https://github.com/OHF-Voice/piper1-gpl) (GPL-3.0). Each Piper voice has its own license on its model card.
- [Strata](https://github.com/Niko1221/Strata) (MIT) is a separate project. Phosphor talks only to its local API.

Search results come from DuckDuckGo, Wikipedia (CC BY-SA) and vatican.va. Their content belongs to them.
