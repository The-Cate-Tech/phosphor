# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Help for people new to local AI: a glossary, a model-name decoder and a
"will it fit?" estimate. Everything here works offline and needs no model.

The fit and speed numbers are rules of thumb, and they are labelled that way:
  * a model needs about its file size in memory, plus room for the conversation
    (the KV cache) and some working space;
  * generating a token reads (roughly) every active weight once, so speed is
    mostly memory bandwidth divided by the bytes read per token.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# ------------------------------------------------------------------ glossary
# term -> (title, explanation). Aliases point at a main term.
GLOSSARY: dict[str, tuple[str, str]] = {
    "token": ("Token", "Models read and write text in tokens: pieces of words, about "
              "three quarters of an English word each. 100 tokens is roughly 75 words. "
              "Speed is counted in tokens per second, and memory limits in tokens too."),
    "context": ("Context window", "How much text the model can keep in view at once: "
                "the system prompt, the conversation so far, any file you gave it and "
                "its own reply, all counted in tokens. When it fills up the oldest "
                "messages have to go, which is why a long chat can 'forget' its start. "
                "More context needs more memory (see: kv cache)."),
    "parameters": ("Parameters (the B in 8B)", "The numbers the model learned in training. "
                   "8B means 8 billion of them. More parameters usually means more "
                   "knowledge and better reasoning, but also more memory and slower "
                   "replies. At 4-bit, each billion parameters takes about 0.6 GB."),
    "quantization": ("Quantization (Q4_K_M and friends)", "Storing each parameter in fewer "
                     "bits so the model fits in less memory. The original is usually 16 "
                     "bits; Q8 keeps 8, Q4 keeps about 4.5 to 5. Q4_K_M is the usual sweet "
                     "spot: a quarter of the original size with only a small quality loss. "
                     "Below Q4 the model gets noticeably worse. K means a 'k-quant' (smarter "
                     "grouping), S/M/L means small, medium, large within that level, and IQ "
                     "marks the newer 'i-quants', which are smaller for the same quality "
                     "but can run slower on a CPU."),
    "gguf": ("GGUF", "The file format llama.cpp, LM Studio and Strata use for local models. "
             "One file (sometimes split in parts) holds the weights, the tokenizer and the "
             "chat template. The name usually tells you the model, its size and its "
             "quantization: try /decode with a file name."),
    "moe": ("Mixture of experts (MoE)", "A model made of many smaller 'expert' networks, "
            "where each token only goes through a few of them. Qwen3.6-35B-A3B has 35 "
            "billion parameters in total but only about 3 billion are Active per token, so "
            "it runs closer to the speed of a 3B model while knowing much more. The "
            "experts that are not in use can sit in system RAM, which is what Strata does "
            "to run a 35B model on an 8 GB card."),
    "vram": ("VRAM", "The graphics card's own memory. It is many times faster than system "
             "RAM, so a model that fits entirely in VRAM runs fastest. Whatever does not "
             "fit has to live in RAM and be worked on by the CPU or streamed across the "
             "PCIe bus, which is slower. /fit shows what fits on this machine."),
    "offload": ("Offloading", "Splitting a model between the GPU and the CPU when it does "
                "not fit in VRAM. LM Studio and llama.cpp usually move whole layers; Strata "
                "keeps a mixture-of-experts model's experts in RAM. It works, but every "
                "token then waits on the slower part."),
    "temperature": ("Temperature", "How adventurous the model is when it picks the next "
                    "token. 0 always takes the most likely word (repeatable, a bit flat). "
                    "0.7 is a common default. 1.0 and above gets more creative, and much "
                    "higher starts to ramble. Try /temp 1.1 and ask for a story."),
    "top_p": ("Top-p (nucleus sampling)", "Another creativity dial: the model only chooses "
              "among the most likely tokens that together make up p of the probability. "
              "0.95 trims away the weird long tail while keeping variety. Usually you "
              "change temperature and leave top-p alone."),
    "system prompt": ("System prompt", "Hidden instructions sent before your first "
                      "message that set the model's role, tone and rules. Phosphor's "
                      "personalities are different system prompts. /system shows exactly "
                      "what is being sent right now."),
    "tok/s": ("Tokens per second", "How fast the model writes once it has started. "
              "Reading speed is about 5 to 10 tokens per second, so anything above 15 "
              "feels quick. It depends mostly on how fast the model's weights can be read "
              "from memory. /bench measures it."),
    "first token": ("Time to first token", "The wait before the first word appears. The "
                    "model must read the whole prompt first (prompt processing), so long "
                    "conversations and big files make this wait longer, while tokens per "
                    "second stays about the same."),
    "kv cache": ("KV cache", "Working memory the model keeps for every token in the "
                 "context, so it does not have to reread the whole conversation for each "
                 "new word. It grows with the context length: a few gigabytes for long "
                 "contexts on bigger models. That is why the context size is a memory "
                 "setting."),
    "reasoning": ("Reasoning / thinking", "Some models write out their thinking before "
                  "answering. It helps with hard questions but costs time and tokens. "
                  "Phosphor shows the thinking dimmed and only speaks the answer. THINK "
                  "(or /think) sets how much Strata's model thinks."),
    "tools": ("Tool calling", "The model can ask the app to run a tool, such as a web "
              "search, and then answer from the result. The model only writes a request; "
              "Phosphor decides what actually runs. Models trained for tool use do this "
              "far more reliably."),
    "abliterated": ("Abliterated / uncensored", "A model with its refusal behaviour removed. "
                    "'Abliteration' finds the direction inside the network that triggers "
                    "refusals and cancels it; other uncensored models (Dolphin, for "
                    "example) were retrained on data without refusals. They follow "
                    "instructions more literally, and they can be confidently wrong just "
                    "like any model."),
    "fine-tune": ("Fine-tune", "A model trained further on top of a base model to change "
                  "its behaviour: 'Instruct' or 'it' means tuned to follow instructions "
                  "and chat, 'Coder' for programming, names like Dolphin or Hermes for a "
                  "particular style. The base model's name usually stays in the file name."),
    "hallucination": ("Hallucination", "When a model states something false with full "
                      "confidence. It predicts likely text rather than looking facts up, "
                      "so names, dates, quotes and numbers deserve checking. Tools like "
                      "web search help, and so does asking it for its source."),
    "local": ("Local AI", "The model runs on your own computer: nothing you type or say "
              "goes to a company's server. Phosphor only reaches the internet for web "
              "lookups, and only while WEB is on. The trade-off is that your hardware "
              "sets the size and speed of the models you can run."),
    "whisper": ("Whisper", "OpenAI's open speech-recognition model, run here through "
                "faster-whisper. It turns your voice into text on this machine. small.en "
                "is a good balance of speed and accuracy for English."),
    "tts": ("Text to speech", "The voice that reads answers aloud. Phosphor uses Kokoro, an "
            "82-million-parameter neural voice, or the lighter Piper, both on this machine, so "
            "speech never leaves it either. /voice switches and shows each one's licence."),
    "strata": ("Strata", "The engine Phosphor starts by default. It runs big mixture-of-"
               "experts models on modest GPUs by keeping the experts in system RAM, and "
               "it speaks the same API as OpenAI, so any app can talk to it."),
    "lm studio": ("LM Studio", "A desktop app for downloading and running local models, "
                  "built on llama.cpp. Its server (Developer tab) speaks the OpenAI API. "
                  "Phosphor can list its library and load models through it."),
    "llama.cpp": ("llama.cpp", "The open-source engine behind most local AI on PCs. It "
                  "runs GGUF models on CPUs and GPUs, and can split one model across "
                  "several cards. LM Studio and many other apps use it, and Phosphor runs "
                  "its llama-server itself for the models in your own folder."),
    "prompt processing": ("Prompt processing", "Before writing a word the model reads "
                          "everything sent to it: the conversation, any file, the "
                          "instructions. That reading is done in big batches, so it is "
                          "many times faster than writing, and the GPU's raw compute "
                          "matters more than its memory speed. /bench full measures it."),
    "pcie": ("PCIe lanes and generations", "The slot a graphics card sits in. Each "
             "generation doubles the speed per lane (Gen3 about 1 GB/s, Gen4 2, Gen5 4) and "
             "a slot has 1 to 16 lanes. It matters when a model loads, when two cards "
             "share one model, and when experts move between RAM and the card. Cards drop "
             "to a slow link when idle, so look at it while they work: /bench full does."),
    "backend": ("GPU backend: CUDA, ROCm, Vulkan", "How llama.cpp talks to the graphics "
                "card. CUDA is NVIDIA's, the fastest on NVIDIA cards. ROCm is AMD's, "
                "fast on the Radeon cards it supports. Vulkan works on almost any GPU "
                "from NVIDIA, AMD or Intel, including the graphics built into CPUs; it is "
                "a native backend, not a translation layer, and often close in speed."),
    "igpu": ("Integrated graphics (iGPU / APU)", "Graphics built into the processor, like "
             "the Radeon 780M in a Ryzen 8700G. It has no memory of its own: it borrows "
             "system RAM, so it is only as fast as the RAM. Small models (under about 4B "
             "parameters) run fine on one, which is the whole point of the starter models."),
    "bandwidth": ("Memory bandwidth", "How many gigabytes per second a chip can read. "
                  "Writing each token means reading the active weights once, so for local "
                  "AI bandwidth sets the speed limit: a card with 672 GB/s reading a 4 GB "
                  "model tops out around 160 tokens per second. CH4 shows this per level."),
    "embedding": ("Embedding model", "A model that turns text into a list of numbers that "
                  "captures its meaning, used for searching documents by meaning. It "
                  "cannot chat, which is why Phosphor hides embedding models."),
}

