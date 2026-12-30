"""One offline ASR screen per fresh process, using 80 published ASCEND clips."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "src")]
from fetch_screen_model import HOME
from prepare_asr_candidate import CANDIDATES

CONVERTED = {"S2": "cohere", "S7": "large", "S8": "small"}


def command(*args):
    return subprocess.check_output(args, text=True, timeout=20)


def swap():
    value = command("sysctl", "-n", "vm.swapusage")
    number, unit = re.search(r'used =\s*([\d.]+)([KMG])', value).groups()
    return float(number) * {'K': 1/1024, 'M': 1, 'G': 1024}[unit]


def peak_bytes():
    report = command("footprint", "-f", "bytes", "--noCategories", str(os.getpid()))
    value = re.search(r"phys_footprint_peak:\s+(\d+)", report)
    if not value:
        raise RuntimeError("No process peak in footprint output")
    return int(value[1])


class ResourceMonitor:
    """Process CPU and footprint, system swap delta and device-wide GPU utilization."""
    def __init__(self):
        self.stop = threading.Event()
        self.samples = []
        self.worker = threading.Thread(target=self.sample, daemon=True)

    def __enter__(self):
        self.before = swap()
        self.start = time.monotonic()
        self.cpu = time.process_time()
        self.worker.start()
        return self

    def sample(self):
        while not self.stop.is_set():
            try:
                text = command("ioreg", "-r", "-c", "AGXAccelerator", "-d", "1")
            except (OSError, subprocess.SubprocessError):
                return
            value = re.search(r'"Device Utilization %"=(\d+)', text)
            if value:
                self.samples.append(int(value[1]))
            self.stop.wait(.5)

    def finish(self):
        elapsed = time.monotonic() - self.start
        cpu = (time.process_time() - self.cpu) / elapsed * 100
        self.stop.set()
        self.worker.join()
        peak = peak_bytes()
        gpu = sum(self.samples) / len(self.samples) if self.samples else None
        return dict(cpu=cpu, gpu=gpu, peak=peak, share16=100 * peak / 2**34,
                    swap=swap() - self.before)

    def __exit__(self, *exc):
        self.stop.set()
        self.worker.join()


def decoder(key, *, installed=None):
    if key == "S1":
        from transcriber import resolve_backend
        _, decode = resolve_backend("mlx-community/whisper-large-v3-turbo")

        def whisper(audio):
            text = decode(audio)
            return text, decode.last_language

        whisper.preview = decode.preview  # Text only, same greedy pass as live capture.
        return whisper

    from mlx_audio.stt.utils import load_model
    directory = CANDIDATES[CONVERTED[key]][0].replace("/", "--") if key in CONVERTED else key
    path = (installed or HOME / directory).resolve(strict=True)
    if installed is None and not path.is_relative_to(HOME):
        raise ValueError("Expected a benchmark-local model")
    model = load_model(str(path))

    def local(audio):
        result = model.generate(audio, language=None)
        return result.text or "", getattr(result, "language", None)
    return local


def screen(key):
    import numpy as np
    from opencc import OpenCC
    import soundfile as sf
    from score_real_fixtures import load_refs, cer
    from transcriber import NPU_LOCK, normalize_language
    from translation import decide, STATUS_PENDING

    rows = load_refs()
    if Counter(row["language"] for row in rows) != {"mixed": 40, "zh": 20, "en": 20}:
        raise ValueError("Expected 40 mixed, 20 Chinese and 20 English ASCEND clips")
    convert = OpenCC("t2s").convert
    scores = {k: [] for k in ("mixed", "zh", "en")}
    languages, normalized = Counter(), Counter()
    times, skipped = [], []
    with ResourceMonitor() as monitor:
        start = time.monotonic()
        with NPU_LOCK:
            infer = decoder(key)
            infer(np.zeros(16000, dtype="float32"))
        load = time.monotonic() - start
        for row in rows:
            audio, sr = sf.read(ROOT / "fixtures/asr" / row["path"], dtype="float32")
            if sr != 16000 or audio.ndim != 1:
                raise ValueError("Expected 16 kHz mono")
            with NPU_LOCK:
                start = time.monotonic()
                text, raw = infer(audio)
                times.append(time.monotonic() - start)
            code = normalize_language(raw, text)
            languages[str(raw)] += 1
            normalized[str(code)] += 1
            expected = row["language"]
            for target in ("zh-CN", "en"):
                if (expected, target) in (("zh", "zh-CN"), ("en", "en")):
                    continue
                status, script = decide(code, row["duration"], text, target, supports_mixed=True)
                if status != STATUS_PENDING:
                    skipped.append([row["path"], target, status, script])
            ref = row["reference"]
            scores[expected].append([cer(ref, text), cer(convert(ref), convert(text))])
        metrics = monitor.finish()
    return dict(model=key, load=load, delay=np.percentile(times, [50, 95]).tolist(),
                languages=languages, normalized=normalized, skipped=skipped,
                cer={k: np.mean(v, axis=0).tolist() for k, v in scores.items()}, **metrics)


def speech_probe():
    locales = json.loads(command("swift", str(ROOT / "tools/speech_locales.swift")))
    missing = [lang for lang in ("en", "zh") if not any(x.startswith(lang) for x in locales)]
    reason = ("Missing installed languages: " + ", ".join(missing) if missing else
              "Single-locale recognition requires a mixed-language routing strategy")
    return dict(model="S6", installed=locales, blocked=reason)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", choices=[f"S{n}" for n in range(1, 10)])
    key = parser.parse_args().candidate
    os.environ.update(HF_HOME=str(HOME), HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                      HF_HUB_DISABLE_IMPLICIT_TOKEN="1")
    result = speech_probe() if key == "S6" else screen(key)
    print(json.dumps(result, allow_nan=False))
    if "blocked" in result:
        sys.exit(1)
