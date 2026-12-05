# Licensing: what Phosphor is, what it stands on, and how that stays true

Written for Phosphor 0.12.0, the first public release, on 2026-11-09. This is the
reasoning behind [LICENSE](../LICENSE), [THIRD-PARTY.md](../THIRD-PARTY.md) and
[TRADEMARKS.md](../TRADEMARKS.md). It is not legal advice: nobody involved is a lawyer.
It is a careful reading of each project's own licence, done in the open so that anyone
can check it.

## The decision

**Phosphor is GPL-3.0-or-later.** Copyright (C) 2026 Dennis Godowsky. Every source file
says so in its first two lines (`SPDX-License-Identifier: GPL-3.0-or-later`).

Why the GPL, and why version 3:

1. **The program as shipped is GPL-3.0 whatever Phosphor's own files say.** Piper
   (GPL-3.0-or-later) is imported into Phosphor's process and carries espeak-ng
   (GPL-3.0-or-later). The FFmpeg inside PyAV, which faster-whisper needs, is built with
   `--enable-version3` and links x264 and x265, which makes it GPL-3.0. An MIT or Apache
   Phosphor would still reach people as one GPL-3.0 program, so a permissive licence
   would only have looked more open than it is.
2. **GPL-2.0 can't hold these parts.** Piper and espeak-ng are "version 3 or later", so
   they can't join a GPL-2.0-only program. Apache-2.0 (huggingface_hub, tokenizers,
   requests) is compatible with GPL-3.0 and not with GPL-2.0.
3. **Kokoro needs espeak-ng too.** Its phonemes come from espeak-ng, here through Piper's
   bridge. Under a permissive Phosphor that would have been a problem. Under the GPL it
   isn't.
4. **It matches what Phosphor is for.** Phosphor is a private, local, open tool. The GPL
   keeps every shared version of it open, with its source. Nobody can take it closed.
5. **"Or later"** lets Phosphor follow the FSF if a GPL-4 ever fixes something, as Piper
   and espeak-ng already allow.

AGPL was considered and isn't needed. Phosphor Link serves your own devices over your own
tailnet, not the public, so the AGPL's network clause would add nothing.

**The names stay with their owner.** "Phosphor by Cate-Tech", "Cate-Tech" and the logo
belong to Dennis Godowsky ([TRADEMARKS.md](../TRADEMARKS.md)). The GPL covers the code,
not the names, so forks rename. Firefox and Debian work the same way. It stops a changed
program from being passed off under a name people trust.

**Contributions** come in under the same licence, signed off with the Developer
Certificate of Origin ([CONTRIBUTING.md](../CONTRIBUTING.md)).

## The audit (2026-11-09)

Every Python package Phosphor installs was read from its own metadata (`*.dist-info`):
licence expression, classifiers and licence files. Native libraries inside the wheels
were listed from the wheels themselves (`*.libs/`), and FFmpeg's build flags were read
out of the shipped `libavutil` binary. Models and voices were read from their model
cards, and voices also from the licence pages of the recordings they were trained on.

### Code

| part | licence | with GPL-3.0-or-later |
|---|---|---|
| PySide6 / shiboken6 / Qt 6 | LGPL-3.0-only, GPL-2.0-only or GPL-3.0-only (choice) | yes: used under LGPL-3.0 (or GPL-3.0) |
| pyte | LGPL-3.0 | yes |
| Piper, espeak-ng | GPL-3.0-or-later | yes, and they set the floor |
| PyAV | BSD-3-Clause | yes |
| FFmpeg in PyAV (with x264, x265) | GPL-3.0 as built (`--enable-version3`) | yes |
| faster-whisper, CTranslate2, onnxruntime, gguf, Whisper weights | MIT | yes |
| numpy (with OpenBLAS, libgfortran), segno, protobuf, PyAV's helpers | BSD-style; libgfortran GPL-3.0 with the runtime exception | yes |
| huggingface_hub, tokenizers, requests, flatbuffers, packaging | Apache-2.0 | yes (with GPL-3.0; not with GPL-2.0) |
| certifi, tqdm | MPL-2.0 | yes |
| typing_extensions | PSF-2.0 | yes |
| llama.cpp, Strata | MIT, run as separate programs | yes |
| NVIDIA CUDA libraries | NVIDIA's terms | never shipped by Phosphor; your computer fetches them |

