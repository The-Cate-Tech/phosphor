# Roadmap

What is planned, in order, and what is only an idea. Updated with every version; the
reasons behind each choice go in DECISIONS.md once it is built.

## The very next update: what's left of it

Built in 0.20.0 (see CHANGELOG and DECISIONS): Phosphor apps as tools under TOOLS, with the
warning before every link, and CH7 showing and searching the guides of the installed apps.
[docs/APPS.md](APPS.md) is how it works. Still open from Dennis's two requests (2026-12-29
and 2026-12-30):

1. **A guide in every app.** Share and Show ship one. Doctor, Rewind, Disk and Shield come
   first, because the model can already use them. Local AI reads whatever is there, so
   nothing waits for the last app.
2. **The measurement.** Done when: with three apps installed, a small model (about 4B)
   answers twenty how-to questions from their guides without inventing a button, and says so
   when a guide doesn't have the answer. `scripts/guides-dataset.py` makes the questions; it
   needs a real model and three guides. Not run yet.
3. **"Load this app's instructions first"** (Dennis, 2026-12-30, asked for with Phosphor Show):
   a switch beside each linked app, **optional and off by default**. When it's on, the "For a
   local AI" section of the app's guide goes to the model as its first input, so it knows the
   app's tools before the first question. Say what it costs (Show's is about 800 tokens). When
   it's off, nothing changes: the model gets the passages that fit a question. Small models
   need it most. Show's guide has that section; the other apps still need one: when to use the
   tools, when not to, and what to ask the person first.
   With it, **a how-to page for controlling an app**, from the app's row under TOOLS: how to
   allow it on both sides, what you can say, what it can't do. Show's guide has it under
   "Phosphor Show and a local AI". To be built after Dennis has tested the other apps.
4. **Finding by meaning.** "How do I get photos off my phone?" doesn't find Share's "files
   from my phone", because the lookup matches words. A small embedding model would; it has
   to run on the processor in milliseconds and ship offline, or it isn't worth it.
5. **A refusal as a field in the contract** (format 2), instead of reading "don't ask again"
   from the app's sentence.
6. **With a real desktop:** a yes and a no in Doctor's, Shield's and Share's own windows,
   started by a real model. So far the apps were driven by Local AI's toolbox without a
   desktop or a model.

## Hand-offs to the other apps

(Dennis, 2026-12-23: "what connects to what other app, where and why".) The tools above
let the model *ask* an app. These let *you* send something from Local AI to an app, with a
button. Each waits for the app's own side; in the order those are ready:

- **Share: "Send to a device"**: built in 0.20.0 for the picture or video on CH6 (and
  `/send FILE` for anything). Still to do: the same button for a saved story or transcript,
  and in the Simple view's picture bubbles.
- **Notes: "Keep as a note"** for an answer or a selection. Needs a way in on Notes' side.
- **Date: "Remind me"**: the model proposes a date and a title, Date shows them, you
  confirm. Date has a bus; Local AI doesn't use it yet.
- **Film: "Open in Film"** for pictures and videos made on CH6.
- **Doc-Docs: "Open as a document"** for a story hand-off or a screenplay (Fountain today).
- **Files: "Show in Files"** instead of the desktop's file manager, where Files is installed.
- **Scan, Read, Convert, Photo** as tools, once each has a connector: "scan this and file it
  under taxes" is a chain of three apps, each step proposed and approved.

## The cast (CH8), next

- **A face of your own**: choose one of the twelve drawings for a character card you wrote,
  so the library's characters can sit on CH8 too.
- **A voice each**: a Kokoro voice per character, switched with them.
- **More of them**, a few at a time, each tried on a small model first. A character a 4B
  model can't hold isn't worth a tile.
- **The cast on the phone** (Phosphor Link and Phosphor U share the card format).

## Also asked for, not built yet

- **Whisper's model, checked** like the engine and the voices (0.19.3 left it to
  faster-whisper).
- **Several PCs at once**: a recipe in PACKAGING.md for a shared engine archive, voices and
  Whisper, with the SELinux notes and how to prune.
- **CUDA and ROCm in one PC**, side by side, through llama.cpp's RPC.
- **The full bug pass on real hardware** on Rocky and RHEL: what 0.20.0's pass covered and
  didn't is in TESTING.md.
- **Windows**, after the RPMs across the suite and Phosphor Petra Installer are finished.

## After that

