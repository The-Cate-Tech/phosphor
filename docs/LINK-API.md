# Phosphor Link API

For anyone writing an app that talks to Phosphor: the Android app first, a script, or
another Phosphor (that's what `/remote add` does). Version 1, since Phosphor 0.11 (unchanged
in 0.12).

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
  "loading": false
}
```

Poll this (every few seconds at most) to show "loading..." while `loading` is true.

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

## Using another Phosphor as an engine

Phosphor itself is a client of this API: `/remote add <pairing code>` on one computer
lists the other's models on MODEL's REMOTE tab, `/v1/models/load` loads the one you pick,
and chat goes through `/v1/chat/completions`. Speech to text and the voice stay on the
computer you're sitting at.
