"""Replay a public WAV through one offline speech and subtitle pair on macOS."""
import argparse
from contextlib import ExitStack
import csv
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures/asr"
sys.path.insert(0, str(ROOT / "tools"))
from screen_speech import HOME, ResourceMonitor, command, decoder, speech_probe
from screen_translation import load
import translation as tr

RATE = 16000
BLOCK = 480


def public_file(path):
    path = Path(path).absolute()
    if not path.is_relative_to(FIXTURES) or ".." in path.parts:
        raise ValueError("Only public fixtures under fixtures/asr are accepted")
    if any(part.lower() in ("history", "context", "logs", ".env") for part in path.parts):
        raise ValueError("Private fixture path")
    if path.resolve() != path or not path.is_file():
        raise ValueError("Expected an existing non-symlink fixture")
    return path


class StampedQueue(queue.Queue):
    """Pass timing metadata between the app's VAD and inference threads unchanged."""
    def __init__(self, upstream=None):
        super().__init__(maxsize=3000 if upstream is None else 0)
        self.upstream = upstream
        self.end = None
        self.position = 0
        self.boundary = Boundary()
        self.current = None
        self.rows = []
        self.paced = False
        self.in_flight = False
        self.pending = 0
        self.preview_type = ()

    def busy(self):
        with self.mutex:
            return self.pending > 0

    def put(self, item, *args, **kwargs):
        stamp = self.upstream.end if self.upstream is not None else time.monotonic()
        if self.upstream is not None and not isinstance(item, threading.Event):
            with self.mutex:
                self.pending += 1
        super().put((stamp, item), *args, **kwargs)

    def get(self, *args, **kwargs):
        if self.in_flight:
            # The ASR worker requests another item only after its listener returns.
            with self.mutex:
                self.pending -= 1
            self.in_flight = False
        stamp, item = super().get(*args, **kwargs)
        if isinstance(item, threading.Event):
            item.set()
            raise queue.Empty
        if isinstance(item, self.preview_type):
            self.in_flight = True
            self.current = None  # A failed preview must never mark an earlier final failed.
            return item
        if self.upstream is None:
            self.position += BLOCK
            if item[1]:
                if not self.boundary.voiced:
                    self.start_sample = self.position - BLOCK
                span = (self.position - self.start_sample) / RATE
                self.end = (stamp, self.position / RATE, 0., span)
            elif self.paced and self.end:
                # Timestamp the last voiced frame on the audio clock, relative
                # to this frame's submission. Queue and neural gate time remain real.
                silence = self.position / RATE - self.end[1]
                self.end = (stamp - silence, self.end[1], silence, self.end[3])
            # Reset even when the gate rejects this segment before ASR.
            self.boundary.closes(item[1])
        else:
            self.in_flight = True
            self.current = dict(end=stamp[0], audio_s=stamp[1], span_s=stamp[3], status="ASR filtered")
            if self.upstream.paced:
                self.current["endpoint_s"] = stamp[2]
            self.rows.append(self.current)
        return item

    def drain(self):
        # The single consumer only asks for another item after finishing this one.
        marker = threading.Event()
        self.put(marker, timeout=60)
        if not marker.wait(timeout=1800):
            raise TimeoutError("Replay worker did not drain")


