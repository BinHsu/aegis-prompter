"""Full-app counters with synthetic callbacks, local temporary WAVs and no devices."""
import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import transcriber as tr  # noqa: E402


@pytest.fixture
def track(monkeypatch):
    monkeypatch.setattr(tr, "resolve_backend", lambda model_path: ("stub", lambda audio: ""))
    return tr.Transcriber(None, "Participant", object())


def deliver(track, adc, status=None):
    track._audio_callback(np.zeros((480, 1), dtype=np.float32), 480,
                          SimpleNamespace(inputBufferAdcTime=adc), status)


def test_playback_is_separate_from_session_and_final_wav(track, tmp_path, monkeypatch):
    window = tr.PlaybackWindow()
    path = tmp_path / "capture.wav"
    track.start(open_input_stream=False, archive_path=str(path), playback_window=window)
    try:
        now = iter([1., 2., 2., 2.2, 2.5, 3., 3.])
        monkeypatch.setattr(tr, "time", SimpleNamespace(monotonic=lambda: next(now)))
        deliver(track, 0.)
        window.begin()
        deliver(track, 0.03)
        deliver(track, 0.18)
        deliver(track, 0.21)
        window.end()
        deliver(track, 0.24)
    finally:
        track.stop()

    report = track.capture_report()
    assert report["session"]["frames"] == 5 * 480
    assert report["session"]["callbacks"] == 5
    assert report["window_start_s"] == 2.
    assert report["window_end_s"] == 3.
    assert report["playback"] == dict(
        callbacks=3, frames=1440, first_s=2., last_s=2.5, adc_gaps=1,
        missing_frames=1920, reversals=0, unavailable=0, flags={})
    assert report["writer"] == dict(requested=True, drained=True, dropped_blocks=0,
                                    error=False, frames_written=2400, wav_frames=2400)
    assert str(tmp_path) not in json.dumps(report)
    path.write_bytes(path.read_bytes()[:-2])
    assert track.capture_report()["writer"]["error"]
    assert track.capture_report()["writer"]["wav_frames"] is None


def test_flags_are_bounded_and_invalid_adc_breaks_continuity():
    class Flags:
        input_overflow = input_underflow = True

        def __str__(self):
            raise AssertionError("callback formatted status")

    clock = tr.CaptureClock(16000)
    for adc in (4.0, 3.0, float("nan"), None, 20.):
        clock.observe(480, SimpleNamespace(inputBufferAdcTime=adc), Flags(), 1.)
    assert clock.totals() == dict(
        callbacks=5, frames=2400, first_s=1., last_s=1., adc_gaps=0,
        missing_frames=0, reversals=1, unavailable=2,
        flags={"input_overflow": 5, "input_underflow": 5})


def test_missing_archive_and_empty_window_are_explicit(track, tmp_path):
    window = tr.PlaybackWindow()
    blocked = tmp_path / "file"
    blocked.touch()
    track.start(False, str(blocked / "failed.wav"), playback_window=window)
    try:
        deliver(track, 0.)
        window.begin()
        window.end()
    finally:
        track.stop()
    report = track.capture_report()
    assert report["writer"]["requested"] and report["writer"]["error"]
    assert report["writer"]["wav_frames"] is None
    assert report["playback"]["first_s"] is report["playback"]["last_s"] is None
    assert report["session"]["frames"] == 480
    track.start(False, playback_window=tr.PlaybackWindow())
    track.stop()
    fresh = track.capture_report()
    assert fresh["session"]["frames"] == fresh["decodes"] == 0
    assert not fresh["writer"]["requested"]
    assert not fresh["writer"]["error"]
    assert not fresh["stream_opened"]


def test_decode_counts_include_rejected_text_and_exclude_warmup(track):
    decoded = threading.Event()
    track._transcribe = lambda audio: decoded.set() or ""
    track.start(False, playback_window=tr.PlaybackWindow())
    try:
        track.inference_queue.put((np.zeros(4800, dtype=np.float32), tr.time.monotonic()))
        assert decoded.wait(timeout=2)
    finally:
        track.stop()
    assert track.capture_report()["decodes"] == 1


