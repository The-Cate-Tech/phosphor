# Phosphor U: licences

Phosphor U is free software: GPL-3.0-or-later. Copyright (C) 2026 Dennis Godowsky.
You may use, study, share and change it under the terms of the GNU General Public License,
version 3 or any later version (COPYING.txt). It comes with no warranty.

The source of this app, exactly as built, is at
https://github.com/The-Cate-Tech/phosphor under the tag of its version (android-u/).
llama.cpp is built from its own source at the commit pinned in
android-u/app/src/main/cpp/CMakeLists.txt; the voice and sherpa-onnx are fetched by
scripts/fetch-u-parts.sh, pinned by SHA-256. GitHub's build log for the tag shows how
this APK was made.

"Phosphor" and the CRT icon are names and marks of Cate-Tech (TRADEMARKS.md in the source).

## What's inside, and their licences

| Part | Licence | Text |
|---|---|---|
| llama.cpp and ggml, release b13019 (the ggml authors) | MIT | MIT-and-public-domain.txt |
| nlohmann/json (Niels Lohmann), inside llama.cpp | MIT | MIT-and-public-domain.txt |
| cpp-httplib (yhirose), inside llama.cpp | MIT | MIT-and-public-domain.txt |
| subprocess.h (sheredom), inside llama.cpp | public domain (Unlicense) | MIT-and-public-domain.txt |
| KleidiAI 1.32.0 (Arm Limited), inside llama.cpp | Apache-2.0 | Apache-2.0.txt |
| LiteRT-LM 0.16.1 for Android, with LiteRT (Google) | Apache-2.0, with its third-party notices | litert-lm/LICENSE, litert-lm/THIRD_PARTY_NOTICE.txt |
| sherpa-onnx 1.13.8 (Xiaomi Corporation and the k2-fsa authors) | Apache-2.0 | Apache-2.0.txt |
| ONNX Runtime 1.28 (Microsoft), inside sherpa-onnx | MIT, with its third-party notices | onnxruntime/LICENSE, onnxruntime/ThirdPartyNotices.txt |
| Whisper tiny.en model (OpenAI), converted to ONNX by k2-fsa | MIT | MIT-and-public-domain.txt |
| Kokoro 82M v0.19 model (hexgrad), converted to ONNX by k2-fsa | Apache-2.0 | ../voice/kokoro/LICENSE |
| espeak-ng data (the espeak-ng authors), with Kokoro | GPL-3.0-or-later | COPYING.txt; source: https://github.com/espeak-ng/espeak-ng |
| gson (Google), used by LiteRT-LM | Apache-2.0 | Apache-2.0.txt |
| AndroidX, Jetpack Compose with Material 3 (Google) | Apache-2.0 | Apache-2.0.txt |
| Kotlin standard library, kotlinx.coroutines, kotlinx.serialization (JetBrains) | Apache-2.0 | Apache-2.0.txt |

All of them allow being part of a GPL-3.0 app. The models you download or import are
yours to choose; each comes with its own licence on its Hugging Face page.