class Sink:
    """Retain only timing/status in the report. Keep source text in memory for CER."""
    def __init__(self):
        self.rows = {}
        self.cv = threading.Condition()

    def add(self, row, text):
        with self.cv:
            turn = len(self.rows) + 1
            now = time.monotonic()
            row.update(turn=turn, source=text, status="awaiting gate", asr_s=now-row["end"])
            if "span_s" in row:
                first = row["revisions"][0][0] if row.get("revisions") else now
                row["first_words_s"] = row["span_s"] + (first - row["end"])
            self.rows[turn] = row
            return turn

    def set_translation(self, session, turn, status, **fields):
        with self.cv:
            row = self.rows[turn]
            if status == tr.STATUS_PENDING:
                row["eligible"] = True
            if status == tr.STATUS_DONE:
                row["delay_s"] = time.monotonic() - row["end"]
            if fields.get("error"):
                row["reason"] = fields["error"]
            if "source_lang" in fields:
                row["language"] = fields["source_lang"]
            row["status"] = status
            self.cv.notify_all()
            return True

    def drain(self):
        with self.cv:
            waiting = ("awaiting gate", tr.STATUS_PENDING, tr.STATUS_STREAMING)
            if not self.cv.wait_for(lambda: all(r["status"] not in waiting
                                                for r in self.rows.values()), timeout=180):
                raise TimeoutError("Subtitle worker did not drain")


class Track:
    def __init__(self, sink):
        self.frames = StampedQueue()
        self.segments = StampedQueue(self.frames)
        self.sink = sink
        self.revisions = []

    def set_provisional(self, role, text):
        # The same single ASR worker publishes each track's previews and finals.
        # Rejection, filtering or decode failure discards uncommitted revisions.
        if text is None:
            self.revisions.clear()
        elif text or self.revisions:
            # A prefix that disappears still counts toward edits and first-word time.
            self.revisions.append((time.monotonic(), text))

    def add_entry(self, role, text):
        if self.revisions:
            self.segments.current["revisions"], self.revisions = self.revisions, []
        return self.sink.add(self.segments.current, text)


class Backend(tr.TranslatorBackend):
    supports_mixed = True

    def __init__(self, translate, resources):
        self.translate_row = translate
        self.resources = resources

    def translate(self, text, target, glossary):
        return self.translate_row(dict(text=text, target=target, glossary=[]))

    def close(self):
        self.resources.close()


class Boundary:
    """Predict only scheduling points. The app still cuts and gates each segment."""
    def __init__(self):
        self.voiced = self.silence = 0

    def closes(self, speech):
        if speech:
            self.voiced += 1
            self.silence = 0
        else:
            self.silence += 1
        if self.voiced and (self.silence >= int(.4 / .03) or self.voiced >= int(15 / .03)):
            self.voiced = self.silence = 0
            return True
        return False


class Pacer:
    """Keep audio-clock spacing between dispatches while downstream workers are busy."""
    def __init__(self, busy, now=time.monotonic, sleep=time.sleep):
        self.busy, self.now, self.sleep = busy, now, sleep
        self.origin = now()

    def dispatch(self, audio_position):
        due = self.origin + audio_position
        while (remaining := due - self.now()) > 0:
            if not self.busy():
                self.origin -= remaining
                return
            self.sleep(min(remaining, .002))


def busy(tracks):
    if any(t.inference_queue.busy() for t in tracks):
        return True
    service = tracks[0].turn_listener.__self__
    with service._lock:
        if service._open:
            return True
    return not service.worker._pump_idle.is_set()


def feed(tracks, wavs, seconds, accelerated=False, paced=False):
    import numpy as np
    import soundfile as sf

    with ExitStack() as stack:
        inputs = [stack.enter_context(sf.SoundFile(path)) for path in wavs]
        if any(w.samplerate != RATE or w.channels != 1 or w.format != "WAV" for w in inputs):
            raise ValueError("Expected mono 16 kHz WAV")
        count = min(int(seconds * RATE), *(len(w) for w in inputs))
        if count <= 0:
            raise ValueError("Empty replay")
        started = time.monotonic()
        if paced:
            pacer = Pacer(lambda: busy(tracks))
            boundaries = [Boundary() for _ in tracks]
            for track in tracks:
                track.audio_queue.paced = True
        # Flush the final segment through the same WebRTC hangover and silence rule.
        for offset in range(0, count + RATE, BLOCK):
            if not accelerated and not paced:
                time.sleep(max(0, started + (offset + BLOCK) / RATE - time.monotonic()))
            frames = []
            for track, wav in zip(tracks, inputs):
                frame = np.zeros(BLOCK, dtype="int16")
                size = min(BLOCK, count - offset)
                if size > 0:
                    frame[:size] = wav.read(size, dtype="int16")
                speech = track.vad.is_speech(frame.tobytes(), RATE)
                frames.append((frame, speech))
            # Update both predictors, including simultaneous boundaries.
            closes = paced and any([b.closes(item[1]) for b, item in zip(boundaries, frames)])
            if closes:
                pacer.dispatch((offset + BLOCK) / RATE)
            for track, item in zip(tracks, frames):
                track.audio_queue.put(item, timeout=5)
            if closes:
                # Wait for VAD to reject or enqueue on both tracks before
                # checking downstream idleness. Never drain ASR here.
                for track in tracks:
                    track.audio_queue.drain()
        for track in tracks:
            track.audio_queue.drain()
            track.inference_queue.drain()
        return count / RATE


