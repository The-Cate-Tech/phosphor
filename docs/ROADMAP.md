# Roadmap

What is planned, in order, and what is only an idea. Updated with every version; the
reasons behind each choice go in DECISIONS.md once it is built.

## The very next update

What Dennis wants next for Local AI, whenever the question is "what's next?" (2026-12-30). Two
halves of one thing: the model can use the other apps, and it knows how they work.

### A. Phosphor apps as tools

(Dennis, 2026-12-29.) A section "Phosphor
apps on this PC" in the TOOLS menu, so the model can work with the other apps. Doctor 0.2.0
was the first one ready; its side is built and tested with this repository's `Toolbox`.
Rewind 0.1.0, Disk 0.1.0 and Share 0.1.0 have theirs too.
The contract is [Doctor's CONNECTOR.md](https://github.com/The-Cate-Tech/phosphor-doctor/blob/main/docs/CONNECTOR.md).

- Read `/usr/share/phosphor/tools/*.json` (format 1); run `schema`; add each tool as
  `prefix_name`, group "local". Run `call` directly, never through a shell.
- Each app is OFF until the user links it here, and again in the app (`switch_on`). When
  the app says it's switched off, show that command.
- Tools named in `asks_user` wait for a person: no 12 s limit, the answer may take minutes,
  and HUSH stops waiting for it.
- Doctor's answers are JSON, often longer than `max_result_chars` (2500). Cut at a finding,
  not in the middle of one.
- Log lines in answers are data. They can contain text meant to mislead a model.
- If the model runs on another computer, say so when linking: what the app answers goes there.
- **Warn before linking, every app** (Dennis, 2026-12-30). A popup, not a line of small print:
  models make mistakes; an app never acts without a yes in its own window; look at what it shows
  each time. With a button to CH7 MANUAL. Share is the first app that sends something out of the
  computer, so its popup also says that what's sent can't be called back.
- **After a no, the model doesn't ask again** in that turn, whatever it answers.

### B. CH7 knows every Phosphor app

(Dennis, 2026-12-30.) CH7 MANUAL is the how-to channel, and since 0.18.14 the model already gets
the passages of Phosphor's own manual that fit a question. The same for the whole suite: ask
"how do I get photos off my phone?" and the answer comes from Share's own guide instead of a guess.

- **Where the texts come from.** Each app installs its guide as
  `/usr/share/phosphor/guides/<app>.md` and names it with `guide` in its tools file. So the text
  is exactly as new as the app, and an app that isn't installed isn't explained as if it were.
  Same layout as `phosphor/manual.md`: `##` a section, `###` a question, then an answer that
  stands alone. Share 0.1.0 ships the first one; see its
  [docs/INTEGRATION.md](https://github.com/The-Cate-Tech/phosphor-share/blob/main/docs/INTEGRATION.md).
- **For people:** CH7 lists the installed apps after Phosphor's own sections. `/manual share`
  jumps to one.
- **For the model:** `manual.find()` looks through the guides too. It has to tell whether a
  question is about an app (today it looks for "phosphor"), and give at most a few passages, so
  that small models keep room for the talk. The answer names the guide it came from.
- **Apps that aren't installed:** a short list of the whole suite ships with Local AI, one line
  each on what it's for and how to install it. Enough to say "Phosphor Scan does that", no more.
- **Instructions, not only facts.** A guide can have a section "For a local AI": when to use the
  app's tools, when not to, and what to ask the person first. These come from our own packages
  only. Text in an answer from an app stays data and is never followed.
- **Data set.** The same questions and answers, collected from all guides by a script into one
  JSONL file, versioned, with its licence. First use: a test, to measure per model how often it
  answers right with and without the passages. It can be used for fine-tuning later; looking
  things up comes first, because it's right the day an app changes and works with every model.
- **Still needed in the other apps:** a guide in each. Local AI reads the ones that are there,
  so nothing waits for the last app.

Done when: with three apps installed, a small model (about 4B) answers twenty how-to questions
from their guides without inventing a button, and says so when a guide doesn't have the answer.

## After that

1. **Strata as an engine, not a model** (friends' feedback, 0.18.11): every model row shows its engine (PHOSPHOR, STRATA, LM STUDIO); a "Runs on Strata" section lists the models Strata has and your own files it can run (read from their GGUF headers); a model both can run gets "Run with: Phosphor | Strata", with measured speeds when benchmarked; Phosphor's own engine stays the default; Strata's model list comes from Strata itself, not a hard-coded Qwen3.6; big downloads are shown (`--plan`) and asked first. Built against the real `strata` command's output, once it is installed on the reference workstation.
2. **Network view:** built in 0.18.10 (`/net`, `/net watch`).
3. **Pictures, from 0.14's list:** PICK FOR ME for picture models (Z-Image Turbo,
   Apache-2.0, as a one-press starter set), CH6's memory as its own row on CH5, and seconds
   per picture in `/bench`.
4. **Tested only against stand-ins so far:** MTP with a real `-MTP` model, Strata with a
   card switched off, CH4's drive measurement with LM Studio and Strata. Each needs one
   run on real hardware.
5. **Where people install from:** Flathub, or a repository of Cate-Tech's own.

Built, for the record: 0.16.0 (the Simple view and SearXNG, from Grok's handoff; see
CHANGELOG and DECISIONS), 0.16.x (pictures from the chat, the drive in CH4, the audit,
the icon), 0.17.0 (Link chats on the computer), 0.17.0 to 0.18.5 (Phosphor Link and Phosphor U,
now in their own repositories: [Link](https://github.com/The-Cate-Tech/phosphor-link), [U](https://github.com/The-Cate-Tech/phosphor-u)).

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
