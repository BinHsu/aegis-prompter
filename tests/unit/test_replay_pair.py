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


@pytest.fixture
def replay_asr(monkeypatch):
    for module in ("sounddevice", "webrtcvad", "torch", "voice_gate"):
        monkeypatch.setitem(sys.modules, module, Mock())
    # Restore even an initially absent module after importing it over audio stubs.
    monkeypatch.setitem(sys.modules, "transcriber", None)
    del sys.modules["transcriber"]
    import transcriber
    monkeypatch.setattr(transcriber.webrtcvad, "Vad", lambda level: SimpleNamespace(
        is_speech=lambda data, rate: bool(np.frombuffer(data, dtype="int16").any())))
    monkeypatch.setitem(sys.modules, "opencc", SimpleNamespace(
        OpenCC=lambda mode: SimpleNamespace(convert=lambda x: x)))
    return transcriber


@pytest.mark.parametrize("paced", [False, True])
def test_pair_replay_times_both_tracks_and_preserves_language(tmp_path, monkeypatch, paced, replay_asr):
    monkeypatch.setattr(pair, "decoder", lambda key: lambda x: ("Please postpone the meeting", None))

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
        metrics = report["source_metrics"][turn["track"]]
        assert metrics["first_words_s"] == pytest.approx([turn["asr_s"] + 2.01] * 2)
        assert metrics["first_words_over_8s_s"] is None
        assert metrics["changed_words"]["ratio"] == metrics["changed_words_t2s"]["ratio"] == 0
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


def test_span_includes_short_pauses_and_resets_after_rejection_and_cap():
    track = pair.Track(pair.Sink())
    frames = track.frames

    def feed(speech, count):
        for _ in range(count):
            frames.put((None, speech))
            frames.get()

    feed(True, 3)  # Too short to reach the inference queue.
    feed(False, 13)
    feed(True, 20)
    feed(False, 5)
    feed(True, 480)  # Duration cap.
    track.segments.put("long")
    feed(True, 10)
    feed(False, 13)
    track.segments.put("short")
    assert track.segments.get() == "long"
    assert track.segments.current["span_s"] == pytest.approx(505 * .03)
    assert track.segments.get() == "short"
    assert track.segments.current["span_s"] == pytest.approx(.3)


def test_source_metrics_include_revisions_and_exclude_text(monkeypatch):
    monkeypatch.setitem(sys.modules, "opencc", SimpleNamespace(
        OpenCC=lambda mode: SimpleNamespace(convert=lambda x: x.replace("\u8eca", "\u8f66"))))
    sink = pair.Sink()
    track = pair.Track(sink)
    monkeypatch.setattr(pair.time, "monotonic", lambda: 12.)
    rows = track.segments.rows
    rows.append(dict(end=11., audio_s=11., span_s=10.,
                     revisions=[(3., "TAKE, a bus!"), (5., "take a \u8eca")]))
    sink.add(rows[-1], "Take the \u8f66")
    rows.append(dict(end=9., audio_s=9., span_s=8.))
    sink.add(rows[-1], "Go")
    rows.append(dict(end=8., audio_s=8., span_s=7., status="ASR filtered"))
    tracks = [SimpleNamespace(inference_queue=q) for q in (track.segments, pair.StampedQueue())]
    report = pair.summarize(tracks, 12, False)
    assert "TAKE" not in json.dumps(report)
    metrics = report["source_metrics"]["A"]
    assert metrics["lines"] == 2 and metrics["over_8s"] == 1
    assert metrics["first_words_s"] == pytest.approx([6.5, 10.55])
    assert metrics["first_words_over_8s_s"] == [2., 2.]
    assert metrics["final_text_s"] == pytest.approx([2., 2.9])
    assert metrics["changed_words"] == dict(edits=3, final_words=4, ratio=.75)
    assert metrics["changed_words_t2s"] == dict(edits=2, final_words=4, ratio=.5)
    empty = report["source_metrics"]["B"]
    assert empty["first_words_s"] is None and empty["changed_words"]["ratio"] is None


def test_changed_counts_deletions_and_replacements_but_not_insertions():
    assert pair.changed(pair.words("Go, NOW!"), pair.words("go there now.")) == 0
    assert pair.changed(pair.words("go home now"), pair.words("go")) == 2
    assert pair.changed(pair.words("go home"), pair.words("home go")) == 1
    assert pair.words("Test\u9999\u6e2f\u3002") == ["test", "\u9999", "\u6e2f"]


def test_agreement_compares_complete_words(replay_asr):
    prefix = replay_asr.agreed_prefix
    assert prefix("Look at cars", "look, at carpets") == "look, at"
    assert prefix("We can", "We can't go") == "We"
    assert prefix("Go\u9999\u6e2f", "GO\u9999\u8eca") == "GO\u9999"
    assert prefix("Hello", "Hello!") == "Hello"
    assert prefix("...", "...") == ""


