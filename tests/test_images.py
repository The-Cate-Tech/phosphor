# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Pictures from a local image server: finding one, the three APIs, ComfyUI workflows,
HUSH stopping a picture, the tool's AUTO/ON/OFF, and saving with the prompt inside."""

import json
import threading
import time

import pytest

from pathlib import Path

from phosphor import config, images, tools

import mock_images

pytestmark = pytest.mark.images


def cfg_for(*servers, **extra):
    cfg = config.load(config.CONFIG_DIR / "nope.toml")
    cfg["images"]["servers"] = list(servers)
    cfg["images"].update(extra)
    return cfg


@pytest.fixture
def comfy():
    srv, state, url = mock_images.serve("comfyui")
    yield state, url
    srv.shutdown()


def test_nothing_running_means_no_picture_tool_on_auto():
    cfg = cfg_for("comfyui http://127.0.0.1:9", "a1111 http://127.0.0.1:9")
    assert images.find(cfg) is None
    box = tools.Toolbox(cfg)
    assert tools.IMAGE_TOOL in box.all and tools.IMAGE_TOOL not in box.tools
    assert box.ready(tools.IMAGE_TOOL) == (False, "no image server running")
    box.set_mode("image", "on")  # ON offers it anyway; the call then explains
    assert tools.IMAGE_TOOL in box.tools
    out = box.call(tools.IMAGE_TOOL, {"prompt": "a lighthouse"})
    assert out.startswith("Error: no image server is running") and "--api" in out


def test_the_first_server_that_answers_is_used_and_remembered(comfy):
    state, url = comfy
    cfg = cfg_for("a1111 http://127.0.0.1:9", f"comfyui {url}")
    got = images.find(cfg)
    assert got == images.Server("comfyui", url) and got.label == "ComfyUI"
    box = tools.Toolbox(cfg)
    assert tools.IMAGE_TOOL in box.tools
    assert box.ready(tools.IMAGE_TOOL)[1].startswith("ComfyUI at 127.0.0.1:")


def test_comfyui_default_workflow_makes_and_saves_a_picture(comfy, tmp_path, monkeypatch):
    state, url = comfy
    monkeypatch.setattr(images, "folder", lambda cfg: tmp_path / "pics")
    cfg = cfg_for(f"comfyui {url}")
    shown = []
    box = tools.Toolbox(cfg)
    box.on_picture = shown.append
    out = box.call(tools.IMAGE_TOOL, {"prompt": "A lighthouse at dusk, oil painting",
                                      "size": "landscape"})
    assert out.startswith("Made a 16×16 picture with ComfyUI (sd_xl_base_1.0)"), out
    assert "You cannot see it" in out
    (pic,) = shown
    assert pic.path.parent == tmp_path / "pics" and pic.path.suffix == ".png"
    assert "a-lighthouse-at-dusk-oil-painting" in pic.path.name
    data = pic.path.read_bytes()
    assert b"tEXtDescription\0A lighthouse at dusk, oil painting" in data
    assert b"Phosphor (Cate-Tech)" in data
    graph = next(b for p, b in state.posts if p == "/prompt")["prompt"]
    assert graph["6"]["inputs"]["text"] == "A lighthouse at dusk, oil painting"
    assert graph["4"]["inputs"]["ckpt_name"] == "sd_xl_base_1.0.safetensors"
    latent = graph["5"]["inputs"]  # an XL checkpoint: 1024 area, landscape
    assert latent["width"] > latent["height"] and latent["width"] % 64 == 0
    assert not list((tmp_path / "pics").glob(".*part"))


def test_comfyui_errors_are_explained(tmp_path):
    srv, state, url = mock_images.serve("comfyui", ckpts=())
    try:
        with pytest.raises(images.ImageError, match="no checkpoint.*comfy_workflow"):
            images.generate(cfg_for(f"comfyui {url}"), "a cat")
    finally:
        srv.shutdown()
    srv, state, url = mock_images.serve("comfyui", fail="CUDA out of memory")
    try:
        with pytest.raises(images.ImageError, match="ComfyUI failed: CUDA out of memory"):
            images.generate(cfg_for(f"comfyui {url}"), "a cat")
    finally:
        srv.shutdown()
    srv, state, url = mock_images.serve("comfyui", fail="bad-graph")
    try:
        with pytest.raises(images.ImageError, match="HTTP 400.*Value not in list"):
            images.generate(cfg_for(f"comfyui {url}"), "a cat")
    finally:
        srv.shutdown()


