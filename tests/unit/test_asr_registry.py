"""Local ASR admission, restart, loader and disclosure contracts."""
import os
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))
import bootstrap
import model_search as catalog


MODEL = "example/speech-local"
ROW = catalog.LocalASR("a" * 40, "Example (US)", "MIT", "8-bit", "mlx-audio",
                       "public", "test only")


@pytest.fixture
def stack(monkeypatch):
    for name in ("webrtcvad", "sounddevice", "mlx_whisper"):
        monkeypatch.setitem(sys.modules, name, Mock())
    monkeypatch.delitem(sys.modules, "transcriber", raising=False)
    import transcriber
    monkeypatch.setitem(catalog.LOCAL_ASR, MODEL, ROW)
    monkeypatch.setattr(bootstrap, "enforce_offline", Mock())
    monkeypatch.delenv("ASR_OPT_IN", raising=False)
    yield transcriber
    sys.modules.pop("transcriber", None)


def test_no_implicit_opt_in_or_unknown_artifact(stack, monkeypatch):
    with pytest.raises(ValueError, match="ASR_OPT_IN"):
        stack.resolve_backend(MODEL)
    with pytest.raises(ValueError, match="ASR_OPT_IN"):
        bootstrap.download_models({"ASR_MODEL": MODEL})
    monkeypatch.setenv("ASR_OPT_IN", "true")
    for unknown in ["Qwen/Qwen3-ASR-1.7B", "mlx-community/Qwen3-ASR", MODEL + "-copy"]:
        with pytest.raises(ValueError, match="AI-BOM"):
            stack.resolve_backend(unknown)
    from dataclasses import replace
    monkeypatch.setitem(catalog.LOCAL_ASR, MODEL, replace(ROW, measurement=""))
    with pytest.raises(ValueError, match="incomplete"):
        stack.resolve_backend(MODEL)


def test_configuration_selects_local_backend_after_restart(stack, monkeypatch):
    old = {"ASR_MODEL": MODEL, "ASR_OPT_IN": "false"}
    new = dict(old, ASR_OPT_IN="true")
    assert bootstrap.fingerprint(old) != bootstrap.fingerprint(new)
    monkeypatch.setattr(bootstrap, "_applied_fingerprint", None)
    monkeypatch.setattr(os, "environ", {})
    bootstrap.apply_environment(old)
    assert bootstrap.needs_restart(new)
    with pytest.raises(ValueError, match="ASR_OPT_IN"):
        stack.resolve_backend(MODEL)
    bootstrap.apply_environment(new)
    assert not bootstrap.needs_restart(new)
    snapshot = Mock(return_value="/local")
    loader = Mock()
    loader.return_value.generate.return_value = SimpleNamespace(text="source", language="en")
    monkeypatch.setitem(sys.modules, "huggingface_hub", SimpleNamespace(snapshot_download=snapshot))
    monkeypatch.setitem(sys.modules, "mlx_audio.stt.utils", SimpleNamespace(load_model=loader))
    kind, call = stack.resolve_backend(new["ASR_MODEL"])
    assert kind == "mlx-audio"
    loader.assert_not_called()
    with stack.NPU_LOCK:
        assert call([0.0]) == "source"
        assert call.last_language == "en"
        assert stack.resolve_backend(MODEL)[1]([0.0]) == "source"
    snapshot.assert_called_once_with(MODEL, revision=ROW.revision, local_files_only=True)
    loader.assert_called_once_with("/local")
    bootstrap.enforce_offline.assert_called()
    label = catalog.disclosure(MODEL)
    assert all(value in label for value in [MODEL, ROW.origin, ROW.license, "UNVERIFIED"])


def test_default_still_uses_whisper(stack):
    default = bootstrap.FIELDS_BY_KEY["ASR_MODEL"].default
    fake = sys.modules["mlx_whisper"].transcribe
    fake.return_value = {"text": "source", "language": "en"}
    kind, call = stack.resolve_backend(default)
    assert kind == "whisper"
    assert call([0.0]) == "source"
    assert fake.call_args.kwargs["path_or_hf_repo"] == default
    assert "UNVERIFIED" in catalog.disclosure(default)