1. **Strata as an engine, not a model** (friends' feedback, 0.18.11): every model row shows its engine (PHOSPHOR, STRATA, LM STUDIO); a "Runs on Strata" section lists the models Strata has and your own files it can run (read from their GGUF headers); a model both can run gets "Run with: Phosphor | Strata", with measured speeds when benchmarked; Phosphor's own engine stays the default; Strata's model list comes from Strata itself, not a hard-coded Qwen3.6; big downloads are shown (`--plan`) and asked first. Built against the real `strata` command's output, once it is installed on the reference workstation.
2. **Network view:** built in 0.18.10 (`/net`, `/net watch`).
3. **Pictures, from 0.14's list:** PICK FOR ME for picture models (Z-Image Turbo,
   Apache-2.0, as a one-press starter set), CH6's memory as its own row on CH5, and seconds
   per picture in `/bench`.
4. **Tested only against stand-ins so far:** MTP with a real `-MTP` model, Strata with a
   card switched off, CH4's drive measurement with LM Studio and Strata. Each needs one
   run on real hardware.
5. **Where people install from:** the Phosphor repository, since 0.19.0 (Software, Discover
   and dnf on Rocky and RHEL 10). Flathub and the other package formats come after the RPMs
   across the suite are settled (Dennis, 2026-12-30).
6. **Fedora, what 0.21.0 left open.** The package builds, installs and runs on Fedora 45,
   and is published nowhere. To decide and do, in this order:
   - **Where it lives.** A COPR project pointed at this repository ("make srpm",
     `.copr/Makefile`) is the plain route; it needs the maintainer's Fedora account.
   - **NVIDIA on Fedora.** Fedora's llama.cpp has no CUDA and no Vulkan. Either the COPR
     build is made `--with engine_downloads` (Phosphor fetches llama.cpp as elsewhere, which
     Fedora itself wouldn't take), or NVIDIA owners are told to bring their own
     llama-server. Not decided.
   - **`phosphor-packages add` should take only EL 10 packages**, so a release page can
     carry a Fedora RPM without it ever reaching the repository for RHEL and Rocky.
   - **SOFTWARE-MANAGERS.md's wording** on pkcon's exit codes and `dnf -q` should follow
     what was measured (DECISIONS, 0.21.0), since the other apps are built from it.
   - **Fedora Workstation's own Software** uses a dnf5 plugin, not PackageKit; not tried.
     The "ask the dnf5 daemon" step the rule mentions isn't written.
   - **A real desktop.** Nobody has yet opened this package from GNOME or KDE on Fedora,
     spoken into it, or run it on a card.
7. **The smallest starter thinks, or doesn't.** Qwen3 0.6B gets "2+2" wrong with THINK off
   and right with it on, and THINK starts off. Decide whether the starter turns it on.
8. **faster-whisper's model, checked.** whisper.cpp's is checked since 0.21.0; the other
   engine still uses its own downloader.
9. **The search fallback, in a real window.** For 0.21.0 it ran against the real Phosphor
   Search 0.1.0 in a container, by its functions (TESTING). Open: TESTING's list for a
   person, with a model, on a real desktop; saying before the first failed search that
   Phosphor Search's own half is still off (today the first failure says it); a refusal
   as a field instead of a sentence, with format 2 of the contract (item 5 above); the
   same fallback for the search inside `vatican_documents`, if it is wanted there.

Built, for the record: 0.16.0 (the Simple view and SearXNG, from Grok's handoff; see
CHANGELOG and DECISIONS), 0.16.x (pictures from the chat, the drive in CH4, the audit,
the icon), 0.17.0 (Link chats on the computer), 0.17.0 to 0.18.5 (Phosphor Link and Phosphor U,
now in their own repositories: [Link](https://github.com/The-Cate-Tech/phosphor-link), [U](https://github.com/The-Cate-Tech/phosphor-u)),
0.19.0 to 0.19.3 (the RPM, updates through the Phosphor repository, ROCm, checked downloads),
0.20.0 (the other Phosphor apps as tools, their guides on CH7, CH8 CAST), 0.21.0 (the
update check through the software service, a package for Fedora, speech on whisper.cpp,
files that survive a power cut, no proxy between Phosphor and its own model, Phosphor
Search as the last resort for a web search that fails).

## Ideas, not yet decided

- **Picture to video:** Wan 2.2 TI2V starts from a picture as well as a prompt; CH6 could
  send the shown picture as the first frame.
- **More picture families:** FLUX.2 klein 4B (Apache-2.0), Lumina 2, the Wan 14B pair,
  LTX video: each needs its parts and a real test first.
- **A CUDA picture engine** built from source by an installer step, if Vulkan turns out
  much slower than llama.cpp's CUDA on the same card.

- **A/B benchmark:** `/bench ab` runs the same model twice with one setting changed (MTP,
  a card off, context) and shows the difference with its spread.
- **Model notes:** a line of your own per model, shown in MODEL and on CH3.
- **Session export:** a conversation with its settings and timings, as Markdown.
- **Power and temperature budget:** stop or slow a long `/bench all` when a card runs hot.
