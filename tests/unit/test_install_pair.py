"""Pinned app installation and local adapter tests with synthetic files only."""
from dataclasses import replace
import io
import json
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tools import install_pair as installer
from local_artifacts import Artifact
from local_subtitles import Apple, GGUF, prompt


def test_unsupported_ids_refused_before_fetch():
    with pytest.raises(ValueError, match="no admitted"):
        installer.lookup("T99")


def test_staging_and_file_integrity(tmp_path, monkeypatch):
    spec = Artifact("S2", "a"*40, "model.safetensors")
    def stage(candidate, temp):
        path = temp / candidate.key
        path.mkdir()
        (path / candidate.filename).write_bytes(b"fixture")
        return path
    stub = Mock(side_effect=stage)
    monkeypatch.setattr(installer, "stage", stub)
    assert not spec.installed(tmp_path)
    installer.install(tmp_path, spec)
    assert spec.installed(tmp_path)
    installer.install(tmp_path, spec)
    stub.assert_called_once()
    folder = spec.verify(tmp_path)
    (folder / spec.filename).write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        installer.install(tmp_path, spec)
    (folder / "extra").symlink_to(folder / spec.filename)
    with pytest.raises(ValueError, match="link"):
        spec.verify(tmp_path)


def test_wrong_source_pin_and_unsafe_paths_fail_closed(tmp_path):
    with pytest.raises(ValueError):
        Artifact("T1", "0"*64, "../file")
    with pytest.raises(ValueError, match="revision"):
        installer.check_source(Artifact("S2", "0"*40, "model.safetensors"))
    with pytest.raises(ValueError, match="link"):
        (tmp_path / "reviewed").symlink_to(tmp_path)
        Artifact("S3", "0"*40, "model.safetensors").path(tmp_path)


def test_pinned_speech_requires_opt_in_and_matches_revision(monkeypatch):
    repo, revision, _ = installer.CANDIDATES["cohere"]
    spec = Artifact("S2", revision, "model.safetensors")
    catalog = installer.model_search
    row = catalog.LocalASR(revision, "Test (Canada)", "MIT", "8-bit", "mlx-audio",
                           "public", "fixture", spec)
    monkeypatch.setitem(catalog.LOCAL_ASR, repo, row)
    assert installer.lookup("S2") == spec
    assert catalog.disqualified_reason(repo, None)
    assert not catalog.disqualified_reason(repo, "true")
    assert not replace(row, revision="a"*40).complete()


def apple_process(monkeypatch, *frames):
    import local_subtitles
    proc = Mock(stdin=io.BytesIO())
    proc.stdout.read1.side_effect = frames
    monkeypatch.setattr(local_subtitles.subprocess, "Popen", Mock(return_value=proc))
    monkeypatch.setattr(local_subtitles.select, "select", lambda *a: ([proc.stdout], [], []))
    return proc


def test_apple_preserves_target_and_rejects_glossary(monkeypatch):
    proc = apple_process(monkeypatch, b'{"status":"ready"}\n', b'{"text":"ok"}\n')
    engine = Apple("test", "zh-TW")
    assert engine.translate("source", "zh-TW", ()) == "ok"
    assert json.loads(proc.stdin.getvalue()) == {"target": "zh-TW", "text": "source"}
    with pytest.raises(ValueError):
        engine.translate("source", "zh-TW", [{"source": "a", "target": "b"}])
    engine.close()
    proc.wait.assert_called_once()


@pytest.mark.parametrize("target", ["zh-TW", "zh-CN", "en"])
def test_apple_probes_selected_target_before_start(monkeypatch, tmp_path, target):
    proc = apple_process(monkeypatch, b'{"error":"missing language pack"}\n')
    tr = installer.translation
    name = "T1 Apple Translation"
    row = tr.LOCAL_TRANSLATORS[name]
    monkeypatch.setitem(tr.LOCAL_TRANSLATORS, name, replace(row, installed=lambda: True))
    monkeypatch.setattr(Artifact, "verify", lambda self: tmp_path)
    settings = tr.TranslationSettings(enabled=True, translator=name, target_language=target)
    with pytest.raises(RuntimeError, match=target):
        tr.build_local_backend(settings)
    assert subprocess.Popen.call_args.args[0] == [str(tmp_path / row.artifact.filename), target]
    proc.wait.assert_called_once()