ALIASES = {
    "tokens": "token", "ctx": "context", "context window": "context", "params": "parameters",
    "parameter": "parameters", "b": "parameters", "billion": "parameters",
    "quant": "quantization", "quants": "quantization", "quantisation": "quantization",
    "q4": "quantization", "q4_k_m": "quantization", "q8": "quantization",
    "mixture of experts": "moe", "experts": "moe", "a3b": "moe", "gpu memory": "vram",
    "expert offload": "offload", "offloading": "offload", "temp": "temperature",
    "top-p": "top_p", "topp": "top_p", "sampling": "top_p", "system": "system prompt",
    "prompt": "system prompt", "speed": "tok/s", "tokens per second": "tok/s",
    "ttft": "first token", "time to first token": "first token",
    "pp": "prompt processing", "reading speed": "prompt processing", "kv": "kv cache",
    "thinking": "reasoning", "pci": "pcie", "pci-e": "pcie", "lanes": "pcie", "cuda": "backend",
    "rocm": "backend", "vulkan": "backend", "hip": "backend", "apu": "igpu",
    "integrated": "igpu", "integrated graphics": "igpu", "memory bandwidth": "bandwidth",
    "tool calling": "tools", "function calling": "tools", "tool": "tools",
    "uncensored": "abliterated", "abliteration": "abliterated", "finetune": "fine-tune",
    "instruct": "fine-tune", "privacy": "local", "offline": "local", "stt": "whisper",
    "speech": "whisper", "piper": "tts", "voice": "tts", "lmstudio": "lm studio",
    "llamacpp": "llama.cpp", "llama-cpp": "llama.cpp", "embeddings": "embedding",
    "hallucinations": "hallucination",
}


