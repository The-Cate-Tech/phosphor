# THE PHOSPHOR MANUAL

What Phosphor is, how each part works, and what the words around local AI mean. Read it on
CH7 (Alt+7, or `/manual`), or in the Simple view under ⚙ → Manual. Ask the model about any
of it too: when a question is about Phosphor, the model is handed the parts of this manual
that answer it, so it answers from here instead of guessing.

## 1. What Phosphor is

### What is Phosphor?
Phosphor is a program for talking to AI models that run on your own computer. You type or
speak; a language model writes the answer; a voice can read it back. It can also draw
pictures and short videos, look things up on the web when you allow it, read your files,
help with role-play and stories, and show you exactly how your hardware is running a model.
It is made by Cate-Tech (Dennis Godowsky) and is free software under the GPL-3.0-or-later
licence: you may use, study, change and share it.

### Does anything I say leave my computer?
No. Phosphor sends none of your data anywhere: your words, the model's answers, your
files and your voice stay on this computer. The
exceptions are things you switch on or ask for: the web tools (search, Wikipedia,
vatican.va, reading a web page), downloads you start (models, voices, the engine), the
update check when you click the version number, and Phosphor Link, which talks only to your
own devices over Tailscale. There is no account, no telemetry and no crash reporting.
`/net` shows every connection Phosphor and the programs it started have right now.

### What do I need to run it?
A 64-bit Linux computer (Intel or AMD processor): Rocky, Fedora, RHEL, Ubuntu, Mint,
Debian, Arch and the rest. Not Windows or macOS. A graphics card makes models much faster
(NVIDIA or AMD; Intel graphics run on the processor for now), but everything works on the
processor alone with a small model. Memory decides how big a model you can run: roughly the
model file's size has to fit in graphics memory, system RAM, or both.

### What are the three parts working together?
Ears, brain and voice. Whisper turns your speech into text (the ears). A language model
writes the answer (the brain). Kokoro, Piper or espeak-ng reads the answer out loud (the
voice). Each can be used without the others: you can type and read with no sound at all.

### What is an engine, and which one does Phosphor use?
The engine is the program that actually runs a model file. Phosphor's own is llama.cpp
(`llama-server`), which it downloads, starts and stops for you. It can also use LM Studio,
Strata (when installed) or any server that speaks the common OpenAI-style API. Pictures and
videos use stable-diffusion.cpp, llama.cpp's sibling for picture models.

## 2. Getting started

### What should I do first?
Type `/start` on CH2. It walks you through seven small steps: get a model, load it, ask it
something, look at the machine (CH3), see where the model lives (CH4), measure it (`/bench`)
and ask why it is as fast as it is (`/doctor`). Phosphor notices each step as you do it and
says what is next. `/tour` is the two-minute explanation of the parts.

### How do I get a model?
A model is one `.gguf` file in your models folder (`~/Phosphor/models` unless you chose
another). Four ways to fill it:
- **⇩ GET STARTER** in the MODEL window, or `/get`: a small free model picked for this
  computer, downloaded from its publisher and checked as it arrives.
- **✦ PICK FOR ME**, or `/pick chat` (or write, code, study, story): three models that suit
  this computer for that job (the best it runs well, the fastest good one, a small one).
  One click downloads and loads it.
- **⇄ IMPORT**, or `/import`: brings over the models LM Studio, Alpaca or Ollama already
  have, by moving, linking or copying them. `/import undo` puts the last import back.
- **Any `.gguf` you downloaded**: put it in the folder or drop it on Phosphor's window. It
  shows up by itself once it has finished copying.

### Where do I find models myself?
On Hugging Face: search for a model's name plus "GGUF". Pick a file a little smaller than
your graphics memory (see section 7 for what the names mean). Only use publishers you
trust: a model is a file you run.

### How do I load a model?
Press **⌬ MODEL** and double-click one, or type `/model` to list them and `/model 3` (or a
name) to switch. A folder model loads by itself the next time Phosphor opens. While it
loads, CH1 shows the engine's log. **⏏ UNLOAD** frees its memory (for a game, say);
**↻ RELOAD** brings it back.

### How do I ask something?
Type on CH2's bottom line, or in the text box, and press Enter. Or hold **F9** (or the
**● TALK** button) while you speak and let go when you're done. Or press **◎ VOICE** for
hands-free conversation.

### Is there a simpler way to use it?
Yes, the Simple view: a plain chat window with a mic button, a picture button, a model
button and a ⚙ menu. The welcome screen offers it; **▭ SIMPLE VIEW** under SYSTEM switches
to it, and **Open the full panel** in its ⚙ menu switches back. Switching never unloads the
model or loses the conversation.

## 3. Talking and typing

### How does the CH2 command line work?
The bottom line of CH2 is a prompt. Type a question and press Enter, or a `/command`.
- **Tab** completes commands, their arguments and file paths.
- **Up / Down** recall earlier lines.
- **Esc** clears the line; **Ctrl+L** clears the screen (the conversation is kept).
- **Ctrl+V** pastes; **Ctrl+C** stops the current answer.
Typing brings the screen back to the newest line if you had scrolled back.

### How do I talk to it?
Three ways:
- **Hold F9** (or hold **● TALK [F9]**): push-to-talk. Speak while holding, let go to send.
- **◎ VOICE**: hands-free. It listens, ends your turn after a pause, answers, and listens
  again.
- **The mic button** in the Simple view: click, talk, click again to send.
What you said appears in the transcript, then the answer.

### How does it know I've finished speaking?
It listens in 30 ms slices and learns how loud the room is while you're quiet. Your turn
starts when sound stays well above that for about 90 ms, and ends after 900 ms of quiet
(`end_silence_ms`). If it cuts you off, raise `end_silence_ms` to 1200–1500 in the config;
if background noise sets it off, raise `sensitivity`.

