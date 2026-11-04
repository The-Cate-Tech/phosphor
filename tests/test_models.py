import json
import os
import stat
import time

import pytest

from phosphor import config, models
from phosphor.llm import StrataClient
from phosphor.models import Profile

import mock_lmstudio
from mock_strata import ANSWER, MODEL, serve
from test_core import FakeSTT, FakeTTS, _engine, _wait


def _gguf(path, size=1000):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\0" * size)


def _lmstudio_home(tmp_path):
    root = tmp_path / ".lmstudio" / "models"
    _gguf(root / "bartowski" / "Dolphin3.0-Llama3.1-8B-GGUF" / "Dolphin3.0-Llama3.1-8B-Q4_K_M.gguf")
    _gguf(root / "lmstudio-community" / "gemma-3-4b-it-GGUF" / "gemma-3-4b-it-Q4_K_M.gguf")
    _gguf(root / "lmstudio-community" / "gemma-3-4b-it-GGUF" / "mmproj-model-f16.gguf")
    big = root / "unsloth" / "Big-GGUF"
    _gguf(big / "Big-Q4-00001-of-00002.gguf", 3000)
    _gguf(big / "Big-Q4-00002-of-00002.gguf", 2000)
    return root


def _fake_lms(tmp_path, ls_items, loaded=()):
    """A stand-in `lms` that answers ls/ps with JSON and records every call."""
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    log = tmp_path / "lms.log"
    script = bindir / "lms"
    script.write_text(
        "#!/bin/sh\n"
        f'echo "$@" >> "{log}"\n'
        'case "$1" in\n'
        f"  ls) cat <<'EOF'\n{json.dumps(ls_items)}\nEOF\n;;\n"
        f"  ps) cat <<'EOF'\n{json.dumps([{'modelKey': k} for k in loaded])}\nEOF\n;;\n"
        "  load) echo loaded ;;\n"
        "  server) echo started ;;\n"
        "esac\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return bindir, log


# ------------------------------------------------------------------ discovery
def test_scan_disk_finds_chat_models_and_skips_projectors_and_extra_shards(tmp_path):
    root = _lmstudio_home(tmp_path)
    found = {p.name: p for p in models.scan_disk([root])}
    assert set(found) == {"bartowski/Dolphin3.0-Llama3.1-8B-Q4_K_M",
                          "lmstudio-community/gemma-3-4b-it-Q4_K_M", "unsloth/Big-Q4"}
    big = found["unsloth/Big-Q4"]
    assert big.path == "unsloth/Big-GGUF/Big-Q4-00001-of-00002.gguf"
    assert big.size_gb == round(5000 / 1e9, 1)
    assert all(p.source == "lmstudio" and p.url == models.LMSTUDIO_URL for p in found.values())


def test_lmstudio_roots_follow_a_moved_downloads_folder(tmp_path):
    moved = tmp_path / "bigdisk" / "llms"
    moved.mkdir(parents=True)
    (tmp_path / ".lmstudio").mkdir()
    (tmp_path / ".lmstudio" / "settings.json").write_text(
        json.dumps({"downloadsFolder": str(moved)}))
    _lmstudio_home(tmp_path)
    roots = models.lmstudio_roots(tmp_path)
    assert roots[0] == moved and tmp_path / ".lmstudio" / "models" in roots


def test_discover_puts_uncensored_looking_models_first(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path / "nothing"))
    monkeypatch.setattr(models, "lms_bin", lambda: None)
    _lmstudio_home(tmp_path)
    found = models.discover_lmstudio("http://127.0.0.1:9", home=tmp_path)
    assert found[0].name.startswith("bartowski/Dolphin")
    assert found[0].uncensored_looking
    assert not any(p.uncensored_looking for p in found[1:])


def test_lms_list_uses_lm_studios_own_keys_and_skips_embeddings(tmp_path, monkeypatch):
    items = [
        {"type": "llm", "modelKey": "dolphin3.0-llama3.1-8b", "displayName": "Dolphin 3.0 8B",
         "path": "bartowski/Dolphin3.0-Llama3.1-8B-GGUF/x.gguf", "sizeBytes": 4.9e9,
         "paramsString": "8B", "architecture": "llama", "trainedForToolUse": True},
        {"type": "embedding", "modelKey": "nomic-embed-text-v1.5"},
    ]
    bindir, _ = _fake_lms(tmp_path, items)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    found = models.lms_list()
    assert [p.key for p in found] == ["dolphin3.0-llama3.1-8b"]
    assert found[0].size_gb == 4.9 and "tool use" in found[0].note


