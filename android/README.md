# Phosphor Link for Android

A chat app for the models on your own computer. Your phone asks; Phosphor on your
computer answers, with its own tools (web search through your SearXNG or DuckDuckGo,
Wikipedia, reading a page, pictures through CH6) and the thinking level you pick. The
chats live on the computer. The phone keeps only the key to it, sealed in Android's
Keystore.

Works on GrapheneOS and any Android 10 or newer. No Google Play services, no account, no
analytics, no crash reporting. It talks to one thing: your computer, over Tailscale. It
refuses any address that isn't Tailscale's (`100.64.0.0/10`, `fd7a:115c:a1e0::/48`,
`*.ts.net`).

GPL-3.0-or-later, like Phosphor. Copyright Dennis Godowsky. The licences of everything inside the app
travel with it, on its Licences screen (⋮ → About & licences); [docs/LICENSING.md](../docs/LICENSING.md#the-phone-apps-0183) explains them.

**Download:** [Phosphor-Link.apk](https://github.com/The-Cate-Tech/phosphor/releases/latest/download/Phosphor-Link.apk) (always the newest; every version
is on the [releases page](https://github.com/The-Cate-Tech/phosphor/releases)). Open the
link on the phone, tap the file, allow your browser to install apps when Android asks.
You need Phosphor on a computer, with Tailscale on both. For models on the phone itself,
with no computer, see [Phosphor U](../android-u/README.md).

**Where things are:** `app/src/main/java/org/catetech/phosphor/link/`: `data/LinkApi.kt`
talks to the computer ([the API](../docs/LINK-API.md)), `data/Pairing.kt` reads the pairing
code and refuses anything that isn't Tailscale, `data/TokenStore.kt` seals the key in the
Keystore, `AppViewModel.kt` is the app's state, `ui/Screens.kt` the screens. The computer's
side is `phosphor/link.py` and `phosphor/link_chats.py`.

## Pairing

1. On the computer, in Phosphor: `/link on`, then `/link pair`. A QR code appears.
2. On the phone: Tailscale on, open Phosphor Link, and either
   - **Scan the code**, or
   - type the **computer** and the **code** that `/link pair` shows underneath (like
     `desktop` and `K7QM-4XRP`; the code works once, for ten minutes), or
   - paste the whole `phosphor+link://...` code (it's on the computer's clipboard after
     `/link pair`).

The code holds the computer's Tailscale address and, since Phosphor 0.17.0, its Tailscale
name. When the address changes (a new tailnet, a re-login), the app tries the name, so
you don't have to pair again. `/link new-token` on the computer unpairs every phone.

## Using it

- **New chat**, then ask. The answer streams in. Tool steps show as small lines
  ("⚙ wikipedia: Cyrix 6x86 ✓"): tap one to see what came back. "Thought (N words)"
  opens the model's thinking.
- **⌬ model chip**: the models on the computer. Tap one to load it; **Unload** frees the
  computer's memory for a game or Resolve.
- **Thinking chip**: Off, Low, Medium, High. Levels the loaded model can't use are greyed
  out, with a sentence saying why.
- **🖼** beside the message box: what you type next is drawn as a picture by the
  computer's picture engine (CH6), even with no chat model loaded. `/image a lighthouse`
  does the same. When the computer can't draw right now, tapping 🖼 says why. The ⌬ model list has a
  *Picture models* section: tap one to choose what 🖼 draws with.
- **■** stops the answer. Lose signal mid-answer and it still finishes on the computer;
  open the chat again and it's there.
- Long-press a chat to rename or delete it (deleting removes it from the computer).
- **Characters** (with Phosphor 0.18.0 on the computer): *New chat* offers the
  characters from the computer's library, for role-play, co-writing or screenplays. The
  chat keeps its own copy of the card. Its ⋮ menu: *Update the story so far* (the model
  writes what has happened), *The story so far*, and *Save as a file*: one Markdown
  document with the card, the story so far and the whole conversation, saved wherever
  you choose. Phosphor on the computer loads it back with `/story load`.

Voice (talking to it) isn't in this version yet; the computer's Link already has the
endpoints for it.

## Building

Needs JDK 17 or newer and the Android SDK (platform 35, build-tools 35).

```bash
cd android
echo "sdk.dir=$HOME/Android/Sdk" > local.properties   # where your SDK is
./gradlew testDebugUnitTest assembleDebug
```

The APK is `app/build/outputs/apk/debug/app-debug.apk`.

### A release key (once, on your own computer)

Android only installs an update signed with the same key as the version already
installed. Make the key once and keep it safe: lose it, and every phone has to uninstall
and reinstall.

```bash
keytool -genkeypair -v -keystore ~/phosphor-link-release.jks -alias phosphor-link \
  -keyalg RSA -keysize 4096 -validity 36500 -dname "CN=Cate-Tech"
```

To build signed on your computer, write `android/keystore.properties` (it is in
`.gitignore`; never commit it):

```
storeFile=/home/you/phosphor-link-release.jks
storePassword=...
keyAlias=phosphor-link
keyPassword=...
```

then `./gradlew assembleRelease`.

For GitHub to build and sign the APK with each release, add four repository secrets
(Settings, Secrets and variables, Actions): `PHOSPHOR_KEYSTORE_B64` (the output of
`base64 -w0 ~/phosphor-link-release.jks`), `PHOSPHOR_KEYSTORE_PASSWORD`,
`PHOSPHOR_KEY_ALIAS` (`phosphor-link`) and `PHOSPHOR_KEY_PASSWORD`. Without them the
release is published without an APK, and the build log says so.

## Installing on GrapheneOS

Download [Phosphor-Link.apk](https://github.com/The-Cate-Tech/phosphor/releases/latest/download/Phosphor-Link.apk) (or `Phosphor-Link-VERSION.apk` from a release) and open it. GrapheneOS asks you to
allow installs from that app (your browser or file manager) the first time. Check it
first if you like: `sha256sum -c SHA256SUMS --ignore-missing` on a computer.

## Third-party code

AndroidX and Jetpack Compose (Apache-2.0), Kotlin and kotlinx.coroutines and
kotlinx.serialization (Apache-2.0), ZXing and zxing-android-embedded (Apache-2.0), all
compatible with GPL-3.0. The full list is in ../THIRD-PARTY.md.
