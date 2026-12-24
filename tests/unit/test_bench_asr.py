"""Benchmark guards that require no model downloads or hardware."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest


def tool(name):
    path = Path(__file__).resolve().parents[2] / "tools" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_swap_reports_mib(monkeypatch):
    bench = tool("bench_asr_backends")
    for raw, expected in (("3.00G", 3072), ("512K", 0.5), ("0.00M", 0)):
        monkeypatch.setattr(bench.subprocess, "check_output",
                            lambda *a, **kw: f"total = 5G used = {raw} free = 2G")
        assert bench.swap() == expected


def test_conversion_pinned_offline(monkeypatch, tmp_path):
    prep = tool("prepare_asr_candidate")
    monkeypatch.setattr(prep.os, "environ", {})
    calls = []
    hub = SimpleNamespace(snapshot_download=lambda name, **opts: calls.append(opts) or "local")
    monkeypatch.setitem(sys.modules, "huggingface_hub", hub)
    monkeypatch.setattr(prep.subprocess, "run", lambda command, **opts: calls.append((command, opts)))
    prep.prepare("small", tmp_path, False)
    fetch, (cmd, opts) = calls
    assert fetch["token"] is False and fetch["local_files_only"]
    assert len(fetch["revision"]) == 40
    assert opts["env"]["HF_HUB_OFFLINE"] == "1" and opts["check"]
    assert cmd[-2:] == ["--q-bits", "8"]


def test_bad_cached_audio_rejected_before_decode(monkeypatch, tmp_path):
    fixtures = tool("fetch_nonspeech_fixtures")
    monkeypatch.setitem(sys.modules, "soundfile", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "scipy.signal", SimpleNamespace(resample_poly=None))
    (tmp_path / next(iter(fixtures.ESC))).write_bytes(b"bad")
    with pytest.raises(ValueError, match="SHA-256"):
        fixtures.environmental(tmp_path)
