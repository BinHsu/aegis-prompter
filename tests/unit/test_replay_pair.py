"""Pair replay tests over synthetic frames and stub engines. No native models or devices."""
from contextlib import ExitStack
import json
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tools import replay_pair as pair


def test_public_path_must_stay_inside_fixtures(tmp_path, monkeypatch):
    root = tmp_path / "public"
    root.mkdir()
    monkeypatch.setattr(pair, "FIXTURES", root)
    sample = root / "public.wav"
    sample.touch()
    assert pair.public_file(sample) == sample
    outside = tmp_path / "other.wav"
    outside.touch()
    (root / "link.wav").symlink_to(outside)
    for path in (outside, root / "link.wav", root / "../other.wav"):
        with pytest.raises(ValueError):
            pair.public_file(path)


def test_pair_replay_times_both_tracks_and_preserves_language(tmp_path, monkeypatch):
    for module in ("sounddevice", "webrtcvad", "torch", "voice_gate"):
        monkeypatch.setitem(sys.modules, module, Mock())
    monkeypatch.delitem(sys.modules, "transcriber", raising=False)
    import transcriber
    monkeypatch.setattr(transcriber.webrtcvad, "Vad", lambda level: SimpleNamespace(
        is_speech=lambda data, rate: bool(np.frombuffer(data, dtype="int16").any())))
    monkeypatch.setattr(pair, "decoder", lambda key: lambda x: ("Please postpone the meeting", None))
    monkeypatch.setitem(sys.modules, "opencc", SimpleNamespace(
        OpenCC=lambda mode: SimpleNamespace(convert=lambda x: x)))

    class Audio:
        samplerate = pair.RATE
        channels = 1
        format = "WAV"

        def __len__(self):
            return pair.RATE * 2

        def read(self, size, dtype):
            return np.ones(size, dtype=dtype)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setitem(sys.modules, "soundfile", SimpleNamespace(SoundFile=lambda path: Audio()))
    args = SimpleNamespace(speech="S2", target="zh-CN")
    sink = pair.Sink()
    translate = Mock(return_value="synthetic translation")
    with ExitStack() as stack:
        wavs = [tmp_path / "a.wav", tmp_path / "b.wav"]
        tracks = pair.replay(args, wavs, sink, stack, translate)
        seconds = pair.feed(tracks, wavs, 2, accelerated=True)
        sink.drain()
    report = pair.summarize(tracks, seconds, False)
    assert report["translated"] == report["eligible"] == 2
    assert report["coverage"] == 1 and report["delay"][0] > 0
    assert {turn["track"] for turn in report["turns"]} == {"A", "B"}
    for turn in report["turns"]:
        assert turn["language"] == "en"
        assert turn["delay_s"] >= turn["asr_s"]
        assert turn["audio_s"] == pytest.approx(2, abs=.03)
    assert "Please postpone" not in json.dumps(report)
    assert "synthetic translation" not in json.dumps(report)


def test_gate_skips_and_failures_are_not_hidden(monkeypatch):
    monkeypatch.setitem(sys.modules, "opencc", SimpleNamespace(
        OpenCC=lambda mode: SimpleNamespace(convert=lambda x: x)))
    sink = pair.Sink()
    track = pair.Track(sink)
    for status in (pair.tr.STATUS_SKIPPED_TARGET, pair.tr.STATUS_ERROR):
        row = dict(end=pair.time.monotonic(), audio_s=1)
        track.segments.rows.append(row)
        turn = sink.add(row, "source")
        if status == pair.tr.STATUS_ERROR:
            sink.set_translation("public", turn, pair.tr.STATUS_PENDING)
        sink.set_translation("public", turn, status)
    sink.drain()
    report = pair.summarize([SimpleNamespace(inference_queue=track.segments)], 1, False)
    assert report["eligible"] == 1 and report["coverage"] == 0
    assert len(report["turns"]) == 2 and report["delay"] is None
