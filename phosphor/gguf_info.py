# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""What is inside a .gguf file, read from its header only (the weights are never
loaded): architecture, layer count, experts, context length, and how many bytes
each layer's experts and everything else take.

The EXPERTS screen uses this to say where a model's bytes end up (graphics memory,
system RAM, or the disk) and what each part costs per token. Split models
(-00001-of-00003) are summed across their parts.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

_SHARD = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.I)
_EXPERT = re.compile(r"\.ffn_(gate|up|down)_exps\.")
_SHARED_EXPERT = re.compile(r"\.ffn_(gate|up|down)_shexp\.")
_BLOCK = re.compile(r"^blk\.(\d+)\.")
_KV = re.compile(r"^blk\.(\d+)\.attn_(k|v)\.weight$")


@dataclass
class LayerBytes:
    index: int
    experts: int = 0  # routed experts (what --n-cpu-moe moves to the CPU)
    shared: int = 0  # shared experts: used every token, stay with the layer
    other: int = 0  # attention, norms, dense feed-forward

    @property
    def total(self) -> int:
        return self.experts + self.shared + self.other


@dataclass
class ModelInfo:
    path: str
    arch: str = ""
    name: str = ""
    n_layer: int = 0
    n_expert: int = 0
    n_expert_used: int = 0
    n_ctx_train: int = 0
    n_embd: int = 0
    n_params: int = 0
    file_type: str = ""  # the quantisation the file says it is
    size_bytes: int = 0  # all parts together
    layers: list[LayerBytes] = field(default_factory=list)
    embed_bytes: int = 0  # token embeddings
    output_bytes: int = 0  # output projection and final norm
    parts: int = 1
    think: str = ""  # from the chat template: "switch" (can be turned off), "always", or ""
    tokenizer_pre: str = ""  # tokenizer.ggml.pre: how text is split before tokens ("qwen4")
    tokenizer: str = ""  # tokenizer.ggml.model: every text model has one; image models don't
    general_type: str = ""  # general.type: "model", or "mmproj" for a vision projector
    license: str = ""  # general.license, as the file states it (apache-2.0, mit, llama3.1...)
    mtp_layers: int = 0  # multi-token prediction heads (<arch>.nextn_predict_layers)
    new_types: list[int] = field(default_factory=list)  # quant types newer than gguf-py
    family_hint: str = ""  # what the tensors say a picture model is ("minimax_h3")
    table_bytes: int = 0  # a per-layer token table (Qwen4's n-grams, Gemma's PLE): a lookup
    loops: int = 0  # a looped model: how many times it runs its layers per token (0: unknown)
    # where each layer's bytes sit in the file(s): layer -> [(file, start, length, expert)],
    # for measuring which of them are in memory and which would be read from the drive
    layer_ranges: dict = field(default_factory=dict)
    kv_bytes_per_token: int = 0  # the conversation memory one token takes (f16 K+V), from
    # the attention layers' own shapes; 0: can't tell (fused or compressed attention)
    error: str = ""

    @property
    def looped(self) -> bool:
        return "loop" in self.arch.lower() or self.loops > 1

    @property
    def is_moe(self) -> bool:
        return self.n_expert > 1

    @property
    def mtp_only(self) -> bool:
        """Only the multi-token prediction heads, split out of a model (mtp-NAME.gguf, a
        gigabyte or so beside the full model): the header counts every layer, but the
        file holds weights for the MTP layers alone. A drafting add-on, not a model."""
        filled = [ly for ly in self.layers if ly.total]
        return bool(self.mtp_layers and self.n_layer > self.mtp_layers
                    and 0 < len(filled) <= self.mtp_layers)

    @property
    def tensor_bytes(self) -> int:
        """All weights together (the file adds a small header on top)."""
        return sum(ly.total for ly in self.layers) + self.embed_bytes + self.output_bytes

    @property
    def expert_bytes(self) -> int:
        return sum(ly.experts for ly in self.layers)

    @property
    def shared_bytes(self) -> int:
        return sum(ly.shared for ly in self.layers)

    @property
    def dense_bytes(self) -> int:
        """Everything that is read for every token when nothing is offloaded:
        attention and dense layers, shared experts, embeddings, output."""
        return sum(ly.other + ly.shared for ly in self.layers) + self.embed_bytes \
            + self.output_bytes

    @property
    def active_bytes_per_token(self) -> int:
        """Bytes read per token: dense parts plus the experts that fire (n_expert_used
        of n_expert per layer). A dense model reads everything."""
        if not self.is_moe or not self.n_expert_used:
            return self.tensor_bytes
        frac = self.n_expert_used / self.n_expert
        return self.dense_bytes + int(self.expert_bytes * frac)

    def summary(self) -> str:
        gb = self.size_bytes / 1e9
        moe = (f", {self.n_expert} experts per layer, {self.n_expert_used} used per token"
               if self.is_moe else ", dense")
        if self.looped:
            moe += (f", looped ×{self.loops}" if self.loops else ", looped")
        return (f"{self.arch or '?'} · {self.n_layer} layers{moe} · {gb:.1f} GB"
                + (f" · {self.file_type}" if self.file_type else ""))


