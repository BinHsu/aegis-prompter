"""Measure native S4 streaming on two simultaneous public ASCEND tracks."""
import argparse
from contextlib import ExitStack
import csv
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import sys
import time

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from replay_pair import BLOCK, RATE, Boundary, FIXTURES, cer, public_file
from screen_speech import HOME, peak_bytes


def words(text):
    """Count each Han character separately, breaking other words at punctuation."""
    spaced = re.sub(r"([\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af])", r" \1 ", text)
    return re.findall(r"[^\W_]+", spaced.casefold())


def revisions(before, after):
    """Minimize edit distance, then deletions + replacements of visible words."""
    previous = [(i, 0) for i in range(len(after) + 1)]
    for i, x in enumerate(before, 1):
        row = [(i, i)]
        for j, y in enumerate(after, 1):
            d, r = previous[j-1]
            row.append(min((d + (x != y), r + (x != y)),
                           (previous[j][0] + 1, previous[j][1] + 1),
                           (row[-1][0] + 1, row[-1][1])))
        previous = row
    return previous[-1][1]


@dataclass
class Line:
    span: float
    last_voice: float
    updates: list = field(default_factory=list)

    def emit(self, pieces, now):
        text = (self.updates[-1][1] if self.updates else "") + "".join(pieces)
        if text.strip() and pieces:
            self.updates.append((now(), text))

    def finish(self, now):
        if self.updates:
            self.updates.append((now(), self.updates[-1][1].strip()))


def score(lines, reference, convert):
    def percentiles(values):
        return np.percentile(values, [50, 95]).tolist() if values else None

    def quality(normalize):
        changed = total = 0
        for line in lines:
            previous = []
            for _, text in line.updates:
                current = words(normalize(text))
                changed += revisions(previous, current)
                previous = current
            total += len(previous)
        source = "".join(line.updates[-1][1] for line in lines)
        return dict(changes=changed, words=total, changed=changed / total if total else None,
                    cer=cer(normalize(reference), normalize(source)))

    def timing(rows):
        return dict(lines=len(rows),
                    first_s=percentiles([r.span + (r.updates[0][0] - r.last_voice) for r in rows]),
                    final_s=percentiles([r.updates[-1][0] - r.last_voice for r in rows]))

    return dict(**timing(lines), over_8s=timing([r for r in lines if r.span > 8]),
                raw=quality(lambda text: text), t2s=quality(convert))


class Track:
    """One VAD and one persistent decoder session. Reset only at segment boundaries."""
    def __init__(self, session, vad, lock, gate, now):
        self.session, self.vad, self.lock = session, vad, lock
        self.gate, self.now = gate, now
        self.boundary = Boundary()
        self.frames = []
        self.lines = []

    def push(self, frame, offset, submitted):
        speech = self.vad.is_speech(frame.tobytes(), RATE)
        if speech:
            if not self.frames:
                self.start = offset
                self.line = Line(0, submitted)
            self.line.span = (offset + BLOCK - self.start) / RATE
            self.line.last_voice = submitted
            samples = frame.astype(np.float32) / 32767.0
            self.frames.append(samples)
            with self.lock:
                self.session.feed(samples)
                self.line.emit(self.session.step(max_decode_tokens=256), self.now)
        if self.boundary.closes(speech):
            # The gate needs a complete segment. Never re-decode earlier audio.
            with self.lock:
                if len(self.frames) * BLOCK >= .3 * RATE and self.gate(np.concatenate(self.frames)):
                    self.session.close()
                    while not self.session.done:
                        self.line.emit(self.session.step(max_decode_tokens=256), self.now)
                    self.line.finish(self.now)
                    if self.line.updates:
                        self.lines.append(self.line)
                self.session.reset()
            self.frames.clear()


def replay(model, inputs, delay_ms, seconds, lock, vad_factory, gate,
           now=time.monotonic, sleep=time.sleep):
    count = int(seconds * RATE)
    if len(inputs) != 2 or any(w.samplerate != RATE or w.channels != 1 or w.format != "WAV"
                               or len(w) < count for w in inputs):
        raise ValueError("Expected two full-length mono 16 kHz WAVs")
    with lock:
        tracks = [Track(model.create_streaming_session(transcription_delay_ms=delay_ms),
                        vad_factory(3), lock, gate, now) for _ in inputs]
    start = now()
    # Identical deadlines for both inputs. A slow decode consumes the next frame's budget.
    for offset in range(0, count + RATE, BLOCK):
        due = start + (offset + BLOCK) / RATE
        sleep(max(0, due - now()))
        frames = []
        for wav in inputs:
            frame = np.zeros(BLOCK, dtype="int16")
            size = min(BLOCK, count - offset)
            if size > 0:
                frame[:size] = wav.read(size, dtype="int16")
            frames.append(frame)
        submitted = now()
        for track, frame in zip(tracks, frames):
            track.push(frame, offset, submitted)
    return [track.lines for track in tracks], now() - start


def run(delay_ms, seconds):
    os.environ.update(HF_HOME=str(HOME), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                      HF_HUB_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_IMPLICIT_TOKEN="1",
                      PYANNOTE_METRICS_ENABLED="0")
    import soundfile as sf
    import torch
    import webrtcvad
    from mlx_audio.stt.utils import load_model
    from opencc import OpenCC
    from transcriber import NPU_LOCK
    import voice_gate

    folder = HOME / "S4"
    if folder.resolve() != folder or not (folder / "model.safetensors").is_file():
        raise FileNotFoundError("Fetch S4 with tools/fetch_screen_model.py first")
    torch.backends.mkldnn.enabled = False
    torch.set_num_threads(4)
    with NPU_LOCK:
        if not voice_gate.is_live():
            raise RuntimeError("Voice gate failed the offline silence test")
        model = load_model(str(folder))
    root = FIXTURES / "conversation"
    with ExitStack() as stack:
        inputs = [stack.enter_context(sf.SoundFile(public_file(root / f"track_{k}.wav")))
                  for k in "AB"]
        tracks, elapsed = replay(model, inputs, delay_ms, seconds, NPU_LOCK, webrtcvad.Vad,
                                 voice_gate.has_speech)
    peak = peak_bytes()
    convert = OpenCC("t2s").convert
    with public_file(root / "turns.tsv").open(encoding="utf8") as f:
        refs = [row for row in csv.DictReader(f, delimiter="\t") if float(row["end_s"]) <= seconds]
    scores = {}
    for key, lines in zip("AB", tracks):
        reference = "".join(row["reference"] for row in refs if row["track"] == key)
        scores[key] = score(lines, reference, convert)
    return dict(delay_ms=delay_ms, duration_s=seconds, elapsed_s=elapsed, peak_bytes=peak,
                tracks=scores)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delay-ms", type=int, choices=(80, 320, 560, 1120), required=True)
    parser.add_argument("--seconds", type=int, default=600)
    args = parser.parse_args()
    if args.seconds <= 0:
        parser.error("--seconds must be positive")
    print(json.dumps(run(args.delay_ms, args.seconds), allow_nan=False))
