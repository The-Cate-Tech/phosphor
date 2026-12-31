# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Importing models from LM Studio and Ollama/Alpaca into the Phosphor folder."""

import json
import os

import pytest

from phosphor import importer


def gguf(path, size=64):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"GGUF" + b"\0" * (size - 4))
    return path


def lmstudio_tree(root):
    gguf(root / "lmstudio-community" / "Qwen3-8B-GGUF" / "Qwen3-8B-Q4_K_M.gguf", 100)
    gguf(root / "lmstudio-community" / "Qwen3-8B-GGUF" / "mmproj-Qwen3-8B-F16.gguf", 10)
    for i in (1, 2):
        gguf(root / "unsloth" / "Big-GGUF" / f"Big-Q4_K_M-0000{i}-of-00002.gguf", 50)
    return root


def ollama_tree(root):
    blobs = root / "blobs"
    model = gguf(blobs / "sha256-aaa", 80)
    proj = gguf(blobs / "sha256-ppp", 8)
    (blobs / "sha256-ttt").write_text("{{ .Prompt }}")
    lay = [{"mediaType": importer.MODEL_TYPE, "digest": "sha256:aaa", "size": 80},
           {"mediaType": "application/vnd.ollama.image.template", "digest": "sha256:ttt"}]
    for tag in ("8b", "latest"):  # two tags, one blob
        m = root / "manifests" / "registry.ollama.ai" / "library" / "qwen3" / tag
        m.parent.mkdir(parents=True, exist_ok=True)
        m.write_text(json.dumps({"layers": lay}))
    v = root / "manifests" / "hf.co" / "someone" / "Vision-GGUF" / "Q4_K_M"
    v.parent.mkdir(parents=True, exist_ok=True)
    v.write_text(json.dumps({"layers": [
        {"mediaType": importer.MODEL_TYPE, "digest": "sha256:vvv"},
        {"mediaType": importer.PROJECTOR_TYPE, "digest": "sha256:ppp"}]}))
    gguf(blobs / "sha256-vvv", 40)
    s = root / "manifests" / "registry.ollama.ai" / "library" / "newthing" / "latest"
    s.parent.mkdir(parents=True, exist_ok=True)
    s.write_text(json.dumps({"layers": [{"mediaType": importer.MODEL_TYPE,
                                         "digest": "sha256:sss"}]}))
    (blobs / "sha256-sss").write_bytes(b"NOTGGUF")
    return root, model, proj


def test_find_lmstudio_groups_shards_and_projector(tmp_path):
    root = lmstudio_tree(tmp_path / "lms")
    found = {f.name: f for f in importer.find_lmstudio([root])}
    assert set(found) == {"lmstudio-community/Qwen3-8B-GGUF/Qwen3-8B-Q4_K_M",
                          "unsloth/Big-GGUF/Big-Q4_K_M"}
    q = found["lmstudio-community/Qwen3-8B-GGUF/Qwen3-8B-Q4_K_M"]
    assert len(q.files) == 2 and q.size == 110
    assert q.dest[0] == "lmstudio-community/Qwen3-8B-GGUF/Qwen3-8B-Q4_K_M.gguf"
    assert len(found["unsloth/Big-GGUF/Big-Q4_K_M"].files) == 2


def test_find_ollama_names_dedupes_and_flags(tmp_path):
    root, _, _ = ollama_tree(tmp_path / "ollama")
    found = {f.name: f for f in importer.find_ollama([root])}
    assert set(found) == {"qwen3:8b", "Vision-GGUF:Q4_K_M", "newthing:latest"}
    q = found["qwen3:8b"]
    assert q.dest == ["ollama/qwen3-8b/qwen3-8b.gguf"] and len(q.manifests) == 2
    v = found["Vision-GGUF:Q4_K_M"]
    assert v.dest[1] == "ollama/Vision-GGUF-Q4_K_M/mmproj-Vision-GGUF-Q4_K_M.gguf"
    assert not found["newthing:latest"].ok and "not a .gguf" in found["newthing:latest"].note


