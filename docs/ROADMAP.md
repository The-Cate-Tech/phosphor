# Roadmap

What is planned, in order, and what is only an idea. Updated with every version; the
reasons behind each choice go in DECISIONS.md once it is built.

## Next

0. **Strata as an engine, not a model** (friends' feedback, 0.18.11): every model row shows its engine (PHOSPHOR, STRATA, LM STUDIO); a "Runs on Strata" section lists the models Strata has and your own files it can run (read from their GGUF headers); a model both can run gets "Run with: Phosphor | Strata", with measured speeds when benchmarked; Phosphor's own engine stays the default; Strata's model list comes from Strata itself, not a hard-coded Qwen3.6; big downloads are shown (`--plan`) and asked first. Built against the real `strata` command's output, once it is installed on the reference workstation.
1. **Network view:** built in 0.18.10 (`/net`, `/net watch`).
2. **Pictures, from 0.14's list:** PICK FOR ME for picture models (Z-Image Turbo,
   Apache-2.0, as a one-press starter set), CH6's memory as its own row on CH5, and seconds
   per picture in `/bench`.
3. **Tested only against stand-ins so far:** MTP with a real `-MTP` model, Strata with a
   card switched off, CH4's drive measurement with LM Studio and Strata. Each needs one
   run on real hardware.
4. **Where people install from:** Flathub, or a repository of Cate-Tech's own.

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