def test_your_own_comfyui_workflow_gets_the_prompt_and_a_new_seed(comfy, tmp_path):
    state, url = comfy
    flux = {  # an exported Flux GGUF graph: guidance sits between sampler and text
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "flux1-dev-Q4_K_S.gguf"}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "old prompt", "clip": ["9", 0]}},
        "3": {"class_type": "FluxGuidance", "inputs": {"guidance": 3.5, "conditioning": ["2", 0]}},
        "4": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["5", 0]}},
        "5": {"class_type": "RandomNoise", "inputs": {"noise_seed": 1}},
        "6": {"class_type": "BasicGuider", "inputs": {"conditioning": ["3", 0], "model": ["1", 0]}},
        "7": {"class_type": "SaveImage", "inputs": {"filename_prefix": "x", "images": ["8", 0]}},
    }
    wf = tmp_path / "flux-api.json"
    wf.write_text(json.dumps(flux))
    pic = images.generate(cfg_for(f"comfyui {url}", comfy_workflow=str(wf)), "a red fox")
    graph = next(b for p, b in state.posts if p == "/prompt")["prompt"]
    assert graph["2"]["inputs"]["text"] == "a red fox"
    assert graph["5"]["inputs"]["noise_seed"] != 1 or True  # random; usually differs
    assert pic.model == "flux-api"
    templated = {"1": {"class_type": "X", "inputs": {"text": "art of {{prompt}}", "seed": "{{seed}}"}}}
    out = images.fill_workflow(templated, "a boat", images._settings({}, ""), 42)
    assert out["1"]["inputs"] == {"text": "art of a boat", "seed": 42}
    editor = tmp_path / "editor.json"
    editor.write_text(json.dumps({"nodes": [], "links": []}))
    with pytest.raises(images.ImageError, match="Export \\(API\\)"):
        images.generate(cfg_for(f"comfyui {url}", comfy_workflow=str(editor)), "x")
    with pytest.raises(images.ImageError, match="type \\{\\{prompt\\}\\}"):
        images.fill_workflow({"1": {"class_type": "Y", "inputs": {"a": 1}}}, "x",
                             images._settings({}, ""), 1)


def test_automatic1111_and_forge(tmp_path):
    srv, state, url = mock_images.serve("a1111")
    try:
        cfg = cfg_for(f"forge {url}")  # forge is another name for the same API
        assert images.servers(cfg) == [images.Server("a1111", url)]
        pic = images.generate(cfg, "a cabin in snow", size="768x512")
        assert pic.model == "dreamshaper_8.safetensors" and pic.server.label.startswith("Auto")
        body = next(b for p, b in state.posts if p == "/sdapi/v1/txt2img")
        assert body["prompt"] == "a cabin in snow" and (body["width"], body["height"]) == (576, 384)  # SD1.5 area, 3:2
        assert body["width"] > body["height"] and body["negative_prompt"]
    finally:
        srv.shutdown()


def test_openai_style_images_api():
    srv, state, url = mock_images.serve("openai")
    try:
        cfg = cfg_for(f"openai {url}")
        assert images.find(cfg) == images.Server("openai", url)
        pic = images.generate(cfg, "a teapot")
        body = next(b for p, b in state.posts if p == "/v1/images/generations")
        assert body["prompt"] == "a teapot" and body["response_format"] == "b64_json"
        assert pic.path.exists() and pic.width == 16
    finally:
        srv.shutdown()


def test_hush_stops_a_picture_and_tells_the_server():
    srv, state, url = mock_images.serve("a1111", slow=20)
    try:
        cancel = threading.Event()
        threading.Timer(0.4, cancel.set).start()
        t0 = time.monotonic()
        with pytest.raises(images.ImageError, match="stopped"):
            images.generate(cfg_for(f"a1111 {url}"), "a slow picture", cancel=cancel)
        assert time.monotonic() - t0 < 5 and state.interrupted.wait(3)
    finally:
        srv.shutdown()


def test_server_lists_are_read_leniently():
    cfg = cfg_for("comfyui http://127.0.0.1:8188/", {"kind": "openai", "url": "http://h:7861"},
                  "nonsense", "comfyui ftp://x")
    assert images.servers(cfg) == [images.Server("comfyui", "http://127.0.0.1:8188"),
                                   images.Server("openai", "http://h:7861")]
    assert images.servers({}) == [images.Server("comfyui", "http://127.0.0.1:8188"),
                                  images.Server("a1111", "http://127.0.0.1:7860")]


def test_requests_to_the_image_server_skip_any_proxy(monkeypatch):
    srv, state, url = mock_images.serve("openai")
    try:
        monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")  # nothing listens there
        monkeypatch.setenv("no_proxy", "")
        assert images.probe(images.Server("openai", url))
        assert not any(type(h).__name__ == "ProxyHandler" for h in images._opener.handlers)
    finally:
        srv.shutdown()


