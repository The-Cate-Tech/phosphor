# Using Phosphor

The channels, the commands, the looks, the voices and the phone. Back to the [README](../README.md).

## What it does

**Local AI you can talk to, on your own computer.** Drop any `.gguf` model in `~/Phosphor/models` and Phosphor runs it itself with llama.cpp: no account, no cloud, no other app needed. Talk or type; Whisper writes down what you said, the model answers, and a natural-sounding offline voice (Kokoro, Apache-2.0) reads the answer back. When it needs to, it looks things up on the web (through your own SearXNG if you have one), Wikipedia or vatican.va. It can also drive the [Strata](https://github.com/Niko1221/Strata) engine or your LM Studio library.

- **Chat and voice**, with the model's thinking shown apart from its answer, and a thinking level you choose.
- **Pictures and short videos** from picture models in your own folder (Z-Image, Qwen Image, Wan 2.2), using stable-diffusion.cpp.
- **Characters and stories**: role-play, co-writing and screenplays, saved as Markdown or Fountain.
- **A cast to talk to**: CH8 has twelve characters with little moving faces (a dog, an owl, a sea captain, a monk who keeps bees…). Pick one and chat; it's your own model in their voice.
- **The other Phosphor apps**: link Phosphor Doctor, Rewind, Disk, Shield, Share or Search and ask "what's wrong with my PC?". An app never changes or sends anything without your yes in its own window.
- **Your own files**: `/read` lets a model read them without them leaving the machine.
- **Knowing your hardware**: `/fit` says which models your graphics card can run and how fast, `/bench` measures them, `/doctor` says why a model is as fast as it is and what would help, and `/compare` puts two models' answers side by side.
- **Your phone**: [Phosphor Link](https://github.com/The-Cate-Tech/phosphor-link) chats with these models from anywhere on your Tailscale network; [Phosphor U](https://github.com/The-Cate-Tech/phosphor-u) runs small models on the phone itself.

## The two views

**Built for newcomers.** `/start` walks a first-timer from nothing to a running, measured model in seven small steps. `/import` brings over the models LM Studio or Alpaca already have, `/get` fetches a starter model that suits the machine (integrated graphics included), and a built-in glossary explains the jargon.

**And for people who want to see underneath.** The full panel is an instrument panel styled after a CRT terminal, Phosphor's signature look: **CH2** is the conversation as a command line, with `/commands` and Tab completion (Phosphor opens here); **CH1** is the engine at work; **CH3 STATS** shows speed, memory, power and every card's PCIe link; **CH4 EXPERTS** shows where a model's experts live and what each costs per token; **CH5 VRAM** shows every megabyte of graphics memory and who holds it; **CH6 PICTURES** draws; **CH7 MANUAL** explains everything, the other Phosphor apps included; **CH8 CAST** is the characters. Live CPU, RAM and GPU gauges sit underneath.

**Two ways to use it.** Start simple, and open the full panel whenever you want to see what is going on underneath. Switching never unloads the model or loses the conversation.

| **Simple view**: a plain chat window, with a mic, pictures and settings | **Full instrument panel**: channels, gauges, experts, memory, benchmarks |
|---|---|
| ![Simple view](screenshot-simple-modern.png) | ![Full panel](screenshot-chat-modern.png) |

The welcome screen asks which you want ("Just chat" is picked to start with). Later, **⚙ → Open the full panel** in the Simple view, or **▭ SIMPLE VIEW** under SYSTEM in the panel, switches. The view is separate from the look: every look (CRT, MODERN, GLASS, SYNTHWAVE) works in both, and the Simple view uses its colours and font without the scanlines and glow.

| CH2: the conversation as a terminal session (Phosphor opens here) | CH1: the engine at work (llama-server loading a model) |
|---|---|
| ![CH2](screenshot-chat.png) | ![CH1](screenshot.png) |
| **`/doctor` on CH2**: why it is this fast | **The MODEL window**: your folder first, other engines on tabs |
| ![commands](screenshot-commands.png) | ![picker](screenshot-picker.png) |
| **CH3: stats and benchmarks** | **CH4: where the experts live** |
| ![stats](screenshot-stats.png) | ![experts](screenshot-experts.png) |

*All of these were captured in the test setup, which has no GPU: the readings are stand-ins shaped like a Ryzen 9 5900X with an RTX 4070 Ti Super and an RTX 4060 running a 30B mixture of experts. Your own numbers will differ.*

## The eight CRT channels

Switch with the buttons on the bezel or **Alt+1** to **Alt+8**. A blinking amber light on the bezel means a hidden channel has something new.

- **CH1 ENGINE** shows the engine at work: llama-server's log while Phosphor loads a model from your folder, Strata's monitor when you pick Strata under MODEL, or a bash prompt from **$ SHELL**. Click it and type; your keys go straight to the program.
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

- **CH3 STATS** is the machine at a glance, redrawn every two seconds while it shows: CPU and its generation, RAM, the distribution, each GPU with its PCIe link (now and at most), live load, memory, temperature and power, the model and engine in use, the last answer's numbers (generation and reading speed, exact token counts from Phosphor's own engine), the session, the benchmark table for this machine and the last benchmark in full.
- **CH4 EXPERTS** shows where the current model's bytes live (below).
- **CH5 VRAM** (`/vram`) is a task manager for graphics memory (below).
- **CH6 PICTURES** (▣ PICTURES / VIDEO) draws with a picture or video model from your folder, and shows what you made inside the glass, videos playing (below).
- **CH7 MANUAL** (`/manual`) is the manual, and after it the guide of every other Phosphor app installed on this PC.
- **CH8 CAST** (`/cast`) is twelve characters to pick and talk to (below).

The pages are text: select and copy them like anything else, or `/copy stats`. Nothing on them runs while they are hidden. PgUp/PgDn scroll a long page, R redraws.

When you ask something, the CRT jumps to CH2 on its own (`ui.crt_follow`). Press Alt+1 to watch Strata's tok/s while it answers. The teletype speeds up when the model gets ahead of it, so it never lags behind the voice.

## Commands, and learning as you go

Type these on CH2 (or in the text box). Tab completes them.

| Command | What it does |
|---|---|
| `/help`, `/tour` | the command list; the two-minute explanation of the parts |
| `/start [reset, off]` | the guided first run (shown on the first start): get a model, load it, ask it, look at CH3 and CH4, benchmark it, ask the doctor. Phosphor notices each step as you do it and says what is next |
| `/model [n or name]` | lists your folder models first, then LM Studio's and Strata, with fit badges, or switches to one |
| `/import [move, link, copy, undo]` | finds the models LM Studio and Alpaca have; with a mode, brings them into your folder (below) |
| `/engines [names]` | which engines MODEL shows: `/engines phosphor` for only your own folder, `/engines all` for everything |
| `/doctor` | why the model runs as fast as it does, and what would help, with rough numbers (below) |
| `/compare 1 2 [-- question]` | the same question to two (or three) models, speeds and answers side by side (below) |
| `/card` | a 1200×630 picture of your last benchmark, saved to `~/Pictures/Phosphor` and put on the clipboard |
| `/character [name\|off\|list]` | role-play, co-writing and screenwriting with a character card (no name: the library) |
| `/story save\|load\|remember` | the whole story as one Markdown file; continue one; have the model update the story so far |
| `/persona [name]` | swaps the personality and keeps the conversation: *plain* (no hidden instructions at all), *assistant*, *creative*, *teacher* (one idea at a time, checks you followed), *coach* (a Linux terminal coach for bash on Rocky) |
| `/temp`, `/think`, `/web` | temperature, Strata's thinking, web lookups, each with a one-line explanation |
| `/net [watch, stop]` | what Phosphor and the programs it started are connected to right now, read from `/proc` (nothing sent); `watch` notes each new connection, `stop` sums it up |
| `/read FILE` | gives the model a text, Markdown, code, PDF (needs `pdftotext` from `poppler-utils`), Word `.docx` or LibreOffice `.odt` file. It goes with your next question and never leaves the machine. Dropping a file on the window does the same. Long files are cut to fit the model's context. |
| `/fit [name]` | which of your models fit in graphics memory, and roughly how fast they'll run (below) |
| `/bench`, `/bench full`, `/bench list` | measures the current model (below) and keeps a speed board of your models in `~/.local/share/phosphor/bench.csv` |
| `/gpu [n, all, cpu]` | lists your graphics cards with their PCIe links and what llama.cpp sees, or moves a folder model to another card |
| `/gpu off n`, `/gpu on n` | switches a card off for Phosphor: its own engine, Strata and Whisper leave it alone (a slow second card, say) until you switch it back on |
| `/mtp [on, off, 1-4]` | multi-token prediction: a model with MTP heads drafts its next tokens and checks them in one pass, often 25-65% faster; for Strata, its own `--mtp` switch |
| `/font [screen, ui] name`, `/font size n` | the screen's font and the interface's, chosen separately; `/font` lists them |
| `/context [n]`, `/moe [n, all]` | context size, and how many layers keep their experts in system RAM, for a folder model |
| `/folder [add, remove, open, scan]` | your models folders and what is in them |
| `/welcome` | the first-start screen again: where your models are, and (AppImage) the app menu |
| `/menu [add, remove]` | the AppImage's menu entry and `phosphor` command: what is there and whose, add them, take them out |
| `/get [name]` | a small starter model, downloaded into your folder |
| `/experts [on, off]` | shows CH4, or switches the experts tracking off |
| `/testlog [ok, partial, fail, list]` | records that this version works (or not) on this machine and distribution |
| `/decode [name]` | explains a model name: `Qwen3.6-35B-A3B-UD-Q4_K_XL` is Qwen 3.6, 35 billion parameters with 3 billion active per token, 4-bit Unsloth Dynamic quantization… |
| `/explain [term]` | an offline glossary of 31 terms: token, context, quantization, MoE, VRAM, offload, PCIe, bandwidth, CUDA/ROCm/Vulkan, prompt processing, integrated graphics, abliterated and more |
| `/system` | shows the hidden instructions the model gets before your first message |
| `/stats` | this session: questions, average speed, tokens, lookups, how full the context is |
| `/save` | the conversation as Markdown in `~/Documents/Phosphor/` |
| `/copy [all, screen, raw, log, stats]` | copies the last answer, the whole conversation, everything on the CRT channel, the last exchange raw, llama-server's command line and log, or the STATS page as text |
| `/raw [n]` | shows what was really sent and streamed in the last (or nth last) exchange |
| `/tokens` | the last reply in alternating colours, one colour change per streamed token |
| `/forget`, `/clear` | clear the model's memory; clear the screen |

Each answer's stats line now shows how full the context is (`ctx 1.2K/8.0K`), and so does the status bar. It turns amber near the limit, which is when a long chat starts forgetting its beginning.

**How `/fit` estimates.** A model needs about its file size in memory, plus room for the conversation (the KV cache, about 0.015 GB per thousand tokens per billion parameters) and half a gigabyte of working space. Speed is mostly memory bandwidth: every token reads the active weights once, so tok/s ≈ 0.7 × the card's bandwidth ÷ the bytes read. Phosphor knows the bandwidth of the RTX 20, 30, 40 and 50 series (laptop and desktop), the GTX 16 series, NVIDIA's workstation cards (RTX A, RTX Ada and RTX PRO Blackwell), Radeon RX 5000 to 9000 and the Radeon AI PRO R9700, and the common Ryzen integrated graphics. These are rules of thumb, labelled as such. On the laptop's RTX 4060 an 8B model at Q4 comes out at about 37 tok/s, and a 12B spills into RAM at about 10.

## Using it

The buttons are grouped by job, top to bottom:

| Group | Control | What it does |
|---|---|---|
| **TALK** | **◎ VOICE** | Hands-free mode. It listens, ends your turn after a pause, answers, then listens again. |
| | **● TALK [F9]** / hold **F9** | Push-to-talk: hold it while you speak |
| | **✕ HUSH** | Cuts off the answer (generation, lookups, speech) and stops a picture being drawn |
| | SPEAK / BARGE-IN | Read answers aloud; interrupt the AI by talking over it |
| | **◐ THINK** | How long the model reasons before answering: none, low, medium, high. Default is *none*, which answers right away and is best for voice. Strata's own default is *high*. |
| | **⟲ FORGET** | Clears conversation memory |
| **MODEL** | **⌬ MODEL** | Switch models. The LLAMA.CPP tab is your models folder; LM Studio and Strata get their own tabs when installed. Picking Strata starts it in the CRT (CH1). A picture model opens in CH6. GET STARTER and IMPORT are here too (below). |
| | **⏏ UNLOAD** / **↻ RELOAD** | Takes the model out of memory, so its graphics memory and RAM are free for a game, Resolve or another program, and brings it back. Also `/unload`, `/reload`, and `POST /v1/models/unload` over Phosphor Link. |
| | **GPU ● RTX 4070 Ti SUPER 16G ○ RTX 3050 8G** | One button per graphics card. Lit (●) means Phosphor may use it; click to switch a card off (○) or on for Phosphor's engine, Strata, Whisper and the picture engine. The model reloads on the cards that are on. Same as `/gpu off N`. |
| | **⚙ ENGINE** | Phosphor's llama.cpp builds: update, switch, keep copies (`/llama`) |
| | **▶ BENCH** | Measure the loaded model (`/bench`) |
| | **⤓ STATS IMAGE** | Your last benchmark as a picture to share (below) |
| **MAKE** | **▣ PICTURES / VIDEO** | CH6: draw with a picture model, browse what you made |
| | **⚒ TOOLS** | What the model may use: AUTO, ON or OFF per tool |
| **SYSTEM** | **◑ LOOK** | CRT, MODERN, GLASS, SYNTHWAVE |
| | **Aa FONT** | The screen's font, the buttons' font, and the size (`/font`) |
| | **$ SHELL** | A normal bash prompt in the CRT |
| | **⚑ BUG REPORT** | Something went wrong? Saves a report to `~/Phosphor/bug-reports` and copies it, for you to pass on. Phosphor sends it nowhere (below). Also `/bug what happened`. |

Above the groups: CHAT · WRITE · CODE · STUDY · STORY, the job at hand (instructions, temperature, length and thinking in one press).

### When something goes wrong: `/bug`

**⚑ BUG REPORT** (or `/bug the engine window froze when I pressed USE`) writes one text file to `~/Phosphor/bug-reports` and copies it to the clipboard. **Phosphor sends it nowhere**: you paste it or attach it yourself, to whoever is helping. `/bug open` shows the folder.

What is in it: Phosphor's version and how it was installed, your hardware, the engine and model, your settings, every time the window stopped responding for a second or more (with the exact line of code it was stuck on), errors nothing caught, Phosphor's own messages and command names, and the last lines of the engine's log.

What is never in it: your conversation. No question, no answer, nothing you dictated. Where one of Phosphor's own messages repeats words you typed (a personality's name, a picture's description), they are struck out as `[your words]`. Your home folder, user name, computer name, other accounts' folder names, the addresses of other computers and anything shaped like a key are removed too. Read it before you share it all the same.

Freezes and crashes are written to `stalls.log` and `crashes.log` in `~/.local/share/phosphor` the moment they happen, so a freeze you had to end by force is still there for the next `/bug`.

On a short screen (a 1080p laptop at 125% or 150%, or 1366×768) the scopes and the transcript give way first; buttons keep their size and shorten their labels ("◑ LOOK: SYNTHWAVE" becomes "◑ SYNTHWAVE") rather than being cut off, and on a screen shorter still the panel scrolls.

The lamps follow each turn: LISTEN → HEAR → STT → THINK → WEB → SPEAK. **MIC** is your microphone and **VOICE** is the model's voice as it speaks.

Only the **answer** is spoken. The model's reasoning shows in grey in the transcript but isn't read aloud. If you want it read too, set `speak_thoughts = true`.

Thinking gets its own token budget on top of the answer's (`max_tokens`). Qwen can still think until the budget runs out, and before 0.2.2 that meant no answer at all. Now Phosphor notices, says so in the transcript, and asks again with thinking off, so you always get an answer.

Requests with instructions (any personality but *plain*, or when tools are offered) include today's date as a plain fact. Without it, Strata's model assumed it was still 2024 and insisted Pope Leo XIV didn't exist. Phosphor also keeps the findings from your most recent lookup, so "read me what you found" works on the next turn.

## Looks: CRT, MODERN, GLASS, SYNTHWAVE

The **LOOK** button (beside BARGE-IN) steps through four looks, live; `/theme` lists them and `/theme modern` picks one. Your choice is remembered. A new install starts in **MODERN**; anyone who used Phosphor before keeps **CRT**. `[ui] theme` in the config sets the first look instead.

| CRT: the original tube and control panel | MODERN: flat, no screen effects, calm colours |
|---|---|
| ![CRT](looks/chat-crt.png) | ![MODERN](looks/chat-modern.png) |
| **GLASS**: modern and slightly see-through | **SYNTHWAVE**: 80s neon, glow and soft scanlines |
| ![GLASS](looks/chat-glass.png) | ![SYNTHWAVE](looks/chat-synthwave.png) |

Each look covers everything: the panel, the screen's colours (the CH2 to CH4 pages included), the monitor case, the scopes, the gauges and the stat card. GLASS needs a see-through window, which has to be set before the window first opens: switch to it and it fully takes effect the next time Phosphor starts. It relies on your desktop's compositor (GNOME and KDE have one); without one the see-through parts show black. The CRT look still follows `scanlines`, `bloom` and `phosphor` (color, green or amber) in `[ui]`.

*The GLASS picture is laid over a made-up desktop so the effect shows.*

### Fonts: `/font`

The screen (the chat, logs and pages) and the interface (buttons, labels) each take a
font of their own, in every look: `/font` lists them, `/font screen vt323` and
`/font ui inter` pick one, `/font size 14` sets the screen's size, `/font reset` goes back.
They all ship with Phosphor under the SIL Open Font License, so nothing is downloaded:

- **Modern:** JetBrains Mono, IBM Plex Mono, Share Tech Mono, and Inter for the interface.
- **Retro:** VT323, the dot-matrix letters of a 1980s DEC terminal.
- **Bleeding:** Creepster and Nosifer, letters that drip. They aren't monospaced, so the
  screen's columns run a little ragged; Nosifer is wide, best at a smaller size.

| VT323 | Creepster, screen and buttons |
|---|---|
| ![VT323](looks/font-vt323.png) | ![Creepster](looks/font-creepster.png) |

## `/compare` and `/card`

`/compare 1 2` (the numbers from `/model`; `this` means the model in use) asks two or three models the same question, one after the other: each loads on its own with graphics memory freed in between, temperature 0, thinking off where it can be. The speeds go in a table and the answers side by side; which is better is yours to judge. `/compare 1 2 -- your own question` asks something else. Results go to `~/.local/share/phosphor/compare.csv`, and Phosphor goes back to the model you were using.

**⤓ STATS IMAGE** (the button under MODEL, also on the screen's right-click menu) turns your last benchmark into a 1200×630 picture in the look you use, the size social sites preview, and asks where to save it: your Downloads folder to start with (the desktop's own Downloads, whatever its name in your language), then wherever you saved the last one. It goes on the clipboard too. No benchmark yet? It offers to run a quick one and asks where to save when that ends. `/card` saves straight to that same folder without asking, `/card pick` opens the dialog, and `/card ~/somewhere` saves there. It prints everything that decides the number (model and quantization, engine and llama.cpp build, context, how many runs, the card and its PCIe link, power, temperature, CPU, RAM and OS) so a number can be compared like with like. No user or computer name goes on it.

![an example /card](card-example.png)

*An example card, with the stand-in readings from the test setup.*

## Phosphor Link: your phone, your other computers, over Tailscale

`/link on` lets your phone ([Phosphor Link](https://github.com/The-Cate-Tech/phosphor-link), for Android and GrapheneOS) or another computer use this Phosphor: chat with its models, switch between them, talk through its Whisper and hear its voice, run a benchmark and get the stats image. `/link pair` shows a QR code to scan.

It listens on this computer's **Tailscale** address only (`100.x.y.z`): not on your home network, not on localhost, not on the internet. Requests from anywhere but a Tailscale address are refused, every request needs the link's token, and ten wrong tokens lock an address out for five minutes. Traffic goes over your tailnet, encrypted by WireGuard. The token lives in `~/.local/share/phosphor/link.json`, readable by you only; `/link new-token` unpairs every device. `/link off` stops it; it's off until you switch it on, and remembered.

**Chats from your phone, answered by your computer (0.17.0).** The phone app is a chat app; your computer is its server. Chats are kept on the computer (`/chats` lists them there too), and a message from the phone is answered exactly as one typed here: the same tools (your SearXNG or DuckDuckGo, Wikipedia, reading a page, pictures through CH6), with the thinking level you pick (off, low, medium, high), streamed live with each tool step. Stop it from the phone; lose signal and the answer is still there when you come back.

**Pictures from the phone (0.18.1).** The app's **🖼** button (or `/image ...` typed in a chat) has CH6 draw it on the computer and send it back into the chat, with or without a chat model loaded. When the computer can't draw right now, 🖼 says why straight away.

The API is the OpenAI one for chat plus Phosphor's own endpoints, chats included: `docs/LINK-API.md` has everything an app needs.

### Phosphor U: models on the phone itself (0.18.3)

Phosphor Link borrows your computer's models. **[Phosphor U](https://github.com/The-Cate-Tech/phosphor-u)** (its own app,
with a **U** on the CRT) runs models on the phone, offline: llama.cpp for any `.gguf`,
Google's LiteRT-LM for `.litertlm` on the GPU, the model's own thinking switch,
personalities (the same ones as here, plus your own), and voice built in: Whisper
listens, Kokoro speaks. Nothing leaves the phone. [Its README](https://github.com/The-Cate-Tech/phosphor-u#readme) has the
details, and why the Tensor TPU isn't usable yet.

### Using another Phosphor's models: `/remote`

On the workstation: `/link on`, then `/link pair`. On the laptop: `/remote add` and the code the workstation showed (`phosphor+link://...`). The workstation's models appear on MODEL's **REMOTE** tab; pick one and the workstation loads it and answers, while speech to text and the voice stay on the laptop. A laptop with an 8 GB card can talk to a 35B model on a 16 GB desktop this way, from anywhere on your tailnet.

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

## Task buttons

The row under the input, **CHAT · WRITE · CODE · STUDY · STORY**, sets the job instead of the dials: each sets the instructions, the temperature, how long the answer may be, and how long a thinking model thinks.

| Task | For | Temperature | Thinking |
|---|---|---|---|
| CHAT | talking: short answers that sound right read out loud | 0.7 | none |
| WRITE | emails, posts, letters, documents: the finished text first | 0.7 | low |
| CODE | programs, scripts and commands, in code blocks, with how to run them | 0.2 | medium |
| STUDY | one idea at a time, then a question that checks you got it | 0.5 | low |
| STORY | fiction, role-play, games, told out loud | 1.0 | none |

The task carries over when you switch models; press it again (or `/task off`) for the model's own personality and settings. `/persona` and `/temp` are still there for fine control.

## How "done speaking" works

Phosphor reads your mic in 30 ms slices and learns how loud the room is while you're quiet:

- **Your turn starts** when sound stays well above the room level (`sensitivity`) for about 90 ms.
- **Your turn ends** after `end_silence_ms` of quiet (900 ms by default).
- **Too short:** anything shorter than `min_speech_ms` is ignored.

If it cuts you off, raise `end_silence_ms` to 1200–1500. If it triggers on background noise, raise `sensitivity`.

The mic is ignored while the AI is thinking, searching or talking, so it can't hear itself. **BARGE-IN** lets you interrupt by talking. Use headphones for that.

## Config

`~/.config/phosphor/config.toml`. Every option is commented in `config.example.toml`. Most settings say `auto` and adapt to the machine. `phosphor --check` shows what each one became.

## Voices: `/voice`

| voice | what it is | size | weights | trained on |
|---|---|---|---|---|
| **Kokoro** (the default) | 82M parameters, natural, 28 English voices (`/voice list`) | 326 MB once (92 MB 8-bit: `/voice small`) | Apache-2.0 | public domain, Apache/MIT, CC BY and synthetic audio |
| **Piper** LibriTTS-R | light and quick, for older processors | 79 MB | MIT | LibriTTS-R, CC BY 4.0 |
| **espeak-ng** | the retro robot, instant | comes with Piper | GPL-3.0 | rules, not recordings |

`/voice kokoro am_michael` switches (fetching what's missing, checked against Hugging Face's SHA-256) and is remembered. `/voice test` says a line and times it: a real-time factor under 1 means it keeps up with speech. `/voice` alone shows what speaks now and its licence. Kokoro runs on the processor with half its cores (at most 4, `kokoro_threads`), and needs nothing beyond what Piper already installs: onnxruntime runs it, and espeak-ng (through Piper) gives it its phonemes. If a voice isn't downloaded yet, the next one that is speaks instead, and Phosphor says so.

**Every voice Phosphor offers is free to use for anything, recordings included.** A Piper voice's "MIT" label covers its repository, not always the recordings it learned from. **Lessac, Phosphor's default before 0.12, was trained on recordings licensed for research only.** If an older install still speaks with it, Phosphor says so once, and `/voice kokoro` switches. Other Piper voices (`phosphor --get-voice de_DE-thorsten-medium`, then `tts.piper_voice`) are your choice: read the voice's MODEL_CARD first. Phosphor flags the ones it knows are restricted (Lessac, Ryan, HFC). The whole check is in [docs/LICENSING.md](LICENSING.md).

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
