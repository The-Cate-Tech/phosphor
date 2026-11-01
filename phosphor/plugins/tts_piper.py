"""Piper text-to-speech: free, offline, natural-sounding, fast on CPU."""

from __future__ import annotations

from pathlib import Path


class PiperTTS:
    def __init__(self, cfg: dict) -> None:
        from piper import PiperVoice
        from piper.config import SynthesisConfig

        t = cfg["tts"]
        path = Path(t["piper_voice"]).expanduser()
        if not path.exists():
            raise FileNotFoundError(
                f"Piper voice not found: {path}\n"
                "Download one with: phosphor --get-voice en_US-lessac-medium"
            )
        self.voice = PiperVoice.load(str(path))
        self._limit_threads(path, int(t.get("threads", 2)))
        self.rate = self.voice.config.sample_rate
        self.normal = SynthesisConfig(length_scale=float(t.get("piper_length_scale", 1.0)))
        self.fast = SynthesisConfig(length_scale=float(t.get("thought_length_scale", 0.85)))

    def _limit_threads(self, path: Path, threads: int) -> None:
        """Piper talks while Strata is still generating on the CPU. By default ONNX
        Runtime grabs every core, which slows Strata down, so keep the voice small."""
        if threads <= 0:
            return
        try:
            import onnxruntime
            opts = onnxruntime.SessionOptions()
            opts.intra_op_num_threads = threads
            opts.inter_op_num_threads = 1
            self.voice.session = onnxruntime.InferenceSession(
                str(path), sess_options=opts, providers=["CPUExecutionProvider"])
        except Exception:
            pass  # keep Piper's own session

    def synthesize(self, text: str, thought: bool = False) -> tuple[bytes, int]:
        cfg = self.fast if thought else self.normal
        pcm = b"".join(chunk.audio_int16_bytes for chunk in self.voice.synthesize(text, cfg))
        return pcm, self.rate


def register(reg) -> None:
    reg.add_tts("piper", PiperTTS)