def test_move_then_undo_restores_everything(tmp_path):
    lms = lmstudio_tree(tmp_path / "lms")
    oll, blob, _ = ollama_tree(tmp_path / "ollama")
    folder = tmp_path / "Phosphor" / "models"
    log = tmp_path / "imports.jsonl"
    found = importer.find_lmstudio([lms]) + importer.find_ollama([oll])
    pl = importer.plan(found, folder, "move")
    text = "\n".join(importer.describe(pl))
    assert "skip  newthing:latest" in text and pl.count == 4
    res = importer.run(pl, log_path=log)
    assert res["done"] == 4 and not res["failed"]
    assert (folder / "ollama" / "qwen3-8b" / "qwen3-8b.gguf").read_bytes()[:4] == b"GGUF"
    assert not blob.exists()
    # the tags went into the backup folder, so Alpaca no longer lists a broken model
    assert not (oll / "manifests" / "registry.ollama.ai" / "library" / "qwen3" / "8b").exists()
    assert (folder / ".imported-manifests" / "registry.ollama.ai" / "library" / "qwen3"
            / "latest").exists()
    assert not (lms / "unsloth").exists()  # empty folders left behind are tidied
    again = importer.plan(importer.find_lmstudio([lms]) + importer.find_ollama([oll]),
                          folder, "move")
    assert again.count == 0  # nothing left to import
    back = importer.undo(log)
    assert not back["failed"]
    assert blob.exists() and (oll / "manifests" / "registry.ollama.ai" / "library" / "qwen3"
                              / "8b").exists()
    assert (lms / "unsloth" / "Big-GGUF" / "Big-Q4_K_M-00002-of-00002.gguf").exists()
    assert not (folder / "ollama").exists()
    assert importer.undo(log)["batch"] == ""  # undone already


def test_link_and_copy_keep_the_originals_and_never_overwrite(tmp_path):
    lms = lmstudio_tree(tmp_path / "lms")
    folder = tmp_path / "models"
    log = tmp_path / "log.jsonl"
    pl = importer.plan(importer.find_lmstudio([lms]), folder, "link")
    importer.run(pl, log_path=log)
    src = lms / "lmstudio-community" / "Qwen3-8B-GGUF" / "Qwen3-8B-Q4_K_M.gguf"
    dst = folder / "lmstudio-community" / "Qwen3-8B-GGUF" / "Qwen3-8B-Q4_K_M.gguf"
    assert src.exists() and os.stat(src).st_ino == os.stat(dst).st_ino
    again = importer.plan(importer.find_lmstudio([lms]), folder, "copy")
    assert again.count == 0 and "already in your folder" in "\n".join(importer.describe(again))
    importer.undo(log)
    assert src.exists() and not dst.exists()
    # a different file with the same name is never replaced
    gguf(dst, 7)
    pl = importer.plan(importer.find_lmstudio([lms]), folder, "copy")
    assert any("different file" in s.skip for _, st in pl.items for s in st)


def test_copy_refuses_without_room(tmp_path, monkeypatch):
    lms = lmstudio_tree(tmp_path / "lms")
    monkeypatch.setattr(importer, "_free_bytes", lambda _f: 10)
    pl = importer.plan(importer.find_lmstudio([lms]), tmp_path / "m", "copy")
    assert pl.problems and "needs" in pl.problems[0]


def test_two_models_sharing_one_mmproj_move_without_a_failure(tmp_path):
    lms = tmp_path / "lms"
    repo = lms / "pub" / "Repo-GGUF"
    repo.mkdir(parents=True)
    for n in ("m-Q4_0.gguf", "m-q2_0.gguf", "mmproj-BF16.gguf"):
        gguf(repo / n, 100)
    found = importer.find_lmstudio([lms])
    assert len(found) == 2
    dest = tmp_path / "models"
    pl = importer.plan(found, dest, "move")
    res = importer.run(pl, log_path=tmp_path / "log.jsonl")
    assert res["failed"] == [] and res["done"] == 2
    assert sorted(p.name for p in (dest / "pub" / "Repo-GGUF").iterdir()) == [
        "m-Q4_0.gguf", "m-q2_0.gguf", "mmproj-BF16.gguf"]
    importer.undo(log_path=tmp_path / "log.jsonl")
    assert sorted(p.name for p in repo.iterdir()) == [
        "m-Q4_0.gguf", "m-q2_0.gguf", "mmproj-BF16.gguf"]