# ggml file types, from llama.cpp's llama_ftype
_FTYPES = {0: "F32", 1: "F16", 2: "Q4_0", 3: "Q4_1", 7: "Q8_0", 8: "Q5_0", 9: "Q5_1",
           10: "Q2_K", 11: "Q3_K_S", 12: "Q3_K_M", 13: "Q3_K_L", 14: "Q4_K_S", 15: "Q4_K_M",
           16: "Q5_K_S", 17: "Q5_K_M", 18: "Q6_K", 19: "IQ2_XXS", 20: "IQ2_XS", 21: "Q2_K_S",
           22: "IQ3_XS", 23: "IQ3_XXS", 24: "IQ1_S", 25: "IQ4_NL", 26: "IQ3_S", 27: "IQ3_M",
           28: "IQ2_S", 29: "IQ2_M", 30: "IQ4_XS", 31: "IQ1_M", 32: "BF16", 36: "TQ1_0",
           37: "TQ2_0", 38: "MXFP4_MOE", 39: "NVFP4", 40: "Q1_0", 41: "Q2_0", 42: "F8_E4M3"}

# ggml tensor types newer than the gguf package pinned here (from ggml.h)
NEW_GGML_TYPES = {39: "MXFP4", 40: "NVFP4", 41: "Q1_0", 42: "Q2_0", 43: "F8_E4M3"}

# How ggml stores each tensor type: (values per block, bytes per block), by type number
# (ggml.h; the same table as the gguf package's GGML_QUANT_SIZES, kept here so reading a
# model needs nothing but Python: tests/test_gguf_info.py checks the two agree). A type
# that isn't here is sized from where its data starts and where the next tensor's starts.
QUANT_SIZES = {
    0: (1, 4), 1: (1, 2), 2: (32, 18), 3: (32, 20), 6: (32, 22), 7: (32, 24), 8: (32, 34),
    9: (32, 40), 10: (256, 84), 11: (256, 110), 12: (256, 144), 13: (256, 176),
    14: (256, 210), 15: (256, 292), 16: (256, 66), 17: (256, 74), 18: (256, 98),
    19: (256, 50), 20: (32, 18), 21: (256, 110), 22: (256, 82), 23: (256, 136), 24: (1, 1),
    25: (1, 2), 26: (1, 4), 27: (1, 8), 28: (1, 8), 29: (256, 56), 30: (1, 2),
    34: (256, 54), 35: (256, 66), 39: (32, 17), 40: (64, 36), 41: (128, 18),
}
# No real header comes near this (the largest, with a 260,000-word tokenizer, are tens of
# MB). A damaged count in a header used to make the reader ask for more and more of the
# file, up to all of a 40 GB model in memory.
MAX_HEADER = 128 << 20


_SCALAR = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?",
           10: "<Q", 11: "<q", 12: "<d"}


class _Field:
    def __init__(self, value):
        self.value = value

    def contents(self):
        return self.value


class _Tensor:
    def __init__(self, name, n_elements, n_bytes, shape=()):
        self.name, self.n_elements, self.n_bytes = name, n_elements, n_bytes
        self.shape = tuple(int(d) for d in shape)
        self.data_offset = None  # where its bytes start in the file (as gguf's reader)


class _Short(Exception):
    """The bytes read so far end inside the header: read more."""


