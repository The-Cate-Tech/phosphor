# Third-party software, models and voices

Phosphor is GPL-3.0-or-later ([LICENSE](LICENSE)). It stands on the work below. Each part
keeps its own licence, and every one of them is compatible with Phosphor's.
[docs/LICENSING.md](docs/LICENSING.md) explains how that was checked and keeps the checks
honest from one version to the next.

Versions are the ones the RPM carries (pinned with their hashes in
`packaging/bundle-requirements.txt` and `scripts/pins.sh`). Newer ones that a `pip install`
picks up keep the same licences unless their projects change them, and
`tests/test_licences.py` fails if they do.

## Installed with Phosphor (Python packages)

`install.sh` installs these from PyPI. The RPM (`phosphor-local-ai`, in `/usr/lib64/phosphor-local-ai`)
and the AppImage carry them inside themselves; the RPM keeps every package's own licence files
in `/usr/lib64/phosphor-local-ai/doc/`.

| package | version | licence | source |
|---|---|---|---|
| PySide6 (Qt for Python) and shiboken6; the AppImage uses PySide6-Essentials | 6.12.1 | LGPL-3.0-only (or GPL-2.0/3.0) | https://code.qt.io/cgit/pyside/pyside-setup.git/ |
| Qt 6 (the libraries inside the PySide6 wheels) | 6.12 | LGPL-3.0-only | https://download.qt.io/official_releases/qt/ |
| pyte | 0.8.2 | LGPL-3.0 | https://github.com/selectel/pyte |
| piper-tts (Piper), with espeak-ng built in | 1.9.2 | GPL-3.0-or-later | https://github.com/OHF-Voice/piper1-gpl |
| espeak-ng (inside piper-tts: phonemes for Piper and Kokoro) | bundled | GPL-3.0-or-later | https://github.com/espeak-ng/espeak-ng |
| faster-whisper | 1.2.1 | MIT | https://github.com/SYSTRAN/faster-whisper |
| CTranslate2 | 4.9.4 | MIT (text in `licenses/MIT-CTranslate2.txt`) | https://github.com/OpenNMT/CTranslate2 |
| onnxruntime | 1.32.0 | MIT | https://github.com/microsoft/onnxruntime |
| PyAV (av) | 19.1.0 | BSD-3-Clause | https://github.com/PyAV-Org/PyAV |
| FFmpeg, inside the PyAV wheel | 9.0.1 | GPL-3.0 as built: `--enable-version3` with x264 and x265 linked in | https://github.com/pyav-org/pyav-ffmpeg (build), https://ffmpeg.org/download.html (source) |
| x264, x265, dav1d, SVT-AV1, libvpx, libwebp, opus, LAME, GnuTLS, nettle, GMP and others inside the PyAV wheel | as built | x264, x265: GPL-2.0-or-later; GnuTLS, nettle, GMP: LGPL; the rest BSD-style | listed by https://github.com/pyav-org/pyav-ffmpeg |
| numpy, with OpenBLAS and libgfortran inside | 2.5.5 | BSD-3-Clause (and 0BSD, MIT, Zlib, CC0 parts); libgfortran: GPL-3.0 with the GCC Runtime Library Exception | https://github.com/numpy/numpy |
| gguf (from llama.cpp) | 0.19.0 | MIT | https://github.com/ggml-org/llama.cpp |
| segno | 1.6.6 | BSD-3-Clause | https://github.com/heuer/segno |
| psutil (Windows only) | 7.2.2 | BSD-3-Clause | https://github.com/giampaolo/psutil |
| sounddevice (Windows only, with PortAudio inside its wheel) | 0.5.6 | MIT; PortAudio MIT | https://github.com/spatialaudio/python-sounddevice |
| colorama (Windows only, pulled in by tqdm) | 0.4.6 | BSD-3-Clause | https://github.com/tartley/colorama |
| cryptography (with OpenSSL 3, inside its wheel) | 51.0.1 | Apache-2.0 OR BSD-3-Clause; OpenSSL Apache-2.0 | https://github.com/pyca/cryptography |
| cffi | 2.1.1 | MIT-0 | https://github.com/python-cffi/cffi |
| pycparser | 3.12 | BSD-3-Clause | https://github.com/eliben/pycparser |
| huggingface_hub, hf-xet | 2.8.0, 1.8.2 | Apache-2.0 | https://github.com/huggingface/huggingface_hub |
| tokenizers | 0.23.3 | Apache-2.0 (text in `licenses/Apache-2.0.txt`) | https://github.com/huggingface/tokenizers |
| flatbuffers | 26.12.11 | Apache-2.0 (text in `licenses/Apache-2.0.txt`) | https://github.com/google/flatbuffers |
| protobuf | 7.37.1 | BSD-3-Clause | https://github.com/protocolbuffers/protobuf |
| requests | 2.34.2 | Apache-2.0 | https://github.com/psf/requests |
| packaging | 26.4 | Apache-2.0 or BSD-2-Clause | https://github.com/pypa/packaging |
| certifi | 2026.11.20 | MPL-2.0 | https://github.com/certifi/python-certifi |
| tqdm | 4.70.2 | MPL-2.0 and MIT | https://github.com/tqdm/tqdm |
| anyio, charset-normalizer, filelock, h11, pathvalidate, pyyaml, truststore, urllib3, wcwidth | various | MIT | their PyPI pages |
| click, fsspec, httpx2, httpcore2, idna | various | BSD-3-Clause | their PyPI pages |
| typing_extensions | 4.16.0 | PSF-2.0 | https://github.com/python/typing_extensions |

