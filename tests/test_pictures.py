# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Picture and video models: which family a file is, the parts it needs, the engine
(against a stand-in sd-server), the header reader with quant types newer than gguf-py,
and CH6 in the window."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import struct
import sys
import threading
import zipfile
from pathlib import Path

import gguf
import numpy as np
import pytest
from fakeprog import python_program

from phosphor import gguf_info, pictures

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC")
WEBM = b"\x1aE\xdf\xa3" + b"\x00" * 60  # the EBML magic: enough to be saved as is

STAND_IN = r'''
import base64, json, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
argv = sys.argv[1:]
if "--list-devices" in argv:
    print("Vulkan0\tNVIDIA GeForce RTX 4060")
    print("Vulkan1\tNVIDIA GeForce RTX 4070 Ti SUPER")
    sys.exit(0)
port = int(argv[argv.index("--listen-port") + 1])
log = argv[argv.index("--log") + 1] if "--log" in argv else None
PNG = base64.b64decode(%(png)r)
WEBM = base64.b64decode(%(webm)r)
jobs, polls = {}, {}
with open(%(argvlog)r, "w") as f:
    json.dump(argv, f)
class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.path == "/sdcpp/v1/capabilities":
            return self._send(200, {"supported_modes": ["img_gen", "vid_gen"]})
        if self.path.startswith("/sdcpp/v1/jobs/"):
            jid = self.path.rsplit("/", 1)[1]
            kind, body = jobs[jid]
            polls[jid] = polls.get(jid, 0) + 1
            if polls[jid] < 2:
                return self._send(200, {"id": jid, "status": "generating",
                                        "progress": {"stage": "sampling", "completed": 3,
                                                     "total": body["sample_params"]["sample_steps"]}})
            if kind == "vid_gen":
                res = {"output_format": "webm", "fps": body["fps"],
                       "frame_count": body["video_frames"],
                       "b64_json": base64.b64encode(WEBM).decode(),
                       "generation_info": {"seed": body["seed"]}}
            else:
                res = {"output_format": "png", "images": [
                    {"index": 0, "b64_json": base64.b64encode(PNG).decode(),
                     "generation_info": {"seed": body["seed"]}}]}
            with open(%(reqlog)r, "w") as f:
                json.dump(body, f)
            return self._send(200, {"id": jid, "status": "completed", "result": res})
        self._send(404, {"error": "no"})
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        if self.path in ("/sdcpp/v1/img_gen", "/sdcpp/v1/vid_gen"):
            jid = f"job{len(jobs) + 1}"
            jobs[jid] = (self.path.rsplit("/", 1)[1], body)
            return self._send(202, {"id": jid, "status": "queued"})
        if self.path.endswith("/cancel"):
            return self._send(200, {"status": "cancelled"})
        self._send(404, {"error": "no"})
print("stand-in sd-server on", port, flush=True)
# Windows lets a second server bind a port the first still holds (its address
# reuse means more there): then a check can reach the old one
ThreadingHTTPServer.allow_reuse_address = sys.platform != "win32"
ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
'''


def stand_in(tmp_path) -> Path:
    script = tmp_path / "sd" / "stand_in_sd_server.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(STAND_IN % {
        "png": base64.b64encode(PNG).decode(), "webm": base64.b64encode(WEBM).decode(),
        "argvlog": str(tmp_path / "argv.json"), "reqlog": str(tmp_path / "request.json")})
    return Path(python_program(tmp_path / "sd" / "sd-server", script))  # .cmd on Windows


def free_port() -> int:
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def picture_gguf(path: Path, arch: str) -> Path:
    w = gguf.GGUFWriter(str(path), arch)
    w.add_tensor("double_blocks.0.img_attn.qkv.weight", np.zeros((8, 8), dtype=np.float16))
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()
    return path


def z_image_folder(tmp_path) -> tuple[Path, Path]:
    folder = tmp_path / "pmodels"
    (folder / "16gb").mkdir(parents=True)
    model = picture_gguf(folder / "16gb" / "z-anime-base-q8_0.gguf", "lumina2")
    (folder / "text").mkdir()
    (folder / "text" / "Qwen3-4B-Instruct-2507-Q4_K_M.gguf").write_bytes(b"x")
    (folder / "vae").mkdir()
    (folder / "vae" / "ae.safetensors").write_bytes(b"x")
    return folder, model


# ------------------------------------------------------------------ families and parts