def test_fast_header_reader_matches_the_reference_reader(tmp_path):
    gguf = pytest.importorskip("gguf")

    from make_gguf import write_tiny
    from phosphor import gguf_info
    f = tmp_path / "tiny.gguf"
    write_tiny(f)
    fast, ref = gguf_info._FastReader(str(f)), gguf.GGUFReader(str(f))
    assert [(t.name, int(t.n_elements), int(t.n_bytes)) for t in fast.tensors] == \
           [(t.name, int(t.n_elements), int(t.n_bytes)) for t in ref.tensors]
    arch = ref.fields["general.architecture"].contents()
    assert fast.fields["general.architecture"].contents() == arch
    assert fast.fields[f"{arch}.block_count"].contents() == \
           ref.fields[f"{arch}.block_count"].contents()


def test_a_move_to_another_drive_never_leaves_half_a_model(tmp_path, monkeypatch):
    """Across drives a move is a copy: it went straight to the model's name, so a full disk
    or a power cut left a cut-off file there that looked like a model. Now the bytes take
    the name only when they are all there (0.21.0)."""
    import errno
    src = tmp_path / "a" / "model.gguf"
    gguf(src, 4096)
    dst = tmp_path / "b" / "model.gguf"
    dst.parent.mkdir()

    def other_drive(a, b):
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    monkeypatch.setattr(importer.os, "rename", other_drive)
    seen = []
    real_copy = importer.shutil.copyfile

    def copy(a, b):
        seen.append(str(b))
        return real_copy(a, b)

    monkeypatch.setattr(importer.shutil, "copyfile", copy)
    importer._transfer(src, dst, "move")
    assert dst.read_bytes()[:4] == b"GGUF" and not src.exists()
    assert seen == [str(dst.parent / ".model.gguf.part")]      # never the model's own name
    assert [p.name for p in dst.parent.iterdir()] == ["model.gguf"]
    # the disk fills up halfway: the original stays, nothing is left under the name
    gguf(src, 4096)
    dst.unlink()

    def full(a, b):
        open(b, "wb").write(b"GG")
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(importer.shutil, "copyfile", full)
    with pytest.raises(OSError):
        importer._transfer(src, dst, "move")
    assert src.exists() and list(dst.parent.iterdir()) == []
    with pytest.raises(OSError):
        importer._transfer(src, dst, "copy")
    assert src.exists() and list(dst.parent.iterdir()) == []
    # a real problem (not "another drive") is said, not worked around
    monkeypatch.setattr(importer.os, "rename",
                        lambda a, b: (_ for _ in ()).throw(PermissionError(13, "denied")))
    with pytest.raises(PermissionError):
        importer._transfer(src, dst, "move")


def test_undo_still_works_when_the_log_ends_mid_line(tmp_path):
    """The log is written just before each file moves. A power cut there leaves a last
    line cut short, and that one line used to make undo find nothing at all."""
    lms = lmstudio_tree(tmp_path / "lms")
    folder = tmp_path / "Phosphor" / "models"
    log = tmp_path / "imports.jsonl"
    res = importer.run(importer.plan(importer.find_lmstudio([lms]), folder, "move"),
                       log_path=log)
    assert res["done"] >= 1 and not res["failed"]
    with open(log, "a") as f:
        f.write('{"batch": "' + res["batch"] + '", "mode": "move", "src": "/x/y.gg')  # cut
    with open(log, "a") as f:
        f.write('\n[1, 2]\n"word"\n{"batch": 5}\n\x00\x01\n')                          # junk
    batch, rows = importer.last_batch(log)
    assert batch == res["batch"] and rows
    back = importer.undo(log)
    assert back["batch"] == res["batch"] and back["restored"] >= 1 and not back["failed"]
    assert (lms / "unsloth" / "Big-GGUF" / "Big-Q4_K_M-00002-of-00002.gguf").exists()
    assert importer.undo(log)["batch"] == ""          # undone already, and the log is whole
    assert all(json.loads(line)["undone"] for line in log.read_text().splitlines())