def test_local_model_never_enters_download_queue(stack, monkeypatch):
    snapshot = Mock()
    monkeypatch.setitem(sys.modules, "huggingface_hub", SimpleNamespace(snapshot_download=snapshot))
    cached = Mock(return_value=True)
    monkeypatch.setattr(bootstrap, "weights_present", cached)
    monkeypatch.setattr(bootstrap, "_record_progress", Mock())
    complete = Mock()
    config = {"ASR_MODEL": MODEL, "ASR_OPT_IN": "true"}
    bootstrap.download_models(config, on_complete=complete).join(timeout=3)
    complete.assert_called_once()
    cached.assert_called_once_with(bootstrap.resolved_model(config, "EMBEDDING_MODEL"))
    snapshot.assert_not_called()


def test_archive_before_cold_start(monkeypatch, tmp_path):
    """Archive may import the Hub first. Only the setup worker may get online."""
    import relisten

    for name in ("webrtcvad", "sounddevice", "mlx_whisper"):
        monkeypatch.setitem(sys.modules, name, Mock())
    monkeypatch.delitem(sys.modules, "transcriber", raising=False)
    monkeypatch.setattr(bootstrap, "_LAUNCH_OFFLINE", None)
    monkeypatch.setenv("HF_HUB_OFFLINE", "0")
    monkeypatch.setenv("HF_HOME", str(tmp_path))
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    constants = SimpleNamespace(HF_HUB_OFFLINE=False)
    monkeypatch.setitem(sys.modules, "huggingface_hub.constants", constants)
    cold = Mock(side_effect=OSError("offline cache miss"))
    monkeypatch.setitem(sys.modules, "huggingface_hub", SimpleNamespace(snapshot_download=cold))
    monkeypatch.setattr(bootstrap, "_readiness", {})
    monkeypatch.setattr(bootstrap, "_progress", {})
    model = bootstrap.FIELDS_BY_KEY["ASR_MODEL"].default
    monkeypatch.setattr(bootstrap, "required_repos", lambda settings: [model])
    (tmp_path / "huggingface_hub.py").write_text("""
import os
from pathlib import Path
offline = os.getenv("HF_HUB_OFFLINE") == "1"
def snapshot_download(repo, ignore_patterns):
    assert not offline and "onnx/*" in ignore_patterns
    Path(os.environ["HF_HOME"], "downloaded").write_text(repo)
""")
    relisten.run(str(tmp_path / "input.md"), {"mic": str(tmp_path / "missing.wav")},
                 model_path=model, use_context=False)
    assert constants.HF_HUB_OFFLINE and os.environ["HF_HUB_OFFLINE"] == "1"
    complete = Mock()
    bootstrap.download_models({"ASR_MODEL": model}, on_complete=complete).join(timeout=5)
    complete.assert_called_once()
    assert (tmp_path / "downloaded").read_text() == model
    assert constants.HF_HUB_OFFLINE and os.environ["HF_HUB_OFFLINE"] == "1"
    assert all(call.kwargs["local_files_only"] for call in cold.call_args_list)


@pytest.mark.parametrize("language,text,expected", [
    (["Chinese"], "hello", "zh"), (["English"], "\u4f60\u597d", "en"),
    (["English", "Chinese"], "hello", None), ([], "hello", "en"),
    ("en_US", "hello", "en"), ("Chinese", "\u4f60\u597d", "zh"),
    ("zh-Hans-CN", "\u4f60\u597d", "zh"), ("<|en|>", "hello", "en"),
    (None, "hello", "en"), ("", "\u4f60\u597d", "zh"),
    (None, "hello \u4f60\u597d", "zh"), (None, "42", None),
    ("yue", "\u4f60\u597d", None), ("fr", "bonjour", None),
])
def test_local_language_adapter(stack, monkeypatch, language, text, expected):
    monkeypatch.setenv("ASR_OPT_IN", "true")
    model = Mock()
    model.generate.return_value = SimpleNamespace(language=language, text=text)
    monkeypatch.setattr(stack, "_local_model", lambda *_: model)
    _, transcribe = stack.resolve_backend(MODEL)
    with stack.NPU_LOCK:
        assert transcribe([0.0]) == text
    assert transcribe.last_language == expected