def lookup(term: str) -> tuple[str, str] | None:
    key = term.strip().lower().strip("?.!")
    key = ALIASES.get(key, key)
    if key in GLOSSARY:
        return GLOSSARY[key]
    # forgive small things: plurals and a prefix
    for k in GLOSSARY:
        if k.startswith(key) and len(key) >= 3:
            return GLOSSARY[k]
    return None


def terms() -> list[str]:
    return sorted(GLOSSARY)


# ------------------------------------------------------------------ model names
QUANTS = {  # name: (approx bits per weight, what it means)
    "Q2_K": (3.0, "2-bit: very small, clearly worse answers"),
    "Q3_K_S": (3.5, "3-bit small: small, some quality loss"),
    "Q3_K_M": (3.9, "3-bit medium: small, some quality loss"),
    "Q3_K_L": (4.3, "3-bit large: small, some quality loss"),
    "Q4_0": (4.5, "4-bit, older style: fine, Q4_K_M is usually better"),
    "Q4_K_S": (4.6, "4-bit small: good balance"),
    "Q4_K_M": (4.8, "4-bit medium: the usual sweet spot"),
    "Q4_K_XL": (5.0, "4-bit, Unsloth's extra-large mix: a bit better than Q4_K_M"),
    "Q5_K_S": (5.5, "5-bit small: a little better than Q4, a little bigger"),
    "Q5_K_M": (5.7, "5-bit medium: a little better than Q4, a little bigger"),
    "Q6_K": (6.6, "6-bit: very close to the original"),
    "Q8_0": (8.5, "8-bit: practically the original, twice the size of Q4"),
    "F16": (16.0, "16-bit: the original precision, the largest"),
    "BF16": (16.0, "16-bit: the original precision, the largest"),
    "MXFP4": (4.25, "4-bit floating point, the format gpt-oss ships in"),
}
_IQ = re.compile(r"^IQ(\d)", re.I)