### Can I interrupt it?
**✕ HUSH** (or Ctrl+C on CH2) stops everything at once: the answer, any lookup, the speech,
a picture being drawn. With **BARGE-IN** ticked you can interrupt by talking over it (use
headphones for that, or it hears itself).

### It answered something I never said. Why?
With speakers instead of headphones, the end of an answer can come back through the mic,
and Whisper sometimes invents phrases like "Thanks for watching!" from noise. Phosphor
waits a little after speaking, ignores Whisper's known phantom phrases and anything that
matches what it just said, and notes each one in the transcript. Headphones remove the
problem completely.

### What do SPEAK, THINK and FORGET do?
- **SPEAK**: read answers out loud. Only the answer is spoken, not the model's thinking
  (`speak_thoughts = true` in the config reads that too).
- **◐ THINK**: how long a thinking model reasons before answering: none, low, medium or
  high. None answers right away and suits voice best.
- **⟲ FORGET** (or `/forget`): clears the model's memory of the conversation and starts
  fresh.

### Why does a long chat forget its beginning?
A model sees a limited amount of text at once, its context (counted in tokens). Each
answer's stats line and the status bar show how full it is (`ctx 1.2K/8.0K`), amber near
the limit. When it fills, the oldest messages drop out. `/context` gives a folder model more
room, at the cost of memory; FORGET starts over.

### What are the lamps above the buttons?
They follow each turn: LISTEN (waiting for you), HEAR (you are speaking), STT (Whisper is
writing it down), THINK (the model is working), WEB (a lookup is running), SPEAK (the voice
is talking). MIC shows your microphone's sound; VOICE shows the model's voice.

## 4. The screen and its channels

### What are the channels?
The full panel's screen has eight channels. Switch with the bezel buttons under the screen
or **Alt+1** to **Alt+8**. A blinking amber light on a button means that hidden channel has
something new.
- **CH1 ENGINE**: the engine at work. llama-server's log while a model loads, Strata's
  monitor when Strata runs, or a bash prompt from **$ SHELL**. Click it and type: your keys
  go to the program.
- **CH2 CHAT**: the conversation, laid out like a terminal session. Phosphor opens here.
- **CH3 STATS**: the machine and the numbers: CPU, RAM, each graphics card with its PCIe
  link, load, memory, temperature and power, the model in use, the last answer's speed,
  the session, and the benchmark board.
- **CH4 EXPERTS**: where the current model's bytes live (graphics memory, RAM, disk) and
  what each costs per token.
- **CH5 VRAM**: every megabyte of graphics memory and which program holds it.
- **CH6 PICTURES**: draws pictures and videos with a picture model.
- **CH7 MANUAL**: this manual, and the guide of every other Phosphor app on this PC.
- **CH8 CAST**: characters to pick and talk to, each with a little moving face.

### How do I read CH2?
```
> what does laudato si say about creation?      what you said
  · the user wants a summary…                   the model thinking (dim)
$ vatican_documents "laudato si creation"       a lookup, written as a command
  ↳ 5 results · Laudato si' (24 May 2015)       what came back
Laudato si is Pope Francis's 2015 encyclical…   the answer
  [35.5 tok/s · first word 3.0s]                its speed
```
The right end of the bottom line shows what the AI is doing (thinking…, searching…,
speaking).

### How do I scroll back?
- **Mouse wheel**: a notch moves three lines; spin it and it speeds up (up to fifteen lines
  a notch). Hold **Shift** while turning it to move a page at a time.
- **Touchpad**: two fingers scroll as far as they move.
- **The scroll bar** at the screen's right edge: drag the bright part, or click above or
  below it to jump there.
- **Shift+PgUp / Shift+PgDn** move a page; **Shift+Home** goes to the oldest line kept,
  **Shift+End** back to the newest.
- On the pages (CH3 to CH5, CH7) **PgUp / PgDn**, the arrow keys, **Home** and **End** work
  without Shift.
Each channel keeps the last 1,000 lines. A badge says how far back you are. While you read
back, new text waits below instead of pulling the page away; the badge says "new text
below", and it appears when you scroll down to it or type.

### How do I copy and paste?
Drag to select, double-click a word, triple-click a line. **Ctrl+Shift+C** copies,
**Ctrl+Shift+V** pastes; on Linux the selection is also ready for middle-click paste.
Right-click for more: copy everything on the channel, the last answer, the whole
conversation, or the last exchange raw. `/copy` does the same from the keyboard.

### How do I change how it looks?
**◑ LOOK** steps through four looks: CRT (the original tube), MODERN (flat and calm), GLASS
(see-through; needs a desktop compositor, and takes full effect after a restart) and
SYNTHWAVE (80s neon). `/theme` lists them. **Aa FONT** (or `/font`) picks the screen's font
and the buttons' font separately, and `/font size 14` sets the size. Every font ships with
Phosphor.

## 5. The buttons, group by group