def make_decoder(infer, track, normalize):
    def decode(audio):
        try:
            text, language = infer(audio)
        except Exception:
            if track.segments.current is not None:
                track.segments.current["status"] = "ASR failed"
            raise
        decode.last_language = normalize(language, text)
        return text

    if hasattr(infer, "preview"):
        decode.preview = infer.preview
    return decode


def installed_pair(root, speech, translator):
    """Explicit replay selection checks both app receipts without changing app preferences."""
    from install_pair import lookup, model_home

    reason = tr.BLOCKED_PAIRS.get((speech, translator))
    if reason:
        raise ValueError(reason)
    home = model_home(root)
    voice, subtitles = lookup(speech), lookup(translator)
    if voice is None:
        raise ValueError("Whisper uses the original benchmark cache. Omit --storage-root.")
    if not voice.installed(home) or not subtitles.installed(home):
        raise ValueError("Install both selected models and their loaders first")
    speech_dir = voice.verify(home, full=True)
    subtitle_dir = subtitles.verify(home, full=True)
    return speech_dir, subtitle_dir / subtitles.filename if translator == "T1" else subtitle_dir


def replay(args, wavs, sink, stack, translator, speech_dir=None):
    import transcriber as asr
    import voice_gate
    import torch
    torch.backends.mkldnn.enabled = False
    torch.set_num_threads(4)
    if not voice_gate.is_live():
        raise RuntimeError("Voice gate failed the offline silence test")
    with asr.NPU_LOCK:
        infer = (decoder(args.speech, installed=speech_dir) if speech_dir else decoder(args.speech))

    tracks = []
    for wav in wavs:
        data = Track(sink)
        data.segments.preview_type = asr.Preview

        decode = make_decoder(infer, data, asr.normalize_language)
        with patch.object(asr, "resolve_backend", return_value=(args.speech, decode)):
            track = asr.Transcriber(None, tr.ROLE_PARTICIPANT, data, model_path=args.speech,
                                    gate=(True, voice_gate.DEFAULT_MODEL_ID, .25),
                                    provisional=getattr(args, "provisional", False),
                                    early_preview=getattr(args, "early_preview", False),
                                    preview_agreement=getattr(args, "preview_agreement", False))
        track.audio_queue, track.inference_queue = data.frames, data.segments
        tracks.append(track)

    settings = tr.TranslationSettings(enabled=True, target_language=args.target)
    backend = Backend(translator, stack.pop_all())
    service = tr.TranslationService(sink, backend, settings, "public")
    stack.callback(service.shutdown)
    for track in tracks:
        track.turn_listener = service.on_turn
        track.start(open_input_stream=False)
        stack.callback(track.stop)
    return tracks