_VER = r"(?:(\d+(?:\.\d+)?)(?![\d.]*[bm](?![a-z])))?"  # a version, never the size

FAMILIES = [  # (pattern, name)
    (r"gpt[-_]?oss", "gpt-oss (OpenAI's open-weight model)"),
    (r"llama[-_ ]?" + _VER, "Llama {0} (Meta)"),
    (r"qwen[-_ ]?" + _VER, "Qwen {0} (Alibaba)"),
    (r"qwq", "QwQ (Alibaba, a reasoning model)"),
    (r"gemma[-_ ]?" + _VER, "Gemma {0} (Google)"),
    (r"mistral[-_ ]?small", "Mistral Small (Mistral AI)"),
    (r"ministral", "Ministral (Mistral AI)"),
    (r"mistral[-_ ]?nemo", "Mistral Nemo (Mistral AI with NVIDIA)"),
    (r"mistral", "Mistral (Mistral AI)"),
    (r"devstral", "Devstral (Mistral AI, for coding)"),
    (r"phi[-_ ]?" + _VER, "Phi {0} (Microsoft)"),
    (r"deepseek", "DeepSeek"),
    (r"granite", "Granite (IBM)"),
    (r"olmo", "OLMo (Allen AI, fully open)"),
    (r"glm", "GLM (Zhipu AI)"),
    (r"command[-_ ]?r", "Command R (Cohere)"),
    (r"smollm", "SmolLM (Hugging Face)"),
    (r"seed[-_ ]?oss", "Seed-OSS (ByteDance)"),
]

TUNES = [  # (pattern, meaning)
    (r"abliterat", "abliterated: refusals removed"),
    (r"uncensor", "uncensored"),
    (r"dolphin", "Dolphin: an uncensored fine-tune that follows instructions literally"),
    (r"hermes", "Hermes (Nous Research): a fine-tune for following instructions and roles"),
    (r"josiefied", "Josiefied: an abliterated fine-tune"),
    (r"lexi", "Lexi: an uncensored fine-tune"),
    (r"heretic", "Heretic: refusals removed automatically"),
    (r"(?<![a-z])r1(?![0-9])|distill", "distilled from DeepSeek-R1: thinks before answering"),
    (r"thinking|reason", "a thinking (reasoning) version"),
    (r"coder|code(?![a-z])", "tuned for programming"),
    (r"(?<![a-z])vl(?![a-z])|vision", "can look at images"),
    (r"instruct|(?<![a-z])it(?![a-z])|chat", "instruction-tuned: made for chatting"),
    (r"(?<![a-z])base(?![a-z])", "a base model: completes text, not tuned to chat"),
]


