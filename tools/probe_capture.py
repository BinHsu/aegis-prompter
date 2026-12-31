"""Compare simultaneous HAL and PortAudio delivery during identical local playback."""

import argparse
import ctypes as c
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
MODES = ("idle", "app-only", "inference")


def timeline(rows, rate, names):
    """Compare first-frame timestamps with frames preceding the final block."""
    if len(rows) < 2 or rate <= 0 or any(row[-1] <= 0 for row in rows):
        raise ValueError("Missing callbacks, invalid native timestamps or empty buffers")
    frames = sum(row[-1] for row in rows)
    expected = (frames - rows[-1][-1]) / rate
    result = dict(callbacks=len(rows), frames=int(frames), rate=rate,
                  delivered_s=round(frames / rate, 6))
    for i, name in enumerate(names):
        span = rows[-1][i] - rows[0][i]
        if not all(math.isfinite(row[i]) for row in rows):
            raise ValueError(f"Invalid {name} clock")
        jumps = [b[i] - a[i] - a[-1] / rate for a, b in zip(rows, rows[1:])]
        result[name] = dict(span_s=round(span, 6), deficit_s=round(span - expected, 6),
                            forward_over_5ms=sum(j > .005 for j in jumps),
                            backward_over_5ms=sum(j < -.005 for j in jumps),
                            max_late_ms=round(max(0, max(jumps)) * 1000, 3))
    return result


def compare(native, rate, callbacks, start, end):
    # Both readers use mach_absolute_time at entry. ADC and sample epochs differ.
    hal = [(arrival, sample / rate, host, frames)
           for arrival, sample, host, frames in native if start <= arrival < end]
    pa = [row for row in callbacks if start <= row[0] < end]
    return dict(playback_s=round(end - start, 6),
                native=timeline(hal, rate, ("arrival", "sample", "host")),
                portaudio=timeline([(t, adc, n) for t, adc, n, _, _ in pa],
                                   16000, ("arrival", "adc")),
                flagged_callbacks=sum(bool(flags) for _, _, _, flags, _ in pa),
                input_overflows=sum(overflow for _, _, _, _, overflow in pa))


def pipeline(mode, index, record, calls, now=time.monotonic):
    import transcriber as tr

    if mode == "idle":
        return tr.sd.InputStream(device=index, samplerate=16000, channels=1,
                                 blocksize=480, dtype="float32", callback=record)
    if mode == "app-only":
        with patch.object(tr, "resolve_backend", return_value=("disabled", lambda audio: "")):
            worker = tr.Transcriber(index, "Participant", None)
    else:
        worker = tr.Transcriber(index, "Participant", None)
        decode = worker._transcribe

        def measured(audio):
            # Called under the worker's NPU_LOCK. Discard all transcript text.
            before = now()
            decode(audio)
            calls.append((before, now()))
            return ""

        worker._transcribe = measured
    forward = worker._audio_callback

    def callback(*args):
        record(*args)
        forward(*args)

    worker._audio_callback = callback
    return worker


def measure(mode, library, info, clip, directory):
    from transcriber import Transcriber

    index, _ = Transcriber.find_device_index([info["device_name"]], fallback_to_default=False)
    if index is None:
        raise RuntimeError("Published tap missing")
    callbacks, calls = [], []
    now = library.clock_now
    now.restype = c.c_double

    def record(data, frames, timing, status):
        callbacks.append((now(), timing.inputBufferAdcTime, frames,
                          bool(status), status.input_overflow))

    worker = pipeline(mode, index, record, calls, now)
    rate = c.c_double()
    error = library.begin_clock(info["device_uid"].encode(), c.byref(rate))
    if error:
        raise RuntimeError(f"Cannot start native reader (OSStatus {error})")
    ticks = c.POINTER(c.c_double * 4)()
    try:
        if mode == "idle":
            worker.start()
        else:
            worker.start(archive_path=str(directory / f"{mode}.wav"))
            if worker.archive is None:
                raise RuntimeError("Temporary archive unavailable")
        time.sleep(.5)
        start = now()
        subprocess.run(["/usr/bin/afplay", str(clip)], check=True)
        end = now()
    finally:
        count = library.end_clock(c.byref(ticks))
        try:
            worker.stop()
        finally:
            if mode == "idle":
                worker.close()
    if count < 0:
        raise RuntimeError("Native trace exceeded capacity or reader failed to stop")
    result = compare(ticks[:count], rate.value, callbacks, start, end)
    overlap = [min(b, end) - max(a, start) for a, b in calls if b > start and a < end]
    result.update(mode=mode, inference_calls=len(overlap), inference_s=round(sum(overlap), 3))
    if mode != "idle":
        result.update(writer_drops=worker.archive.dropped_blocks,
                      writer_error=bool(worker.archive.error),
                      archive_including_preroll_s=round(worker.archive.duration_s, 3))
    print(json.dumps(result), flush=True)
    if mode == "inference" and not overlap:
        raise RuntimeError("No successful live inference. Check permissions, cache and speech clip.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clip", type=Path, help="Local public speech clip, played aloud once per mode")
    parser.add_argument("--mode", choices=("all", *MODES), default="all")
    args = parser.parse_args()
    if not args.clip.is_file():
        parser.error("Supply a local speech recording")
    os.environ["HF_HUB_OFFLINE"] = "1"
    sys.path.insert(0, str(ROOT / "src"))
    from system_audio import SystemAudioTap

    with tempfile.TemporaryDirectory(prefix="aegis-probe-") as temp:
        # TMPDIR may point into the checkout. Never record system audio there.
        directory = Path(temp).resolve(strict=True)
        if directory.is_relative_to(ROOT):
            raise RuntimeError("Set TMPDIR to a location outside the checkout")
        binary = directory / "clock.dylib"
        subprocess.run(["clang", "-dynamiclib", "-framework", "CoreAudio", "-framework",
                        "CoreFoundation", str(ROOT / "tools/capture_clock.c"), "-o", str(binary)],
                       check=True)
        # Keep the GIL for the tiny clock read at Python callback entry.
        library = c.PyDLL(str(binary))
        tap = SystemAudioTap()
        try:
            info = tap.start()
            for mode in MODES if args.mode == "all" else [args.mode]:
                print(f"Starting {mode}", file=sys.stderr, flush=True)
                measure(mode, library, info, args.clip.resolve(), directory)
        finally:
            tap.stop()


if __name__ == "__main__":
    main()
