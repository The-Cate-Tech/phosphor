# Third-party software, models and voices

Phosphor is GPL-3.0-or-later ([LICENSE](LICENSE)). It stands on the work below. Each part
keeps its own licence, and every one of them is compatible with Phosphor's.
[docs/LICENSING.md](docs/LICENSING.md) explains how that was checked and keeps the checks
honest from one version to the next.

Versions are the ones Phosphor 0.12.0 was tested with. Newer ones that a `pip install`
picks up keep the same licences unless their projects change them, and
`tests/test_licences.py` fails if they do.

## Installed with Phosphor (Python packages)

`install.sh` installs these from PyPI. The AppImage carries them inside itself.

| package | version | licence | source |
|---|---|---|---|
| PySide6 (Qt for Python) and shiboken6; the AppImage uses PySide6-Essentials | 6.12.0 | LGPL-3.0-only (or GPL-2.0/3.0) | https://code.qt.io/cgit/pyside/pyside-setup.git/ |
| Qt 6 (the libraries inside the PySide6 wheels) | 6.12 | LGPL-3.0-only | https://download.qt.io/official_releases/qt/ |
| pyte | 0.8.2 | LGPL-3.0 | https://github.com/selectel/pyte |
| piper-tts (Piper), with espeak-ng built in | 1.8.0 | GPL-3.0-or-later | https://github.com/OHF-Voice/piper1-gpl |
| espeak-ng (inside piper-tts: phonemes for Piper and Kokoro) | bundled | GPL-3.0-or-later | https://github.com/espeak-ng/espeak-ng |
| faster-whisper | 1.2.1 | MIT | https://github.com/SYSTRAN/faster-whisper |
| CTranslate2 | 4.8.4 | MIT (text in `licenses/MIT-CTranslate2.txt`) | https://github.com/OpenNMT/CTranslate2 |
| onnxruntime | 1.31.1 | MIT | https://github.com/microsoft/onnxruntime |
| PyAV (av) | 19.0.2 | BSD-3-Clause | https://github.com/PyAV-Org/PyAV |
| FFmpeg, inside the PyAV wheel | 9.0.1 | GPL-3.0 as built: `--enable-version3` with x264 and x265 linked in | https://github.com/pyav-org/pyav-ffmpeg (build), https://ffmpeg.org/download.html (source) |
| x264, x265, dav1d, SVT-AV1, libvpx, libwebp, opus, LAME, GnuTLS, nettle, GMP and others inside the PyAV wheel | as built | x264, x265: GPL-2.0-or-later; GnuTLS, nettle, GMP: LGPL; the rest BSD-style | listed by https://github.com/pyav-org/pyav-ffmpeg |
| numpy, with OpenBLAS and libgfortran inside | 2.5.4 | BSD-3-Clause (and 0BSD, MIT, Zlib, CC0 parts); libgfortran: GPL-3.0 with the GCC Runtime Library Exception | https://github.com/numpy/numpy |
| gguf (from llama.cpp) | 0.19.0 | MIT | https://github.com/ggml-org/llama.cpp |
| segno | 1.6.6 | BSD-3-Clause | https://github.com/heuer/segno |
| huggingface_hub, hf-xet | 2.4.0, 1.8.0 | Apache-2.0 | https://github.com/huggingface/huggingface_hub |
| tokenizers | 0.23.3 | Apache-2.0 (text in `licenses/Apache-2.0.txt`) | https://github.com/huggingface/tokenizers |
| flatbuffers | 25.12.19 | Apache-2.0 (text in `licenses/Apache-2.0.txt`) | https://github.com/google/flatbuffers |
| protobuf | 7.36.2 | BSD-3-Clause | https://github.com/protocolbuffers/protobuf |
| requests | 2.34.2 | Apache-2.0 | https://github.com/psf/requests |
| packaging | 26.3 | Apache-2.0 or BSD-2-Clause | https://github.com/pypa/packaging |
| certifi | 2026.10.23 | MPL-2.0 | https://github.com/certifi/python-certifi |
| tqdm | 4.70.1 | MPL-2.0 and MIT | https://github.com/tqdm/tqdm |
| anyio, charset-normalizer, filelock, h11, pathvalidate, pyyaml, truststore, urllib3, wcwidth | various | MIT | their PyPI pages |
| click, fsspec, httpx2, httpcore2, idna | various | BSD-3-Clause | their PyPI pages |
| typing_extensions | 4.16.0 | PSF-2.0 | https://github.com/python/typing_extensions |

The AppImage also carries CPython 3.12 from python-build-standalone (PSF-2.0, with the
licences of the libraries it bundles inside it) and the AppImage runtime (MIT).

## In the Android app, Phosphor Link (android/, since 0.17.0)

Built into the APK; every one is under a licence that allows it inside a GPL-3.0 app.

| Library | Licence | Used for |
|---|---|---|
| AndroidX (Activity, Lifecycle) and Jetpack Compose with Material 3 | Apache-2.0 | the screens |
| Kotlin standard library, kotlinx.coroutines | Apache-2.0 | the language, background work |
| kotlinx.serialization | Apache-2.0 | reading the computer's answers |
| ZXing core and zxing-android-embedded | Apache-2.0 | scanning the pairing code, without Google Play services |

## In Phosphor U (android-u/, since 0.18.3)

Each phone app also carries these notices and licence texts inside its APK (`assets/licenses/`, on its Licences screen): docs/LICENSING.md says which and why.

Built into the APK; every one is under a licence that allows it inside a GPL-3.0 app.

| Part | Licence | Used for |
|---|---|---|
| [llama.cpp](https://github.com/ggml-org/llama.cpp) b13019 (with ggml, its common library, minja/Jinja, nlohmann/json) | MIT | running GGUF models on the phone's CPU |
| ARM KleidiAI (through ggml) | Apache-2.0 | fast quantized maths on ARM |
| [LiteRT-LM](https://github.com/google-ai-edge/LiteRT-LM) 0.16.1 for Android, with LiteRT | Apache-2.0 | running `.litertlm` models on the GPU or CPU |
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) 1.13.8 for Android | Apache-2.0 | running Whisper and Kokoro |
| ONNX Runtime (inside sherpa-onnx) | MIT | the neural-network runtime under sherpa-onnx |
| Whisper tiny.en (OpenAI; ONNX int8 conversion by k2-fsa) | MIT | listening |
| Kokoro 82M v0.19 (hexgrad; ONNX int8 conversion by k2-fsa) | Apache-2.0 | speaking |
| espeak-ng data (inside the Kokoro package) | GPL-3.0-or-later | turning words into sounds for Kokoro; source: https://github.com/espeak-ng/espeak-ng |
| gson | Apache-2.0 | used by LiteRT-LM |
| AndroidX, Jetpack Compose with Material 3, Kotlin, kotlinx.coroutines, kotlinx.serialization | Apache-2.0 | the app itself |

The large parts are fetched at build time by `scripts/fetch-u-parts.sh`, pinned by
SHA-256; llama.cpp by CMake at a pinned commit.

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

Written offer: for three years from the date of any Phosphor release, Dennis Godowsky
will provide the complete corresponding source code of the GPL and LGPL parts of that
release, at no more than the cost of providing it, to anyone who asks through the
project's issue tracker. Phosphor's own source is always the repository itself.