def test_speech_menu_installation(stack, tmp_path):
    assert ROW.measurement in catalog.speech_label(MODEL)
    assert catalog.CAPACITY_NOTICE in catalog.speech_label(MODEL)
    command = catalog.speech_installation(MODEL, tmp_path)
    assert "Not installed" in command and "--revision " + ROW.revision in command
    snapshot = tmp_path / "hub/models--example--speech-local/snapshots" / ROW.revision
    snapshot.mkdir(parents=True)
    (snapshot / "config.json").touch()
    (snapshot / "model.safetensors").touch()
    assert "Cached" in catalog.speech_installation(MODEL, tmp_path)


@pytest.mark.parametrize("generation", [1, 2, 3, 4])
def test_optional_models_only_require_m4(monkeypatch, generation):
    import subprocess
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: f"Apple M{generation}")
    whisper = "mlx-community/whisper-large-v3-turbo"
    optional = next(iter(catalog.LOCAL_ASR))
    assert not catalog.unsupported_configuration(whisper, False)
    for model, translating in [(optional, False), (optional, True), (whisper, True)]:
        assert catalog.unsupported_configuration(model, translating) is (generation < 4)


@pytest.mark.parametrize("name,unsupported", [("Apple M3 Max", True), ("Apple M4", False),
                                              ("Apple M5 Pro", False), ("Intel", True)])
def test_chip_requirement(monkeypatch, name, unsupported):
    import subprocess
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: name)
    assert catalog.unsupported_chip() is unsupported


@pytest.mark.parametrize("key,repo,origin", [
    ("S2", "CohereLabs/cohere-transcribe-2.0", "Canada"),
    ("S3", "CohereLabs/cohere-transcribe-2.0-nano", "Canada"),
    ("S8", "Qwen/Qwen3-ASR-0.6B", "China"),
])
def test_reviewed_speech_only_loads_from_verified_opt_in(stack, monkeypatch, tmp_path,
                                                        key, repo, origin):
    from tools import install_pair
    import json
    entry = catalog.LOCAL_ASR[repo]
    spec = entry.artifact
    assert spec.key == key and install_pair.lookup(key) == spec
    assert entry.complete()
    label = catalog.speech_label(repo)
    assert all(term in label for term in (origin, "Apache-2.0", "GB peak", catalog.CAPACITY_NOTICE))
    with pytest.raises(ValueError, match="ASR_OPT_IN"):
        stack.resolve_backend(repo)
    monkeypatch.setenv("ASR_OPT_IN", "true")
    monkeypatch.setenv("HF_HOME", str(tmp_path))
    snapshot = Mock()
    monkeypatch.setitem(sys.modules, "huggingface_hub", SimpleNamespace(snapshot_download=snapshot))
    load = Mock()
    load.return_value.generate.return_value = SimpleNamespace(text="test", language=["English"])
    monkeypatch.setitem(sys.modules, "mlx_audio.stt.utils", SimpleNamespace(load_model=load))
    _, recognize = stack.resolve_backend(repo)
    with stack.NPU_LOCK:
        with pytest.raises(ValueError, match="receipt"):
            recognize([0.0])
    folder = spec.path()
    folder.mkdir(parents=True)
    (folder / spec.filename).write_bytes(b"fixture")
    (folder / "installation.json").write_text(json.dumps(spec.receipt(folder)))
    with stack.NPU_LOCK:
        assert recognize([0.0]) == "test"
    assert recognize.last_language == "en"
    load.assert_called_once_with(str(folder))
    snapshot.assert_not_called()


def test_compact_speech_options_keep_capacity_and_provenance():
    default = bootstrap.FIELDS_BY_KEY["ASR_MODEL"].default
    assert "OpenAI (USA) · MIT" in catalog.speech_option(default)
    for repo in [default, *catalog.LOCAL_ASR]:
        option = catalog.speech_option(repo)
        assert option.endswith(catalog.CAPACITY_NOTICE)
        assert len(option) <= 120
        if repo in catalog.LOCAL_ASR:
            entry = catalog.LOCAL_ASR[repo]
            assert all(value in option for value in (repo.split("/")[-1], entry.origin,
                                                      entry.license, entry.measurement.split(",")[0]))
            assert entry.revision not in option
            assert entry.revision in catalog.speech_label(repo)
