# Phosphor

A retro voice front-end for the [Strata](https://github.com/Niko1221/Strata) local LLM engine. Strata's monitor runs in a real terminal drawn as a glowing CRT, with live CPU, RAM and GPU gauges underneath. Next to it is a comms panel. You talk, it works out when you've finished, Whisper writes down what you said, and the model answers. It can look things up on the web, Wikipedia or vatican.va when it needs to, and a free offline voice reads the answer to you while a green soundwave moves with it.

| CH1: Strata's monitor | CH2: the conversation as a terminal session |
|---|---|
| ![CH1](docs/screenshot.png) | ![CH2](docs/screenshot-chat.png) |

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

### Upgrading from 0.1

If you never edited `config.toml`, it's replaced with the new one and the old file is kept as `config.toml.v0.1.bak`. If you edited it, your file is kept. The installer then:

- switches off reading thoughts aloud
- adds `reasoning_effort = "low"`
- adds the `[tools]` section
- keeps a backup as `config.toml.bak`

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

The bottom line of CH2 is a **command line**. Type a question and press Enter, the same as the text box. It also supports:

- **Up / Down** to recall earlier questions
- **Esc** to clear the line
- **Ctrl+V** to paste
- **Ctrl+C** to hush the current answer

The right end of that line shows what the AI is doing (thinking…, searching…, speaking).

When you ask something, the CRT jumps to CH2 on its own (`ui.crt_follow`). Press Alt+1 to watch Strata's tok/s while it answers. The teletype speeds up when the model gets ahead of it, so it never lags behind the voice.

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
| **⌬ MODEL** | Switch models: Strata, anything in your LM Studio library, or your own profiles (see below) |
| SPEAK / WEB / BARGE-IN | Voice output, web lookups, interrupting by talking |

The lamps follow each turn: LISTEN → HEAR → STT → THINK → WEB → SPEAK. **MIC** is your microphone and **VOICE** is the model's voice as it speaks.

Only the **answer** is spoken. The model's reasoning shows in grey in the transcript but isn't read aloud. If you want it read too, set `speak_thoughts = true`.

Thinking gets its own token budget on top of the answer's (`max_tokens`). Qwen can still think until the budget runs out, and before 0.2.2 that meant no answer at all. Now Phosphor notices, says so in the transcript, and asks again with thinking off, so you always get an answer.

Each request includes today's date. Without it, the model assumed it was still 2024 and insisted Pope Leo XIV didn't exist. Phosphor also keeps the findings from your most recent lookup, so "read me what you found" works on the next turn.

## Other models (LM Studio and friends)

Strata runs one model family. **⌬ MODEL** opens a list with:

- **[STRATA]**: the default, set up by `[strata]` in config.toml
- **[LM STUDIO]**: every chat model in your LM Studio library. Phosphor asks LM Studio's `lms` command, or scans `~/.lmstudio/models` (and a moved downloads folder) for `.gguf` files if `lms` isn't installed. Vision projectors, embedding models and extra file shards are skipped. **★** marks names that look uncensored (abliterated, Dolphin, Josiefied, Lexi, uncensored…). That is only a guess from the file name.
- **[SAVED]** and **[CONFIG]**: your own profiles

For each model you pick a **personality** (*assistant* is short and factual; *creative* runs looser at temperature 1.0 and is told that strong language and insults are fine when you ask for them), a temperature, and whether it may search the web. **★ SAVE PROFILE** keeps those settings for that model.

When you pick an LM Studio model, Phosphor:

1. stops Strata first if it's running, so the GPU memory is free (you can untick that)
2. starts LM Studio's server (`lms server start`) if it isn't up
3. loads the model (`lms load`) unless it's already loaded
4. clears the conversation, so the new model doesn't inherit the last one's replies

Without `lms`, start the server in LM Studio's Developer tab and load the model there (or turn on just-in-time loading). Running `~/.lmstudio/bin/lms bootstrap` once puts `lms` on your PATH. Phosphor remembers your last model and selects it at startup, but doesn't start or load anything until you press MODEL and pick it.

Things to know:

- **Uncensored comes from the model, not from Phosphor.** An abliterated model answers what Qwen refused. Phosphor adds no filter of its own, and the *creative* prompt only stops the model from softening language you asked for.
- **Web search is off by default for LM Studio models.** Small models often fumble tool calls. If the server rejects tools, Phosphor turns them off and keeps going.
- **THINK shows n/a** for these models. Reasoning switches are only sent to Strata, or to profiles with `reasoning = true`.
- **Speed on 8 GB.** A 7–8B model at Q4 (about 5 GB) fits entirely in the laptop's VRAM, usually beating Strata's 35B in tokens per second. It is noticeably less knowledgeable.
- Any OpenAI-compatible server works through a `[[profiles]]` entry: llama.cpp's `llama-server`, Ollama on port 11434, or LM Studio on another machine on your tailnet. See the end of `config.example.toml`.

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

Tested in a Linux sandbox (`python -m pytest`, 98 tests, plus offscreen screenshots):

- turn detection on synthetic speech, pauses, blips and over-long speech
- the streaming client against a mock Strata, for both reasoning formats and both tool-call formats (native `tool_calls` and raw `<tool_call>` text), cancelling, and a server that refuses tools
- the full loop: tool call → lookup → result back to the model → spoken answer, with thoughts never spoken and history kept to plain Q&A
- the web tools against mock DuckDuckGo (both page layouts), Wikipedia and vatican.va pages. That covers Windows-1252 encoding, English-only filtering, passage picking, captcha/refusal handling, and blocking of local addresses and redirects.
- hardware parsing for the Ryzen 9 9900X, Ryzen 9 5900X, Ryzen 7 7735HS, RTX 4060 (laptop and desktop) and RTX 4070 Ti Super + 4060. Covers the per-machine Strata command and where Whisper goes.
- the MODEL picker: finding LM Studio models on disk (skipping vision projectors and extra shards, following a moved downloads folder), reading a stand-in `lms ls --json`, starting and loading through a stand-in `lms`, saved profiles, the last model coming back at startup, and a full switch in the GUI where the next question goes to the second server with the new temperature, prompt and no reasoning switches
- the CRT terminal and both channels (word-wrapping that never splits a streamed word, the teletype pacing, the CH2 prompt and its keys, re-layout on resize), the voice display timing, the audio plumbing (with stand-in commands), and the installer in throwaway home folders (fresh install, plus upgrades over untouched and edited 0.1 configs)

**Not tested**, because the sandbox has no sound hardware, GPU or real web access:

- real DuckDuckGo, Wikipedia and vatican.va responses
- Strata's real tool calling with Qwen3.6
- the real LM Studio and its `lms` command (the JSON field names and the `--yes` flag come from LM Studio's docs, not a live run)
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