def test_apple_turn_error_keeps_helper_alive(monkeypatch):
    proc = apple_process(monkeypatch, b'{"status":"ready"}\n', b'{"error":"failed"}\n',
                         b'{"text":', b'"ok"}\n')
    engine = Apple("test", "zh-TW")
    with pytest.raises(RuntimeError, match="translation unavailable"):
        engine.translate("first", "zh-TW", ())
    proc.wait.assert_not_called()
    assert engine.translate("second", "zh-TW", ()) == "ok"
    subprocess.Popen.assert_called_once()
    engine.close()


def test_apple_reaps_stuck_helper_once_and_preserves_error(monkeypatch):
    proc = apple_process(monkeypatch, b'{"status":"ready"}\n', b'{"text":', b'')
    proc.wait.side_effect = [subprocess.TimeoutExpired("helper", 1),
                             subprocess.TimeoutExpired("helper", 1), 0]
    engine = Apple("test", "en")
    with pytest.raises(EOFError):
        engine.translate("first", "en", ())
    engine.close()
    proc.terminate.assert_called_once()
    proc.kill.assert_called_once()
    assert proc.wait.call_count == 3
    assert all(0 < call.kwargs["timeout"] <= 5 for call in proc.wait.call_args_list)


def test_gguf_rejects_truncated_translation(monkeypatch):
    llama = Mock()
    llama.return_value.create_chat_completion.return_value = {
        "choices": [{"finish_reason": "length", "message": {"content": "partial"}}]}
    monkeypatch.setitem(sys.modules, "llama_cpp", SimpleNamespace(
        Llama=llama, llama_supports_gpu_offload=lambda: False))
    with pytest.raises(RuntimeError, match="truncated"):
        GGUF("fixture.gguf").translate("source", "zh-CN", ())


def test_gguf_uses_screened_prompt_and_cpu_only(monkeypatch):
    llama = Mock()
    llama.return_value.create_chat_completion.return_value = {"choices": [{"message": {"content": "ok"}}]}
    mod = SimpleNamespace(Llama=llama, llama_supports_gpu_offload=lambda: False)
    monkeypatch.setitem(sys.modules, "llama_cpp", mod)
    engine = GGUF("fixture.gguf")
    assert llama.call_args.kwargs["n_gpu_layers"] == 0
    assert engine.translate("source", "zh-CN", [{"source": "x", "target": "y"}]) == "ok"
    row = dict(text="source", target="zh-CN", glossary=[("x", "y")])
    message = llama.return_value.create_chat_completion.call_args.kwargs["messages"][0]
    assert message["content"] == prompt(row)
    assert "x translates to y" in message["content"]
    engine.close()
    mod.llama_supports_gpu_offload = lambda: True
    with pytest.raises(RuntimeError, match="CPU-only"):
        GGUF("fixture.gguf")


def test_translator_pins_and_disclosures_match_installer(monkeypatch):
    monkeypatch.setattr(installer, "find_spec", lambda name: True)
    monkeypatch.setattr(installer.shutil, "which", lambda name: "/test/swiftc")
    entries = installer.translation.LOCAL_TRANSLATORS
    assert {"T1", "T2", "T6"} <= {row.artifact.key for row in entries.values()}
    for name, row in entries.items():
        spec = installer.lookup(row.artifact.key)
        installer.check_source(spec)
        assert name.startswith(spec.key)
        assert row.glossary == (spec.key != "T1")
        if spec.key == "T6":
            assert "Tencent (China)" in row.label(name)
        assert all(term in row.label(name) for term in (
            row.maker, row.country, row.license, row.memory, "not yet confirmed on 16 GB"))
    settings = installer.translation.TranslationSettings
    for invalid in (None, "absent"):
        assert installer.translation.build_local_backend(settings(enabled=True, translator=invalid)) is None


