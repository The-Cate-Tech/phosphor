# Roadmap

What is planned, in order, and what is only an idea. Updated with every version; the
reasons behind each choice go in DECISIONS.md once it is built.

## Next

1. **Phosphor Link for Android** (`android/`, in this repository): the chat app for
   0.17.0's chats. Pairing by QR (glare-proof) or by hand, the computer remembered by its
   Tailscale name as well as its address, the token in the Android Keystore; a chat list;
   a chat with bubbles, streaming, a model chip and a thinking chip; tool steps as small
   collapsible lines; pictures inline; loading and unloading models. The look of the
   Simple view in MODERN's colours, the new icon. Built by GitHub with each release.
2. **Network view:** which programs Phosphor started hold network connections, read from
   /proc, so you can see whether a model (or its engine) reaches out on its own. Dennis
   planned to measure this for Qwen-family models.
3. **Pictures, from 0.14's list:** PICK FOR ME for picture models (Z-Image Turbo,
   Apache-2.0, as a one-press starter set), CH6's memory as its own row on CH5, and seconds
   per picture in `/bench`.
4. **Tested only against stand-ins so far:** MTP with a real `-MTP` model, Strata with a
   card switched off, CH4's drive measurement with LM Studio and Strata. Each needs one
   run on real hardware.
5. **Where people install from:** Flathub, or a repository of Cate-Tech's own.

Built, for the record: 0.16.0 (the Simple view and SearXNG, from Grok's handoff; see
CHANGELOG and DECISIONS), 0.16.x (pictures from the chat, the drive in CH4, the audit,
the icon), 0.17.0 (Link chats on the computer).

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