@pytest.mark.parametrize("arch,name,want", [
    ("lumina2", "z-anime-base-q8_0.gguf", "z-image"),
    ("lumina2", "Z-Image-Turbo-Q8_0.gguf", "z-image-turbo"),
    ("qwen_image21", "qwen-image-2.1-step90000-BF16.gguf", "qwen-image-21"),
    ("qwen_image", "Qwen_Image-Q4_K_M.gguf", "qwen-image"),
    ("wan", "Wan2.2-TI2V-5B-Q8_0.gguf", "wan22-ti2v-5b"),
    ("wan", "Wan2.2-T2V-A14B-HighNoise-Q4.gguf", None),  # 14B needs two models: not yet
    ("lumina2", "lumina-image-2.0.gguf", None),  # real Lumina 2 needs Gemma 2: not yet
    ("flux", "flux1-dev-Q8_0.gguf", None),
])
def test_the_family_comes_from_the_header_and_the_name(arch, name, want):
    fam = pictures.family_of(arch, name)
    assert (fam.key if fam else None) == want


def test_parts_already_on_disk_are_found_by_name_and_missing_ones_are_named(tmp_path):
    folder, model = z_image_folder(tmp_path)
    plan = pictures.plan_for(model, "lumina2", [folder])
    assert plan.ready and plan.found["llm"].name.startswith("Qwen3-4B")
    assert plan.found["vae"].name == "ae.safetensors"
    # Qwen Image 2.1: neither part is here, so both are offered, the VAE's licence said
    q = picture_gguf(folder / "16gb" / "qwen-image-2.1-step90000-BF16.gguf", "qwen_image21")
    plan = pictures.plan_for(q, "qwen_image21", [folder])
    assert not plan.ready and [p.role for p in plan.missing] == ["llm", "vae"]
    text = plan.missing_text()
    assert "Qwen3VL-8B-Instruct-Q4_K_M.gguf" in text and "Qwen/Qwen3-VL-8B-Instruct-GGUF" in text
    assert "qwen_image_2.1_vae_bf16.safetensors" in text and "research licence" in text
    assert not plan.missing[1].open_licence and plan.missing[0].open_licence
    # a vision projector is never taken for the text encoder
    (folder / "text" / "mmproj-Qwen3VL-8B-Instruct-F16.gguf").write_bytes(b"x")
    assert pictures.find_part(plan.missing[0], [folder]) is None


def test_every_part_points_at_a_real_looking_hugging_face_file():
    for fam in pictures.FAMILIES.values():
        for part in fam.parts:
            assert part.url.startswith("https://huggingface.co/") and "/resolve/main/" in part.url
            assert part.size_mb > 10 and part.license and part.note


def test_the_command_listens_on_localhost_only_with_every_part(tmp_path):
    folder, model = z_image_folder(tmp_path)
    plan = pictures.plan_for(model, "lumina2", [folder])
    argv = pictures.command(Path("/x/sd-server"), plan, 8199, "Vulkan1", 12)
    assert argv[:5] == ["/x/sd-server", "--listen-ip", "127.0.0.1", "--listen-port", "8199"]
    assert argv[argv.index("--diffusion-model") + 1] == str(model)
    assert "--llm" in argv and "--vae" in argv and argv[argv.index("--backend") + 1] == "Vulkan1"


def test_the_fastest_card_that_is_on_draws(tmp_path, monkeypatch):
    from phosphor import cards, hardware
    monkeypatch.setattr(cards, "PATH", tmp_path / "cards.json")
    gpus = [hardware.GPU(0, "NVIDIA GeForce RTX 4070 Ti SUPER", 16376, bus_id="0000:2b:00.0"),
            hardware.GPU(1, "NVIDIA GeForce RTX 3050", 8192, bus_id="0000:05:00.0")]
    devs = pictures.parse_devices("load_backend: loaded Vulkan backend\n"
                                  "Vulkan0\tNVIDIA GeForce RTX 3050\n"
                                  "Vulkan1\tNVIDIA GeForce RTX 4070 Ti SUPER\nCPU\tAMD Ryzen\n")
    assert [d[0] for d in devs] == ["Vulkan0", "Vulkan1"]
    assert pictures.pick_device(devs, gpus)[0] == "Vulkan1"
    cards.set_off(gpus[0], True)
    assert pictures.pick_device(devs, gpus)[0] == "Vulkan0"
    assert pictures.pick_device([], gpus)[0] == ""


# ------------------------------------------------------------------ the engine