# ------------------------------------------------------------------ profiles and state
def test_saved_profile_overrides_the_discovered_one_with_the_same_name(tmp_path):
    cfg = config.load(tmp_path / "none.toml")
    state_path = tmp_path / "models.json"
    found = Profile(name="bartowski/Dolphin", source="lmstudio", temperature=0.7)
    mine = Profile(name="bartowski/Dolphin", source="lmstudio").with_style("creative")
    models.save_profile(mine, state_path)
    merged = models.all_profiles(cfg, [found], models.load_state(state_path))
    assert merged[0].name == "Strata" and merged[0].kind == "strata"
    dolphin = [p for p in merged if p.name == "bartowski/Dolphin"]
    assert len(dolphin) == 1 and dolphin[0].source == "saved"
    assert dolphin[0].temperature == 1.0 and dolphin[0].persona == "creative"
    assert models.persona_prompt(dolphin[0], cfg) == models.CREATIVE_PROMPT
    models.set_active("bartowski/Dolphin", state_path)
    models.forget_profile("bartowski/Dolphin", state_path)
    assert models.load_state(state_path) == {"active": "", "profiles": []}


def test_config_profiles_are_read_from_config_toml(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('[[profiles]]\nname = "story"\nurl = "http://127.0.0.1:1234"\n'
                    'model = "dolphin"\ntemperature = 1.1\n\n[[profiles]]\nurl = "no name"\n')
    cfg = config.load(path)
    got = models.config_profiles(cfg)
    assert [(p.name, p.model, p.temperature, p.source) for p in got] == \
        [("story", "dolphin", 1.1, "config")]


def test_broken_state_file_is_ignored(tmp_path):
    path = tmp_path / "models.json"
    path.write_text("{not json")
    assert models.load_state(path) == {"active": "", "profiles": []}


def test_resolve_model_id_matches_the_servers_name():
    p = Profile(name="x", model="bartowski/Dolphin3.0-Llama3.1-8B-GGUF/Dolphin3.0-Llama3.1-8B-Q4_K_M.gguf",
                path="bartowski/Dolphin3.0-Llama3.1-8B-GGUF/Dolphin3.0-Llama3.1-8B-Q4_K_M.gguf")
    assert models.resolve_model_id(p, ["dolphin3.0-llama3.1-8b-q4_k_m", "other"]) == \
        "dolphin3.0-llama3.1-8b-q4_k_m"
    assert models.resolve_model_id(p, []) == p.model


# ------------------------------------------------------------------ starting a model
def test_prepare_loads_the_model_through_lms(tmp_path, monkeypatch):
    srv, _, url = serve("tags")
    try:
        bindir, log = _fake_lms(tmp_path, [])
        monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
        p = Profile(name="dolphin", url=url, model="dolphin-key", key="dolphin-key",
                    source="lmstudio")
        said = []
        assert models.prepare(p, said.append) == "dolphin-key"
        calls = log.read_text().splitlines()
        assert "ps --json" in calls and "load dolphin-key" in calls
        assert any("Loading dolphin" in s for s in said)
    finally:
        srv.shutdown()


def test_prepare_skips_loading_a_model_that_is_already_loaded(tmp_path, monkeypatch):
    srv, _, url = serve("tags")
    try:
        bindir, log = _fake_lms(tmp_path, [], loaded=["dolphin-key"])
        monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
        p = Profile(name="dolphin", url=url, model="dolphin-key", key="dolphin-key",
                    source="lmstudio")
        assert models.prepare(p, lambda s: None) == "dolphin-key"
        assert not any(c.startswith("load") for c in log.read_text().splitlines())
    finally:
        srv.shutdown()


def test_prepare_reports_an_offline_server_without_lms(monkeypatch):
    monkeypatch.setattr(models, "lms_bin", lambda: None)
    said = []
    p = Profile(name="x", url="http://127.0.0.1:9", source="lmstudio")
    assert models.prepare(p, said.append, wait_s=0) is None
    assert said and "Developer tab" in said[-1]


# ------------------------------------------------------------------ engine
def test_engine_uses_the_profiles_prompt_sampling_and_no_reasoning_switches():
    srv, handler, url = serve("tags")
    eng, _, events = _engine(url, FakeSTT(), FakeTTS())
    try:
        eng.history.append({"role": "user", "content": "old"})
        p = Profile(name="dolphin", url=url, model=MODEL, source="lmstudio",
                    tools=False).with_style("creative")
        eng.apply_profile(p)
        assert eng.history == [] and eng.reasoning_effort is None
        eng.send_text("roast my old Cyrix")
        assert _wait(lambda: any(k == "done" for k, _ in events))
        req = handler.requests[-1]
        assert req["temperature"] == 1.0 and req["top_p"] == 0.95
        assert req["model"] == MODEL and req["max_tokens"] == 900
        assert "reasoning_effort" not in req and "chat_template_kwargs" not in req
        assert "tools" not in req and "\nUser:" in req["stop"]
        assert req["messages"][0]["content"].startswith(models.CREATIVE_PROMPT)
        assert "".join(t for k, t in events if k == "answer") == ANSWER
    finally:
        eng.shutdown()
        srv.shutdown()


def test_switching_back_to_strata_restores_its_settings():
    srv, handler, url = serve("tags")
    eng, _, events = _engine(url, FakeSTT(), FakeTTS())
    try:
        eng.apply_profile(Profile(name="x", url=url, model=MODEL).with_style("creative"))
        eng.apply_profile(models.builtin_profile(eng.cfg))
        eng.send_text("hello")
        assert _wait(lambda: any(k == "done" for k, _ in events))
        req = handler.requests[-1]
        assert req["reasoning_effort"] == "none" and "top_p" not in req
        assert req["temperature"] == 0.7 and req["tools"]
        assert req["messages"][0]["content"].startswith(config.SYSTEM_PROMPT)
    finally:
        eng.shutdown()
        srv.shutdown()


# ------------------------------------------------------------------ picker window
def test_picker_offers_lm_studio_models_and_applies_the_creative_style(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from phosphor.ui.picker import ModelPicker

    app = QApplication.instance() or QApplication([])
    cfg = config.load(tmp_path / "none.toml")
    found = [Profile(name="bartowski/Dolphin3.0-8B", source="lmstudio", size_gb=4.9),
             Profile(name="google/gemma-3-4b", source="lmstudio", size_gb=3.3)]
    dlg = ModelPicker(cfg, models.builtin_profile(cfg), discover=lambda: found,
                      state_path=tmp_path / "models.json")
    end = time.time() + 5
    while dlg.list.count() < 3 and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    rows = [dlg.list.item(i).text() for i in range(dlg.list.count())]
    assert rows[0].startswith("● ") and "[STRATA]" in rows[0]
    assert "★" in rows[1] and "4.9 GB" in rows[1] and "★" not in rows[2]
    assert not dlg.save_btn.isEnabled()  # Strata's settings live in config.toml
    dlg.list.setCurrentRow(1)
    dlg.style_box.setCurrentIndex(dlg.style_box.findData("creative"))
    assert dlg.temp.value() == pytest.approx(1.0)
    dlg.save_btn.click()
    assert models.load_state(tmp_path / "models.json")["profiles"][0]["temperature"] == 1.0
    dlg.list.setCurrentRow(1)
    assert "[SAVED]" in dlg.list.currentItem().text()
    dlg._use()
    assert dlg.chosen.name == "bartowski/Dolphin3.0-8B"
    assert dlg.chosen.persona == "creative" and dlg.free_memory


def test_last_used_lm_studio_model_comes_back_at_startup(tmp_path):
    cfg = config.load(tmp_path / "none.toml")
    path = tmp_path / "models.json"
    assert models.active_profile(cfg, path) is None  # first run: Strata
    picked = Profile(name="bartowski/Dolphin", source="lmstudio", key="dolphin",
                     model="dolphin").with_style("creative")
    models.set_active(picked, path)
    back = models.active_profile(cfg, path)
    assert back.name == "bartowski/Dolphin" and back.temperature == 1.0 and back.key == "dolphin"
    models.set_active(models.builtin_profile(cfg), path)
    assert models.active_profile(cfg, path) is None


# ------------------------------------------------------------------ LM Studio's REST API
def test_rest_api_lists_chat_models_with_what_is_loaded():
    srv, _, url = mock_lmstudio.serve()
    try:
        found = {p.key: p for p in models.discover_lmstudio(url)}
        assert set(found) == {"dolphin3.0-llama3.1-8b", "google/gemma-3-12b"}  # no embedder
        d = found["dolphin3.0-llama3.1-8b"]
        assert (d.params, d.quant, d.arch, d.size_gb, d.max_context) == \
            ("8B", "Q4_K_M", "llama", 4.9, 131072)
        assert d.tool_use and not d.vision and d.uncensored_looking
        assert "loaded now" in found["google/gemma-3-12b"].note
        assert list(found)[0] == "dolphin3.0-llama3.1-8b"  # uncensored-looking first
    finally:
        srv.shutdown()


def test_older_lm_studio_falls_back_to_the_v0_api():
    srv, _, url = mock_lmstudio.serve(v1=False)
    try:
        entries = models.rest_models(url)
        assert {e["key"] for e in entries} == {"dolphin3.0-llama3.1-8b", "google/gemma-3-12b"}
        assert [e["loaded"] for e in entries if e["key"] == "google/gemma-3-12b"][0]
    finally:
        srv.shutdown()


def test_prepare_unloads_the_other_model_then_loads_through_the_api(monkeypatch):
    monkeypatch.setattr(models, "lms_bin", lambda: None)
    srv, handler, url = mock_lmstudio.serve()
    try:
        p = [x for x in models.discover_lmstudio(url) if x.key.startswith("dolphin")][0]
        said = []
        assert models.prepare(p, said.append) == "dolphin3.0-llama3.1-8b"
        posts = [(path, body) for verb, path, body in handler.calls if verb == "POST"]
        assert posts == [("/api/v1/models/unload", {"instance_id": "google/gemma-3-12b"}),
                         ("/api/v1/models/load", {"model": "dolphin3.0-llama3.1-8b",
                                                  "echo_load_config": True})]
        assert p.context == 4096
        assert any("Unloaded Gemma 3 12B" in s for s in said)
        assert any(s.startswith("Loaded in 3") for s in said)
        # picking it again: already loaded, nothing to do
        handler.calls.clear()
        assert models.prepare(p, said.append) == "dolphin3.0-llama3.1-8b"
        assert not [c for c in handler.calls if c[0] == "POST"]
    finally:
        srv.shutdown()


def test_prepare_can_keep_other_models_loaded(monkeypatch):
    monkeypatch.setattr(models, "lms_bin", lambda: None)
    srv, handler, url = mock_lmstudio.serve()
    try:
        p = [x for x in models.discover_lmstudio(url) if x.key.startswith("dolphin")][0]
        models.prepare(p, lambda s: None, unload_others=False)
        assert [c[1] for c in handler.calls if c[0] == "POST"] == ["/api/v1/models/load"]
    finally:
        srv.shutdown()


def test_api_key_is_sent_everywhere(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "lms_bin", lambda: None)
    srv, handler, url = mock_lmstudio.serve(api_key="s3cret")
    try:
        assert models.discover_lmstudio(url, api_key="wrong", home=tmp_path) == []
        found = models.discover_lmstudio(url, api_key="s3cret")
        assert len(found) == 2
        p = found[0]
        p.api_key = "s3cret"
        model_id = models.prepare(p, lambda s: None)
        client = StrataClient(url, model_id, api_key="s3cret")
        text = "".join(t for k, t in client.stream_chat([{"role": "user", "content": "hi"}])
                       if k == "answer")
        assert text == "Hello from LM Studio."
        bad = StrataClient(url, model_id, api_key="")
        with pytest.raises(RuntimeError, match="API key"):
            list(bad.stream_chat([{"role": "user", "content": "hi"}]))
    finally:
        srv.shutdown()


def test_lms_load_is_never_given_a_yes_flag_and_never_waits_for_input(tmp_path, monkeypatch):
    srv, _, url = serve("tags")  # an OpenAI server without LM Studio's REST API
    try:
        bindir, log = _fake_lms(tmp_path, [])
        monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
        p = Profile(name="dolphin", url=url, model="dolphin-key", key="dolphin-key",
                    source="lmstudio")
        models.prepare(p, lambda s: None)
        loads = [c for c in log.read_text().splitlines() if c.startswith("load")]
        assert loads == ["load dolphin-key"]
    finally:
        srv.shutdown()


def test_disk_scan_reads_size_and_quant_from_file_names(tmp_path):
    root = _lmstudio_home(tmp_path)
    found = {p.name: p for p in models.scan_disk([root])}
    d = found["bartowski/Dolphin3.0-Llama3.1-8B-Q4_K_M"]
    assert (d.params, d.quant) == ("8B", "Q4_K_M")


def test_api_keys_are_never_written_to_the_state_file(tmp_path):
    path = tmp_path / "models.json"
    p = Profile(name="x", key="x", source="lmstudio", api_key="s3cret")
    models.save_profile(p, path)
    models.set_active(p, path)
    assert "s3cret" not in path.read_text()


def test_picker_folder_models_get_engine_settings(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from phosphor import hardware
    from phosphor.ui.picker import ModelPicker

    app = QApplication.instance() or QApplication([])
    cfg = config.load(tmp_path / "none.toml")
    hw = hardware.Hardware(gpus=[
        hardware.GPU(0, "NVIDIA GeForce RTX 4070 Ti SUPER", 16376, pcie_gen=4, pcie_width=16,
                     pcie_gen_max=4, pcie_width_max=16),
        hardware.GPU(1, "NVIDIA GeForce RTX 4060", 8188, pcie_gen=3, pcie_width=4,
                     pcie_gen_max=3, pcie_width_max=4)], ram_gb=125.0)
    found = [Profile(name="Qwen3-30B-A3B-Q4_K_M", source="folder", kind="llamacpp",
                     path="/m/Qwen3-30B-A3B-Q4_K_M.gguf", size_gb=18.6).with_style("plain"),
             Profile(name="google/gemma-3-4b", source="lmstudio", size_gb=3.3)]
    dlg = ModelPicker(cfg, models.builtin_profile(cfg), discover=lambda: found, hw=hw,
                      state_path=tmp_path / "models.json")
    end = time.time() + 5
    while dlg.list.count() < 3 and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    rows = [dlg.list.item(i).text() for i in range(dlg.list.count())]
    assert "[FOLDER] Qwen3-30B-A3B-Q4_K_M" in rows[1] and "1 in your folders, 1 in LM Studio" \
        in dlg.status.text()
    labels = [dlg.device_box.itemText(i) for i in range(dlg.device_box.count())]
    assert labels[1].startswith("GPU 0: RTX 4070 Ti SUPER (16 GB, PCIe Gen4 x16")
    assert "all cards, split by layers" in labels and labels[-1].startswith("CPU only")
    dlg.list.setCurrentRow(2)  # LM Studio: the engine rows are not ours to set
    assert not dlg.device_box.isEnabled() and not dlg.moe.isEnabled()
    dlg.list.setCurrentRow(1)
    assert dlg.device_box.isEnabled() and dlg.ctx.isEnabled()
    assert "llama-server" in dlg.details.toPlainText()
    dlg.device_box.setCurrentIndex(dlg.device_box.findData("gpu:1"))
    dlg.ctx.setValue(16384)
    dlg.moe.setValue(-1)
    dlg._use()
    p = dlg.chosen
    assert (p.device, p.want_context, p.cpu_moe, p.is_folder) == ("gpu:1", 16384, -1, True)


def test_folders_added_from_the_app_are_kept(tmp_path):
    cfg = config.load(tmp_path / "none.toml")
    state = tmp_path / "models.json"
    d = tmp_path / "Downloads"
    d.mkdir()
    assert models.add_folder(d, state) and not models.add_folder(d, state)
    assert models.model_folders(cfg, state)[-1] == d
    assert models.remove_folder(d, state) and d not in models.model_folders(cfg, state)


def test_find_lmstudio_file_tolerates_loose_paths(tmp_path):
    f = tmp_path / "mradermacher" / "minicpm5-2b-heretic-GGUF" / "minicpm5-2b-heretic.Q6_K.gguf"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"x")
    (f.parent / "mmproj-x.gguf").write_bytes(b"x")
    r = [tmp_path]
    assert models.find_lmstudio_file("mradermacher/minicpm5-2b-heretic-GGUF/minicpm5-2b-heretic.Q6_K.gguf", roots=r) == f
    assert models.find_lmstudio_file("minicpm5-2b-heretic", roots=r) == f
    assert models.find_lmstudio_file("minicpm5-2b-heretic-GGUF", roots=r) == f
    assert models.find_lmstudio_file("nothing-like-it", roots=r) is None