### Voices

| voice | weights | the recordings it learned from | listed? |
|---|---|---|---|
| Kokoro 82M | Apache-2.0 | public domain, Apache/MIT, CC BY, synthetic | **yes, the default** |
| Piper LibriTTS-R (medium) | MIT | LibriTTS-R, CC BY 4.0 | **yes, the light one** |
| Piper Lessac (the default before 0.12) | MIT label | Blizzard 2013 Lessac: research only, no commercial use, no redistribution | **no** |
| Piper Ryan | MIT label | RyanSpeech: CC BY-NC-SA 4.0 | no |
| Piper HFC female | MIT label | Hi-Fi-CAPTAIN: CC BY-NC-SA 4.0 | no |
| Piper Amy | MIT label | "see the Mimic 3 voices repository": not confirmed | no (until confirmed) |
| Chatterbox | MIT, every output watermarked (Perth) | not stated in full | not yet: needs PyTorch, measured first |
| Orpheus 3B | Apache-2.0 label | fine-tuned from the gated Llama 3.2 3B, whose own licence may still apply | no (until clear) |
| XTTS-v2, Fish-Speech | Coqui's non-commercial model licence; CC BY-NC-SA (as published when last looked at; not re-read for 0.12) | | no |

**The rule for voices:** a voice is listed only if BOTH its weights and its training
recordings are under Apache-2.0, MIT, BSD, CC0 or CC BY. No NonCommercial, no
ShareAlike, no research-only. A repository's "MIT" label is not enough, because it often
covers only the repository and not the recordings. Lessac is the example: labelled MIT,
trained on research-only data.

**About Kokoro's training data:** its author says part of it is synthetic audio made with
commercial TTS services. The weights are Apache-2.0 and the author publishes them as
such. Whether those services' terms reach the model is the author's question to answer,
not something a user of the weights inherits under any licence we know of. Phosphor
lists Kokoro, and says this plainly (in `/voice` and here) rather than hide it.

**Voices you add yourself** (any Piper voice through `phosphor --get-voice NAME`, or a
file you put in the voices folder) are your choice. Phosphor still plays them, and it
says what it knows about their recordings: Lessac, Ryan and HFC are flagged by name.

### Language models

PICK FOR ME and `/get` list only Apache-2.0 models (`phosphor/catalog.py`, checked
against Hugging Face when each entry was added). Models you bring yourself keep their own
licences, which MODEL shows from each file's header.

### Picture models (0.14.0)

Phosphor lists no picture model; it runs the ones you bring, with stable-diffusion.cpp
(MIT, a separate program like llama.cpp). A picture model also needs a text encoder and a
VAE. When one is missing, Phosphor names the file, its size, its source and its licence,
and fetches it only on yes. All are Apache-2.0 except Qwen Image 2.1's VAE, which is
under Qwen's research licence (non-commercial use only): the question says so, because
someone who has that model should know what its pictures may be used for. Phosphor never
offers that VAE on its own, only for a Qwen Image 2.1 file already in your folder.

## What the GPL asks of each release, and how Phosphor does it

| obligation | how |
|---|---|
| The licence text goes with the program | `LICENSE` in the source and the AppImage |
| Copyright and licence notices in the source | the two-line header in every file, checked by `tests/test_licences.py` |
| Other parts' licence texts go with the program | each package's own `*.dist-info/licenses/`, plus `licenses/` for the packages whose wheels ship none (Qt/PySide6, tokenizers, flatbuffers, CTranslate2). The AppImage copies all of them into `usr/share/doc/phosphor/` |
| Source for GPL/LGPL object code in the AppImage | `Phosphor-<version>-sources.tar` beside the AppImage on each release page, and the written offer in THIRD-PARTY.md |
| LGPL: you can swap in your own Qt | the AppImage keeps Qt as separate shared libraries. Extract it (`--appimage-extract`), replace them, run `AppRun` |
| CC BY credit for LibriTTS-R | THIRD-PARTY.md |
| No warranty, stated | GPL sections 15 and 16, and `/licence` |

## The phone apps (0.18.3)

Phosphor Link and Phosphor U are GPL-3.0-or-later too, and each APK is its own
distribution, so each carries everything the licences of its parts ask, inside the APK
(`assets/licenses/`), shown on a **Licences** screen (Link: ⋮ → About & licences; U:
Settings → Licences and source):