def test_failed_writer_cannot_hang_stop_with_a_full_queue(track, tmp_path, monkeypatch):
    monkeypatch.setattr(tr.audio_archive, "QUEUE_BLOCKS", 1)
    track.start(False, str(tmp_path / "failure.wav"), playback_window=tr.PlaybackWindow())
    try:
        def fail(data):
            raise OSError("synthetic error")

        monkeypatch.setattr(track.archive._wav, "writeframes", fail)
        deliver(track, 0.)
        track.archive._thread.join(timeout=2)
        assert not track.archive._thread.is_alive()
        deliver(track, 0.03)
        deliver(track, 0.06)
    finally:
        track.stop()
    writer = track.capture_report()["writer"]
    assert writer["error"] and not writer["drained"]
    assert writer["dropped_blocks"] == 1
    assert writer["wav_frames"] is None


@pytest.fixture
def fake_input(tmp_path, monkeypatch, track):
    """Launch the real helper with deterministic PortAudio instead of a microphone."""
    (tmp_path / "sounddevice.py").write_text("""
from types import SimpleNamespace

def query_devices():
    return [{"name": "Synthetic input", "max_input_channels": 1}]

class RawInputStream:
    active = True

    def __init__(self, device, channels, samplerate, blocksize, dtype, callback):
        assert (device, channels, samplerate, blocksize, dtype) == (0, 1, 16000, 480, "float32")
        self.callback = callback

    def __enter__(self):
        data = bytearray(480 * 4)
        for adc in (1., 1.03, 1.09):
            self.callback(data, 480, SimpleNamespace(inputBufferAdcTime=adc),
                          SimpleNamespace(input_overflow=adc == 1.03))
        data[:] = b'X' * len(data)
        return self

    def __exit__(self, *args):
        # Last block delivered during Stop must still reach the WAV.
        self.callback(bytes(480 * 4), 480, SimpleNamespace(inputBufferAdcTime=1.12), None)
""")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    track.device_idx = 7
    track.device_name = "Synthetic"
    return track


def test_child_timestamps_survive_a_stalled_reader_and_stop_drains(fake_input, tmp_path):
    import wave
    track = fake_input
    path = tmp_path / "worker.wav"
    window = tr.PlaybackWindow()
    release = threading.Event()
    receive = track._receive_live

    def stalled(*args):
        assert release.wait(timeout=5)
        receive(*args)

    track._receive_live = stalled
    window.begin()
    try:
        track.start(archive_path=str(path), playback_window=window)
        worker = track.live_input.process
        assert track.device_idx == 0
        window.end()
    finally:
        release.set()
        track.stop()
    assert worker.returncode == 0
    report = track.capture_report()
    assert report["stream_opened"] and not report["transport_failed"]
    assert report["transport_drops"] == 0
    assert report["playback"]["callbacks"] == 3
    assert report["playback"]["missing_frames"] == 480
    assert report["playback"]["flags"] == {"input_overflow": 1}
    assert report["session"]["frames"] == report["writer"]["wav_frames"] == 4 * 480
    with wave.open(str(path)) as wav:
        assert wav.readframes(4 * 480) == bytes(4 * 480 * 2)


def test_worker_never_uses_stale_index_for_missing_device(fake_input):
    fake_input.device_name = "Missing"
    try:
        fake_input.start(playback_window=tr.PlaybackWindow())
        assert fake_input.device_idx is None
    finally:
        fake_input.stop()
    assert not fake_input.capture_report()["stream_opened"]


def test_worker_loss_is_distinct_from_vad_and_writer_drops(track):
    track.start(False, playback_window=tr.PlaybackWindow())
    try:
        track._capture_loss(5)
        track._capture_loss(None)
    finally:
        track.stop()
    report = track.capture_report()
    assert report["transport_drops"] == 5 and report["transport_failed"]
    assert report["audio_drops"] == report["writer"]["dropped_blocks"] == 0
    assert "Capture worker drops: 5" in track.capture_clock.warning()