def test_a_picture_from_the_engine_is_saved_with_its_settings(tmp_path):
    folder, model = z_image_folder(tmp_path)
    plan = pictures.plan_for(model, "lumina2", [folder])
    eng = pictures.Engine(stand_in(tmp_path), plan, port=free_port(), device="Vulkan1")
    eng.start(timeout=30)
    try:
        seen = []
        res = pictures.run(eng, pictures.Ask("a red fox", seed=7, steps=12), tmp_path / "out",
                           progress=seen.append, poll=0.05)
    finally:
        eng.stop()
    assert not eng.running()
    assert res.kind == "image" and res.path.suffix == ".png" and res.path.read_bytes()[:4] == b"\x89PNG"
    assert any((s.get("progress") or {}).get("completed") == 3 for s in seen)
    side = json.loads(res.path.with_suffix(".png.json").read_text())
    assert side["prompt"] == "a red fox" and side["seed"] == 7 and side["steps"] == 12
    assert side["family"] == "z-image" and side["model"] == model.name
    sent = json.loads((tmp_path / "request.json").read_text())
    assert sent["sample_params"]["guidance"]["txt_cfg"] == 4.0 and sent["output_format"] == "png"
    argv = json.loads((tmp_path / "argv.json").read_text())
    assert "--listen-ip" in argv and argv[argv.index("--listen-ip") + 1] == "127.0.0.1"
    assert pictures.gallery(tmp_path / "out") == [res.path]
    assert pictures.settings_of(res.path)["prompt"] == "a red fox"


def test_a_video_comes_back_as_webm_with_its_frames(tmp_path):
    folder = tmp_path / "models"
    folder.mkdir()
    model = picture_gguf(folder / "Wan2.2-TI2V-5B-Q8_0.gguf", "wan")
    (folder / "umt5-xxl-encoder-Q8_0.gguf").write_bytes(b"x")
    (folder / "wan2.2_vae.safetensors").write_bytes(b"x")
    plan = pictures.plan_for(model, "wan", [folder])
    assert plan.ready and set(plan.found) == {"t5xxl", "vae"}
    eng = pictures.Engine(stand_in(tmp_path), plan, port=free_port())
    eng.start(timeout=30)
    try:
        res = pictures.run(eng, pictures.Ask("waves", seed=1, frames=17), tmp_path / "out",
                           poll=0.05)
    finally:
        eng.stop()
    assert res.kind == "video" and res.path.suffix == ".webm" and res.path.read_bytes() == WEBM
    assert res.settings["frames"] == 17 and res.settings["codec"] == "VP8 in WebM"
    sent = json.loads((tmp_path / "request.json").read_text())
    assert sent["output_format"] == "webm" and sent["video_frames"] == 17


def test_an_engine_that_dies_says_its_last_words(tmp_path):
    folder, model = z_image_folder(tmp_path)
    plan = pictures.plan_for(model, "lumina2", [folder])
    exe = tmp_path / "sd-server"
    exe.write_text("#!/bin/sh\necho 'error: failed to load the VAE'\nexit 3\n")
    exe.chmod(0o755)
    eng = pictures.Engine(exe, plan, port=free_port())
    with pytest.raises(pictures.EngineError, match="(?s)exit 3.*failed to load the VAE"):
        eng.start(timeout=10)