def cer(reference, hypothesis):
    """Exact Levenshtein CER with the fixture normalizer and a bit-vector DP column."""
    from score_real_fixtures import normalise
    ref, hyp = normalise(reference), normalise(hypothesis)
    if not ref:
        return None
    masks = {}
    for i, ch in enumerate(ref):
        masks[ch] = masks.get(ch, 0) | (1 << i)
    distance = len(ref)
    high = 1 << (distance - 1)
    positive, negative = -1, 0
    for ch in hyp:
        same = masks.get(ch, 0)
        vertical = same | negative
        horizontal = (((same & positive) + positive) ^ positive) | same
        plus = negative | ~(horizontal | positive)
        minus = positive & horizontal
        distance += bool(plus & high) - bool(minus & high)
        plus = (plus << 1) | 1
        minus <<= 1
        positive = minus | ~(vertical | plus)
        negative = plus & vertical
    return distance / len(ref)


def words(text):
    """Count each Han character separately, splitting other words at punctuation."""
    return re.findall(r"[\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af]|"
                      r"[^\W_\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af]+",
                      text.casefold())


def changed(old, new):
    """Minimize (Levenshtein distance, old words deleted or replaced) in that order."""
    prev = [(i, i) for i in range(len(old) + 1)]
    for j, right in enumerate(new, 1):
        row = [(j, 0)]
        for i, left in enumerate(old, 1):
            if left == right:
                row.append(prev[i - 1])
            else:
                cost, edits = min(row[-1], prev[i - 1])  # Delete or replace.
                row.append(min((cost + 1, edits + 1), (prev[i][0] + 1, prev[i][1])))
        prev = row
    return prev[-1][1]


def revision_counts(rows, convert):
    """Revisions are ordered (monotonic timestamp, source text) pairs, per segment."""
    edits = total = 0
    for row in rows:
        previous = []
        for _, text in row.get("revisions", ()):
            current = words(convert(text))
            edits += changed(previous, current)
            previous = current
        final = words(convert(row["source"]))
        edits += changed(previous, final)
        total += len(final)
    return dict(edits=edits, final_words=total, ratio=edits / total if total else None)


def source_metrics(rows, convert):
    import numpy as np

    def percentiles(values):
        return np.percentile(values, [50, 95]).tolist() if values else None

    finals = [r for r in rows if "source" in r]
    first = [r for r in finals if "first_words_s" in r]
    long = [r for r in first if r["span_s"] > 8]
    return dict(lines=len(finals), over_8s=len(long),
                first_words_s=percentiles([r["first_words_s"] for r in first]),
                first_words_over_8s_s=percentiles([r["first_words_s"] for r in long]),
                final_text_s=percentiles([r["asr_s"] for r in finals]),
                changed_words=revision_counts(finals, lambda text: text),
                changed_words_t2s=revision_counts(finals, convert))


def summarize(tracks, seconds, reference):
    import numpy as np
    from opencc import OpenCC

    refs = []
    if reference:
        with public_file(FIXTURES / "conversation/turns.tsv").open(encoding="utf8") as f:
            refs = [r for r in csv.DictReader(f, delimiter="\t") if float(r["end_s"]) <= seconds]
    convert = OpenCC("t2s").convert
    turns, scores, metrics = [], {}, {}
    for key, track in zip("AB", tracks):
        rows = track.inference_queue.rows
        metrics[key] = source_metrics(rows, convert)
        truth = "".join(r["reference"] for r in refs if r["track"] == key)
        if truth:
            source = "".join(row.get("source", "") for row in rows)
            scores[key] = [cer(truth, source), cer(convert(truth), convert(source))]
        for r in rows:
            turns.append(dict(track=key, **{k: v for k, v in r.items() if k not in ("source", "end", "revisions")}))
    turns.sort(key=lambda row: row["audio_s"])
    eligible = sum(bool(r.get("eligible")) for r in turns)
    delays = [r["delay_s"] for r in turns if r["status"] == tr.STATUS_DONE]
    return dict(source_metrics=metrics, cer=scores, translated=len(delays), eligible=eligible,
                coverage=len(delays)/eligible if eligible else None,
                delay=np.percentile(delays, [50, 95]).tolist() if delays else None, turns=turns)


