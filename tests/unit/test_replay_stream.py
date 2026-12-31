"""Synthetic dual-stream timing and revision checks. No hardware or weights."""
from threading import Lock
from types import SimpleNamespace

import numpy as np
import pytest

from tools import replay_stream as stream


def test_simultaneous_tracks_keep_separate_locked_decoder_caches():
    lock = Lock()
    clock = 0.0

    def advance(delay):
        nonlocal clock
        clock += delay

    events = []

    class Wav:
        samplerate, channels, format = stream.RATE, 1, "WAV"

        def __init__(self, sign):
            self.sign = sign
            self.frames = 0

        def __len__(self):
            return self.samplerate

        def read(self, size, dtype):
            self.frames += 1
            return np.full(size, self.sign if self.frames <= 10 else 0, dtype=dtype)

    class Session:
        def __init__(self, transcription_delay_ms):
            assert lock.locked() and transcription_delay_ms == 320
            self.reset()

        def reset(self):
            assert lock.locked()
            self.count = 0
            self.closed = self.done = False

        def feed(self, samples):
            assert lock.locked() and len(samples) == stream.BLOCK
            self.name = "left" if samples[0] < 0 else "right"
            self.count += 1
            events.append((self.name, self.count))

        def close(self):
            assert lock.locked()
            self.closed = True

        def step(self, *, max_decode_tokens):
            assert lock.locked()
            if self.closed:
                self.done = True
                return [f" {self.count}"]
            return [self.name] if self.count == 2 else []

    def vad(level):
        assert level == 3
        return SimpleNamespace(is_speech=lambda data, rate: any(data))

    model = SimpleNamespace(create_streaming_session=Session)
    tracks, elapsed = stream.replay(model, [Wav(-1), Wav(1)], 320, 1, lock, vad,
                                    lambda samples: True, now=lambda: clock, sleep=advance)
    assert events == [(side, n) for n in range(1, 11) for side in ("left", "right")]
    assert elapsed == pytest.approx(2.01)
    for (line,), name in zip(tracks, ("left", "right")):
        assert line.updates[-1][1] == name + " 10"
        assert line.span + line.updates[0][0] - line.last_voice == pytest.approx(.06)
        assert line.updates[-1][0] - line.last_voice == pytest.approx(.39)


def test_latency_percentiles_revisions_and_cer():
    lines = [
        stream.Line(2, 2, [(1, "A cat"), (1.5, "a dog"), (2.5, "a cat!")]),
        stream.Line(9, 12, [(5, "run"), (13, "run fast")]),
    ]
    result = stream.score(lines, "a bat run fast", lambda s: s.replace("dog", "cat"))
    assert result["lines"] == 2
    assert result["first_s"] == pytest.approx([1.5, 1.95])
    assert result["final_s"] == pytest.approx([.75, .975])
    assert result["over_8s"] == dict(lines=1, first_s=[2, 2], final_s=[1, 1])
    assert result["raw"] == dict(changes=2, words=4, changed=.5, cer=1 / 11)
    assert result["t2s"]["changed"] == 0


def test_word_alignment_prefers_preserving_existing_words():
    assert stream.words("Hi,ABC\u4e00\u4e8c!") == ["hi", "abc", "\u4e00", "\u4e8c"]
    assert stream.revisions(["a", "b"], ["b", "a"]) == 1
    assert stream.revisions(["x"], ["a", "x", "b"]) == 0
    assert stream.revisions(["a", "b"], []) == 2
    result = stream.score([], "hello", str)
    assert result["first_s"] is result["final_s"] is result["raw"]["changed"] is None
    assert result["raw"]["cer"] == 1