@pytest.mark.parametrize("early", [False, True])
def test_agreement_retracts_and_resets_without_losing_edits(monkeypatch, replay_asr, early):
    first_frames, second_frames = (10, 20) if early else (20, 40)
    results = {first_frames: "Go home", second_frames: "Go there",
               second_frames + 20: "Stay there", second_frames + 40: "Stay here"}
    monkeypatch.setattr(pair, "decoder", lambda _: lambda x: (
        results.get(len(x) // pair.BLOCK, "Stay here now"), "en"))
    sink = pair.Sink()
    args = SimpleNamespace(speech="S2", target="en", provisional=True,
                           early_preview=early, preview_agreement=True)
    with ExitStack() as stack:
        track, = pair.replay(args, [None], sink, stack, Mock())
        segments = track.inference_queue

        def feed(count, voiced=True):
            for _ in range(count):
                track.audio_queue.put((np.ones(pair.BLOCK, dtype="int16"), voiced))
            track.audio_queue.drain()
            segments.drain()

        feed(first_frames)
        assert not track.buffer.revisions
        feed(second_frames - first_frames)
        assert track.buffer.revisions[-1][1] == "Go"
        feed(20)
        assert track.buffer.revisions[-1][1] == ""
        feed(20)
        assert track.buffer.revisions[-1][1] == "Stay"
        feed(2)
        feed(13, False)
        results[first_frames] = "Stay here"
        feed(first_frames)
        assert not track.buffer.revisions
        feed(2)
        feed(13, False)
        sink.drain()
    first, second = segments.rows
    assert first["source"] == second["source"] == "Stay here now"
    assert [text for _, text in first["revisions"]] == ["Go", "", "Stay"]
    assert "revisions" not in second
    assert pair.revision_counts(segments.rows, lambda x: x)["edits"] == 1


@pytest.mark.parametrize("early,first_frames", [(False, 20), (True, 10)])
def test_replay_keeps_preview_times_on_their_own_segment(monkeypatch, replay_asr, early, first_frames):
    """Drive the real queue wrappers without native inference, devices or wall-clock pacing."""
    asr = replay_asr
    draft, final = "a blue preview", "a green preview"
    monkeypatch.setattr(pair, "decoder", lambda _: lambda x: (
        draft if len(x) == first_frames * pair.BLOCK else final, "en"))
    sink = pair.Sink()
    args = SimpleNamespace(speech="S1", target="en", provisional=True, early_preview=early)
    with ExitStack() as stack:
        track, = pair.replay(args, [None], sink, stack, Mock())
        frames = track.audio_queue
        segments = track.inference_queue

        def feed(count, voiced):
            for _ in range(count):
                frames.put((np.ones(pair.BLOCK, dtype="int16"), voiced))
            frames.drain()
            segments.drain()

        feed(first_frames, True)
        assert not segments.rows and not sink.rows
        feed(2, True)
        feed(13, False)
        # The preview of a rejected segment must vanish before a short next turn.
        gate = sys.modules["voice_gate"].has_speech
        feed(first_frames, True)
        assert track.buffer.revisions
        gate.return_value = False
        feed(13, False)
        assert not track.buffer.revisions
        gate.return_value = True
        feed(10, True)
        feed(2, True)
        feed(13, False)
        sink.drain()
    first, second = segments.rows
    assert first["revisions"][0][1] == draft and first["source"] == final
    if early:
        assert second["revisions"][0][1] == draft
    else:
        assert "revisions" not in second
    assert first["first_words_s"] < first["span_s"] + first["asr_s"]
    report = pair.summarize([track], 3., False)
    assert report["source_metrics"]["A"]["changed_words"]["edits"] == 1 + int(early)
    assert "preview" not in json.dumps(report)


@pytest.mark.parametrize("replay", [False, True])
def test_only_whisper_previews_are_greedy(monkeypatch, replay_asr, replay):
    from dialogue_buffer import DialogueBuffer

    asr = replay_asr
    fake = Mock()
    monkeypatch.setitem(sys.modules, "mlx_whisper", fake)
    fake.transcribe.side_effect = [
        dict(text="warm up", language="en"),
        dict(text="temporary source", language="zh"),
        dict(text="completed source", language="en"),
    ]
    if replay:
        infer = pair.decoder("S1")
        wrapped = pair.make_decoder(infer, pair.Track(pair.Sink()), asr.normalize_language)
        monkeypatch.setattr(asr, "resolve_backend", lambda path: ("S1", wrapped))
    buffer = DialogueBuffer()
    track = asr.Transcriber(None, "Participant", buffer, gate=(True, "stub", .25),
                            provisional=True)
    track.is_running = True
    audio = np.zeros(9600, dtype=np.float32)
    track._decode_preview(asr.Preview(0, audio))
    assert buffer.live_captions()[0]["text"] == "temporary source"
    assert track._transcribe.last_language == "en"
    with asr.NPU_LOCK:
        assert track._transcribe(audio) == "completed source"
    warmup, preview, final = fake.transcribe.call_args_list
    assert "temperature" not in final.kwargs
    assert warmup.kwargs == final.kwargs
    assert preview.kwargs == {**final.kwargs, "temperature": 0.0}
