# Phosphor U for Android

**Phosphor on your phone itself.** Phosphor Link talks to the models on your computer;
Phosphor U runs them on the phone, with no computer and no connection. U, as in you.

GPL-3.0-or-later, like Phosphor. Copyright Dennis Godowsky. The licences of everything inside the app
travel with it, on its Licences screen (Settings → Licences and source); [docs/LICENSING.md](../docs/LICENSING.md#the-phone-apps-0183) explains them.

**Download:** [Phosphor-U.apk](https://github.com/The-Cate-Tech/phosphor/releases/latest/download/Phosphor-U.apk) (always the newest; about 340 MB, the
voice is inside). Open the link on the phone, tap the file, allow your browser to install
apps when Android asks. Then ⌬ Models → download Qwen3 1.7B → tap it → New chat.

**Where things are:**

| Path | What it does |
|---|---|
| `app/src/main/cpp/u_engine.cpp` | the llama.cpp engine: the model's own chat template, thought apart from the answer, earlier turns reused |
| `app/src/main/cpp/jni.cpp` | the bridge from Kotlin to the engine |
| `app/src/main/cpp/test/` | the engine run on a computer against a real model |
| `app/src/main/java/org/catetech/phosphor/u/engine/` | the two engines behind one interface: `LlamaEngine.kt`, `LiteRtEngine.kt` |
| `.../u/voice/Voice.kt` | Whisper (listening) and Kokoro (speaking) through sherpa-onnx |
| `.../u/data/` | chats, personalities, settings (JSON in the app's private storage), the download list |
| `.../u/UViewModel.kt`, `.../u/ui/Screens.kt` | the app's state and screens |
| `../scripts/fetch-u-parts.sh` | fetches the voice and sherpa-onnx, pinned by SHA-256 |

## What it does

- **Chats with a model on the phone.** The answer streams in; a model that thinks shows
  its thinking folded away ("Thought, 214 words"), apart from the answer.
- **Two engines, picked by the file:**
  - **llama.cpp** for `.gguf`: any GGUF model, the same files Phosphor runs on the
    computer, on the phone's CPU (with ARM's KleidiAI kernels). The model's own chat
    template builds the prompt, so thinking switches work as the model intends: Qwen3's
    Off really is off; gpt-oss's Low, Medium and High set how much it thinks.
  - **LiteRT-LM** for `.litertlm`: Google's engine, on the GPU (falling back to the
    CPU). Faster on the GPU, but only for models Google converts (Gemma, Qwen2.5 and a
    few others).
- **Personalities.** Assistant, Creative, Teacher, Terminal coach, Writer, Storyteller
  and Plain come with it (the same instructions as Phosphor on the computer). Make your
  own: a name, who they are and how they talk, temperature, how long an answer may be,
  how much to think, and which voice. Tap a built-in one to make your own copy.
- **Voice, on the phone.** Hold 🎙 and talk; let go and Whisper writes it down and sends
  it. 🔊 reads answers out loud with Kokoro, a sentence at a time as they arrive. Both
  are inside the APK, so they work offline from the first start.
- **A model to start with.** The first start offers Gemma 4 E2B Heretic (3.4 GB, Apache-2.0):
  Google's phone-sized Gemma 4 with its refusals removed by Heretic. It answers what
  plainer models decline; that doesn't make it more accurate. One tap, checked by SHA-256,
  and it loads itself.
- **Models.** Import a `.gguf` or `.litertlm` you already have, or download one from the
  short list (Qwen3 1.7B and 4B, Gemma 3 4B, Qwen2.5 1.5B for LiteRT). Downloads resume
  if they're cut off.

## The TPU

Not yet, and not by choice. The Tensor chip's TPU is reached through Google's Tensor SDK,
which is a sign-up beta, and the phone only lets in apps on Google's list (by package
name and signing key). A GPL app anyone can build can't be on that list. When Google
opens it, LiteRT-LM is the way in, and Phosphor U already uses LiteRT-LM.

## Privacy

Nothing you say or type leaves the phone. The app makes one kind of connection: a
download you tap, from Hugging Face. No analytics, no crash reporting, no account, no
Google Play services. Android's backup is off for it. Gated models (Gemma's licence) open
their page in your browser instead: Phosphor never signs in for you.

## Phones

Android 12 or newer, 64-bit ARM. A Pixel 10 Pro Fold (16 GB) runs 4B models comfortably
and 8B ones at 4-bit; 8 GB phones should stay at 4B or below. The context setting
(Settings) is the other half of the memory: 4K is the default; 8K or 16K need more RAM.

## Building

Needs JDK 17, the Android SDK (platform 35) and NDK 27.2.12479018 (Gradle installs it).

```bash
scripts/fetch-u-parts.sh          # sherpa-onnx, Whisper and Kokoro, pinned by SHA-256
cd android-u
echo "sdk.dir=$HOME/Android/Sdk" > local.properties
./gradlew testDebugUnitTest assembleDebug
```

llama.cpp is fetched by CMake at the commit pinned in `app/src/main/cpp/CMakeLists.txt`
(set `LLAMA_SRC` to a checkout to build offline). The APK is about 340 MB, nearly all of
it the voice (Kokoro 140 MB, Whisper 100 MB).

The engine can be tested on a computer against a real model, without a phone:

```bash
android-u/app/src/main/cpp/test/host-test.sh ~/Phosphor/models/Qwen3-1.7B-Q4_K_M.gguf
```

Signing: the same release key as Phosphor Link (android/README.md).

## Third-party code

llama.cpp (MIT), LiteRT-LM (Apache-2.0), sherpa-onnx and ONNX Runtime (Apache-2.0 and
MIT), Whisper (MIT), Kokoro (Apache-2.0) with espeak-ng's data (GPL-3.0), AndroidX,
Jetpack Compose, Kotlin, kotlinx (Apache-2.0). The full list is in ../THIRD-PARTY.md.
