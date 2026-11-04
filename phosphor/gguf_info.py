"""What is inside a .gguf file, read from its header only (the weights are never
loaded): architecture, layer count, experts, context length, and how many bytes
each layer's experts and everything else take.

The EXPERTS screen uses this to say where a model's bytes end up (graphics memory,
system RAM, or the disk) and what each part costs per token. Split models
(-00001-of-00003) are summed across their parts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

_SHARD = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.I)
_EXPERT = re.compile(r"\.ffn_(gate|up|down)_exps\.")
_SHARED_EXPERT = re.compile(r"\.ffn_(gate|up|down)_shexp\.")
_BLOCK = re.compile(r"^blk\.(\d+)\.")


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
    error: str = ""

    @property
    def is_moe(self) -> bool:
        return self.n_expert > 1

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
        return (f"{self.arch or '?'} · {self.n_layer} layers{moe} · {gb:.1f} GB"
                + (f" · {self.file_type}" if self.file_type else ""))


# ggml file types, from llama.cpp's llama_ftype
_FTYPES = {0: "F32", 1: "F16", 2: "Q4_0", 3: "Q4_1", 7: "Q8_0", 8: "Q5_0", 9: "Q5_1",
           10: "Q2_K", 11: "Q3_K_S", 12: "Q3_K_M", 13: "Q3_K_L", 14: "Q4_K_S", 15: "Q4_K_M",
           16: "Q5_K_S", 17: "Q5_K_M", 18: "Q6_K", 19: "IQ2_XXS", 20: "IQ2_XS", 21: "Q2_K_S",
           22: "IQ3_XS", 23: "IQ3_XXS", 24: "IQ1_S", 25: "IQ4_NL", 26: "IQ3_S", 27: "IQ3_M",
           28: "IQ2_S", 29: "IQ2_M", 30: "IQ4_XS", 31: "IQ1_M", 32: "BF16", 36: "TQ1_0",
           37: "TQ2_0", 38: "MXFP4"}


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


def read_info(path: str | Path) -> ModelInfo:
    """Read one model (all of its parts). Never raises: look at .error."""
    path = Path(path).expanduser()
    info = ModelInfo(path=str(path))
    try:
        import gguf  # the reference reader; pure Python, memory-maps the file
    except ImportError:
        info.error = "the gguf package is not installed"
        return info
    parts = _parts(path)
    info.parts = len(parts)
    layers: dict[int, LayerBytes] = {}
    for i, part in enumerate(parts):
        try:
            r = gguf.GGUFReader(str(part))
        except Exception as exc:  # a truncated download, or not a gguf at all
            info.error = f"{part.name}: {type(exc).__name__}: {exc}"
            return info
        try:
            info.size_bytes += part.stat().st_size
        except OSError:
            pass
        if i == 0:
            arch = str(_scalar(r, "general.architecture", ""))
            info.arch = arch
            info.name = str(_scalar(r, "general.name", "") or "")
            info.n_layer = int(_scalar(r, f"{arch}.block_count", 0) or 0)
            info.n_expert = int(_scalar(r, f"{arch}.expert_count", 0) or 0)
            info.n_expert_used = int(_scalar(r, f"{arch}.expert_used_count", 0) or 0)
            info.n_ctx_train = int(_scalar(r, f"{arch}.context_length", 0) or 0)
            info.n_embd = int(_scalar(r, f"{arch}.embedding_length", 0) or 0)
            ft = _scalar(r, "general.file_type", None)
            if isinstance(ft, int):
                info.file_type = _FTYPES.get(ft, f"type {ft}")
        for t in r.tensors:
            n = int(t.n_bytes)
            info.n_params += int(t.n_elements)
            m = _BLOCK.match(t.name)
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
    if not info.n_layer:
        info.n_layer = len(info.layers)
    return info
