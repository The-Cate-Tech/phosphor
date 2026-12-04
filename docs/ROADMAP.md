# Roadmap

What is planned, in order, and what is only an idea. Updated with every version; the
reasons behind each choice go in DECISIONS.md once it is built.

## Next

1. **0.14.0, CH6 PICTURES** ([CH6-DESIGN.md](CH6-DESIGN.md)): the picture screen, and
   Phosphor's own picture engine (stable-diffusion.cpp's Linux Vulkan build), picture
   models listed by their weights' licence and disclosed. Video (Wan 2.2, LTX) through the
   same engine, marked untested. CH6 lists the picture and video files already in your
   folders, so you can see what you have.
2. **Phosphor Link for Android, 0.2.0:** the app remembers a computer by its Tailscale
   name as well as its address, so a new tailnet or address doesn't break it; a QR reader
   that copes with glare and small codes; the "expired" message found and fixed; then
   milestone 2 (chat, models, settings, the context warning).

## Ideas, not yet decided

- **Network view:** which programs Phosphor started hold network connections, read from
  /proc (the measurement Dennis planned for Qwen-family models).
- **A/B benchmark:** `/bench ab` runs the same model twice with one setting changed (MTP,
  a card off, context) and shows the difference with its spread.
- **Model notes:** a line of your own per model, shown in MODEL and on CH3.
- **Session export:** a conversation with its settings and timings, as Markdown.
- **Power and temperature budget:** stop or slow a long `/bench all` when a card runs hot.