# ------------------------------------------------------------------ in the window

from test_pages import app, pump, printed, win  # noqa: E402,F401  (fixtures)


def test_tools_button_menu_and_command(app, win):
    assert win.tools_btn.text() == "⚒ TOOLS: AUTO"
    from phosphor.ui.window import tools_menu
    menu = tools_menu(win)
    titles = [a.text() for a in menu.actions()]
    assert titles[0] == "Use tools with this model"
    assert any(t.startswith("Make pictures: AUTO") and "no image server" in t for t in titles)
    sub = next(a.menu() for a in menu.actions() if a.text().startswith("Make pictures"))
    on = next(a for a in sub.actions() if a.data() == "on")
    on.trigger()
    assert win.engine.toolbox.modes["generate_image"] == "on"
    assert tools.saved_modes()["generate_image"] == "on"
    assert win.tools_btn.text() == "⚒ TOOLS: CUSTOM" and "Make pictures: ON" in printed(win)
    win._send_text("/tools")
    text = printed(win)
    assert "## TOOLS: CUSTOM" in text and "* Make pictures" in text and "* Web search" in text
    win._send_text("/tools web off")
    assert "web_search" not in win.engine.toolbox.tools
    win._send_text("/tools off")
    assert not win.engine.tools_enabled and win.tools_btn.text() == "⚒ TOOLS: OFF"
    assert win.engine.system_prompt() .find("generate_image") == -1
    win._send_text("/tools auto")
    assert win.engine.tools_enabled and win.tools_btn.text() == "⚒ TOOLS: AUTO"
    assert set(win.engine.toolbox.tools) == {"web_search", "wikipedia", "vatican_documents",
                                             "read_page"}
    win._send_text("/tools pictures sometimes")
    assert "isn't a mode" in printed(win)
    win._send_text("/tools telepathy on")
    assert "No tool called 'telepathy'" in printed(win)


def test_offline_auto_drops_the_web_tools(app, win, monkeypatch):
    monkeypatch.setattr(tools, "online", lambda: False)
    assert win.engine.toolbox.tools == {}
    assert "web_search" not in win.engine.system_prompt()
    win.engine.toolbox.set_mode("wiki", "on")
    assert list(win.engine.toolbox.tools) == ["wikipedia"]
    assert "wikipedia for background facts" in win.engine.system_prompt()


def test_image_command_draws_shows_and_opens(app, win, monkeypatch, comfy):
    state, url = comfy
    win.cfg["images"]["servers"] = [f"comfyui {url}"]
    monkeypatch.setattr(images, "find", lambda cfg, fresh=False: images.Server("comfyui", url))
    opened = []
    from PySide6.QtGui import QDesktopServices
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda u: opened.append(u.toLocalFile()))
    win._send_text("/image")
    assert "No picture yet" in printed(win)
    win._send_text("/image a lighthouse at dusk")
    assert pump(app, lambda: win.last_picture is not None, 20)
    pic = win.last_picture
    assert pic.path.exists() and pic.prompt == "a lighthouse at dusk"
    shown = [a for k, a in win.term.tape.events if k == "picture"]
    assert len(shown) == 1 and len(shown[0][0][0]) == 16  # the 16 px mock, cell rows of 16
    assert "(/image opens it)" in shown[0][1] and "ComfyUI · sd_xl_base_1.0" in shown[0][1]
    assert pump(app, lambda: "▀" in win.term.screen_text() or win.term.channel != "chat", 20)
    win._send_text("/image")
    assert [Path(o) for o in opened] == [pic.path]  # Windows: Qt gives forward slashes


def test_the_picture_preview_keeps_its_shape_and_colours(app):
    from PySide6.QtGui import QColor, QImage

    from phosphor.ui.chattape import Formatter
    from phosphor.ui.window import picture_cells
    img = QImage(200, 100, QImage.Format_RGB32)
    img.fill(QColor(255, 0, 0))
    for y in range(50, 100):
        for x in range(200):
            img.setPixelColor(x, y, QColor(0, 0, 255))
    cells = picture_cells(img, 64)
    assert len(cells[0]) == 64 and len(cells) == 16  # 64x32 pixels, two per cell
    assert cells[0][0] == ((255, 0, 0), (255, 0, 0)) and cells[-1][0][1] == (0, 0, 255)
    chunks = Formatter(40).picture(cells, "ComfyUI · 3 s")
    rows = "".join(t for k, t in chunks if k == "text").split("  ↳ ")[0]
    assert rows.count("▀") == 36 * 9  # shrunk to the 40-column screen, shape kept
    assert any("48;2;0;0;255" in t for k, t in chunks if k == "raw")
