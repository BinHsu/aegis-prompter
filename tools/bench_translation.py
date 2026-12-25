"""Run one offline subtitle candidate per process against public, authored turns."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import logging
import os
from pathlib import Path
import re
import resource
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def swap():
    output = subprocess.check_output(["sysctl", "-n", "vm.swapusage"], text=True)
    n, unit = re.search(r"used =\s*([\d.]+)([KMG])", output).groups()
    return float(n) * {"K": 1/1024, "M": 1, "G": 1024}[unit]


def prompt(row):
    terms = [f"{src} translates to {dst}" for src, dst in row["glossary"]]
    prefix = "Reference the following translations:\n" + "\n".join(terms) + "\n\n" if terms else ""
    lang = {"zh-TW": "Traditional Chinese (Taiwan, zh-Hant, traditional characters only)",
            "zh-CN": "Simplified Chinese (zh-CN, simplified characters only)",
            "en": "English"}[row["target"]]
    return (prefix + f"Translate every word of the following multilingual text into {lang}. "
            "Only output the translation without explanation:\n\n" + row["text"])


def load(home, candidate):
    if candidate == "opus":
        from transformers import MarianMTModel, MarianTokenizer
        pairs = {}
        for target, direction in (("en", "zh-en"), ("zh-TW", "en-zh")):
            path = home / ("opus-mt-" + direction)
            pairs[target] = (MarianTokenizer.from_pretrained(path, local_files_only=True),
                             MarianMTModel.from_pretrained(path, local_files_only=True).eval())

        pairs["zh-CN"] = pairs["zh-TW"]

        def translate(row):
            tokenizer, model = pairs[row["target"]]
            inputs = tokenizer(row["text"], return_tensors="pt")
            ids = model.generate(**inputs, max_new_tokens=96, num_beams=1)
            yield tokenizer.decode(ids[0], skip_special_tokens=True)

    elif candidate == "cpu":
        from llama_cpp import Llama, llama_supports_gpu_offload
        if llama_supports_gpu_offload():
            raise RuntimeError("Use a CPU-only llama.cpp build")
        path = home / "Hy-MT2-1.8B-GGUF/Hy-MT2-1.8B-Q4_K_M.gguf"
        model = Llama(model_path=str(path), n_gpu_layers=0, n_threads=4, n_ctx=1024,
                      verbose=False, seed=7)

        def translate(row):
            stream = model.create_chat_completion(messages=[{"role": "user", "content": prompt(row)}],
                                                  temperature=0, max_tokens=96, stream=True)
            for item in stream:
                yield item["choices"][0]["delta"].get("content") or ""
        translate.close = model.close
    else:
        from mlx_lm import load as load_mlx, stream_generate
        from transcriber import NPU_LOCK
        with NPU_LOCK:
            model, tokenizer = load_mlx(str(home / "hy-4bit"))

        def translate(row):
            ids = tokenizer.apply_chat_template([{"role": "user", "content": prompt(row)}],
                                                add_generation_prompt=True, tokenize=False)
            stream = stream_generate(model, tokenizer, prompt=ids, max_tokens=96)
            while True:
                with NPU_LOCK:
                    delta = next(stream, None)
                if delta is None:
                    return
                yield delta.text
    return translate


def percentile(values):
    import numpy as np
    return np.percentile(values, [50, 95]).round(2).tolist()


def evaluate(rows, translate, guard):
    import translation as t
    from opencc import OpenCC
    variants = OpenCC("t2s"), OpenCC("s2t")
    first, elapsed, outputs = [], [], {}
    hits = present = inserted = absent = 0
    traditional = simplified = 0
    for row in rows:
        guard()
        text = row["text"]
        code = "en" if t.script_class(text) == t.SCRIPT_LATIN else "zh"
        status, script = t.decide(code, row["duration_s"], text, row["target"], supports_mixed=True)
        if (status != t.STATUS_PENDING) != row["skip"]:
            raise ValueError("Unexpected gate decision on " + row["id"])
        if row["skip"]:
            continue
        start = time.perf_counter()
        chunks = []
        for chunk in translate(row):
            if chunk:
                if not chunks:
                    first.append((time.perf_counter()-start)*1000)
                chunks.append(chunk)
        elapsed.append((time.perf_counter()-start)*1000)
        answer = "".join(chunks).strip()
        folded = answer.casefold()
        ok = bool(answer) and all(folded.count(term) >= count for term, count in
                                  Counter(x.casefold() for x in row["expected"]).items())
        ok = ok and not any(x.casefold() in folded for x in row["forbidden"])
        outputs[row["id"]] = dict(text=answer, ok=ok, script=script)
        for src, dst in row["glossary"]:
            if src in text:
                if dst in row["expected"]:
                    present += text.count(src)
                    hits += min(answer.count(dst), text.count(src))
            else:
                absent += 1
                inserted += int(dst in answer)
        if row["target"] in ("zh-TW", "zh-CN"):
            for ch in re.findall(r"[\u3400-\u9fff]", answer):
                traditional += int(variants[0].convert(ch) != ch)
                simplified += int(variants[1].convert(ch) != ch)
    mixed = [v for v in outputs.values() if v["script"] == t.SCRIPT_MIXED]
    return dict(ttft_ms=percentile(first) if first else None, total_ms=percentile(elapsed),
                translated=len(outputs), passed=sum(v["ok"] for v in outputs.values()),
                mixed=[sum(v["ok"] for v in mixed), len(mixed)], glossary=[hits, present],
                false_insertions=[inserted, absent], script_counts=[traditional, simplified],
                outputs=outputs)


class Timing(logging.Handler):
    def __init__(self):
        super().__init__()
        self.values = []
        self.error = False

    def emit(self, record):
        match = re.search(r"queue [\d.]+ms, inference ([\d.]+)ms", record.getMessage())
        if match:
            self.values.append(float(match[1]))
        if record.levelno >= logging.ERROR or "dropping frame" in record.getMessage():
            self.error = True


def replay(wav, ready, guard):
    import transcriber as t
    import voice_gate
    if not voice_gate.is_live():
        raise RuntimeError("Inactive voice gate")
    sink = type("Sink", (), {"add_entry": lambda *args: None})()
    track = t.Transcriber(None, "Bench", sink, gate=(True, voice_gate.DEFAULT_MODEL_ID, .25))
    timing = Timing()
    t.logger.setLevel(logging.INFO)
    t.logger.addHandler(timing)
    try:
        track.start(open_input_stream=False)
        decode = track._transcribe

        def signal(audio):
            ready.set()
            return decode(audio)

        track._transcribe = signal
        track.feed_wav(str(wav), realtime=False)
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            guard()
            if track.audio_queue.empty() and track.inference_queue.empty():
                time.sleep(1)
                if track.inference_queue.empty():
                    break
            time.sleep(.1)
        else:
            raise TimeoutError("ASR drain")
    finally:
        track.stop()
        t.logger.removeHandler(timing)
    if timing.error or not timing.values or not voice_gate.is_live():
        raise RuntimeError("Incomplete paired ASR")
    return timing.values


def run(home, candidate):
    before = swap()
    import torch
    torch.set_num_threads(4)
    torch.backends.mkldnn.enabled = False
    peak = [before]

    def guard():
        peak[0] = max(peak[0], swap())
        if peak[0] - before >= 4096:
            raise RuntimeError("4 GiB swap limit")

    rows = [json.loads(line) for file in sorted((ROOT/"fixtures/translation").glob("*.jsonl"))
            for line in file.read_text().splitlines() if line]
    wav = home / "translation.wav"
    if not rows or not wav.is_file():
        raise ValueError("Missing fixtures")
    control = replay(wav, threading.Event(), guard)
    translate = load(home, candidate)
    guard()
    try:
        measure(rows, translate, guard, wav, control, peak, before, candidate)
    finally:
        if hasattr(translate, "close"):
            translate.close()


def measure(rows, translate, guard, wav, control, peak, before, candidate):
    import mlx.core as mx
    for mode in ("solo", "paired"):
        mx.reset_peak_memory()
        if mode == "solo":
            result = evaluate(rows, translate, guard)
        else:
            ready = threading.Event()
            with ThreadPoolExecutor(1) as pool:
                worker = pool.submit(replay, wav, ready, guard)
                while not ready.wait(.2):
                    if worker.done():
                        worker.result()
                result = evaluate(rows, translate, guard)
                # Keep the engine busy throughout the control-matched ASR slice.
                while not worker.done():
                    guard()
                    list(translate(rows[0]))
                paired = worker.result()
            if len(control) != len(paired):
                raise ValueError("Unmatched ASR segments")
            ratios = [y/x for x,y in zip(control, paired)]
            result.update(asr_ms=percentile(paired), control_ms=percentile(control),
                          ratios=percentile(ratios), segments=len(control))
        guard()
        result.update(mode=mode, backend=candidate, mlx_mib=mx.get_peak_memory()/2**20,
                      rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/2**20,
                      swap_peak_delta_mib=peak[0]-before)
        print(json.dumps(result, ensure_ascii=False), flush=True)
        if mode == "paired" and result["ratios"][0] >= 2:
            raise RuntimeError("ASR median latency limit")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hf-home", type=Path, default=ROOT/".hf_cache-bench")
    parser.add_argument("--backend", choices=["cpu", "opus", "mlx"], default="cpu")
    args = parser.parse_args()
    os.environ.update(HF_HOME=str(args.hf_home.resolve()), HF_HUB_OFFLINE="1",
                      PYANNOTE_METRICS_ENABLED="0", HF_HUB_DISABLE_TELEMETRY="1")
    run(args.hf_home.resolve(), args.backend)