def test_the_engine_install_is_checked_and_unpacked(tmp_path, monkeypatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("sd-server", "#!/bin/sh\n")
        z.writestr("libstable-diffusion.so", "lib")
        z.writestr("stable-diffusion.cpp.txt", "MIT License")
    data = buf.getvalue()
    monkeypatch.setenv("PHOSPHOR_ENGINES", str(tmp_path / "engines"))
    monkeypatch.setitem(pictures.SDCPP_ASSETS, "cpu",
                        ("sd.zip", len(data), hashlib.sha256(data).hexdigest()))
    asked = []

    class Resp(io.BytesIO):
        headers = {"Content-Length": str(len(data))}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.close()

    def fake_open(req, timeout=0):
        asked.append(req.full_url)
        return Resp(data)
    monkeypatch.setattr(pictures.urllib.request, "urlopen", fake_open)
    exe = pictures.install_engine("cpu")
    assert exe.is_file() and exe.stat().st_mode & 0o111
    assert (exe.parent / "stable-diffusion.cpp.txt").read_text() == "MIT License"
    assert asked == [f"{pictures.SDCPP_PAGE}/releases/download/{pictures.SDCPP_TAG}/sd.zip"]
    assert pictures.server_binary({}) == exe
    # a damaged download is refused and deleted
    monkeypatch.setitem(pictures.SDCPP_ASSETS, "cpu", ("sd.zip", len(data), "0" * 64))
    with pytest.raises(OSError, match="damaged"):
        pictures.install_engine("cpu")
    assert not list((tmp_path / "engines").rglob("*.part"))


# ------------------------------------------------------------------ newer quant types

def test_a_header_with_a_quant_type_newer_than_gguf_py_still_reads(tmp_path):
    path = tmp_path / "Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S.gguf"
    w = gguf.GGUFWriter(str(path), "qwen38next")
    w.add_block_count(2)
    w.add_tokenizer_model("gpt2")
    w.add_tensor("blk.0.ffn_up_exps.weight", np.zeros((64, 64), dtype=np.float16))
    w.add_tensor("blk.1.attn_q.weight", np.zeros((32, 32), dtype=np.float16))
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()
    raw = bytearray(path.read_bytes())
    name = b"blk.0.ffn_up_exps.weight"
    at = raw.index(name) + len(name)
    nd = struct.unpack_from("<I", raw, at)[0]
    struct.pack_into("<I", raw, at + 4 + 8 * nd, 42)  # GGML_TYPE_Q2_0, unknown to gguf 0.19
    path.write_bytes(bytes(raw))
    assert 42 not in {t.value for t in gguf.GGMLQuantizationType}  # what made it fail before
    info = gguf_info.read_info(path)
    assert info.error == "" and info.arch == "qwen38next" and info.new_types == [42]
    assert info.layers[0].experts == 64 * 64 * 2  # sized from where its data starts and ends
    assert info.layers[1].other == 32 * 32 * 2
    assert gguf_info.NEW_GGML_TYPES[42] == "Q2_0"


# ------------------------------------------------------------------ CH6 in the window

from test_pages import HW, app, pump, win  # noqa: E402,F401


def test_ch6_draws_with_a_picture_model_and_shows_it(app, win, tmp_path, monkeypatch):
    from phosphor import images, models
    folder, model = z_image_folder(tmp_path)
    exe = stand_in(tmp_path)
    port = free_port()
    win.cfg["pictures"] = {"command": str(exe), "port": port, "free_chat": False}
    win.cfg["images"] = {"folder": str(tmp_path / "pics")}
    monkeypatch.setattr(models, "model_folders", lambda cfg, path=None: [folder])
    found = models.scan_folders([folder])
    win._lm_models = found
    pic = [p for p in found if p.name.endswith("z-anime-base-q8_0")][0]
    assert pic.not_chat
    asked = []
    win.pictures.ask_yes = lambda title, text: asked.append(title) or True
    # picking it in MODEL opens CH6 with it instead of loading it into llama.cpp
    win.switch_model(pic)
    assert win.term.channel == "pictures" and win.pictures.model == model
    assert "Z-Image" in win.term.screen_text()
    win.term.picture_buffer = "a red fox"
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent
    win.term.keyPressEvent(QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Return, Qt.NoModifier))
    assert pump(app, lambda: win.pictures.shown is not None and not win.pictures.busy, 30)
    try:
        assert asked == []  # everything was there: nothing to download, nothing asked
        shown = win.pictures.shown
        assert shown.parent == images.folder(win.cfg) and shown.suffix == ".png"
        assert win.term.picture is not None and not win.term.picture.isNull()
        win.term.show_channel("pictures")  # the first-run welcome may have taken CH2's turn
        assert "a red fox" in win.term.screen_text() and "Done in" in win.term.screen_text()
        # /size and /steps reach the next request
        win.pictures.submit("/size 768x512")
        win.pictures.submit("/steps 9")
        win.pictures.submit("a blue cat")
        assert pump(app, lambda: not win.pictures.busy and len(pictures.gallery(
            images.folder(win.cfg))) == 2, 30)
        sent = json.loads((tmp_path / "request.json").read_text())
        assert (sent["width"], sent["height"], sent["sample_params"]["sample_steps"]) == (768, 512, 9)
        # ← goes to the older one; Delete asks, then moves it away
        win.pictures.key(Qt.Key_Right.value, 0)
        assert win.pictures.shown != pictures.gallery(images.folder(win.cfg))[0]
        win.pictures.delete_shown()
        assert asked == ["Delete"] and len(pictures.gallery(images.folder(win.cfg))) == 1
    finally:
        win.pictures.shutdown()


def test_ch6_offers_the_missing_parts_and_does_nothing_on_no(app, win, tmp_path, monkeypatch):
    from phosphor import models
    folder = tmp_path / "pmodels"
    folder.mkdir()
    q = picture_gguf(folder / "qwen-image-2.1-step90000-BF16.gguf", "qwen_image21")
    win.cfg["pictures"] = {"command": str(stand_in(tmp_path))}
    monkeypatch.setattr(models, "model_folders", lambda cfg, path=None: [folder])
    texts = []
    win.pictures.ask_yes = lambda title, text: texts.append(text) or False
    win.pictures.open_model(str(q), "qwen_image21")
    win.pictures.draw("a lighthouse")
    assert len(texts) == 1 and "Qwen3VL-8B-Instruct-Q4_K_M.gguf" in texts[0]
    assert "5.0 GB" in texts[0] and "non-commercial" in texts[0] + "commercially"
    assert not win.pictures.busy and win.pictures.engine is None
    win.term.show_channel("pictures")
    assert "Not downloaded" in win.term.screen_text()