The RPM and the AppImage also carry CPython 3.12.16 from python-build-standalone (release
20261211; PSF-2.0, with the licences of the libraries it bundles inside it: OpenSSL Apache-2.0,
SQLite public domain, libffi MIT, xz 0BSD, zlib Zlib, bzip2 BSD-style, mpdecimal BSD-2-Clause,
libedit BSD-3-Clause, ncurses MIT-style; Tcl/Tk are taken out). The AppImage also carries the
AppImage runtime (MIT). The RPM takes everything else (the graphics, sound, fonts and window
libraries) from Rocky Linux or RHEL itself, so those come under the system's own licences and
updates.
Since 0.18.7 it also carries libxcb-cursor (xcb-util-cursor, MIT; its copyright file is
in `usr/share/doc/phosphor/licenses/libxcb-cursor/`), which Qt needs to open a window on
X11 and which some Debian, Ubuntu and Mint installs lack.

**The package for Fedora (0.21.0) carries none of the above.** It is Phosphor's own code and
the four fonts Fedora doesn't have (VT323, Share Tech Mono, Creepster, Nosifer; OFL-1.1),
and it uses Fedora's packages for everything else, under the licences Fedora lists for
them. Three of those are parts the other packages don't use: **pywhispercpp** with
**whisper.cpp** (MIT) in place of faster-whisper and CTranslate2, **qrcode** (BSD-3-Clause)
in place of segno, and Fedora's **llama-cpp** (MIT) in place of a fetched llama.cpp.
Phosphor ships none of the three; its code uses them when they are installed.

## In the phone apps