| obligation | how |
|---|---|
| The GPL text goes with the app | `COPYING.txt`, the same text as `LICENSE` (the test checks they're identical) |
| Where the source is | `NOTICES.md` names the repository and the version's tag; GitHub's build log shows the APK made from it. Phosphor U's native code is built from llama.cpp's source at a pinned commit; its fetched parts are pinned by SHA-256 (`scripts/fetch-u-parts.sh`) |
| Apache-2.0: the licence, and any NOTICE file | `Apache-2.0.txt`; ZXing's `NOTICE` (Link); LiteRT-LM's `LICENSE` and its 2 MB `THIRD_PARTY_NOTICE.txt` (U, taken from the pinned library itself) |
| MIT: each copyright line with the permission notice | `MIT-and-public-domain.txt` (U): llama.cpp/ggml, nlohmann/json, cpp-httplib, Whisper, and subprocess.h's public-domain dedication, copied from their own files |
| ONNX Runtime's own third-party notices (protobuf, abseil and more, inside sherpa-onnx) | `onnxruntime/LICENSE` and `onnxruntime/ThirdPartyNotices.txt`, from ONNX Runtime 1.28.0's release (the library inside sherpa-onnx 1.13.8 is 1.28.2, whose notices weren't published apart from it) |
| GPL data inside the app: espeak-ng's dictionaries (U, with Kokoro) | covered by `COPYING.txt`; `NOTICES.md` names espeak-ng's source |
| The models | Kokoro's licence is `voice/kokoro/LICENSE` in the APK; Whisper's is in the MIT file. Models you download carry their own licence on their pages |

Every part allows being inside a GPL-3.0 app: Apache-2.0, MIT and public domain flow into
GPL-3.0; espeak-ng's data is GPL-3.0 itself.

`tests/test_apk_licences.py` fails when a library is added to either app without a line
in its `NOTICES.md`, when a file `NOTICES.md` names is missing, when `COPYING.txt` differs
from `LICENSE`, or when the LiteRT-LM or llama.cpp versions in the build and the notices
disagree.

## Keeping it true

`tests/test_licences.py` runs with the rest of the suite and fails when:

- a source file lacks the SPDX and copyright header
- `LICENSE` isn't the GNU GPL-3.0 text, word for word (checked by its SHA-256)
- the version in `pyproject.toml` could disagree with `phosphor/__init__.py`
- any package Phosphor installs, however indirectly, has a licence outside the allow-list
  (MIT, BSD, ISC, Apache-2.0, PSF, MPL-2.0, LGPL-3.0, GPL-3.0, Zlib, CC0, 0BSD), or one
  that isn't known at all
- a package ships no licence text and `licenses/` doesn't cover it
- a voice in `phosphor/voices.py` doesn't meet the rule above

A new dependency, voice or model therefore can't arrive unchecked. Adding one means
adding it here and to THIRD-PARTY.md, with the licence read from its source.

## Development before 0.12

Phosphor was written from 0.1.0 (2026-11-01) to 0.11.1 (2026-11-06) without a licence
file. Without one, nobody but its author had any right to use, copy or share it. Those
versions were never published. The only copies went to their author.

When the repository goes public it keeps that whole history, so anyone can see how
Phosphor came to be. **Dennis Godowsky, the copyright holder, licenses every earlier
commit in this repository under GPL-3.0-or-later as well**, so the history is as free
as the current code.

Builds from before 0.12 (tarballs, AppImages) are not offered, for three reasons:

1. They were made before the licence existed and carry no licence.
2. Their AppImages didn't carry the GPL and LGPL notices or source for Qt, Piper,
   espeak-ng and FFmpeg. Passing them on would break those projects' licences.
3. They set up the Lessac voice by default, whose recordings are licensed for research
   only.

Anyone who wants an old version can build it from its tagged commit (`git checkout
v0.11.1`, then `./install.sh`). It installs from source, so nothing needs to be passed on.
See [CHANGELOG.md](../CHANGELOG.md) for what each version did.

## About how Phosphor is written

Phosphor is written by Dennis Godowsky with Claude, Anthropic's AI model, as a
programming assistant. Commits made that way say so in a `Co-Authored-By` line. Dennis
directs the design, decides, tests on his own machines and owns the result. This note is
here because "as legitimate as possible" includes saying how the work is done.