# mixture-of-experts models whose names do not say how many parameters are active
KNOWN_MOE = {"gpt-oss-20b": (21, 3.6), "gpt-oss-120b": (117, 5.1)}


@dataclass
class Decoded:
    family: str = ""
    size_b: float = 0.0  # total parameters, billions
    active_b: float = 0.0  # for MoE: active per token
    quant: str = ""
    bits: float = 0.0
    quant_note: str = ""
    tunes: list[str] | None = None
    unsloth_dynamic: bool = False

    def lines(self) -> list[tuple[str, str]]:
        out = []
        if self.family:
            out.append(("model", self.family))
        if self.size_b:
            if self.active_b:
                out.append(("size", f"{_fmt_b(self.size_b)} parameters in total, "
                                    f"{_fmt_b(self.active_b)} active per token "
                                    "(mixture of experts: runs like a much smaller model)"))
            else:
                out.append(("size", f"{_fmt_b(self.size_b)} parameters"))
        for t in self.tunes or []:
            out.append(("tuned", t))
        if self.quant:
            dyn = " Unsloth Dynamic (UD) keeps the most important layers at higher " \
                  "precision." if self.unsloth_dynamic else ""
            out.append(("quant", f"{self.quant}: {self.quant_note}"
                                 + (f", about {self.bits:g} bits per weight" if self.bits
                                    else "") + "." + dyn))
        return out


def _fmt_b(b: float) -> str:
    if b < 1:
        return f"{b * 1000:.0f} million"
    return f"{b:g} billion"


def decode(name: str, params: str = "", quant: str = "", arch: str = "") -> Decoded:
    """Explain a model name such as 'Dolphin3.0-Llama3.1-8B-Q4_K_M.gguf'."""
    text = name.replace("\\", "/").split("/")[-1] if "/" in name else name
    full = f"{name} {arch}".lower()
    d = Decoded(tunes=[])
    for pat, label in FAMILIES:
        m = re.search(pat, full)
        if m:
            ver = (m.group(1) or "") if m.groups() else ""
            d.family = re.sub(r"\s+", " ", label.format(ver)).strip()
            break
    # size: "35B-A3B" (MoE), "8B", "1.5B", "270M"; LM Studio's params_string if given
    m = re.search(r"(?<![\w.])(\d+(?:\.\d+)?)[bB][-_]?[aA](\d+(?:\.\d+)?)[bB](?![a-z])", text)
    if m:
        d.size_b, d.active_b = float(m.group(1)), float(m.group(2))
    else:
        m = re.search(r"(?:^|[-_ .])(\d+(?:\.\d+)?)([bBmM])(?=$|[-_ .])", text)
        src = params or (m.group(1) + m.group(2) if m else "")
        m2 = re.match(r"(\d+(?:\.\d+)?)\s*([bBmM])", src or "")
        if m2:
            n = float(m2.group(1))
            d.size_b = n / 1000 if m2.group(2).lower() == "m" else n
        m3 = re.search(r"(\d+(?:\.\d+)?)[bB][-_]?[aA](\d+(?:\.\d+)?)[bB]", params or "")
        if m3:
            d.size_b, d.active_b = float(m3.group(1)), float(m3.group(2))
    for known, (total, active) in KNOWN_MOE.items():
        if known in full and not d.active_b:
            d.size_b, d.active_b = total, active
    # quantization
    q = (quant or "").upper()
    if not q and "gpt-oss" in full:
        q = "MXFP4"
    if not q:
        mq = re.search(r"(?:^|[-_.])((?:UD-)?(?:IQ\d[_A-Z0-9]*|Q\d(?:_[0-9A-Z]+)*|F16|BF16|"
                       r"F32|MXFP4))(?=$|[-_.])", text, re.I)
        q = mq.group(1).upper() if mq else ""
    if q.startswith("UD-"):
        d.unsloth_dynamic = True
        q = q[3:]
    if q:
        d.quant = q
        if q in QUANTS:
            d.bits, d.quant_note = QUANTS[q]
        elif _IQ.match(q):
            lvl = int(_IQ.match(q).group(1))
            d.bits = {1: 1.8, 2: 2.5, 3: 3.4, 4: 4.3}.get(lvl, 4.3)
            d.quant_note = (f"{lvl}-bit i-quant: smaller for its quality, "
                            "can be slower on a CPU")
        elif re.match(r"Q(\d)", q):
            lvl = int(q[1])
            d.bits = lvl + 0.8
            d.quant_note = f"{lvl}-bit"
        else:
            d.quant_note = "quantization"
    low = text.lower()
    for pat, label in TUNES:
        if re.search(pat, low) and label not in d.tunes:
            d.tunes.append(label)
    # "it"/"instruct" is implied by most fine-tunes; keep the list short
    if len(d.tunes) > 1 and d.tunes[-1].startswith("instruction-tuned"):
        d.tunes.pop()
    return d


