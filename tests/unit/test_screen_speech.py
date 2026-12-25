"""Exercise benchmark contracts without external services, weights or audio hardware."""
import hashlib
import json
from unittest.mock import Mock

import pytest

from tools import screen_speech as speech
import fetch_screen_model as fetcher


def test_probe_refuses_missing_english(monkeypatch):
    monkeypatch.setattr(speech, "command", lambda *_: '["zh_CN", "zh_TW"]')
    assert "Missing installed languages: en" == speech.speech_probe()["blocked"]


def test_resource_units_and_peak(monkeypatch):
    def command(tool, *args):
        if tool == "ioreg":
            return '"Device Utilization %"=27'
        return "phys_footprint_peak: 4294967296"

    monkeypatch.setattr(speech, "command", command)
    monkeypatch.setattr(speech, "swap", Mock(side_effect=[1.5, 2.0]))
    with speech.ResourceMonitor() as monitor:
        result = monitor.finish()
    assert result["share16"] == 25 and result["swap"] == .5
    assert not monitor.worker.is_alive()


def test_pinned_fetch_checks_existing_bytes_and_revision(monkeypatch, tmp_path):
    monkeypatch.setattr(fetcher, "HOME", tmp_path)
    _, revision, weight = fetcher.SOURCES["T6"]
    meta = dict(sha=revision, siblings=[dict(rfilename=weight, size=3,
                lfs=dict(sha256=hashlib.sha256(b"abc").hexdigest()))])
    monkeypatch.setattr(fetcher.subprocess, "check_output", lambda *_: json.dumps(meta))
    path = tmp_path / "T6" / weight
    path.parent.mkdir()
    path.write_bytes(b"abc")
    fetcher.fetch("T6")
    path.write_bytes(b"xyz")
    with pytest.raises(ValueError, match="Checksum"):
        fetcher.fetch("T6")
    meta["sha"] = "wrong"
    with pytest.raises(ValueError, match="revision"):
        fetcher.fetch("T6")


def test_fetch_refuses_cache_escape(tmp_path):
    folder = tmp_path / "candidate"
    folder.mkdir()
    (folder / "link").symlink_to(tmp_path)
    for name in ("../escape", "/absolute", "link/escape"):
        with pytest.raises(ValueError):
            fetcher.destination(folder, name)
