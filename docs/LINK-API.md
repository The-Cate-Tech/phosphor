# Phosphor Link API

For anyone writing an app that talks to Phosphor: the Android app first, a script, or
another Phosphor (that's what `/remote add` does). Version 2, since Phosphor 0.17.0:
version 1 (0.11 to 0.16) plus **chats kept on the computer** (`/v1/chats`). Everything in
version 1 still works unchanged; `GET /v1/link` says `"api": 2`.

## The deal

- **Off until the user switches it on** (`/link on` in Phosphor). It is remembered.
- **Tailscale only.** The server listens on the computer's Tailscale address
  (`100.x.y.z`) and nowhere else. Requests from outside `100.64.0.0/10` or
  `fd7a:115c:a1e0::/48` get `403`, whatever they carry.
- **A token on every request:** `Authorization: Bearer <token>`. Ten wrong tokens from
  one address lock that address out for five minutes (`429`).
- **Plain HTTP inside the tailnet.** WireGuard already encrypts and authenticates every
  packet between the two devices, so there is no TLS on top. If you want HTTPS anyway,
  `tailscale serve` can put Tailscale's own certificate in front of it.
- Nothing is sent anywhere but the two devices. The computer may reach Hugging Face only
  when its user downloads a model, never because of a Link request.

## Pairing

`/link pair` on the computer shows a QR code holding one URI:

```
phosphor+link://100.101.102.103:8765/?t=<token>&n=<name>&v=1
```

| part  | meaning                                                   |
|-------|-----------------------------------------------------------|
| host  | the computer's Tailscale IPv4 address                     |
| port  | 8765 unless the user changed `[link] port`                |
| `t`   | the token (43 characters, URL-safe base64)                |
| `n`   | what to call this computer ("Phosphor" unless `[link] name` is set) |
| `v`   | the API version, 1                                        |
| `h`   | (since 0.17.0, when Tailscale gives one) the computer's Tailscale name, e.g. `workstation.tail1234.ts.net`: try it when the address stops answering |

Base URL: `http://<host>:<port>`. Keep the token like a password (Android Keystore /
EncryptedSharedPreferences). `/link new-token` on the computer replaces it, which unpairs
every device: the app then gets `401` and should offer to scan again.

### Android and GrapheneOS notes

- The Tailscale app has to be connected (it is a VPN profile; GrapheneOS's "Always-on VPN"
  works with it). Without it the address doesn't route and requests time out.
- Android blocks cleartext HTTP by default. Allow it for this traffic in
  `network_security_config.xml` (it is inside WireGuard), for example
  `<base-config cleartextTrafficPermitted="true"/>`, or put `tailscale serve` in front
  and use its `https://<machine>.<tailnet>.ts.net` name instead.
- Long requests are normal: loading a big model can take minutes, a full benchmark about
  one. Use generous read timeouts (15 minutes for `/v1/models/load`).

## Errors

Every error is JSON with the status code repeated:

```json
{"error": {"message": "missing or wrong token (pair again: /link pair on the computer)", "code": 401}}
```

| code | when                                                                    |
|------|-------------------------------------------------------------------------|
| 400  | a malformed request (the message says what's missing)                   |
| 401  | no token or the wrong one                                               |
| 403  | not from a Tailscale address                                            |
| 404  | no such endpoint, model, or no benchmark yet                            |
| 409  | a model is already loading, a benchmark is already running, or nothing to unload |
| 413  | the body is too big (8 MB for JSON, 32 MB for audio)                    |
| 415  | audio that can't be decoded                                             |
| 429  | locked out after too many wrong tokens                                  |
| 502  | the model server on the computer isn't answering                        |
| 503  | no model loaded, a model loading, or the voice/Whisper switched off     |
| 504  | the computer's window didn't answer in time (it may be very busy)       |

## Endpoints

### `GET /v1/link` — who and what

```json
{
  "app": "phosphor", "version": "0.12.0", "name": "Workstation",
  "model": {"id": "Qwen3.6-35B-A3B-UD-Q4_K_XL", "engine": "llamacpp",
            "ready": true, "context": 32768},
  "voice": {"transcribe": true, "speak": true, "whisper_loaded": false},
  "task": "chat", "machine": "AMD Ryzen 9 5900X / RTX 4070 Ti SUPER",
  "loading": false, "api": 2, "answering": null,
  "thinking": {"can_think": true, "can_turn_off": true, "levels": true,
               "note": "Off always works. Low, Medium and High are passed to the model; many models treat them alike."},
  "tools": [{"name": "web_search", "label": "Web search"},
            {"name": "wikipedia", "label": "Wikipedia"}],
  "pictures": true
}
```

Poll this (every few seconds at most) to show "loading..." while `loading` is true.
Since 0.17.0 it also says what a chat can use with the loaded model: `thinking` (whether
it thinks, whether thinking can be switched off, whether the levels mean anything, and a
sentence to show), `tools` (the ones switched on in Phosphor's TOOLS menu right now),
`pictures` (the computer can draw one now; since 0.18.1 `pictures_note` says why not
when it can't), and `answering` (the chat being answered, or null).

### `GET /v1/models` — what it can switch to

OpenAI's list shape, with Phosphor's extras:

```json
{"object": "list", "data": [
  {"id": "Qwen3.5-9B-Q4_K_M", "object": "model", "owned_by": "phosphor",
   "engine": "llamacpp", "loaded": false, "size_gb": 5.7, "params": "9B",
   "quant": "Q4_K_M", "license": "apache-2.0", "runs": true, "note": ""}
]}
```

`runs: false` means Phosphor already knows it won't load on that computer's llama.cpp
(`note` says why: "not a chat model", "crashed on b12017", ...). Show it greyed out.

### `POST /v1/models/load` — switch model

```json
{"model": "Qwen3.5-9B-Q4_K_M"}
```

Waits until the model is loaded, then `{"ok": true, "model": "Qwen3.5-9B-Q4_K_M"}`.
`409` if another load is under way. Chat requests during a load get `503`.

### `POST /v1/models/unload` — free the computer's memory (since 0.12.1)

No body. Takes the loaded model out of memory, the same as ⏏ UNLOAD on the computer, and
answers `{"ok": true, "unloaded": "Qwen3.5-9B-Q4_K_M"}`. Chat then gets `503` until
`/v1/models/load` loads one again. `409` when nothing Phosphor can unload is loaded
(Strata and other servers manage their own memory) or while a model is loading.

### `POST /v1/chat/completions` — chat

The OpenAI Chat Completions API, passed to the loaded model's server unchanged except
`model`, which is always the loaded one. `stream: true` gives server-sent events
(`data: {...}` lines, ending with `data: [DONE]`), exactly as llama.cpp, LM Studio or
Strata sends them; reasoning arrives in `delta.reasoning_content` where the model thinks.
`tools` work when the model supports them. The conversation lives in the app: send the
whole history each time, as with any OpenAI-style server.

```json
{"messages": [{"role": "user", "content": "Hello"}], "stream": true,
 "temperature": 0.7, "max_tokens": 700}
```

### `POST /v1/audio/transcriptions` — speech to text

Whisper on the computer. Either OpenAI's multipart form (a `file` field, other fields
ignored) or the raw audio as the body with its `Content-Type` (`audio/wav`, `audio/ogg`,
`audio/webm`, `audio/mp4`, `audio/aac`, `audio/mpeg`, `audio/flac`). Anything PyAV
decodes works, so Android's `MediaRecorder` output (AAC in MP4, or Opus in Ogg/WebM) can
be sent as is. 16 kHz mono 16-bit WAV skips decoding entirely.

```json
{"text": "what's the weather like on Mars"}
```

The first request after the computer starts may take a few seconds longer while Whisper
loads (`voice.whisper_loaded` in `/v1/link`).

### `POST /v1/audio/speech` — text to speech

```json
{"input": "Hello from Phosphor."}
```

Returns `audio/wav` (16-bit mono, at the voice's own rate: 24000 Hz for Kokoro, the
default since 0.12, 22050 Hz for most Piper voices; read it from the WAV header) in the
voice chosen on the computer (`/voice`). Up to 4000 characters per request: send long answers a sentence or two at a
time, which also lets playback start sooner. Markdown and emoji are removed before
speaking.

### `POST /v1/bench` — benchmark the loaded model

```json
{"mode": "quick"}
```

`quick` is one 300-token run (a few seconds); `full` adds two more runs, a long-prompt run
for reading speed, and the computer's hardware sampled throughout (about a minute). The
result is recorded on the computer like any `/bench`, shown on its CH2, and returned:

```json
{"model": "Qwen3.5-9B-Q4_K_M", "params": "9B", "quant": "Q4_K_M", "engine": "llama.cpp (cuda)",
 "build": "b12017", "context": 32768, "mode": "quick", "runs": 1, "tok_s": 93.7,
 "prompt_tok_s": null, "first_token_s": 0.21, "counts": "server",
 "gpu": "RTX 4070 Ti SUPER", "gpu_mem": "16 GB", "...": "..."}
```

### `GET /v1/bench/last` and `GET /v1/bench/card.png`

The last result (same shape), and its stats card as a 1200×630 PNG in the look the
computer uses, ready to share. `404` until there is a result.

### Pairing with a short code (since 0.18.0)

`/link pair` also shows the computer's Tailscale name and a code like `K7QM-4XRP`: easier
to type than the long code. The app resolves the name (it must come out as a Tailscale
address) and sends:

```
POST /v1/pair        (no token: this is how the app gets one)
{"code": "K7QM4XRP"}
```

The right code, within ten minutes, answers once with `{"token": "...", "name": "...",
"port": 8765, "dns": "workstation.tail1234.ts.net", "api": 2}`. Case, spaces and dashes
don't matter. A wrong code answers `401`; five wrong tries cancel the code, and every
wrong try counts toward the address's lockout (ten in five minutes). Tailscale peers
only, like everything else.

The QR is drawn dark on light since 0.18.0. Before that it was drawn light on dark, which
scanners that don't try inverted codes can't read; the app reads both.

## Chats (since 0.17.0)

The chats live on the computer, in Phosphor's data folder (`link/chats/<id>.json`,
readable by its user only; pictures in `link/media/<id>/`). The phone keeps nothing but
the token: a lost or wiped phone loses no conversation, and `/chats` on the computer
reads the same chats.

A message is answered by the same loop as a question typed on the computer: Phosphor's
own tools (web search through the user's SearXNG or DuckDuckGo, Wikipedia, reading a
page, pictures through CH6), the same lookup limit, the same retry when thinking runs out
of room. The app sends text and gets events; it never sees the model's raw tool exchange.

One message is answered at a time (another gets `409` until it is done or stopped).

### `GET /v1/chats`, `POST /v1/chats`

```json
{"object": "list", "data": [
  {"id": "3f9c0a1b2c3d4e5f", "title": "Cyrix memories", "created": 1765000000.1,
   "updated": 1765000300.4, "model": "Qwen3.5-9B-Q4_K_M", "messages": 6,
   "preview": "The 6x86 ran hot because..."}
]}
```

Newest first. `POST /v1/chats` with `{"title": "..."}` (or `{}`) starts one and answers
`201` with the whole chat. A chat without a title is named after its first message.

### `GET /v1/chats/<id>`

```json
{"id": "3f9c0a1b2c3d4e5f", "title": "Cyrix memories", "thinking": "medium",
 "model": "Qwen3.5-9B-Q4_K_M", "answering": false, "messages": [
   {"role": "user", "content": "Why did the 6x86 run hot?", "time": 1765000000.2},
   {"role": "assistant", "content": "It drew more power than...", "thought": "...",
    "tools": [{"name": "web_search", "args": {"query": "Cyrix 6x86 heat"},
               "result": "first 1500 characters", "ok": true}],
    "pictures": [{"name": "cpu.png", "url": "/v1/media/3f9c0a1b2c3d4e5f/cpu.png",
                  "caption": "z-image-turbo"}],
    "notes": [], "stats": {"seconds": 8.4, "tool_rounds": 1, "ctx_tokens": 1830},
    "model": "Qwen3.5-9B-Q4_K_M", "thinking": "medium"}
]}
```

`answering: true` means an answer is being written in it right now (the app left and
came back): show it as busy and fetch again in a few seconds. An assistant message may
carry `"stopped": true` (stopped from the app) or `"error": true` with the reason in
`notes`.

### `POST /v1/chats/<id>/messages` — ask, and watch it answer

```json
{"text": "What's new in Rocky Linux 10.3?", "thinking": "medium"}
```

`thinking` is `off`, `low`, `medium` or `high`. The question is saved at once. The
answer streams back as server-sent events, one JSON object per `data:` line:

| `type`      | fields                       | show it as                                   |
|-------------|------------------------------|----------------------------------------------|
| `start`     | `chat`, `model`, `thinking`  | "thinking..."                                |
| `thought`   | `text`                       | add to the collapsed thinking                |
| `answer`    | `text`                       | add to the answer                            |
| `reset`     | (none)                       | what came so far was thinking: clear it      |
| `tool`      | `name`, `args`, `cue`        | a step: "Searching the web." with its args   |
| `tool_done` | `name`, `ok`, `preview`      | that step finished (or failed)               |
| `picture`   | `name`, `url`, `caption`     | the picture, fetched from `url`              |
| `state`     | `state`                      | `thinking` or `searching`                    |
| `info`      | `text`                       | a small note ("Lookup limit reached...")     |
| `done`      | `message`                    | the saved message, as in `GET` above         |
| `error`     | `text`                       | something broke after the answer started     |

If the connection drops, the answer still finishes and is saved: fetch the chat again.
Errors before the stream starts are ordinary JSON errors: `400` (empty, or a bad
`thinking`), `404` (no such chat), `409` (another answer is running), `413` (over 64 KB),
`503` (no model loaded, or one is loading).

Pictures from CH6 are drawn when the answer's text is done: CH6 borrows the graphics card,
and the chat model is loaded again afterwards, so the `picture` event can come a minute
or two after the last `answer` piece. The picture also shows on the computer.

### `POST /v1/chats/<id>/stop`

Stops the answer being written in that chat: `{"ok": true, "stopped": true}`. What was
written so far is kept, marked `stopped`.

### `POST /v1/chats/<id>/rename`, `DELETE /v1/chats/<id>`

`{"title": "..."}` renames. `DELETE` (or `POST .../delete`, for clients without DELETE)
removes the chat and its pictures; `409` while it is answering.

### `POST /v1/chats/<id>/picture` — a picture, drawn on the computer (since 0.18.1)

`{"prompt": "a lighthouse in a storm"}`. CH6's picture engine draws it; no chat model is
needed. The answer streams like a message: `start`, `tool` (`generate_image`),
`picture`, `tool_done`, `done`. The request is kept in the chat as a user message
`/image <prompt>` with `"picture_request": true`, and is never sent to the chat model.
A message whose text is `/image <prompt>` (or `/draw`, `/picture`) is treated the same.
`503` at once, with the reason, when the computer can't draw right now (the same
reason as `pictures_note`).

### Characters (since 0.18.0)

`GET /v1/characters` lists the computer's character library:

```json
{"object": "list", "data": [
  {"id": "ana-ruiz", "name": "Ana Ruiz", "mode": "roleplay", "mode_label": "role-play",
   "you_play": "Marcus Hale", "about": "A night-shift homicide detective in 1987 Miami..."}
]}
```

`POST /v1/chats {"character": "ana-ruiz"}` starts a chat with that character. The chat
gets its own copy of the card (`"character": {...}` in the chat, with `name`, `mode`,
`you_name`, `memory` and the rest), so its story so far is its own; thinking starts at
`off`, and the character's opening line, if any, is the first message (`"opening": true`).
Every message in it is answered with the card's instructions and the STORY task's
sampling, and the model is stopped if it starts writing the user's character.

`POST /v1/chats/<id>/remember` has the model write the story so far into the chat's card:
`{"ok": true, "memory": "..."}`. It can take a minute on a big model; `409` while an
answer is being written, `400` for a chat without a character.

`GET /v1/chats/<id>/export` gives the chat as Markdown (`text/markdown`, with a file
name): for a character chat, the handoff document (the card, the story so far and the
conversation), which Phosphor on the computer loads back with `/story load`; for any
other chat, a plain transcript.

`GET /v1/chats/<id>/export?format=fountain` (0.18.3) gives a character chat's script as a
Fountain screenplay (`.fountain`): a title page, then everything the model wrote, tidied
into screenplay form; the user's directions are left out. `400` for a chat without a
character.

### `GET /v1/media/<id>/<name>`

A picture (or video) from that chat, as named in its `pictures`. Only files the chat was
given are served: copies made in its own folder, never a path on the computer.

## Using another Phosphor as an engine

Phosphor itself is a client of this API: `/remote add <pairing code>` on one computer
lists the other's models on MODEL's REMOTE tab, `/v1/models/load` loads the one you pick,
and chat goes through `/v1/chat/completions`. Speech to text and the voice stay on the
computer you're sitting at.
