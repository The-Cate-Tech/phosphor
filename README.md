# Phosphor

A retro voice front-end for the [Strata](https://github.com/Niko1221/Strata) local LLM engine. Strata's monitor runs in a real terminal drawn as a glowing CRT. Next to it is a comms panel: you talk, it works out when you've finished, Whisper writes down what you said, the model answers, and a free offline voice reads its thinking and then its answer back to you.

Nothing leaves your machine. The only network use is a one-time download of the Whisper model and the Piper voice from Hugging Face during install.

![Phosphor running Strata's monitor](docs/screenshot.png)

## Install (Rocky Linux 10)

```bash
tar xzf phosphor.tar.gz && cd phosphor && ./install.sh
```

The installer works in your home folder, with no root needed. It:

- creates a private Python environment in `~/.local/share/phosphor/venv`
- installs the app and links `phosphor` into `~/.local/bin`
- writes `~/.config/phosphor/config.toml`, keeping an existing one
- downloads the Piper voice `en_US-lessac-medium` and the Whisper model `small.en`
- adds **Phosphor** to the app menu
- runs `phosphor --check`

It asks for sudo only if no microphone or speaker tool is found, and then only to install `pipewire-utils`.

Run `phosphor --check` any time to see what's working.

## Using it

| Control | What it does |
|---|---|
| **▶ LAUNCH STRATA** | Runs the `strata launch …` command from your config inside the CRT. Click the screen to type into it. |
| **$ SHELL** | A normal bash prompt in the CRT, when Strata isn't running there |
| **■ STOP STRATA** | Runs `strata launch --stop` |
| **◎ VOICE** | Hands-free mode. It listens, ends your turn after a pause, answers, then listens again. |
| **● HOLD TO TALK** / hold **F9** | Push-to-talk. Your turn ends when you let go. |
| **✕ HUSH** | Cuts off the current answer, including generation and speech |
| **⟲ FORGET** | Clears the conversation memory |
| Text box | Type instead of talking. Replies are still spoken if SPEAK is on. |
| SPEAK / READ THOUGHTS / BARGE-IN | Voice output, reading the reasoning aloud, interrupting by talking |

The lamps show where you are in a turn: LISTEN → HEAR → STT → THINK → SPEAK. The oscilloscope shows your mic live. The amber dashed lines are how loud you have to be to count as speech.

## How "done speaking" works

Phosphor reads your mic in 30 ms slices and keeps learning how loud the room is while you're quiet:

- **Your turn starts** when the sound is several times louder than the room (`sensitivity`) for about 90 ms. Clicks don't count.
- **Your turn ends** after `end_silence_ms` of quiet. The default is 900 ms, so a short pause mid-sentence doesn't cut you off.
- **Too short:** anything under `min_speech_ms` (a cough, a bump) is thrown away.
- **Too long:** speech longer than `max_utterance_s` is cut there.

If it cuts you off, raise `end_silence_ms` to 1200–1500. If it triggers on background noise, raise `sensitivity`.

The mic is **ignored while the AI is thinking or talking**, so it can't hear itself through the laptop speakers. Turn on **BARGE-IN** if you want to interrupt by talking. Use headphones for that, or the speakers will interrupt it too.

## Reading the model's thoughts

Some models stream their reasoning before the answer. Phosphor picks it up whether it arrives as a separate `reasoning_content` field or as `<think>…</think>` text. It's shown in grey italics and, with READ THOUGHTS on, read aloud a little faster than the answer. After `max_thought_chars` characters it says "Skipping the rest of my thinking." and moves on, so a long chain of reasoning doesn't hold up the answer.

## Config

`~/.config/phosphor/config.toml`. Every option is commented in `config.example.toml`. The ones you're most likely to change:

- `strata.command`: what LAUNCH runs. The default has your `systemd-run` memory cap and last night's model and flags.
- `stt.model`: `base.en` is faster, `medium.en` is more accurate.
- `stt.device`: keep `cpu` on the laptop, because Strata fills the 8 GB GPU. On the workstation, `cuda` may have room.
- `tts.backend`: `piper` sounds natural, `espeak` is a retro robot voice (`sudo dnf install espeak-ng`), `none` turns speech off.
- `ui.phosphor`: `color`, `green` or `amber`

Other Piper voices: `phosphor --get-voice en_GB-alan-medium`, then set `tts.piper_voice` to the new `.onnx` file in `~/.local/share/phosphor/voices/`. The full voice list is on Hugging Face under `rhasspy/piper-voices`.

## Plugins

Speech-to-text and text-to-speech backends are plugins. Whisper (faster-whisper), Piper and espeak are built in. To add your own, drop a `.py` file in `~/.config/phosphor/plugins/`:

```python
class MyTTS:
    def __init__(self, cfg):
        ...
    def synthesize(self, text, thought=False):
        return pcm_int16_mono_bytes, sample_rate

def register(reg):
    reg.add_tts("mine", MyTTS)   # or reg.add_stt(name, factory) with transcribe(audio) -> str
```

Then set `tts.backend = "mine"`. A broken plugin shows an error in the transcript and doesn't stop the app. Plugins run as your user with full access, so only drop in code you trust.

## Memory budget on the laptop

Strata's cap (`MemoryMax=26G`) covers Strata only. Phosphor adds roughly 1–1.5 GB on top: Whisper `small.en` int8 is about 0.5–1 GB, Piper about 100 MB, and Qt a few hundred MB. With 30 GB usable that fits. If things get tight, switch to `stt.model = "base.en"`.

## What was tested, and what wasn't

Tested in a Linux sandbox (`python -m pytest`, 27 tests, plus offscreen GUI screenshots):

- turn detection on synthetic speech, pauses, blips and over-long speech
- the streaming client against a mock Strata server, for both reasoning formats, plus cancelling mid-answer
- the full voice loop with stand-in Whisper and voice: order of states, thoughts before the answer, mic ignored while speaking, HUSH, conversation memory
- the CRT terminal: real programs in a pty, window size reported correctly, typing, exit codes, cursor-position queries, colors (16, 256 and truecolor), box drawing and bar characters
- the mic and speaker plumbing, using stand-in commands
- the installer, end to end in a throwaway home folder, with downloads skipped

**Not tested**, because there's no sound hardware, GPU, Strata or Hugging Face access in the sandbox:

- a real microphone and speakers (`pw-cat`)
- real Whisper transcription
- a real Piper voice
- Strata's actual monitor inside the CRT

The first run on your laptop is the real test. If something's off, `phosphor --check` and the transcript's red error lines are the place to start.

## Credits and licenses

- [PySide6](https://pypi.org/project/PySide6/) (LGPL-3.0)
- [pyte](https://github.com/selectel/pyte) (LGPL-3.0)
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (MIT), which runs OpenAI Whisper models (MIT)
- [Piper](https://github.com/OHF-Voice/piper1-gpl) (GPL-3.0). Each Piper voice has its own license on its model card.
- [Strata](https://github.com/Niko1221/Strata) (MIT) is a separate project. Phosphor only talks to its local API and runs its command.
