# How Phosphor got here

Phosphor's story, in order, from the first build to now. Each version's full notes are in
[CHANGELOG.md](../CHANGELOG.md) and on its git tag (`git show v0.7.0`); the reasons behind
each choice are in [DECISIONS.md](DECISIONS.md). This page is the thread that runs through
them.

Phosphor is written by Dennis Godowsky (Cate-Tech) with Claude, Anthropic's AI model, as
the programmer: Dennis decides what it should be and tests it on real hardware; the code,
the tests and these notes were written in that back and forth. Every commit in this
repository is one released version (or a documentation change between them), so
`git log` reads as the project's diary.

## Where it started: a voice for Strata (1 November 2026, 0.1 to 0.3)

Phosphor began as a front-end for [Strata](https://github.com/Niko1221/Strata), a local
inference engine: something to talk to. **0.1.0** drew Strata's monitor in a real terminal
styled as a green CRT, listened with Whisper, spoke with Piper, and worked out when you had
finished talking from the room's sound level. The same day, **0.2** gave the model web
lookups and made sure a question always ends in an answer, and **0.3** moved the
conversation itself onto the CRT, as a terminal session you can type into.

## Other models, and newcomers (2 November, 0.4 and 0.5)

**0.4** opened it to other engines: the MODEL picker, LM Studio's library, profiles and
personalities. **0.5** made it lighter on the processor and started the work that runs
through everything after it: making local AI understandable for someone who has never
run a model.

## Its own engine (4 November, 0.6 and 0.7)

**0.6** is the turn that defines Phosphor: it runs the `.gguf` files in your own models
folder with llama.cpp itself, no other program needed. CH3 STATS and CH4 EXPERTS appeared
(where a model's bytes live: graphics memory, system RAM or disk). **0.7** made it stand
on its own: the models folder first, importing from LM Studio and Alpaca, the guided
`/start`, `/doctor` (why is it this fast?), `/compare` and `/card`. Then **0.7.1 to
0.7.13**, thirteen small releases in a day, are the first real runs on real machines,
each fixing what they found.

## Making it last (6 November, 0.8 to 0.11)

A busy day. **0.8** added the looks (CRT, MODERN, GLASS, SYNTHWAVE) and remembering which
models crashed. **0.9** took any `.gguf` and kept llama.cpp current (`/llama update`, and
going back instantly), and checked each file against the installed llama.cpp before
loading it. **0.10** was about self-hosting for the long run: every llama.cpp release
Phosphor downloads is kept with its source code, so it can be restored or rebuilt with no
internet. **0.11** brought the TOOLS menu, the task buttons, PICK FOR ME, checksums,
benchmarking every model at once, Phosphor Link (your phone or another computer, over
Tailscale only) and the first AppImage.

## Free software (9 to 14 November, 0.12)

**0.12.0 is the first public release.** Phosphor became GPL-3.0-or-later, with every part
it ships or fetches checked for its licence ([LICENSING.md](LICENSING.md) explains why,
and why the private builds before it aren't offered). It gained a natural offline voice
(Kokoro, Apache-2.0) and CH5 VRAM, every megabyte of graphics memory and who holds it.
**0.12.1 to 0.12.4** added unloading a model, asking where your models are on the first
start, bug reports that leave out anything personal and are sent nowhere, a recorder for
freezes, and Strata under MODEL like any other model.

## A gap, and two graphics cards (3 December, 0.12.5 to 0.14)

Development paused for a few weeks; in that time the computer the early work was done on
was wiped, with its notes and copies of the old versions. What survived was the git
history in a bundle, which is why this repository's history is complete: it was joined
back together, unchanged, when the project moved to GitHub.

Work picked up when a second graphics card went into the reference workstation and
everything got slower. **0.12.5** put models on the fastest card first; **0.13** let you
switch cards off everywhere, explained Strata in words, made multi-token prediction easy to
turn on, and added fonts. **0.14** added CH6 PICTURES / VIDEO: drawing pictures and short
videos with picture models from your own folder, through stable-diffusion.cpp, with the
panel regrouped by job. **0.14.1 to 0.14.3** told each model's purpose in words
("text → image", "looped"), followed llama.cpp's new versioned releases, and found the
real reason for the slowdown with llama-bench (an even split put a third of every token on
the slow card).

## Offline, and a real hardware test (4 December, 0.15)

**0.15.0** made Phosphor installable on a computer with no internet at all: offline packs
built once, carrying every Whisper model, every llama.cpp build, the picture engine and a
starter model. **0.15.1** added search to MODEL and plain explanations for files that can't
run. Then a full test on the reference workstation drove **0.15.2 to 0.15.4**: Qwen 4
needed a llama.cpp from the day before; a model that had seemed corrupt was missing a
tensor in the file itself; and Phosphor had been switching off llama.cpp's own memory
fitting without meaning to. Each fix says in plain words what went wrong.

## Simple, and in public (4 December, 0.16)

**0.16.0** added the Simple view, a plain chat window beside the instrument panel, after
going through an outside proposal (from Grok) item by item and keeping what fit; SearXNG
search on your own computer; and a stats image that shows the whole machine. The same day
Phosphor moved to GitHub with its whole history, every version tagged with its notes, and
an AppImage that GitHub builds from the tagged source in public.

**0.16.1**, an hour later, was the first release made the new way: tagged on Dennis's
computer, built and published by GitHub. It fixed the one problem the hardware test had
left: on a computer with two NVIDIA cards, Whisper (on the spare card) failed at the first
thing you said, because NVIDIA's CUDA libraries weren't installed. Phosphor now checks for
them, falls back to the processor without losing your words, and installs them itself on
two-card machines. Tested on the reference workstation: the mic works on the RTX 3050.

**0.16.2 and 0.16.3** made pictures part of the chat (a chat model like Gemma 4 can't draw,
but it can ask CH6 to, and gets its card back afterwards) and had CH4 measure which experts
really sit on the drive instead of guessing.

**0.16.4** was a start-to-finish audit before telling people about Phosphor: fifteen
findings fixed, from pictures that trampled each other's "done" to an install script that
trusted a version name it was about to delete a folder with. Every finding, and the ones
that turned out not to be bugs, is in [AUDIT-0.16.4.md](AUDIT-0.16.4.md).

**0.17.0** turned Phosphor Link around. Until then the phone app was meant to be a
remote control for the panel; the first one (pairing, a QR reader, the token in the
Keystore) was built in a workspace that was later cleared and never pushed, and only its
design survived. It came back as a chat app, in this repository: the phone asks, the
computer answers with its own tools and keeps the chats. The desktop's answer loop was
lifted out of the voice engine so both are answered by the same code. Testing it against
a real model and the real Wikipedia found that 0.16.4's "plain" User-Agent had quietly
broken Wikipedia lookups.

**0.18.0** added characters: cards for role-play, co-writing and screenwriting, a story
so far the model keeps up to date, and the whole story as one Markdown file that can be
edited and loaded back, on the computer and from the phone. The instructions were tuned
on what a small real model actually did with them.