def test_the_gpu_buttons_switch_cards_and_follow_the_command(app, win, monkeypatch):
    from phosphor import cards, hardware
    gpus = [hardware.GPU(0, "NVIDIA GeForce RTX 4070 Ti SUPER", 16376, bus_id="0000:2b:00.0"),
            hardware.GPU(1, "NVIDIA GeForce RTX 4060", 8188, bus_id="0000:05:00.0"),
            hardware.GPU(2, "AMD Radeon 680M", 512, vendor="amd", integrated=True)]
    monkeypatch.setattr(win.hw, "gpus", gpus)
    win._build_gpu_buttons()
    assert set(win.gpu_btns) == {0, 1}  # one per graphics card; an iGPU gets none
    b = win.gpu_btns[1]
    assert b.isChecked() and b.text().startswith("● RTX 4060")
    b.click()
    assert cards.is_off(gpus[1]) and b.text().startswith("○")
    win.commands.handle("/gpu on 1")
    assert not cards.is_off(gpus[1]) and b.isChecked() and b.text().startswith("●")


def test_hush_stops_a_drawing(app, win):
    ev = threading.Event()
    win.pictures._cancel = ev
    win.cancel_all()
    assert ev.is_set()


def test_the_engine_window_from_the_model_picker_opens_on_top_of_it(app, win, monkeypatch):
    """The picker is modal: an engine window beside it took no clicks, not even CLOSE."""
    from phosphor.ui import enginedlg
    from phosphor.ui.picker import ModelPicker
    from PySide6.QtCore import Qt
    seen = []

    def fake_exec(self):
        seen.append((self.parent(), self.windowModality()))
        return 0
    monkeypatch.setattr(enginedlg.EngineDialog, "exec", fake_exec)
    picker = ModelPicker(win.cfg, win.engine.profile, win, hw=HW, known=[],
                         discover=lambda: [])
    picker._engine()
    assert seen == [(picker, Qt.WindowModal)]
    picker.reject()


def test_a_quant_the_build_does_not_know_asks_for_a_newer_llama_cpp(tmp_path):
    from phosphor import compat
    old = tmp_path / "b12017-cuda" / "llama-server"
    old.parent.mkdir()
    old.write_text("#!/bin/sh\n")
    old.chmod(0o755)
    (old.parent / "libllama.so").write_bytes(b"llama\0qwen2\0gemma\0qwen38next\0")
    (old.parent / "libggml-base.so").write_bytes(b"f16\0q4_0\0q8_0\0iq3_s\0")
    new = tmp_path / "b12500-cuda" / "llama-server"
    new.parent.mkdir()
    new.write_text("#!/bin/sh\n")
    new.chmod(0o755)
    (new.parent / "libllama.so").write_bytes(b"llama\0qwen2\0gemma\0qwen38next\0")
    (new.parent / "libggml-base.so").write_bytes(b"f16\0q4_0\0q8_0\0iq3_s\0q2_0\0")
    path = tmp_path / "Qwen3.8.gguf"
    path.write_bytes(b"GGUF")
    v = compat.check(str(path), str(old), arch="qwen38next", new_quants="Q2_0")
    assert v.kind == "newer" and "Q2_0" in v.why and "/llama update" in v.why and not v.blocks
    assert compat.check(str(path), str(new), arch="qwen38next", new_quants="Q2_0") is None


# ------------------------------------------------------------------ 0.14.1: Sulphur-3 and friends

def comfy_h3_gguf(path: Path) -> Path:
    """Like Sulphur-3-Q5_K_M.gguf: a MiniMax-H3 packed for ComfyUI. Its header says "wan",
    and some F32 tensors are stored flat with their real shape in comfy.gguf.orig_shape."""
    w = gguf.GGUFWriter(str(path), "wan")
    flat = np.arange(32 * 8, dtype=np.float32)
    w.add_tensor("audio_patch_proj.weight", flat)  # really (32, 8)
    w.add_array("comfy.gguf.orig_shape.audio_patch_proj.weight", [32, 8])
    w.add_tensor("adaln_t_table", np.ones(5 * 4, dtype=np.float32))  # really (5, 4)
    w.add_array("comfy.gguf.orig_shape.adaln_t_table", [5, 4])
    w.add_tensor("blocks.0.attn.out_proj.weight", np.zeros((16, 32), dtype=np.float16))
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()
    return path


