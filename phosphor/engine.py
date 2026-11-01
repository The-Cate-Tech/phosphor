"""The voice loop: listen -> detect end of turn -> Whisper -> Strata -> speak.

No Qt in here, so it can be tested headless. The GUI passes in callbacks.

Pipeline threads:
  mic (Recorder)  ->  worker (STT + LLM stream)  ->  synth (TTS)  ->  player
Each turn gets an id; cancelling bumps the id and later stages drop stale work.
"""

from __future__ import annotations

import json
import queue
import threading
import time
from dataclasses import dataclass
from typing import Callable

import numpy as np

from .audio import Player, Recorder
from .llm import StrataClient, ToolsUnsupported
from .textproc import SentenceChunker, clean_for_speech
from .tools import Toolbox
from .vad import Endpointer, frame_rms

# states shown on the panel lamps
IDLE, LOADING, LISTENING, HEARING, TRANSCRIBING, THINKING, SEARCHING, SPEAKING = (
    "idle", "loading", "listening", "hearing", "transcribing", "thinking", "searching",
    "speaking")
BUSY = (TRANSCRIBING, THINKING, SEARCHING, SPEAKING)

TOOL_PROMPT = (
    " You can look things up with tools. Use web_search for current events or anything "
    "that may have changed, wikipedia for background facts, vatican_documents for official "
    "Catholic Church teaching such as encyclicals, the Catechism and council documents, and "
    "read_page to read a link from earlier results. Only use a tool when you actually need "
    "it, and say which source you used."
)


@dataclass
class Callbacks:
    state: Callable[[str], None] = lambda s: None
    level: Callable[[float, float], None] = lambda lvl, thr: None
    frame: Callable[[np.ndarray], None] = lambda f: None
    user_text: Callable[[str], None] = lambda t: None
    thought: Callable[[str], None] = lambda t: None
    answer: Callable[[str], None] = lambda t: None
    turn_done: Callable[[dict], None] = lambda stats: None
    error: Callable[[str], None] = lambda msg: None
    info: Callable[[str], None] = lambda msg: None
    tool_call: Callable[[str, dict], None] = lambda name, args: None
    tool_result: Callable[[str, str], None] = lambda name, result: None
    speech_frame: Callable[[np.ndarray], None] = lambda f: None


