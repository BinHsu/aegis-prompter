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


@pytest.mark.parametrize("paced", [False, True])
def test_pair_replay_times_both_tracks_and_preserves_language(tmp_path, monkeypatch, paced):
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
        seconds = pair.feed(tracks, wavs, 2, accelerated=not paced, paced=paced)
        sink.drain()
    report = pair.summarize(tracks, seconds, False)
    assert report["translated"] == report["eligible"] == 2
    assert report["coverage"] == 1 and report["delay"][0] > 0
    assert {turn["track"] for turn in report["turns"]} == {"A", "B"}
    for turn in report["turns"]:
        assert turn["language"] == "en"
        assert turn["delay_s"] >= turn["asr_s"]
        if paced:
            assert turn["endpoint_s"] == pytest.approx(.39)
            assert turn["asr_s"] >= turn["endpoint_s"]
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


def test_pacer_skips_only_idle_remainder_and_preserves_overlapping_arrivals():
    clock = [0.]
    busy_until = [0.]
    pacer = pair.Pacer(lambda: clock[0] < busy_until[0], lambda: clock[0],
                       lambda delay: clock.__setitem__(0, clock[0] + delay))
    pacer.dispatch(3.)
    assert clock[0] == 0
    busy_until[0] = .05
    pacer.dispatch(3.02)
    assert clock[0] == pytest.approx(.02)
    pacer.dispatch(8.)
    assert .05 <= clock[0] <= .052
    prior = clock[0]
    busy_until[0] = 1.
    pacer.dispatch(8.03)
    assert clock[0] - prior == pytest.approx(.03)


def test_boundary_matches_silence_and_duration_limits():
    b = pair.Boundary()
    assert not any(b.closes(True) for _ in range(499))
    assert b.closes(True)
    assert not any(b.closes(False) for _ in range(25))
    assert not b.closes(True)
    assert not any(b.closes(False) for _ in range(12))
    assert b.closes(False)


def test_fast_cer_agrees_with_original_metric():
    import random
    from score_real_fixtures import cer
    rng = random.Random(17)
    def text():
        return "".join(rng.choices(" AaZ1_.,\u516b\u65e5", k=rng.randrange(120)))
    for _ in range(100):
        a, b = text(), text()
        assert pair.cer(a, b) == cer(a, b)


@pytest.mark.parametrize("speech,translator", [("S8", "T2"), ("S8", "T1"), ("S3", "T2")])
def test_replay_reuses_verified_installations_only(tmp_path, monkeypatch, speech, translator):
    from tools import install_pair
    import local_artifacts
    monkeypatch.setattr(local_artifacts, "find_spec", lambda _: True)
    home = install_pair.model_home(tmp_path)
    with pytest.raises(ValueError, match="Install both"):
        pair.installed_pair(tmp_path, speech, translator)
    for key in (speech, translator):
        spec = install_pair.lookup(key)
        folder = spec.path(home)
        folder.mkdir(parents=True)
        (folder / spec.filename).write_bytes(b"synthetic")
        (folder / local_artifacts.RECEIPT).write_text(json.dumps(spec.receipt(folder)))
    speech_path, translation_path = pair.installed_pair(tmp_path, speech, translator)
    assert speech_path == install_pair.lookup(speech).path(home)
    assert translation_path == (folder / spec.filename if translator == "T1" else folder)
    (folder / spec.filename).write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        pair.installed_pair(tmp_path, speech, translator)


def test_replay_refuses_private_or_disqualified_pair(tmp_path):
    with pytest.raises(ValueError, match="storage root"):
        pair.installed_pair(tmp_path / "History", "S3", "T2")
    with pytest.raises(ValueError, match="7.16 GB"):
        pair.installed_pair(tmp_path, "S2", "T2")
    with pytest.raises(ValueError, match="no admitted"):
        pair.installed_pair(tmp_path, "S7", "T2")