def test_sulphur_3_is_known_by_its_tensors_whatever_its_header_says(tmp_path):
    from phosphor import compat
    m = comfy_h3_gguf(tmp_path / "some-merge-Q5_K_M.gguf")  # no telling name
    info = gguf_info.read_info(m)
    assert info.arch == "wan" and info.family_hint == "minimax_h3" and not info.tokenizer
    v = compat.check_file(str(m), None)
    assert v.kind == "picture" and v.short.startswith("text → video with sound")
    assert "MiniMax-H3" in v.why and "Not yet tried" in v.why
    assert pictures.family_of("wan", "Sulphur-3-Q5_K_M.gguf").key == "minimax-h3-fl2va"


def test_every_picture_model_says_what_it_makes_and_unknown_ones_say_why_not(tmp_path):
    from phosphor import compat
    for fam in pictures.FAMILIES.values():
        assert "→" in fam.does and fam.does.startswith("text → ")
    wan14 = picture_gguf(tmp_path / "Wan2.2-T2V-A14B-HighNoise-Q4_K_M.gguf", "wan")
    v = compat.check_file(str(wan14), None)
    assert v.kind == "not_chat" and v.short == "text → video (or image → video): CH6 can't run it yet"
    assert "high-noise and a low-noise pair" in v.why and "It doesn't chat" in v.why
    sdxl = picture_gguf(tmp_path / "juggernaut-xl.gguf", "sdxl")
    assert compat.check_file(str(sdxl), None).short == "text → image: CH6 can't run it yet"


def test_a_comfyui_header_is_fixed_in_place_and_can_be_undone(tmp_path):
    m = comfy_h3_gguf(tmp_path / "Sulphur-3-Q5_K_M.gguf")
    before = m.read_bytes()
    assert pictures.comfy_folded(m) == 2
    _, tensors, data_start, _, _ = pictures._header(m)
    backup = pictures.comfy_backup_path(m)
    assert pictures.unfold_comfy(m, backup) == 2
    after = m.read_bytes()
    assert len(after) == len(before) and after[data_start:] == before[data_start:]  # weights untouched
    assert pictures.comfy_folded(m) == 0
    r = gguf.GGUFReader(str(m))  # the reference reader takes it, with the real shapes
    shapes = {t.name: [int(x) for x in t.shape] for t in r.tensors}
    assert shapes["audio_patch_proj.weight"] == [8, 32] and shapes["adaln_t_table"] == [4, 5]
    w = [t for t in r.tensors if t.name == "audio_patch_proj.weight"][0]
    assert np.array_equal(np.asarray(w.data).reshape(-1), np.arange(256, dtype=np.float32))
    assert gguf_info.read_info(m).family_hint == "minimax_h3"
    # the backup is exactly the old header: written back, the file is as it was
    with open(m, "r+b") as fh:
        fh.write(backup.read_bytes())
    assert m.read_bytes() == before


def test_minimax_h3_parts_flags_and_frames(tmp_path):
    folder = tmp_path / "pm"
    folder.mkdir()
    m = comfy_h3_gguf(folder / "Sulphur-3-Q5_K_M.gguf")
    plan = pictures.plan_for(m, "wan", [folder], "minimax_h3")
    assert [p.role for p in plan.missing] == ["llm", "connector", "vae", "audio_vae"]
    assert "MiniMax-H3 Community License" in plan.missing_text()
    for name in ("Qwen3VL-8B-Instruct-Q4_K_M.gguf", "mmh3-8b-ClipProj-v3.1.safetensors",
                 "minimax_h3_video_vae_fp16.safetensors", "minimax_h3_audio_vae_fp32.safetensors"):
        (folder / name).write_bytes(b"x")
    plan = pictures.plan_for(m, "wan", [folder], "minimax_h3")
    assert plan.ready
    argv = pictures.command(Path("/x/sd-server"), plan, 8199)
    for flag in ("--llm", "--embeddings-connectors", "--vae", "--audio-vae"):
        assert flag in argv
    # the official 32B encoder, when it is there, needs no bridge
    (folder / "qwen3vl_32b_minimax_h3-Q2_K_M.gguf").write_bytes(b"x")
    plan = pictures.plan_for(m, "wan", [folder], "minimax_h3")
    assert plan.ready and plan.found["llm"].name.startswith("qwen3vl_32b")
    assert "connector" not in plan.found and "--embeddings-connectors" not in pictures.command(
        Path("/x/sd-server"), plan, 8199)
    body = pictures.request(plan.family, pictures.Ask("rain on a tin roof", frames=50, fps=8))
    assert body["video_frames"] == 56 and body["fps"] == 24 and body["output_format"] == "avi"