class _FastReader:
    """Reads a GGUF header without decoding the tokenizer lists. The reference reader
    turns every one of ~150,000 tokens into a Python object (about 12 s per model);
    this one jumps over them (well under a second). Same .fields / .tensors shape."""

    def __init__(self, path: str):
        # Read with plain file reads, not a memory map: touching a mapped page that isn't
        # in memory yet reads the disk while holding Python's lock, which froze the window
        # for seconds while MODEL looked through a folder on a spinning drive. Start with
        # the first 8 MB (most headers fit) and read more only if the header is longer.
        import struct
        size = os.path.getsize(path)
        want = min(size, 8 << 20)
        while True:
            with open(path, "rb") as fh:
                buf = fh.read(want)
            try:
                self._parse(buf, size)
                return
            except (_Short, struct.error, OverflowError, MemoryError):
                if want >= size:
                    raise ValueError("the header runs past the end of the file") from None
                if want >= MAX_HEADER:
                    raise ValueError("the header is damaged (it claims to be larger than "
                                     f"{MAX_HEADER >> 20} MB)") from None
                want = min(size, want * 4)

    def _parse(self, mm: bytes, file_size: int) -> None:
        import struct

        self.fields: dict = {}
        self.tensors: list = []
        self.unknown_types: set[int] = set()
        if True:
            if mm[:4] != b"GGUF":
                raise ValueError("not a GGUF file")
            version, n_tensors, n_kv = struct.unpack_from("<IQQ", mm, 4)
            if version < 2:
                raise ValueError(f"GGUF version {version} is too old")
            pos = 24

            def string(p):
                (n,) = struct.unpack_from("<Q", mm, p)
                if p + 8 + n > len(mm):
                    raise _Short
                return bytes(mm[p + 8:p + 8 + n]).decode("utf-8", "replace"), p + 8 + n

            def skip(t, p):
                if t in _SCALAR:
                    return p + struct.calcsize(_SCALAR[t])
                if t == 8:
                    (n,) = struct.unpack_from("<Q", mm, p)
                    return p + 8 + n
                if t == 9:
                    et, n = struct.unpack_from("<IQ", mm, p)
                    p += 12
                    if et in _SCALAR:
                        return p + n * struct.calcsize(_SCALAR[et])
                    for _ in range(n):
                        p = skip(et, p)
                    return p
                raise ValueError(f"unknown value type {t}")

            for _ in range(n_kv):
                key, pos = string(pos)
                (t,) = struct.unpack_from("<I", mm, pos)
                pos += 4
                if t in _SCALAR:
                    (v,) = struct.unpack_from(_SCALAR[t], mm, pos)
                    self.fields[key] = _Field(v)
                elif t == 8:
                    v, _end = string(pos)
                    # long strings are cut, except the chat template: it says whether the
                    # model thinks, and whether that can be switched off
                    self.fields[key] = _Field(v if (len(v) < 500 or key == "tokenizer.chat_template")
                                              else v[:500])
                pos = skip(t, pos)
            unknown: list[tuple[_Tensor, int]] = []
            offsets: list[int] = []
            for _ in range(n_tensors):
                name, pos = string(pos)
                (nd,) = struct.unpack_from("<I", mm, pos)
                dims = struct.unpack_from(f"<{nd}Q", mm, pos + 4)
                ty, off = struct.unpack_from("<IQ", mm, pos + 4 + 8 * nd)
                pos += 4 + 8 * nd + 4 + 8
                n_el = 1
                for d in dims:
                    n_el *= d
                offsets.append(off)
                if ty in QUANT_SIZES:
                    block, size = QUANT_SIZES[ty]
                    t = _Tensor(name, n_el, n_el // block * size, dims)
                else:
                    # a quant type newer than the table (Q2_0 is 42): size it from
                    # where its data starts and where the next tensor's starts
                    t = _Tensor(name, n_el, 0, dims)
                    unknown.append((t, off))
                    self.unknown_types.add(ty)
                self.tensors.append(t)
            align = int(self.fields.get("general.alignment", _Field(32)).value or 32)
            data_start = -(-pos // align) * align
            for t, off in zip(self.tensors, offsets):
                t.data_offset = data_start + off
            if unknown:
                data_len = file_size - data_start
                ends = sorted(set(offsets)) + [data_len]
                for t, off in unknown:
                    i = ends.index(off)
                    t.n_bytes = max(0, ends[i + 1] - off)
            if pos > len(mm):
                raise _Short


def _parts(path: Path) -> list[Path]:
    m = _SHARD.search(path.name)
    if not m:
        return [path]
    stem = path.name[: m.start()]
    found = sorted(path.parent.glob(f"{stem}-*-of-{m.group(2)}.gguf"))
    return found or [path]


def _scalar(reader, key: str, default=0):
    f = reader.fields.get(key)
    if f is None:
        return default
    try:
        return f.contents()
    except Exception:
        return default


_info_cache: dict[tuple, ModelInfo] = {}


def read_info(path: str | Path) -> ModelInfo:
    """Read one model (all of its parts). Never raises: look at .error. A file read
    before and unchanged since (same size and time on every part) isn't read again, so
    opening MODEL twice doesn't go through 80 headers twice."""
    import copy
    path = Path(path).expanduser()
    try:
        key = tuple((str(p), p.stat().st_size, p.stat().st_mtime_ns) for p in _parts(path))
    except OSError:
        key = None
    if key is not None and key in _info_cache:
        return copy.deepcopy(_info_cache[key])
    info = _read_info(path)
    if key is not None and not info.error:
        if len(_info_cache) > 2000:
            _info_cache.clear()
        _info_cache[key] = copy.deepcopy(info)
    return info


def _read_info(path: Path) -> ModelInfo:
    info = ModelInfo(path=str(path))
    try:
        import gguf  # the reference reader, a second opinion; optional since 0.21.0
    except ImportError:
        gguf = None
    parts = _parts(path)
    info.parts = len(parts)
    layers: dict[int, LayerBytes] = {}
    kv_width: dict[tuple[int, str], int] = {}  # (layer, k|v) -> values per token
    for i, part in enumerate(parts):
        try:
            try:
                r = _FastReader(str(part))
            except Exception:  # anything unusual: the reference reader decides, if here
                if gguf is None:
                    raise
                r = gguf.GGUFReader(str(part))
        except Exception as exc:  # a truncated download, or not a gguf at all
            info.error = f"{part.name}: {type(exc).__name__}: {exc}"
            return info
        for ty in sorted(getattr(r, "unknown_types", ())):
            if ty not in info.new_types:
                info.new_types.append(ty)
        try:
            info.size_bytes += part.stat().st_size
        except OSError:
            pass
        if i == 0:
            arch = str(_scalar(r, "general.architecture", ""))
            info.arch = arch
            info.name = str(_scalar(r, "general.name", "") or "")
            info.tokenizer = str(_scalar(r, "tokenizer.ggml.model", "") or "")
            info.tokenizer_pre = str(_scalar(r, "tokenizer.ggml.pre", "") or "")
            info.general_type = str(_scalar(r, "general.type", "") or "")
            info.license = str(_scalar(r, "general.license", "") or "")
            info.n_layer = int(_scalar(r, f"{arch}.block_count", 0) or 0)
            info.n_expert = int(_scalar(r, f"{arch}.expert_count", 0) or 0)
            info.n_expert_used = int(_scalar(r, f"{arch}.expert_used_count", 0) or 0)
            info.n_ctx_train = int(_scalar(r, f"{arch}.context_length", 0) or 0)
            info.n_embd = int(_scalar(r, f"{arch}.embedding_length", 0) or 0)
            # MTP: extra layers that draft the next tokens, for llama.cpp's draft-mtp
            info.mtp_layers = int(_scalar(r, f"{arch}.nextn_predict_layers", 0) or 0)
            # a looped model (Inkling's inkling2_loop) says how often it repeats its layers
            for key in list(r.fields):
                if key.startswith(f"{arch}.") and "loop" in key:
                    v = _scalar(r, key, 0)
                    if isinstance(v, int) and not isinstance(v, bool) and 1 < v < 1000:
                        info.loops = int(v)
                        break
            tpl = str(_scalar(r, "tokenizer.chat_template", "") or "")
            # "effort": gpt-oss and its fine-tunes always think, and reasoning_effort
            # (low, medium, high) in their template sets how much
            info.think = ("switch" if "enable_thinking" in tpl
                          else "effort" if ("reasoning_effort" in tpl
                                            or "gpt-oss" in (info.arch or "").lower())
                          else "always" if "<think>" in tpl else "")
            ft = _scalar(r, "general.file_type", None)
            if isinstance(ft, int):
                info.file_type = _FTYPES.get(ft, f"type {ft}")
        for t in r.tensors:
            n = int(t.n_bytes)
            info.n_params += int(t.n_elements)
            if not info.mtp_layers and ".nextn." in t.name:  # heads without the key
                info.mtp_layers = 1
            if t.name.startswith("per_layer_token_embd"):
                info.table_bytes += n  # read a row at a time: fine in system RAM
            if t.name.startswith("audio_patch_proj"):  # MiniMax-H3, whatever the header says
                info.family_hint = "minimax_h3"
            m = _BLOCK.match(t.name)
            kv = _KV.match(t.name)
            shape = getattr(t, "shape", ())
            if kv and len(shape) >= 2 and ".nextn." not in t.name:
                kv_width[(int(kv.group(1)), kv.group(2))] = int(shape[1])
            off = getattr(t, "data_offset", None)
            if m and off is not None and n:
                info.layer_ranges.setdefault(int(m.group(1)), []).append(
                    (str(part), int(off), n, bool(_EXPERT.search(t.name))))
            if m:
                ly = layers.setdefault(int(m.group(1)), LayerBytes(int(m.group(1))))
                if _EXPERT.search(t.name):
                    ly.experts += n
                elif _SHARED_EXPERT.search(t.name):
                    ly.shared += n
                else:
                    ly.other += n
            elif t.name.startswith("token_embd"):
                info.embed_bytes += n
            else:
                info.output_bytes += n
    info.layers = [layers[k] for k in sorted(layers)]
    if kv_width:
        # f16 K and V for every attention layer (hybrid models' linear layers have none).
        # A looped model runs its layers several times, each pass with its own K and V.
        info.kv_bytes_per_token = 2 * sum(kv_width.values()) * max(1, info.loops)
    if not info.n_layer:
        info.n_layer = len(info.layers)
    return info
