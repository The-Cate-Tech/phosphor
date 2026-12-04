# Roadmap

What is planned, in order, and what is only an idea. Updated with every version; the
reasons behind each choice go in DECISIONS.md once it is built.

## Next

0. **0.16.0: built** (2026-12-04; see CHANGELOG and DECISIONS). Kept here as the agreed
   list it was built from, checked item by item against Grok's handoff (anything from it
   not listed here stays out, including the welcome-text sentence about Simple):
   - A **View** setting, Simple / Full, separate from the looks (every look works in
     both). Not "Simple" as another look.
   - The first welcome screen asks "Just chat" or "Full instrument panel", with **Just
     chat** pre-selected; changeable any time.
   - The switch lives in the ⚙ menu and as a SIMPLE VIEW button in the Full panel's
     SYSTEM group. No /view command, no keyboard shortcut.
   - Simple view: a real chat window (message bubbles) on the same engine, with a bar:
     model, 🎤 (click to talk, click again to send), 🖼, a ⚙ menu, "Open full panel".
     It takes the look's colors and font but no scanlines or glow (those stay in Full).
     Voice lights (LISTEN/HEAR/STT/THINK) only in Full.
   - `/image PROMPT` in Simple view makes a picture inline, the same as the 🖼 button.
   - Pictures appear inline in the chat, made by CH6's engine (no second picture system).
   - Switching views never unloads the model or loses the conversation (with a test).
   - README: Simple and Full screenshots side by side; a DECISIONS entry (view, not look).
   - Wording: KEEP A COPY reads "Save current engine as backup".
   - Optional **SearXNG** search on your own computer: `[web] search = "searxng"`, on
     127.0.0.1 only, no account or key. The README gives one Podman command; Phosphor
     notices it running and offers to switch. Phosphor never runs containers itself.
1. **0.14.x, after the first real pictures:** fix what Dennis's first run finds; then
   **PICK FOR ME for pictures** (Z-Image Turbo, Apache-2.0, as a one-press starter set),
   picture-engine memory as its own row on CH5, and seconds per picture in `/bench`.
2. **Phosphor Link for Android, 0.2.0:** the app remembers a computer by its Tailscale
   name as well as its address, so a new tailnet or address doesn't break it; a QR reader
   that copes with glare and small codes; the "expired" message found and fixed; then
   milestone 2 (chat, models, settings, the context warning).

## Ideas, not yet decided

- **Picture to video:** Wan 2.2 TI2V starts from a picture as well as a prompt; CH6 could
  send the shown picture as the first frame.
- **More picture families:** FLUX.2 klein 4B (Apache-2.0), Lumina 2, the Wan 14B pair,
  LTX video: each needs its parts and a real test first.
- **A CUDA picture engine** built from source by an installer step, if Vulkan turns out
  much slower than llama.cpp's CUDA on the same card.

- **Network view:** which programs Phosphor started hold network connections, read from
  /proc (the measurement Dennis planned for Qwen-family models).
- **A/B benchmark:** `/bench ab` runs the same model twice with one setting changed (MTP,
  a card off, context) and shows the difference with its spread.
- **Model notes:** a line of your own per model, shown in MODEL and on CH3.
- **Session export:** a conversation with its settings and timings, as Markdown.
- **Power and temperature budget:** stop or slow a long `/bench all` when a card runs hot.