# ------------------------------------------------------------------ will it fit?
# memory bandwidth (GB/s) of common NVIDIA cards, for the speed guess
BANDWIDTH = [
    ("5090", 1792), ("5080", 960), ("5070 ti", 896), ("5070", 672), ("5060 ti", 448),
    ("5060", 448), ("4090 laptop", 576), ("4080 laptop", 432), ("4070 laptop", 256),
    ("4060 laptop", 256), ("4050 laptop", 192), ("4090", 1008), ("4080 super", 736),
    ("4080", 717), ("4070 ti super", 672), ("4070 ti", 504), ("4070 super", 504),
    ("4070", 504), ("4060 ti", 288), ("4060", 272), ("3090 ti", 1008), ("3090", 936),
    ("3080 ti", 912), ("3080", 760), ("3070 ti", 608), ("3070", 448), ("3060 ti", 448),
    ("3060", 360), ("3050", 224), ("2080 ti", 616), ("2080 super", 496), ("2080", 448),
    ("2070 super", 448), ("2070", 448), ("2060 super", 448), ("2060", 336),
    ("1660 ti", 288), ("1660 super", 336), ("1660", 192), ("1650", 128),
    ("a4000", 448), ("a5000", 768), ("a6000", 768),
    # NVIDIA workstation cards. The SFF (low-profile) versions share a name with the full
    # card but have narrower memory, so they come first; "4000 ada" needs both words so
    # it never matches an RTX PRO 4000 Blackwell
    ("a2000", 288), ("a4500", 640), ("a5500", 768),
    ("4000 sff ada", 280), ("4000 ada", 360), ("4500 ada", 432), ("5000 ada", 576),
    ("6000 ada", 960),
    ("pro 4000 sff", 432), ("pro 4000", 672), ("pro 4500", 896), ("pro 5000", 1344),
    ("pro 6000", 1792),
    # AMD Radeon, discrete: the XT/XTX names before the plain ones they contain
    ("r9700", 640),  # Radeon AI PRO R9700, 32 GB: the 9070 XT's memory, twice over
    ("9070 xt", 640), ("9070", 640), ("9060 xt", 320), ("7900 xtx", 960), ("7900 xt", 800),
    ("7900 gre", 576), ("7800 xt", 624), ("7700 xt", 432), ("7600 xt", 288), ("7600", 288),
    ("6950 xt", 576), ("6900 xt", 512), ("6800 xt", 512), ("6800", 512), ("6750 xt", 432),
    ("6700 xt", 384), ("6650 xt", 280), ("6600 xt", 256), ("6600", 224), ("5700 xt", 448),
    ("5700", 448), ("5600 xt", 288), ("5500 xt", 224),
    # integrated graphics read system RAM: these are typical DDR5 / LPDDR5X figures
    ("8060s", 256), ("8050s", 256), ("890m", 120), ("880m", 120), ("780m", 85),
    ("760m", 85), ("680m", 75), ("660m", 75),
]
RAM_BANDWIDTH = 55.0  # GB/s, a typical dual-channel desktop or laptop