class VoiceEngine:
    def __init__(self, cfg: dict, registry, callbacks: Callbacks,
                 client: StrataClient | None = None,
                 recorder_factory=Recorder, player: Player | None = None,
                 toolbox: Toolbox | None = None) -> None:
        self.cfg = cfg
        self.registry = registry
        self.cb = callbacks
        s = cfg["strata"]
        self.client = client or StrataClient(s["url"], s.get("model", ""))
        v = cfg["voice"]
        self.endpointer = Endpointer(
            end_silence_ms=int(v["end_silence_ms"]),
            min_speech_ms=int(v["min_speech_ms"]),
            max_utterance_s=float(v["max_utterance_s"]),
            sensitivity=float(v["sensitivity"]),
        )
        self.speak_replies = bool(v["speak_replies"])
        self.speak_thoughts = bool(v["speak_thoughts"])
        self.barge_in = bool(v["barge_in"])
        self.max_thought_chars = int(v["max_thought_chars"])
        self.reasoning_effort = s.get("reasoning_effort") or None
        t = cfg.get("tools", {})
        self.tools_enabled = bool(t.get("enabled", True))
        self.max_tool_rounds = int(t.get("max_rounds", 3))
        self.announce_tools = bool(t.get("announce", True))
        self.toolbox = toolbox or Toolbox(cfg, getattr(registry, "tools", None))
        self._tools_supported = True

        self.stt = None
        self.tts = None
        self.history: list[dict] = []
        self.listening = False  # the VOICE switch
        self._state = IDLE
        self._lock = threading.RLock()
        self._load_lock = threading.Lock()
        self.stt_error: str | None = None
        self._stt_failed = False
        self._turn = 0
        self._cancel = threading.Event()
        self._ptt_frames: list[np.ndarray] | None = None

        self._recorder_factory = recorder_factory
        self._recorder = None
        self.player = player or Player(v["playback_cmd"],
                                       on_frame=lambda f: self.cb.speech_frame(f))
        self._jobs: queue.Queue = queue.Queue()
        self._speech: queue.Queue = queue.Queue()
        self._audio: queue.Queue = queue.Queue()
        self._stop = threading.Event()
        for target in (self._worker_loop, self._synth_loop, self._play_loop):
            threading.Thread(target=target, daemon=True).start()

    # ---------------------------------------------------------------- state
    @property
    def state(self) -> str:
        return self._state

    def _set_state(self, state: str) -> None:
        with self._lock:
            self._state = state
        self.cb.state(state)

    def _rest_state(self) -> str:
        return LISTENING if self.listening else IDLE

    # ---------------------------------------------------------------- models
    def load_models(self, need_stt: bool = True) -> None:
        """Load Whisper and the voice in the background (they take a few seconds).

        Calls are serialized: a second call waits for the first, then loads
        whatever is still missing.
        """
        def run():
            with self._load_lock:
                want_stt = need_stt and self.stt is None
                want_tts = (self.tts is None and self.speak_replies
                            and self.cfg["tts"]["backend"] != "none")
                if not (want_stt or want_tts):
                    return
                with self._lock:
                    show = self._state in (IDLE, LISTENING)
                if show:
                    self._set_state(LOADING)
                if want_stt:
                    self._stt_failed = False
                    self.cb.info(f"Loading Whisper '{self.cfg['stt']['model']}'...")
                    try:
                        self.stt = self.registry.make_stt(self.cfg)
                        self.stt_error = None
                        where = getattr(self.stt, "where", "")
                        self.cb.info("Whisper ready" + (f" on {where}." if where else "."))
                    except Exception as exc:
                        self.stt_error = f"{type(exc).__name__}: {exc}"
                        self._stt_failed = True
                        self.cb.error(f"Whisper could not load: {self.stt_error}")
                if want_tts:
                    self.cb.info(f"Loading voice '{self.cfg['tts']['backend']}'...")
                    try:
                        self.tts = self.registry.make_tts(self.cfg)
                        self.cb.info("Voice ready.")
                    except Exception as exc:
                        self.cb.error(f"Voice could not load: {type(exc).__name__}: {exc}")
                if self._state == LOADING:
                    self._set_state(self._rest_state())
        threading.Thread(target=run, daemon=True).start()

    # ---------------------------------------------------------------- mic
    def set_listening(self, on: bool) -> bool:
        """The VOICE switch: continuous listening with automatic end-of-turn."""
        self.listening = on
        if on:
            if not self._ensure_mic():
                self.listening = False
                return False
            if self.stt is None:
                self.load_models()
            self.endpointer.reset()
            if self._state == IDLE:
                self._set_state(LISTENING)
        else:
            if self._state in (LISTENING, HEARING):
                self.endpointer.reset()
                self._set_state(IDLE)
        return True

    def _ensure_mic(self) -> bool:
        if self._recorder is not None:
            return True
        rec = self._recorder_factory(self._on_frame, self.cfg["voice"]["record_cmd"])
        if not rec.start():
            self.cb.error(rec.error or "Microphone failed to start.")
            return False
        self._recorder = rec
        return True

    def ptt_press(self) -> None:
        if not self._ensure_mic():
            return
        if self._state in BUSY:
            self.cancel()
        if self.stt is None:
            self.load_models()
        self._ptt_frames = []
        self._set_state(HEARING)

    def ptt_release(self) -> None:
        frames, self._ptt_frames = self._ptt_frames, None
        if frames:
            audio = np.concatenate(frames)
            if audio.size >= 16000 * 0.25:
                self._submit(("audio", audio))
                return
        self._set_state(self._rest_state())

    def _on_frame(self, frame: np.ndarray) -> None:
        self.cb.frame(frame)
        self.cb.level(frame_rms(frame), self.endpointer.threshold)
        if self._ptt_frames is not None:
            self._ptt_frames.append(frame)
            return
        state = self._state
        busy = state in BUSY
        if not self.listening or state == LOADING:
            return
        if busy and not self.barge_in:
            return  # half-duplex: ignore the mic while the AI is working or talking
        for event, payload in self.endpointer.feed(frame):
            if event == "start":
                if busy:
                    self.cancel()
                self._set_state(HEARING)
            elif event == "end":
                self._submit(("audio", payload))
            elif event == "discard":
                self._set_state(self._rest_state())

    # ---------------------------------------------------------------- input
    def send_text(self, text: str) -> None:
        text = text.strip()
        if not text:
            return
        if self._state in BUSY:
            self.cancel()
        self._submit(("text", text))

    def _submit(self, job) -> None:
        with self._lock:
            self._turn += 1
            turn = self._turn
            self._cancel = threading.Event()
        self._jobs.put((turn, job))

    def cancel(self) -> None:
        """Stop the current reply: generation, queued speech and playback."""
        with self._lock:
            self._turn += 1
            self._cancel.set()
        self.player.stop()
        for q in (self._speech, self._audio):
            while True:
                try:
                    q.get_nowait()
                except queue.Empty:
                    break
        self.endpointer.reset()
        self._set_state(self._rest_state())

    def clear_history(self) -> None:
        self.history.clear()

    # ---------------------------------------------------------------- worker
    def _current(self, turn: int) -> bool:
        return turn == self._turn

    def _worker_loop(self) -> None:
        while not self._stop.is_set():
            turn, (kind, payload) = self._jobs.get()
            if not self._current(turn):
                continue
            try:
                if kind == "audio":
                    self._set_state(TRANSCRIBING)
                    if self.stt is None and not self._wait_for_whisper(turn):
                        self._set_state(self._rest_state())
                        continue
                    text = self.stt.transcribe(payload)
                    if not text or not self._current(turn):
                        self._set_state(self._rest_state())
                        continue
                else:
                    text = payload
                self.cb.user_text(text)
                self._respond(turn, text)
            except Exception as exc:
                self.cb.error(f"{type(exc).__name__}: {exc}")
                self._set_state(self._rest_state())

    def _wait_for_whisper(self, turn: int, timeout: float = 180.0) -> bool:
        """Your words are kept while Whisper finishes loading, then transcribed."""
        self._stt_failed = False
        self.load_models()
        self.cb.info("Whisper is still loading; I'll transcribe that as soon as it's ready.")
        end = time.monotonic() + timeout
        while self.stt is None and not self._stt_failed and time.monotonic() < end:
            if not self._current(turn):
                return False
            time.sleep(0.2)
        if self.stt is None:
            self.cb.error(f"Whisper could not load: {self.stt_error or 'timed out'}")
            return False
        return self._current(turn)

    def _respond(self, turn: int, text: str) -> None:
        s = self.cfg["strata"]
        keep = int(s.get("history_turns", 8)) * 2
        self.history.append({"role": "user", "content": text})
        use_tools = self.tools_enabled and self._tools_supported and bool(self.toolbox.tools)
        system = s["system_prompt"] + (TOOL_PROMPT if use_tools else "")
        # tool calls and results live only for this turn; history keeps plain Q&A
        messages = [{"role": "system", "content": system}] + self.history[-keep:]
        self._set_state(THINKING)
        cancel = self._cancel
        speak = self.speak_replies and self.tts is not None
        thought_chunker, answer_chunker = SentenceChunker(), SentenceChunker()
        thought_chars = 0
        thought_cut = False
        answer_parts: list[str] = []
        stats: dict = {}

        for round_no in range(self.max_tool_rounds + 1):
            offer = use_tools and round_no < self.max_tool_rounds
            round_text: list[str] = []
            calls: list[dict] = []
            try:
                stream = self.client.stream_chat(
                    messages, cancel=cancel,
                    max_tokens=int(s["max_tokens"]), temperature=float(s["temperature"]),
                    tools=self.toolbox.specs() if offer else None,
                    reasoning_effort=self.reasoning_effort)
                for kind, payload in stream:
                    if not self._current(turn):
                        break
                    if kind == "done":
                        stats = payload
                        break
                    if kind == "tool_call":
                        calls.append(payload)
                        continue
                    if kind == "thought":
                        self.cb.thought(payload)
                        if speak and self.speak_thoughts and not thought_cut:
                            for sentence in thought_chunker.feed(payload):
                                thought_chars += len(sentence)
                                if self.max_thought_chars and thought_chars > self.max_thought_chars:
                                    thought_cut = True
                                    break
                                self._speech.put((turn, sentence, True))
                        continue
                    round_text.append(payload)
                    answer_parts.append(payload)
                    self.cb.answer(payload)
                    if speak:
                        if self.speak_thoughts and not thought_cut:
                            for sentence in thought_chunker.flush():
                                self._speech.put((turn, sentence, True))
                        for sentence in answer_chunker.feed(payload):
                            self._speech.put((turn, sentence, False))
            except ToolsUnsupported as exc:
                self._tools_supported = False
                use_tools = False
                self.cb.info(f"Strata refused the web tools, continuing without them ({exc}).")
                messages[0] = {"role": "system", "content": s["system_prompt"]}
                continue
            if not self._current(turn) or not calls:
                break

            # the model asked for tools: run them, hand back the results, go again
            if speak:
                for sentence in answer_chunker.flush():
                    self._speech.put((turn, sentence, False))
            messages.append({
                "role": "assistant",
                "content": "".join(round_text) or None,
                "tool_calls": [{"id": c["id"], "type": "function", "function": {
                    "name": c["name"],
                    "arguments": c["arguments"] if isinstance(c["arguments"], str)
                    else json.dumps(c["arguments"])}} for c in calls],
            })
            for call in calls:
                if not self._current(turn):
                    break
                args = call["arguments"]
                if isinstance(args, str):
                    try:
                        args = json.loads(args) if args.strip() else {}
                    except ValueError:
                        pass
                self.cb.tool_call(call["name"], args if isinstance(args, dict) else {"raw": args})
                if speak and self.announce_tools and self.toolbox.cue(call["name"]):
                    self._speech.put((turn, self.toolbox.cue(call["name"]), False))
                self._set_state(SEARCHING)
                result = self.toolbox.call(call["name"], args)
                self.cb.tool_result(call["name"], result)
                messages.append({"role": "tool", "tool_call_id": call["id"],
                                 "name": call["name"], "content": result})
            self._set_state(THINKING)
            if answer_parts and not "".join(answer_parts).endswith((" ", "\n")):
                answer_parts.append(" ")

        if not self._current(turn):
            # interrupted: drop the unanswered question so the history stays paired
            if self.history and self.history[-1]["role"] == "user":
                self.history.pop()
            return
        answer = "".join(answer_parts).strip()
        if answer:
            self.history.append({"role": "assistant", "content": answer})
        else:
            self.history.pop()  # nothing came back; do not keep a dangling question
        self.cb.turn_done(stats)
        if speak:
            for sentence in answer_chunker.flush():
                self._speech.put((turn, sentence, False))
            self._speech.put((turn, None, False))  # end-of-turn marker
        else:
            self._set_state(self._rest_state())

    # ---------------------------------------------------------------- speech
    def _synth_loop(self) -> None:
        while not self._stop.is_set():
            turn, text, thought = self._speech.get()
            if not self._current(turn):
                continue
            if text is None:
                self._audio.put((turn, None, 0))
                continue
            spoken = clean_for_speech(text)
            if not spoken or self.tts is None:
                continue
            try:
                pcm, rate = self.tts.synthesize(spoken, thought=thought)
            except Exception as exc:
                self.cb.error(f"Voice failed: {exc}")
                continue
            self._audio.put((turn, pcm, rate))

    def _play_loop(self) -> None:
        while not self._stop.is_set():
            turn, pcm, rate = self._audio.get()
            if not self._current(turn):
                continue
            if pcm is None:
                time.sleep(0.25)  # let the speaker tail die out before listening again
                if self._current(turn):
                    self.endpointer.reset()
                    self._set_state(self._rest_state())
                continue
            self.player.reset()
            if not self._current(turn):  # cancelled while we were getting ready
                continue
            if self._state != SPEAKING:
                self._set_state(SPEAKING)
            try:
                self.player.play(pcm, rate)
            except Exception as exc:
                self.cb.error(f"Playback failed: {exc}")

    # ---------------------------------------------------------------- shutdown
    def shutdown(self) -> None:
        self.cancel()
        self._stop.set()
        if self._recorder is not None:
            self._recorder.stop()
            self._recorder = None