def test_a_video_with_sound_becomes_webm_when_ffmpeg_is_there(tmp_path, monkeypatch):
    folder = tmp_path / "pm"
    folder.mkdir()
    m = comfy_h3_gguf(folder / "Sulphur-3-Q5_K_M.gguf")
    for name in ("Qwen3VL-8B-Instruct-Q4_K_M.gguf", "mmh3-8b-ClipProj-v3.1.safetensors",
                 "minimax_h3_video_vae_fp16.safetensors", "minimax_h3_audio_vae_fp32.safetensors"):
        (folder / name).write_bytes(b"x")
    plan = pictures.plan_for(m, "wan", [folder], "minimax_h3")
    eng = pictures.Engine(stand_in(tmp_path), plan, port=free_port())
    eng.start(timeout=30)
    try:
        monkeypatch.setattr(pictures.shutil, "which", lambda name: None)
        res = pictures.run(eng, pictures.Ask("waves", seed=1), tmp_path / "out", poll=0.05)
        assert res.path.suffix == ".avi" and res.settings["codec"] == "MJPEG and PCM sound in AVI"
        ff = tmp_path / "ffmpeg"
        ff.write_text("#!/bin/sh\nfor a; do out=$a; done\nprintf 'WEBM-VP9-OPUS' > \"$out\"\n")
        ff.chmod(0o755)
        monkeypatch.setattr(pictures.shutil, "which", lambda name: str(ff))
        res = pictures.run(eng, pictures.Ask("waves", seed=2), tmp_path / "out", poll=0.05)
        assert res.path.suffix == ".webm" and res.path.read_bytes() == b"WEBM-VP9-OPUS"
        assert res.settings["codec"] == "VP9 and Opus sound in WebM"
    finally:
        eng.stop()


def test_a_looped_model_says_so(tmp_path):
    from phosphor import models
    from phosphor.ui import picker
    path = tmp_path / "Inkling-2-Mini-26B-IQ4_NL.gguf"
    w = gguf.GGUFWriter(str(path), "inkling2_loop")
    w.add_block_count(1)
    w.add_tokenizer_model("gpt2")
    w.add_uint32("inkling2_loop.loop_count", 4)
    w.add_tensor("blk.0.attn_q.weight", np.zeros((8, 8), dtype=np.float16))
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()
    info = gguf_info.read_info(path)
    assert info.looped and info.loops == 4 and "looped ×4" in info.summary()
    prof = [p for p in models.scan_folders([tmp_path]) if p.name.startswith("Inkling")][0]
    assert prof.loops == 4 and picker._looped(prof) and picker.makes(prof) == "text → text"


def test_a_load_phosphor_stopped_is_not_a_failure(tmp_path, monkeypatch):
    from phosphor import loadfail
    monkeypatch.setattr(loadfail, "PATH", tmp_path / "loadfail.json")
    model = tmp_path / "DeepSeek-Q8_0.gguf"
    model.write_bytes(b"GGUF....")
    loadfail.record(str(model), "b12017", "llama-server was killed by signal 15 without "
                    "saying why (its last line: loading model tensors)", crashed=False)
    assert loadfail.get(str(model), "b12017") is None  # recorded by 0.14.0: ignored now
    loadfail.record(str(model), "b12017", "unknown model architecture: 'x'", crashed=False)
    assert loadfail.get(str(model), "b12017") is not None


# ------------------------------------------------------------------ 0.15.0

def test_ch6_saves_a_copy_where_you_choose(app, win, tmp_path):
    from phosphor import images
    win.cfg["images"] = {"folder": str(tmp_path / "pics")}
    where = images.folder(win.cfg)
    where.mkdir(parents=True, exist_ok=True)
    pic = where / "phosphor-20261204-a-fox.png"
    pic.write_bytes(PNG)
    (where / "phosphor-20261204-a-fox.png.json").write_text('{"prompt": "a fox"}')
    win.term.show_channel("pictures")
    win.pictures.show(pic)
    win.pictures._place_buttons()
    b = win.pictures.save_btn
    assert not b.isHidden() and b.isEnabled() and b.text() == "⤓ SAVE AS…"
    target = tmp_path / "Downloads" / "fox"
    target.parent.mkdir()
    win.pictures.ask_save_path = lambda start, suffix: str(target)
    b.click()
    assert (tmp_path / "Downloads" / "fox.png").read_bytes() == PNG  # the extension added
    assert (tmp_path / "Downloads" / "fox.png.json").exists()  # and what made it
    win.term.show_channel("chat")
    assert b.isHidden() and win.pictures.folder_btn.isHidden()