def gpu_bandwidth(name: str) -> float | None:
    n = name.lower()
    for key, bw in BANDWIDTH:
        if all(part in n for part in key.split()):
            return float(bw)
    return None


@dataclass
class Fit:
    verdict: str  # fits | tight | spills | too big | unknown
    need_gb: float
    vram_gb: float
    speed: float | None  # rough tokens per second
    why: str
    on_cpu_gb: float = 0.0  # how much has to run from system RAM
    cards: int = 1  # graphics cards it is spread over


def kv_cache_gb(size_gb: float, context: int, params_b: float = 0.0,
                active_b: float = 0.0, kv_per_1k: float = 0.0) -> float:
    """The conversation memory (KV cache): about 0.015 GB per 1K tokens per billion
    parameters for modern models (grouped-query attention); a mixture of experts behaves
    like a smaller model here."""
    if kv_per_1k > 0:  # measured from the model's own attention layers
        return kv_per_1k * context / 1000
    params_b = params_b or size_gb / 0.6  # about 0.6 GB per billion at 4-bit
    return 0.015 * min(params_b, 14 if active_b else params_b) * context / 1024


def need_gb(size_gb: float, context: int, params_b: float = 0.0, active_b: float = 0.0,
            kv_per_1k: float = 0.0) -> float:
    """Graphics memory a model needs: its file, its conversation memory, working buffers."""
    return size_gb + kv_cache_gb(size_gb, context, params_b, active_b, kv_per_1k) + 0.5


def estimate_fit(size_gb: float, gpus: list, ram_gb: float, context: int = 4096,
                 params_b: float = 0.0, active_b: float = 0.0, kv_per_1k: float = 0.0) -> Fit:
    """Rough memory and speed estimate for running a model of `size_gb` here.

    gpus: objects with .vram_mb and .name (hardware.GPU). The biggest card is used.
    """
    if size_gb <= 0:
        return Fit("unknown", 0, 0, None, "The model's size is unknown.")
    params_b = params_b or size_gb / 0.6  # about 0.6 GB per billion at 4-bit
    kv_gb = kv_cache_gb(size_gb, context, params_b, active_b, kv_per_1k)
    need = size_gb + kv_gb + 0.5  # + working buffers
    def usable(g) -> float:
        return max(0.0, g.vram_mb / 1024 * 0.95 - 0.3)  # the desktop uses some

    best = max(gpus, key=lambda g: g.vram_mb, default=None)
    vram = usable(best) if best else 0.0
    bw = gpu_bandwidth(best.name) if best else None
    read_gb = size_gb * (active_b / params_b if active_b and params_b else 1.0)
    if best and need <= vram * 0.92:
        speed = 0.7 * bw / read_gb if bw else None
        return Fit("fits", need, vram, speed,
                   "Everything fits in graphics memory, the fastest way to run it.")
    if best and need <= vram:
        speed = 0.7 * bw / read_gb if bw else None
        return Fit("tight", need, vram, speed,
                   "It fits, with little room left; keep the context short.")
    total = sum(usable(g) for g in gpus)
    if len(gpus) > 1 and need <= total:
        # llama.cpp (LM Studio) can split the layers across the cards; each card reads
        # its share, one after the other
        t, speed = 0.0, None
        bws = [gpu_bandwidth(g.name) for g in gpus]
        if all(bws):
            for g, b in zip(gpus, bws):
                t += read_gb * usable(g) / total / (0.7 * b)
            speed = 1 / t if t > 0 else None
        roomy = need <= total * 0.92
        return Fit("fits" if roomy else "tight", need, total, speed, cards=len(gpus), why=
                   "Too big for one card, but it fits across "
                   + ("both" if len(gpus) == 2 else f"all {len(gpus)}")
                   + " when the engine splits it by layers (Phosphor's own engine and LM Studio do; Strata uses one card)."
                   + ("" if roomy else " Little room left; keep the context short."))
    if need <= vram + ram_gb * 0.7:
        if active_b:
            return Fit("spills", need, vram, None,
                       "Too big for the graphics card, but it is a mixture of experts: "
                       "with the experts in system RAM (what Strata does) it still runs "
                       "well.")
        on_gpu = max(0.0, vram - kv_gb - 0.5)
        on_cpu = max(0.0, size_gb - on_gpu)
        t = (on_gpu / (0.7 * bw) if bw else 0) + on_cpu / (0.6 * RAM_BANDWIDTH)
        speed = 1 / t if t > 0 else None
        return Fit("spills", need, vram, speed,
                   f"About {on_cpu:.1f} GB has to run from system RAM, so it will be "
                   "noticeably slower.", on_cpu_gb=on_cpu)
    return Fit("too big", need, vram, None,
               "Bigger than this machine's graphics memory and RAM together.")