### What is on the right-hand panel?
From top to bottom:
- **The scopes**: MIC (your microphone) and VOICE (the model's voice), then the lamps, the
  transcript, and the text box.
- **The task row**: CHAT · WRITE · CODE · STUDY · STORY, and 🎭 CHARACTER (section 10).
- **TALK**: ◎ VOICE, ● TALK [F9], ✕ HUSH, SPEAK, BARGE-IN, ◐ THINK, ⟲ FORGET.
- **MODEL**: ⌬ MODEL (switch), ⏏ UNLOAD / ↻ RELOAD, one GPU button per graphics card,
  ⚙ ENGINE (llama.cpp builds), ▶ BENCH (measure), ⤓ STATS IMAGE (your last benchmark as a
  picture).
- **MAKE**: ▣ PICTURES / VIDEO (CH6), ⚒ TOOLS (what the model may use).
- **SYSTEM**: ▭ SIMPLE VIEW, ◑ LOOK, Aa FONT, $ SHELL (a bash prompt on CH1), ⚑ BUG REPORT.
At the bottom, the status bar shows the engine's state and the model; the version number in
its right corner is the update button (section 16). Under the screen: CPU, RAM and GPU
gauges.

### What do the GPU buttons do?
One button per graphics card. Lit (●) means Phosphor may use it; click to switch a card off
(○) for Phosphor's engine, Strata, Whisper and the picture engine, for example a slow
second card. The model reloads on the cards that are on. `/gpu off 2` and `/gpu on 2` do
the same.

### What is in the Simple view?
A model button (the same list as MODEL), the mic, the picture button (draws what you typed,
or picks a picture model), ⚙ (view, look, font, reading answers aloud, tools, character,
saving a story, new conversation, engine, bug report, this manual), and the conversation.
The model's thinking folds away under ▸ Thinking.

## 6. Models: what the words mean

### What is a model, really?
A file of numbers (weights) learned in training, plus its tokenizer (how text is cut into
tokens) and its chat template (how a conversation is laid out for it). A model file is
data, not a program: it can't reach the internet or your files by itself. The engine runs
it; Phosphor's tools are the only way it looks anything up.

### What is GGUF?
llama.cpp's file format, and the one Phosphor runs. One `.gguf` holds everything a model
needs. Big models are sometimes split into parts named `-00001-of-00003.gguf`; Phosphor
lists them once, and needs every part in the same folder.

### What do the numbers in a model's name mean?
`/decode NAME` explains any name. For example `Qwen3.6-35B-A3B-UD-Q4_K_XL`:
- **Qwen3.6**: the family and version (Alibaba's Qwen 3.6).
- **35B**: 35 billion parameters, the numbers it learned. More usually means more
  knowledge, and more memory and time.
- **A3B**: only 3 billion are active per token: a mixture of experts (below).
- **UD**: Unsloth Dynamic, a quantization that keeps the important parts more precise.
- **Q4_K_XL**: the quantization: about 4 bits per weight (below).

### What is quantization (Q4_K_M, Q8_0…)?
Storing the weights with fewer bits so the file is smaller and faster to read, at some cost
in quality. A model at Q4 is about a quarter of its original 16-bit size. Q4_K_M is the
usual sweet spot; Q8_0 is practically the original at twice Q4's size; Q2 and Q3 are small
but clearly worse. The table at the end of this manual lists each one.

### What is a mixture of experts (MoE)?
A model split into many small "experts", of which only a few are used for each token. A
35B-A3B model holds 35 billion parameters but reads only 3 billion per token, so it runs
nearly as fast as a 3B model while knowing more. Its experts can sit in system RAM while
the graphics card holds the rest (`/moe`), which is how a model bigger than the card still
runs at a good speed. CH4 shows where they live. A model without experts is called dense:
every weight is read for every token.

### What is a thinking (reasoning) model?
One trained to reason step by step before answering. Its thinking shows dimmed above the
answer and isn't read aloud. ◐ THINK sets how long it may think: none answers at once, high
takes longest and helps with hard problems. Names often say "Thinking", "Reasoning" or
"R1"/"distill".

### What are instruct, chat, base and coder models?
- **Instruct / chat / it**: tuned to follow instructions and hold a conversation. This is
  what you want for chatting.
- **Base**: only trained to continue text, not to chat. It rambles or continues your
  message instead of answering.
- **Coder**: tuned for programming.
- **VL / vision**: can look at pictures, with a separate vision file (below).

### What do abliterated, uncensored and heretic mean?
Versions with the model's refusals removed or weakened, by retraining (uncensored,
Dolphin, Lexi) or by editing out the "refusal direction" (abliterated, Heretic, Josiefied).
They answer what the original declined. That comes from the model, not from Phosphor:
Phosphor adds no filter of its own and removes none. ★ in the model list marks names that
look uncensored, guessed from the name only.

### What is a vision projector (mmproj)?
A small companion file (`mmproj-….gguf`) that lets a vision model see pictures. It goes
beside the model it belongs to and isn't a model itself, so it isn't listed as one.

### What is MTP?
Multi-token prediction: some models carry extra "heads" that guess the next few tokens,
which the model then checks in one pass, often 25–65% faster. Phosphor switches it on by
itself when the file has MTP heads and your llama.cpp build supports it (`/mtp`). A small
`mtp-NAME.gguf` file holding only those heads is an add-on for the full model, not a model,
and Phosphor says so.

### What are picture and video models?
Models that draw instead of write: Z-Image, Qwen Image, Wan (video), MiniMax-H3 (video with
sound) and others packed as GGUF. They run on CH6, not as chat models. MODEL says what each
makes: text → text, text → image, text → video. A picture model file is only the drawing
part; CH6 fetches the text encoder and VAE it also needs, asking first.

### Why won't a model run?
MODEL marks the reason:
- **Not a chat model**: a picture model, a vision projector, a LoRA adapter, or a companion
  file such as Strata's per-layer table or split-out MTP heads.
- **Needs a newer llama.cpp**: its architecture is newer than your engine. `/llama update`
  usually fixes it, often within days of a model's release.
- **✗ crashed / failed on this build**: it broke the engine last time. A newer llama.cpp or
  a replaced file gets a fresh try.
- **Missing parts**: a split model with a part not downloaded.
- **Too big**: `/fit` says what fits; a smaller quantization of the same model often does.

### What do the licence labels mean?
**Open** (Apache-2.0, MIT and the like) means yours to use, change and share for any
purpose. **The publisher's own terms** (Llama, Gemma and others) are often fine for personal
use but come with conditions: read them before using a model commercially. The `/get`
starters and PICK FOR ME suggestions are all Apache-2.0.

### How big a model can my computer run?
About the file's size has to fit in memory, plus room for the conversation (the KV cache)
and half a gigabyte of working space. All in graphics memory is fast; part in system RAM is
slower; a dense model mostly in RAM is slow. A mixture of experts is the exception: its
experts can live in RAM with little loss. `/fit` estimates every model in your folder for
this computer; `/bench` measures the real thing.

## 7. Choosing and running models

### What is in the MODEL window?
Tabs: **PHOSPHOR** (your models folder, run by Phosphor itself), **LM STUDIO** and
**STRATA** when you have them, **REMOTE** for another Phosphor's models, **OTHER** for
servers in your config, and **ALL**. Selecting a model shows what it is: the name decoded,
its context length and abilities, its licence, and whether it fits. Buttons: GET STARTER,
PICK FOR ME, IMPORT, OPEN FOLDER, + ADD FOLDER. `/engines phosphor` hides every tab but your
own folder.

### What settings does a folder model have?
In the MODEL window, and on CH2:
- **Run on** (`/gpu`): auto (the fastest card alone if the model fits; if not, a second
  card that is about as fast, alone, when the model fits that one; else every card), one
  card, all cards, or the processor only.
- **MTP** (`/mtp`): multi-token prediction, on by itself when the model has the heads.
- **Context** (`/context`): how much text it keeps in view; 0 keeps its default.
- **Experts in RAM** (`/moe`): for a mixture of experts bigger than the card, keep the first
  N layers' experts in system RAM, or all of them.
- **Personality, temperature, web tools**: saved per model with ★ SAVE PROFILE.

### How do I keep my models in more than one folder?
**+ ADD FOLDER**, or `/folder add ~/Downloads`. `/folder` lists them; models in sub-folders
are found too.

### What is llama.cpp's build, and how do I update it?
**⚙ ENGINE** or `/llama` shows the build in use and the one this Phosphor was tested with.
`/llama update` fetches the newest release of the same kind (CUDA stays CUDA, Vulkan stays
Vulkan), unloading the model first and loading it again after. Older builds are kept, never
deleted: `/llama use pinned` goes back in seconds. `/llama check on` lets Phosphor ask once
a day whether a newer one is out; it is off unless you switch it on.

Installed from Fedora's own kind of package? Then llama.cpp is Fedora's (`llama-cpp`), it
updates with the system (`sudo dnf upgrade llama-cpp`), and Phosphor downloads no programs:
`/llama update` and `/llama install` say so instead. `/llama` still shows the one in use.
Fedora builds llama.cpp for AMD cards (ROCm) and the processor; to use an NVIDIA card
there, name a llama-server of your own in `config.toml` (`[llamacpp] command`).

### Can I use LM Studio or another server?
Yes. The LM STUDIO tab lists your LM Studio library; picking one starts LM Studio's server
and loads it there. Any server with the OpenAI-style API (Ollama, koboldcpp, vLLM, another
llama-server, LM Studio on another machine) can be added as a `[[profiles]]` entry in the
config and shows under OTHER.

### What is Strata?
A separate engine (MIT licence) that runs very large mixture-of-experts models fast by
keeping experts in system RAM. If it is installed, a STRATA tab appears under MODEL and
picking it starts Strata on CH1. If it isn't installed, Phosphor doesn't mention it and
doesn't need it.

### What does UNLOAD do?
Takes the model out of graphics memory and RAM so another program (a game, DaVinci Resolve)
can have them. ↻ RELOAD (or `/reload`) brings it back. The conversation is kept.

## 8. Speed and your hardware

### How do I know which models will run well?
`/fit` lists your models with an estimate for this computer: whether each fits in graphics
memory, and roughly how many tokens a second. The estimates are rules of thumb: speed is
mostly how fast the model's bytes can be read, so a card's memory bandwidth decides it.

### How do I measure speed?
**▶ BENCH** or `/bench`: one run of the same prompt. `/bench full`: three runs (the median
counts), one long-prompt run for reading speed, and the hardware sampled throughout (load,
power, temperature, the PCIe link while busy). `/bench list` shows the board. `/bench all`
benches every model in your folders one after another and saves the table as CSV and JSON
in Downloads.

### What are tok/s and "first word"?
Tokens per second is how fast the answer is written (a token is about three quarters of a
word). "First word" is how long before the answer starts, mostly the time spent reading
your prompt (prompt processing). Both show after every answer.

### Why is it as fast (or slow) as it is?
`/doctor` looks at the model, the machine and the last answer, and says what holds it back
with a rough number for each fix: the model spilling out of graphics memory (and the
smaller quantization that would fit), part of it on the disk, the card not used, a slow
PCIe link, heat, battery power, other programs holding graphics memory, or a model thinking
far longer than it answers.

### How do I compare two models?
`/compare 1 2` (numbers from `/model`) asks both the same question, one after the other,
and shows their speeds and answers side by side. `/compare 1 2 -- your question` asks
something else. Which answer is better is yours to judge.

### How do I share my results?
**⤓ STATS IMAGE** (or `/card`) turns your last benchmark into a picture, with everything
that decides the number: model, quantization, engine, card, PCIe link, power and more. No
user or computer name goes on it.

### What do CH4 and CH5 tell me?
CH4 shows where the model's bytes are (each graphics card, system RAM, the disk), what each
answer reads from each, and a layer map. CH5 shows every program holding graphics memory,
biggest first, and splits Phosphor's own engine into weights, KV cache and buffers. It
answers "why won't this fit?": often a browser, a game or Resolve is holding a few GB.

## 9. Tasks, personalities, characters and stories

### What do CHAT, WRITE, CODE, STUDY and STORY do?
Each sets the job in one press: the instructions, the temperature, how long the answer may
be, and how long a thinking model thinks.
- **CHAT**: short answers that sound right read out loud.
- **WRITE**: emails, posts, letters, documents, the finished text first.
- **CODE**: programs, scripts and commands, in code blocks, with how to run them.
- **STUDY**: one idea at a time, then a question that checks you followed.
- **STORY**: fiction, role-play and games, told out loud.
Press it again, or `/task off`, for the model's own settings.

### What are personalities?
`/persona NAME` changes the instructions the model gets and keeps the conversation:
**plain** (no hidden instructions at all), **assistant**, **creative** (looser, at a higher
temperature), **teacher** (one idea at a time) and **coach** (a patient Linux terminal coach
for bash). `/system` shows exactly what the model is told.

### What is temperature?
How adventurous the answers are: low (0.2) is focused and repeatable, good for code; around
0.7 is natural conversation; 1.0 and up is more varied and creative, and more likely to go
astray. `/temp 0.5` sets it.

### How do characters work?
**🎭 CHARACTER** (or `/character`) opens a library of character cards for role-play,
co-writing and screenplays. A card holds who they are, how they talk, what they want and
never do, the world and scene, who you play, an opening line, and "the story so far". **▶
USE IN THIS CHAT** makes the model that character; **NEW STORY** starts from the scene;
**PUT AWAY** (or any task button) gives the model back its own personality. Three modes:
role-play (it plays the character and never writes your lines; `[text in brackets]`
directs it), co-write (prose, you direct) and screenplay (standard script format).

### Who are the characters on CH8 CAST?
**CH8 CAST** (Alt+8, or `/cast`) shows twelve characters to talk to, six animals and six
people: Biscuit the dog, Miso the cat, Professor Hoot the owl, Pip the penguin, Fern the
frog, Rusty the fox, Brother Anselm (a monk who keeps bees), Captain Marisol, Gus the
tinkerer, Nana Jo, Astra the astronaut and Wren the park ranger. Click one, or move with the
arrow keys and press Enter, and you're back on CH2 talking with them. `/cast hoot` picks by
name and `/cast list` says what each is good for. In the Simple view, click the face at the
top left.

### Is a CH8 character a different model?
No. Each one is a character played by the model you have loaded, so it's exactly as clever
as that model. A real question still gets a real answer, in the character's voice. The
tools, the date and this manual stay available. They are Phosphor's own characters, not
real people, and they say so if you ask. A small model holds a voice less well than a big
one.

### How do I stop talking to a character?
**PUT AWAY** (beside the face in the full panel, or at the bottom of CH8), `/cast off`, or
any task button. The model has its own voice again and the conversation stays; **FORGET**
starts a fresh one.

### Can I switch the moving faces off?
Yes: `cast_motion = false` under `[ui]` in the settings file draws them still. They only
move while they're on screen, about twelve times a second.

### How do I keep a long story straight?
**UPDATE THE STORY SO FAR** has the model write a short note of what has happened into the
card, so the story survives the model's context letting early parts go. Read and fix it.
**SAVE THE STORY…** (`/story save`) writes the card and the whole conversation as one
Markdown file in `Documents/Phosphor/stories`; edit it and load it back with `/story load`
to continue. Screenplays save as Fountain files (`/story screenplay`), which screenwriting
programs open with the industry layout.

## 10. Tools and the web

### What tools can the model use?
**⚒ TOOLS** sets each to AUTO, ON or OFF:
- **web_search**: DuckDuckGo, or your own SearXNG.
- **wikipedia**: English Wikipedia's article introductions.
- **vatican_documents**: Church documents on vatican.va (encyclicals, the Catechism,
  Vatican II, Canon Law), matched against vatican.va's lists kept on this computer.
- **read_page**: opens a web page, usually a search result.
- **generate_image**: draws a picture when you ask for one.
AUTO offers the web tools only while the computer is online. The menu's top line switches
them all off for the model in use. Every lookup shows in the conversation as it happens.

### Can the model use the other Phosphor apps?
Yes, the ones built for it: Phosphor Doctor (finds what's wrong with the PC), Rewind (what
updates changed, how the backup stands), Disk (how the drives are doing), Shield (how safe
the PC is), Share (sends files to your own devices) and Search (searches and reads pages
through a browser that keeps nothing). **⚒ TOOLS** lists the ones installed under "Phosphor apps on
this PC", and `/apps` shows each with its tools. An app is off until you link it there and
also allow it in the app itself (`phosphor-doctor link on`). Then you can ask "what's wrong
with my PC?" and the model asks Doctor.

### What should I know before linking a Phosphor app?
A local AI model makes mistakes: it can misread what an app tells it or sound sure when
it's wrong. So an app never changes or sends anything because a model asked. It shows you
what it's about to do in its own window and does it only if you say yes there; read that
window every time. After a no, the model isn't asked again in that answer. What an app
answers becomes part of the conversation: if the model runs on another computer, it's sent
there, and Phosphor makes you link the app again for that computer first. Phone chats
through Phosphor Link never get these tools. **⚒ TOOLS** or `/apps unlink doctor` unlinks.

### Why does the model say an app is switched off?
Linking has two halves. In Phosphor: **⚒ TOOLS**, the app's name, **Link**. In the app: its
settings, or the command `/apps` shows (for Doctor: `phosphor-doctor link on` in a
terminal). Only you can do the second half; nothing in Phosphor can.

### How do I send a picture to my phone or another PC?
With Phosphor Share installed, CH6 has **SEND TO A DEVICE…** beside SAVE AS, and `/send`
does the same from anywhere (`/send FILE` for any file). Phosphor Share opens with the file
ready; you choose the device and press Send there. Phosphor Local AI sends nothing itself.

### What do the web tools send, and to whom?
The search words the model writes go to DuckDuckGo (or your SearXNG), a topic to Wikipedia,
the document opened to vatican.va (which never sees your question), and a page the model
picks sees your internet address. With `/search fallback on`, the words of a search that
failed go to Phosphor Search on this PC, and through it to Startpage, Brave Search,
DuckDuckGo or Google. The first time they could be used, Phosphor shows this
and asks whether to keep them on. TOOLS OFF (or `/web off`) means nothing leaves the
computer.

### Why does search sometimes stop working?
DuckDuckGo limits how often one computer may search, and refuses for a while after a burst.
Phosphor then answers from Wikipedia's search and pauses searching for two minutes. The
private way around it is SearXNG, a search engine on your own computer:
`scripts/setup-searxng.sh` sets it up, `/search searxng` switches to it. A second way is
the next question's.

### Can another search take over when a web search fails?
Yes, when you switch it on: `/search fallback on`, or **⚒ TOOLS**, "If a web search fails,
ask Phosphor Search". It needs Phosphor Search, the suite's browser that keeps nothing,
installed and linked: **⚒ TOOLS**, its name, then `phosphor-search link on` in a terminal.
From then on, when DuckDuckGo or your SearXNG fails, the same search words go to Phosphor
Search, which asks Startpage, Brave Search, DuckDuckGo or Google from your internet
address (through your proxy, if this PC is set up for one: Phosphor passes the setting
on). The answer says that this happened and which site answered. It can take a minute;
**HUSH** stops the wait. If Phosphor Search fails too, Wikipedia's search is next after
DuckDuckGo, as before; after your own SearXNG nothing else is asked. `/search fallback off`
ends it, and `/search` shows where it stands.

### Why is the search fallback off until I switch it on?
Because it sends your search words to sites you didn't choose under "Web search goes to".
That matters most with a SearXNG of your own, which you chose so that searches stay on
this computer: a SearXNG that fails is replaced by nothing, unless you switched the
fallback on. Phosphor shows what is sent, once, before the switch goes on. Chats from a
phone never use it, and a model on another computer only if Phosphor Search was linked
for that computer.

### How do I see what Phosphor is connected to?
`/net` lists every connection held by Phosphor and the programs it started, and where each
goes: this computer, your home network, Tailscale or the internet. It reads the computer's
own tables; nothing is sent. `/net watch` notes each new connection every second, `/net
stop` sums it up.

## 11. Pictures and video

### How do I make a picture?
Put a picture model in your models folder (Z-Image Turbo is a good first one), pick it under
MODEL (it is marked ▣ and opens in CH6), type what to draw and press Enter. The first time,
CH6 checks what else it needs (the stable-diffusion.cpp engine, a text encoder, a VAE) and
asks before each download. From the chat, `/image a lighthouse at dusk` draws one into the
conversation, and so does the Simple view's picture button.

### What can I do on CH6?
Type a prompt and press Enter. With nothing typed: ← → browse, Delete moves one to the
trash (after asking), F5 draws it again with a new seed, Ctrl+S saves a copy elsewhere,
Ctrl+O opens it, Ctrl+F opens the folder, Esc or HUSH stops a drawing. Settings typed on
CH6: `/size 1024x768`, `/steps 30`, `/cfg 4`, `/seed 42`, `/neg blurry`, `/frames 49` and
`/fps 16` for video, `/preview on`, `/stop` (free the engine's memory).

### Where are pictures saved?
`~/Pictures/Phosphor`, each a PNG with the prompt inside it and a `.json` beside it with
everything that made it, so any picture can be made again. Videos are WebM.

### Does a picture model need the chat model unloaded?
Often, on one graphics card: both want the same memory. CH6 unloads the chat model first
and says so; MODEL or ↻ RELOAD brings it back. `free_chat = false` under `[pictures]` in the
config keeps it loaded.

## 12. Your files

### How do I ask about my own document?
`/read ~/notes.txt` (or a PDF, Word `.docx`, LibreOffice `.odt`, Markdown or code file), or
drop the file on the window. It goes with your next question and never leaves the computer.
Long files are cut to fit the model's context. PDFs need `pdftotext` (from poppler-utils).

### How do I save a conversation?
`/save` writes it as Markdown in `~/Documents/Phosphor/`. `/copy all` puts it on the
clipboard.

## 13. Your phone and your other computers

### What are Phosphor Link and Phosphor U?
Two Android apps (GrapheneOS too). **Phosphor Link** chats with this computer's models from
anywhere on your Tailscale network, with the same tools, voice and pictures. **Phosphor U**
runs small models on the phone itself, offline. Link when the computer has the big models;
U when there is no computer or no signal.

### How do I connect my phone?
Install Tailscale on both, then `/link on` and `/link pair` here, and scan the QR code with
Phosphor Link. Link listens on this computer's Tailscale address only, every request needs
the link's token, and `/link new-token` unpairs every device. `/link off` stops it. Chats
from the phone are kept on this computer; `/chats` lists them.

### Can a laptop use my desktop's models?
Yes. On the desktop: `/link on`, `/link pair`. On the laptop: `/remote add` and the code the
desktop showed. The desktop's models appear on MODEL's REMOTE tab; the desktop runs the
model while listening and speaking stay on the laptop.

## 14. Voices and listening

### Which voices are there?
`/voice` shows what speaks now. **Kokoro** (the default) is natural, with 28 English voices
(`/voice list`, `/voice kokoro am_michael`). **Piper** is light and quick for older
processors. **espeak-ng** is the instant retro robot. `/voice test` says a line and times
it. Every voice Phosphor offers is free to use for anything.

### Which speech-to-text model listens?
Whisper. `/whisper` shows the ones you have and which listens; bigger models hear better
and need more memory. With two graphics cards (and `./install.sh --gpu-whisper`), Whisper
moves to the card the model isn't using.

Whisper runs on one of two engines, whichever is installed: faster-whisper (the RPM for
RHEL and Rocky, the AppImage and `install.sh` bring it) or whisper.cpp (what Fedora has;
it runs on the processor). They are the same Whisper models in two file formats, and
`/whisper` says which engine is in use. The model is fetched the first time you talk.

## 15. Updating Phosphor

### How do I update Phosphor?
Click the version number in the bottom-right corner of the full panel (or type `/update`).
Phosphor asks GitHub then, and only then. If there is a newer version, the corner reads
`↑ v…`; click it again and it asks before downloading. The new AppImage replaces the old
one only when its signature and checksum match, and the old one is kept as
`Phosphor-x86_64.AppImage.old`. Installed from source? `/update` gives the `git pull` and
`./install.sh` command instead. Your settings, chats and models are never touched.

Installed as a package (**Phosphor Local AI** from the Phosphor repository on Rocky Linux or
RHEL, or Fedora's own package)? Then updates come through your desktop's software app
(Software on GNOME, Discover on KDE), or `sudo dnf upgrade phosphor-local-ai`, like your
other apps. Clicking the version in the corner asks this PC's software service (PackageKit,
the one those apps use; not GitHub) whether a newer one is waiting. Looking needs no
password and installs nothing. If one is waiting, the corner shows ↑ and the new number, and
clicking again opens the software app's updates page. If nobody could be asked, Phosphor
says so instead of telling you that you have the newest.

### Does Phosphor use ROCm on my AMD card?
Once ROCm is installed, yes. On Rocky Linux and RHEL 10 it comes from EPEL: `sudo dnf
install epel-release && sudo dnf install --setopt=install_weak_deps=False rocm-hip hipblas
rocblas` (about 1.4 GB), then `sudo usermod -aG render,video $USER` and log out and in.
Then `/llama install rocm`. `/gpu rocm` says whether everything is in place and what is
missing. Until then Phosphor uses Vulkan, which works on every AMD card with nothing to
install. Cards like the RX 6600 that ROCm's maths library has no kernels for are run on
their family's kernels automatically.

### How do I install it on Rocky Linux or RHEL?
Add the Phosphor repository once (`sudo dnf install
https://the-cate-tech.github.io/phosphor-packages/phosphor-repo.rpm`), then search Software
(on GNOME) or Discover (on KDE) for Phosphor Local AI, or `sudo dnf install
phosphor-local-ai`. If you used `install.sh` before, run `./install.sh --uninstall` first
so the old copy doesn't come first; your settings, chats and models stay.

### Why did it say it couldn't check for an update?
A Phosphor installed as a package asks this PC's software service (PackageKit) whether an
update is waiting. When that service can't be asked, it asks `dnf`, and an ordinary
account's `dnf` often can't read a signed repository. Phosphor then says it couldn't check,
and why, instead of telling you that you have the newest. `/update now` opens your software
app's updates page, which does know; `sudo dnf upgrade phosphor-local-ai` in a terminal
does too. "The newest this PC's software service knows of" means just that: press the
refresh button in Software or Discover to have it look again.

### Is there a package for Fedora?
Yes, since 0.21.0: one built Fedora's way, with Fedora's own Python, Qt, llama.cpp and
whisper.cpp, in the source under `packaging/fedora`. It is not in a repository yet;
`docs/PACKAGING.md` says how to build it. The AppImage runs on Fedora too.

### Why does it check a signature?
A checksum from the same place as the download only catches a broken download. The
signature is made on the maintainer's own computer with a key that never goes to GitHub,
so even someone who took over the GitHub account couldn't make an update Phosphor accepts.

## 16. Where things are kept

### Where are my settings, models and chats?
- Settings: `~/.config/phosphor/config.toml` (every option is explained in
  `config.example.toml`; `phosphor --check` shows what each became). A mistake in it never
  stops Phosphor: that setting falls back to its default, and Phosphor says which one in
  red on CH2 when it starts.
- Models: `~/Phosphor/models` (and any folder you added).
- Engines: `~/Phosphor/engines` (every llama.cpp build kept, with its source).
- Phosphor's own data (benchmarks, phone chats, character cards, logs):
  `~/.local/share/phosphor`.
- Pictures: `~/Pictures/Phosphor`. Saved conversations and stories:
  `~/Documents/Phosphor`.

### How do I report a problem?
**⚑ BUG REPORT** (or `/bug what happened`) writes one text file to `~/Phosphor/bug-reports`
and copies it. Phosphor sends it nowhere: you pass it on yourself. It holds the version,
hardware, settings, freezes and errors, and never your conversation; your name, computer
name and home folder are removed. Read it before you share it.

## 17. Troubleshooting

### It says there is no model.
Press MODEL and use GET STARTER, PICK FOR ME or IMPORT, or put a `.gguf` in
`~/Phosphor/models`. `/start` walks you through it.

### It said "the model is still loading, so that wasn't sent".
You pressed Enter while a model was loading (the first load, a switch, or RELOAD). Your
words are back on your line: press Enter again when CH2 says Loaded.

### It can't reach the model, and this PC uses a proxy.
Since 0.21.0 Phosphor never sends requests for its own model server (or anything on this
computer, your home network or your tailnet) through a proxy, whatever `http_proxy` says.
If an older version said the model wasn't answering on a computer set up for a proxy, that
was why.

### Phosphor started with default settings after a power cut.
A file that was being written when the power went can be damaged. Phosphor treats a damaged
file of its own as missing and starts anyway. Since 0.21.0 its files are written so that
this can't happen to them: each is either the old file or the new one, never half.

### The model won't load.
Look at CH1 (Alt+1) for the engine's own words. Common causes: the model needs a newer
llama.cpp (`/llama update`), a split model is missing a part, it doesn't fit (`/fit`, and
CH5 for what else holds graphics memory), or it isn't a chat model at all. `/bug` saves the
details for whoever helps you.

### It is slow.
Run `/doctor`. Usually the model spills out of graphics memory: a smaller quantization, a
shorter context (`/context`), `/moe all` for a mixture of experts, or closing whatever holds
graphics memory (CH5) fixes it. THINK set to high also makes answers take much longer.

### The answers are strange, or it writes my side of the conversation.
Check you are using an instruct (chat) model, not a base model. Try another personality
(`/persona plain` sends no instructions at all) or a lower temperature. `/raw` shows exactly
what was sent and what came back.

### The mic cuts me off, or hears noise as speech.
Raise `end_silence_ms` (to 1200–1500) or `sensitivity` in the config. Use headphones if it
hears its own voice.

### The AppImage says FUSE isn't available.
Install `fuse3` (`sudo dnf install fuse3`, `sudo apt install fuse3`, `sudo pacman -S
fuse3`), or start it with `--appimage-extract-and-run`.

### GLASS shows black where it should be see-through.
GLASS needs a desktop compositor (GNOME and KDE have one) and takes full effect after a
restart.

### The scroll wheel doesn't move far enough.
Spin it: it speeds up. Shift+wheel moves a page, and the scroll bar on the right edge jumps
anywhere. Shift+Home goes to the oldest line.

## 18. Every command
{{commands}}

## 19. Words you'll meet
{{glossary}}

## 20. Quantizations, from smallest to largest
{{quants}}

## 21. What model names say about how they were tuned
{{tunes}}

## 22. The other Phosphor apps

### What other Phosphor apps are there?
Phosphor Local AI is one of a set of apps for Rocky Linux and RHEL 10, all by Cate-Tech,
free and open source, and none of them needs an account. Add the Phosphor repository once
(`sudo dnf install https://the-cate-tech.github.io/phosphor-packages/phosphor-repo.rpm`),
then install any of them in your software app (Software on GNOME, Discover on KDE: search
"phosphor") or with `sudo dnf install` and the package name. An app that's installed and has a guide is explained in full further
down this manual.

### What is Phosphor Doctor?
Phosphor Doctor is the app to find out what's wrong with the PC: it checks for a problem, explains it in plain words and can repair or fix it.
Package `phosphor-doctor`. The model can use it once linked.

### What is Phosphor Rewind?
Phosphor Rewind is the app to undo a system update that broke something, and to back up
your files (an encrypted backup you can restore). Package `phosphor-rewind`. The model can use it once linked.

### What is Phosphor Disk?
Phosphor Disk is the app to check a drive or disk: its health, what fills the space, and
what is safe to clean up to free space. Package `phosphor-disk`. The model can use it once linked.

### What is Phosphor Share?
Phosphor Share is the app to send a file, a folder or a message between your own devices
on the same network, a phone included, with no account or cloud. Package `phosphor-share`. The model can
use it once linked.

### What is Phosphor Shield?
Phosphor Shield is the app to check how safe the PC is: security updates, the firewall,
what the network can reach, and what to fix. Package `phosphor-shield`. The model can use
it once linked.

### What is Phosphor Search?
Phosphor Search is the app to browse the web in private: a browser that forgets, with no
history, bookmarks, cookies or downloads left once it closes. Package `phosphor-search`. The
model can use it once linked, and it can stand in when a web search fails (`/search
fallback on`).

### What is Phosphor Scan?
Phosphor Scan is the app to scan a document or a photo with a scanner, to print, and to
turn paper into a searchable PDF file. Package
`phosphor-scan`.

### What is Phosphor Read?
Phosphor Read is the app to open and read a PDF file, fill in a form, sign it and
annotate it. Package
`phosphor-read`.

### What is Phosphor Doc-Docs?
Phosphor Doc-Docs is the word processor: the app to write and edit a document, a letter
or a screenplay. Package
`phosphor-doc-doc`.

### What is Phosphor Notes?
Phosphor Notes is the app to write a note, a list or a sticky note, with a PIN lock for
private ones.
Package `phosphor-notes`.

### What is Phosphor Date?
Phosphor Date is the calendar: the app to keep a date, an appointment, a reminder or an
alarm on your own PC. Package `phosphor-date`.

### What is Phosphor Calculator?
Phosphor Calculator is the calculator: exact sums and math, with the working shown. Package `phosphor-calculator`.

### What is Phosphor Files?
Phosphor Files is the file manager: the app to browse, search, copy and move your files
and folders. Package `phosphor-fi`.

### What is Phosphor Convert?
Phosphor Convert is the app to convert a file into another format (a picture, audio,
video, a document) without sending it anywhere. Package `phosphor-convert`.

### What is Phosphor Watch?
Phosphor Watch is the media player: the app to play a video, a film or music. Package `phosphor-watch`.

### What is Phosphor Photo?
Phosphor Photo is the app to edit a photo: develop and colour-grade a RAW picture or a
JPEG. Package `phosphor-photo`.

### What is Phosphor Film?
Phosphor Film is the video editor: the app to edit and cut video footage from a camera
into a film. Package `phosphor-film`.

### What is Phosphor React?
Phosphor React is the app to record your screen and your camera side by side, for a
reaction or demo video. Package `phosphor-react`.

### What is Phosphor Mic?
Phosphor Mic is the app to clean up your microphone sound in real time: pops, hiss, noise
and room echo.
Package `phosphor-mic`.

### What is Phosphor Network?
Phosphor Network is the app to share the PC's wired internet as a Wi-Fi hotspot, through
your VPN.
Package `phosphor-network`.

### What is Phosphor Terminal?
Phosphor Terminal is the terminal: the app to run a command, a shell or a container. Package `phosphor-terminal`.

### What is Phosphor Host?
Phosphor Host is the app to host your own invite-only social site for friends and family
(beta). Package `phosphor-host`.

### What is Phosphor Lin2Win?
Phosphor Lin2Win is the app to make a bootable install USB stick, for Windows or for
Linux. Package
`lin2win`.

### What is Phosphor Petra Installer?
Phosphor Petra Installer is the app to set up a fresh Rocky or RHEL desktop: drivers,
codecs and the apps you choose. Package `phosphor-petra-installer`.

### Which Phosphor apps are on my phone?
Phosphor Link (chat with this PC's models from your phone, over Tailscale) and Phosphor U
(small models on the phone itself) are Android apps, from their own pages on GitHub.