def test_whisper_lists_and_switches_the_kept_models(app, win, monkeypatch, tmp_path):
    from phosphor import whisper_models as wm
    from test_unload import printed
    monkeypatch.setattr(wm, "DATA_DIR", tmp_path)
    for n in ("tiny.en", "large-v3-turbo"):
        (tmp_path / "whisper" / n).mkdir(parents=True)
        (tmp_path / "whisper" / n / "model.bin").write_bytes(b"x")
    win._send_text("/whisper")
    assert "large-v3-turbo" in printed(win) and "tiny.en" in printed(win)
    win._send_text("/whisper large-v3-turbo")
    assert win.cfg["stt"]["model"] == "large-v3-turbo" and wm.chosen({}, tmp_path) == \
        "large-v3-turbo"
    assert "kept by Phosphor (offline)" in printed(win)


def test_the_model_picker_searches_as_you_type(app, win, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from phosphor import models
    from phosphor.ui.picker import ModelPicker
    for n in ("Qwen3.5-9B-Q4_K_M", "Qwen3.5-27B-Q4_K_M", "gemma-4-E4B-heretic-Q4_K_M",
              "dolphin3-8b"):
        make = __import__("make_gguf")
        make.write_tiny(tmp_path / f"{n}.gguf")
    found = models.scan_folders([tmp_path])
    dlg = ModelPicker(win.cfg, None, win, hw=HW, known=found, discover=lambda: found)
    dlg._tab = "phosphor"
    dlg._rebuild()
    total = dlg.list.count()
    assert total >= 4
    dlg.list.setFocus()
    rows = lambda: [dlg.list.item(i).text().lower() for i in range(dlg.list.count())]  # noqa: E731
    QTest.keyClicks(dlg.list, "qwen")  # typing on the list goes to the search box
    assert dlg.search.text() == "qwen" and dlg.list.count() < total
    # names and architectures both count (a Qwen-architecture model without the name too)
    assert sum("qwen3.5" in r for r in rows()) == 2 and not any("dolphin" in r for r in rows())
    dlg.search.setText("qwen3.5 27b")
    assert len(rows()) == 1 and "27b" in rows()[0] and "1 of" in dlg.hint.text()
    QTest.keyClick(dlg, Qt.Key_Escape)
    assert dlg.search.text() == "" and dlg.list.count() == total
    dlg.reject()


# ------------------------------------------------------------------ 0.18.4: the files on a real card

def test_a_community_gguf_of_ltxs_encoder_is_its_encoder(tmp_path):
    """gemma4_12b_ltx25_uncensored-Q8_0.gguf was shown as "a video model CH6 can't run",
    and LTX-2.5 kept asking for the 26 GB encoder it already had."""
    for name in ("VIDEOgemma4_12b_ltx25_uncensored-Q8_0.gguf",
                 "gemma4-12b-with-proj-ltx-2.5-bf16.safetensors"):
        fam, part = pictures.part_of(name)
        assert fam.key == "ltx25-dev" and part.role == "llm"
        assert pictures.family_of("gemma4", name) is None  # never a model to pick
    # the ROCm-only quant stays out (no stock engine reads it)
    assert pictures.part_of("gemma4-12b-heretic-with-proj-ltx-2.5-Q8_0_ROCMFPX.gguf") is None
    (tmp_path / "VIDEOgemma4_12b_ltx25_uncensored-Q8_0.gguf").write_bytes(b"GGUF")
    model = tmp_path / "VIDEOltx25_uncensored_v1.1-Q8_0.gguf"
    model.write_bytes(b"GGUF")
    assert pictures.family_of("ltxv", model.name).key == "ltx25-dev"
    plan = pictures.plan_for(model, "ltxv", [tmp_path])
    assert [p.role for p in plan.missing] == ["vae", "audio_vae"]  # not the encoder


def test_a_part_says_it_is_a_part_in_model():
    piece = pictures.part_of("VIDEOgemma4_12b_ltx25_uncensored-Q8_0.gguf")
    assert piece and piece[0].title == "LTX-2.5"


class _DeadProc:
    returncode = -9
    pid = 1

    def poll(self):
        return -9


def test_the_engine_dying_mid_video_is_said_plainly():
    """[Errno 104] Connection reset by peer was all CH6 said when sd-server died."""
    eng = pictures.Engine(Path("/nonexistent/sd-server"), plan=None, port=9)
    eng.proc = _DeadProc()
    eng.lines = ["[INFO] generating 56 frames", "CUDA error: out of memory",
                 "ggml_cuda_compute_forward: failed"]
    why = eng.why_stopped()
    assert "ran out of graphics memory" in why and "fewer frames" in why
    assert "CUDA error: out of memory" in why
    eng.lines = ["segfault somewhere"]
    assert eng.why_stopped().startswith("the picture engine stopped (exit -9)")
    try:
        eng.job("abc")  # nothing listens on port 9: the connection fails
    except pictures.EngineError as exc:
        assert "stopped (exit -9)" in str(exc)
    else:
        raise AssertionError("no EngineError")
    eng.proc = None
    assert eng.why_stopped() == ""