def fit_line(fit: Fit) -> str:
    badge = {"fits": "FITS", "tight": "TIGHT", "spills": "SPILLS TO RAM",
             "too big": "TOO BIG", "unknown": "?"}[fit.verdict]
    speed = f", roughly {fit.speed:.0f} tok/s" if fit.speed and fit.speed >= 1 else ""
    if fit.verdict == "unknown":
        return fit.why
    gpu = ("no NVIDIA GPU found" if fit.vram_gb <= 0 else
           f"your {fit.cards} GPUs have about {fit.vram_gb:.1f} GB to use" if fit.cards > 1
           else f"your GPU has about {fit.vram_gb:.1f} GB to use")
    return f"{badge}: needs about {fit.need_gb:.1f} GB, {gpu}{speed}. {fit.why}"


# ------------------------------------------------------------------ tips
TIPS = [
    "Type /explain quantization to learn what Q4_K_M in a model's name means.",
    "/fit shows which of your models fit in graphics memory, and roughly how fast they run.",
    "/bench measures the current model's speed and keeps a leaderboard of your models.",
    "/read ~/notes.txt gives the model a file to talk about. It never leaves this machine.",
    "/persona coach turns the model into a Linux terminal coach.",
    "/system shows the hidden instructions the model gets before your first message.",
    "Press Tab at the CH2 prompt to complete commands, like a real shell.",
    "/temp 1.1 makes answers more adventurous; /temp 0.2 makes them steadier.",
    "Ctrl+C at the CH2 prompt stops an answer, just like in a terminal.",
    "Drop a text or PDF file on the window to have the model read it.",
]


def tip_of_the_day(day: int) -> str:
    return TIPS[day % len(TIPS)]


# ---------------------------------------------------------------------------- licences
# Licences that let anyone use, change and share the model for any purpose (OSI-approved
# or the equivalent for weights). Anything else is the publisher's own terms: often fine
# for personal use, but with conditions (who may use it, what for, attribution).
OPEN_LICENSES = {
    "apache-2.0": "Apache-2.0", "mit": "MIT", "bsd-2-clause": "BSD-2", "bsd-3-clause": "BSD-3",
    "gpl-2.0": "GPL-2.0", "gpl-3.0": "GPL-3.0", "lgpl-3.0": "LGPL-3.0", "agpl-3.0": "AGPL-3.0",
    "mpl-2.0": "MPL-2.0", "cc-by-4.0": "CC-BY-4.0", "cc-by-sa-4.0": "CC-BY-SA-4.0",
    "cc0-1.0": "CC0", "unlicense": "Unlicense", "odc-by": "ODC-BY",
}


def license_text(lic: str) -> tuple[str, str]:
    """(kind, sentence) for a model's stated licence: kind is open, terms or unknown."""
    key = (lic or "").strip().lower()
    if not key:
        return ("unknown", "not stated in the file: check the model's page before relying on it")
    if key in OPEN_LICENSES:
        return ("open", f"{OPEN_LICENSES[key]}: an open licence; yours to use, change and "
                        "share, for any purpose")
    return ("terms", f"{lic}: the publisher's own terms (often fine for personal use, with "
                     "conditions); read them on the model's page")