@pytest.mark.parametrize("ids", [("S2", "T2"), ("T2", "S2")])
def test_pair_refused_before_any_setup(ids, tmp_path, monkeypatch, capsys):
    stage = Mock()
    monkeypatch.setattr(installer, "install", stage)
    monkeypatch.setattr(sys, "argv", ["install_pair.py", *ids, "--storage-root", str(tmp_path)])
    with pytest.raises(SystemExit) as stopped:
        installer.main()
    assert stopped.value.code == 2
    assert "7.16 GB" in capsys.readouterr().err
    stage.assert_not_called()
    assert not list(tmp_path.iterdir())


def test_cpu_loader_requires_exact_source_and_disables_both_forced_switches(tmp_path):
    from tools import install_cpu_loader as cpu
    archive = tmp_path / "fake.tar.gz"
    archive.write_bytes(b"bad source")
    with pytest.raises(ValueError, match="checksum"):
        cpu.prepare(archive)
    source = ('set(GGML_METAL "ON" CACHE BOOL "enabled" FORCE)\n'
              'set(GGML_METAL_EMBED_LIBRARY "ON" CACHE BOOL "enabled" FORCE)')
    assert cpu.cpu_config(source) == source.replace('"ON"', '"OFF"')
    with pytest.raises(ValueError):
        cpu.cpu_config("")


def test_fast_load_and_strict_recheck(monkeypatch, tmp_path):
    import os
    import local_artifacts

    monkeypatch.delenv("AEGIS_VERIFY_SHA256", raising=False)
    spec = Artifact("T2", "a"*40, "weights.gguf")
    folder = spec.path(tmp_path)
    folder.mkdir(parents=True)
    weights = folder / spec.filename
    weights.write_bytes(b"good")
    receipt = folder / local_artifacts.RECEIPT
    receipt.write_text(json.dumps(spec.receipt(folder)))
    original = weights.stat().st_mtime_ns
    with monkeypatch.context() as patch:
        patch.setattr(local_artifacts.hashlib, "file_digest", Mock(side_effect=AssertionError))
        assert spec.verify(tmp_path) == folder
        extra = folder / "unexpected"
        extra.touch()
        with pytest.raises(ValueError, match="changed"):
            spec.verify(tmp_path)
        extra.unlink()
        os.utime(weights, ns=(original, original + 10**9))
        with pytest.raises(ValueError, match="changed"):
            spec.verify(tmp_path)
        weights.write_bytes(b"longer")
        os.utime(weights, ns=(original, original))
        with pytest.raises(ValueError, match="changed"):
            spec.verify(tmp_path)
    weights.write_bytes(b"evil")
    os.utime(weights, ns=(original, original))
    assert spec.verify(tmp_path) == folder
    with pytest.raises(ValueError, match="changed"):
        installer.install(tmp_path, spec)
    monkeypatch.setenv("AEGIS_VERIFY_SHA256", "true")
    with pytest.raises(ValueError, match="changed"):
        spec.verify(tmp_path)


def test_legacy_receipt_upgrade_requires_matching_hashes(tmp_path):
    import local_artifacts

    spec = Artifact("S8", "a"*40, "model.safetensors")
    folder = spec.path(tmp_path)
    folder.mkdir(parents=True)
    weights = folder / spec.filename
    weights.write_bytes(b"good")
    receipt = folder / local_artifacts.RECEIPT
    legacy = spec.receipt(folder)
    del legacy["manifest"]
    receipt.write_text(json.dumps(legacy))
    weights.write_bytes(b"evil")
    with pytest.raises(ValueError, match="changed"):
        installer.install(tmp_path, spec)
    assert json.loads(receipt.read_text()) == legacy
    weights.write_bytes(b"good")
    installer.install(tmp_path, spec)
    assert json.loads(receipt.read_text()) == spec.receipt(folder)