Phosphor Link and Phosphor U have their own repositories since 0.18.6; each lists the
parts inside its APK, with their licences, in its `docs/LICENSING.md`:
[Phosphor Link's](https://github.com/The-Cate-Tech/phosphor-link/blob/main/docs/LICENSING.md),
[Phosphor U's](https://github.com/The-Cate-Tech/phosphor-u/blob/main/docs/LICENSING.md).

## Fonts shipped with Phosphor (/font)

Each is under the SIL Open Font License 1.1, which lets them be bundled with any
software as long as they aren't sold on their own; each font's licence, with its
copyright and Reserved Font Names, is beside it in `phosphor/fontfiles/`.

| font | files | copyright | source |
|---|---|---|---|
| Inter 4.1 | Regular, SemiBold | The Inter Project Authors | https://github.com/rsms/inter |
| JetBrains Mono 2.304 | Regular, Bold | The JetBrains Mono Project Authors | https://github.com/JetBrains/JetBrainsMono |
| IBM Plex Mono | Regular, Bold | IBM Corp., with Reserved Font Name "Plex" | https://github.com/google/fonts/tree/main/ofl/ibmplexmono |
| Share Tech Mono | Regular | Carrois Type Design, with Reserved Font Name "Share" | https://github.com/google/fonts/tree/main/ofl/sharetechmono |
| VT323 | Regular | The VT323 Project Authors | https://github.com/google/fonts/tree/main/ofl/vt323 |
| Creepster | Regular | Font Diner, Inc, with Reserved Font Name "Creepster" | https://github.com/google/fonts/tree/main/ofl/creepster |
| Nosifer | Regular | Typomondo, with Reserved Font Name "Nosifer" | https://github.com/google/fonts/tree/main/ofl/nosifer |

## Run as separate programs, fetched when you ask

| what | licence | source |
|---|---|---|
| llama.cpp (`llama-server`), from its GitHub releases. Phosphor archives each release with its source code in `~/Phosphor/engines` | MIT | https://github.com/ggml-org/llama.cpp |
| NVIDIA's CUDA runtime in llama.cpp's CUDA builds, and the cuBLAS and cuDNN wheels `install.sh --gpu-whisper` installs | NVIDIA's own redistribution terms | NVIDIA. Phosphor never ships these. Your computer fetches them from their publishers |
| stable-diffusion.cpp (`sd-server`, the picture engine on CH6), release master-995-fd21ecf, Linux Vulkan build, fetched only when you say yes; its own licence files (`stable-diffusion.cpp.txt`, `ggml.txt`) are kept beside it in `~/Phosphor/engines/stable-diffusion.cpp`. Its build carries libwebp and libwebm (BSD-3-Clause) | MIT | https://github.com/leejet/stable-diffusion.cpp |
| Strata, a separate project Phosphor can talk to | MIT | https://github.com/Niko1221/Strata |
| Image servers (ComfyUI, Forge, Automatic1111) | their own | Phosphor only talks to one you run |

## Models and voices Phosphor offers to download

None are shipped with Phosphor. Your computer fetches each from Hugging Face when you
ask, checked against Hugging Face's SHA-256.

| what | weights | trained on | where |
|---|---|---|---|
| Kokoro 82M v1.0 (ONNX export), the default voice | Apache-2.0 | public domain, Apache/MIT and CC BY audio plus synthetic audio, per its model card. Its CC BY sources: Koniwa `tnc` (CC BY 3.0) and SIWIS (CC BY 4.0) | https://huggingface.co/hexgrad/Kokoro-82M, https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX |
| Piper `en_US-libritts_r-medium`, the light voice | MIT | LibriTTS-R (CC BY 4.0) | https://huggingface.co/rhasspy/piper-voices |
| Whisper `small.en` (CTranslate2 conversion), speech to text; inside the AppImage since 0.16.2 | MIT | OpenAI's Whisper | https://huggingface.co/Systran/faster-whisper-small.en |
| The `/get` and PICK FOR ME language models | Apache-2.0, each listed in `phosphor/catalog.py` with its source | their publishers' | each entry's Hugging Face repository |
| The starter model in the offline packs: Gemma 4 E4B heretic (refusals removed by llmfan46), Q4_K_M, and Gemma 4 E4B's vision projector | Apache-2.0 | Google (Gemma 4); llmfan46 | https://huggingface.co/llmfan46/gemma-4-E4B-it-ultra-uncensored-heretic-GGUF |
| Whisper models in the offline packs (CTranslate2 conversions) | MIT | OpenAI (Whisper); SYSTRAN; Mobius Labs (large-v3-turbo) | https://huggingface.co/Systran |
| NVIDIA CUDA runtime libraries in the offline packs (from llama.cpp's own release) | NVIDIA's CUDA EULA: redistributable with the software that uses them | NVIDIA | https://docs.nvidia.com/cuda/eula/ |
| Parts a picture model you brought needs (CH6), offered only when it is missing, with its licence in the question: Qwen3 4B, Qwen3-VL 8B and Qwen2.5-VL 7B text encoders, UMT5-XXL, the FLUX, Qwen Image and Wan 2.2 VAEs | Apache-2.0 | their publishers' | `phosphor/pictures.py` names each repository |
| ClipProj for Qwen3-VL 8B (`mmh3-8b-ClipProj-v3.1.safetensors`), offered for a MiniMax-H3 model | MIT | NicoLab28 | https://huggingface.co/NicoLab28/ClipProj-MiniMax-H3 |
| MiniMax-H3's video and audio VAEs, offered only for a MiniMax-H3 model you already have (Sulphur-3 is one) | **MiniMax-H3 Community License: free use with restrictions** (said in the question) | MiniMax | https://huggingface.co/Comfy-Org/MiniMax-H3 |
| Qwen Image 2.1's VAE, offered only for a Qwen Image 2.1 model you already have | **Qwen's research licence: non-commercial use only** (said in the question before it is fetched) | Qwen's | https://huggingface.co/Comfy-Org/Qwen-Image-2.1 |

**Credit asked for by CC BY:** LibriTTS-R: Y. Koizumi, H. Zen, S. Karita, Y. Ding,
K. Yatabe, N. Morioka, M. Bacchiani, Y. Zhang, W. Han and A. Bapna, "LibriTTS-R: A
Restored Multi-Speaker Text-to-Speech Corpus", arXiv, 2023, CC BY 4.0,
https://www.openslr.org/141/. It is derived from LibriTTS and LibriSpeech (CC BY 4.0),
which come from LibriVox's public-domain audiobooks.

## Source code for the GPL and LGPL parts

When you get Phosphor's AppImage you get object code of GPL and LGPL software: Qt and
PySide6, pyte, Piper and espeak-ng, and FFmpeg with x264 and x265. You're entitled to its
source code. It is on the same release page as the AppImage, in
`Phosphor-<version>-sources.tar`, which `scripts/build-appimage.sh` makes: the source
packages from PyPI of every GPL or LGPL Python package inside, and `SOURCES.txt` with the
exact version and upstream source of each library, Qt and FFmpeg included, whose source
is too large to repeat.

The RPM (`phosphor-local-ai`) carries the same kinds of parts at the versions pinned in
`packaging/bundle-requirements.txt`. Their source is `phosphor-<version>-vendored.tar` on the
same release page (also the RPM's `Source0`, so `rpmbuild -ta` rebuilds the RPM from it): Phosphor's
source, the exact wheels inside, and in `vendor/sources/` the PyPI source packages of piper-tts
(with espeak-ng), pyte and PyAV, listed with their SHA-256 in `packaging/bundle-sources.txt`.
The installed RPM says what is inside and where each source is in
`/usr/lib64/phosphor-local-ai/doc/SOURCES.txt`.

Written offer: for three years from the date of any Phosphor release, Dennis Godowsky
will provide the complete corresponding source code of the GPL and LGPL parts of that
release, at no more than the cost of providing it, to anyone who asks through the
project's issue tracker. Phosphor's own source is always the repository itself.