def run(args):
    if args.speech == "S6":
        raise RuntimeError(speech_probe()["blocked"])
    paths = [args.wav] if args.wav else [FIXTURES / f"conversation/track_{k}.wav" for k in "AB"]
    wavs = [public_file(path) for path in paths]
    chip = command("sysctl", "-n", "machdep.cpu.brand_string").strip()
    ram = int(command("sysctl", "-n", "hw.memsize"))
    before = command("memory_pressure", "-Q").strip()
    speech_dir = subtitle_path = None
    if args.storage_root is not None:
        speech_dir, subtitle_path = installed_pair(args.storage_root, args.speech, args.translator)
    sink = Sink()
    with ExitStack() as stack, ResourceMonitor() as monitor:
        start = time.monotonic()
        translator = load(args.translator, stack, installed=subtitle_path)
        tracks = replay(args, wavs, sink, stack, translator, speech_dir)
        load_s = time.monotonic() - start
        seconds = feed(tracks, wavs, args.seconds, args.accelerated, args.paced)
        sink.drain()
        elapsed = time.monotonic() - start - load_s
        metrics = monitor.finish()
        helper = translator.peak() if args.translator == "T1" else 0
        peak = metrics["peak"] + helper
        metrics.update(driver_peak=metrics["peak"], helper_peak=helper, peak=peak,
                       share16=100 * peak / 2**34, under_7GB=peak < 7_000_000_000)
        after = command("memory_pressure", "-Q").strip()
    return dict(speech=args.speech, translation=args.translator, target=args.target,
                chip=chip, ram_bytes=ram, pressure_before=before, pressure_after=after,
                mode="paced" if args.paced else "stress" if args.accelerated else "realtime",
                accelerated=args.accelerated, paced=args.paced, provisional=args.provisional,
                early_preview=args.early_preview, preview_agreement=args.preview_agreement,
                duration_s=seconds, replay_s=elapsed, load=load_s,
                **metrics, **summarize(tracks, seconds, not args.wav))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("speech", choices=[f"S{i}" for i in range(1, 10)])
    parser.add_argument("translator", choices=[f"T{i}" for i in range(1, 9)])
    parser.add_argument("--storage-root", type=Path,
                        help="Use reviewed app installs for the selected pair, offline")
    parser.add_argument("--target", choices=("zh-CN", "en"))
    parser.add_argument("--wav", type=Path, help="Public mono 16 kHz WAV under fixtures/asr")
    parser.add_argument("--seconds", type=float, default=600)
    parser.add_argument("--provisional", action="store_true",
                        help="Measure provisional source captions during real-time replay")
    parser.add_argument("--early-preview", action="store_true",
                        help="With --provisional, try an extra pass at 300 ms of speech")
    parser.add_argument("--preview-agreement", action="store_true",
                        help="With --provisional, display only words confirmed by a second pass")
    speed = parser.add_mutually_exclusive_group()
    speed.add_argument("--paced", action="store_true", help="Skip idle gaps between segment dispatches")
    speed.add_argument("--accelerated", action="store_true", help="Queue stress only, not live latency")
    args = parser.parse_args()
    if args.early_preview and not args.provisional:
        parser.error("--early-preview requires --provisional")
    if args.preview_agreement and not args.provisional:
        parser.error("--preview-agreement requires --provisional")
    if args.provisional and (args.accelerated or args.paced):
        parser.error("Provisional timings require real-time replay")
    os.environ.update(HF_HOME=str(HOME), HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                      HF_HUB_DISABLE_IMPLICIT_TOKEN="1", TRANSFORMERS_OFFLINE="1",
                      PYANNOTE_METRICS_ENABLED="0")
    if args.target:
        print(json.dumps(run(args), allow_nan=False))
    else:
        for target in ("zh-CN", "en"):
            subprocess.run([sys.executable, *sys.argv, "--target", target], check=True)
