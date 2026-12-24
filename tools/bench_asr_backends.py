"""One fresh process per offline ASR evaluation. No audio hardware."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import resource
import subprocess
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))


def swap():
    value = subprocess.check_output(['sysctl', '-n', 'vm.swapusage'], text=True)
    number, unit = re.search(r'used =\s*([\d.]+)([KMG])', value).groups()
    return float(number) * {'K': 1/1024, 'M': 1, 'G': 1024}[unit]


class Counter:
    turns = 0

    def add_entry(self, *args):
        self.turns += 1


def smoke(wavs, model):
    import transcriber
    import voice_gate
    tracks = [transcriber.Transcriber(None, role, Counter(), model,
              gate=(True, voice_gate.DEFAULT_MODEL_ID, 0.25)) for role in ('A', 'B')]
    try:
        for track in tracks:
            track.start(open_input_stream=False)
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda t, wav: t.feed_wav(str(wav), realtime=False), tracks, wavs))
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            if all(t.audio_queue.empty() and t.inference_queue.empty() for t in tracks):
                time.sleep(2)
                if all(t.inference_queue.empty() for t in tracks):
                    break
            time.sleep(.2)
        else:
            raise TimeoutError("Queues did not drain")
    finally:
        for track in tracks:
            track.stop()
    counts = [t.buffer.turns for t in tracks]
    if not min(counts) or not voice_gate.is_live():
        raise RuntimeError("Dual-track smoke or gate failed")
    return counts


def run(args):
    before = swap()
    import mlx.core as mx
    import numpy as np
    import soundfile as sf
    import torch
    from opencc import OpenCC
    import transcriber
    import voice_gate
    import score_real_fixtures as score
    from probe_nonspeech_real import segments_for
    torch.backends.mkldnn.enabled = False
    if not voice_gate.is_live():
        raise RuntimeError("Inactive voice gate")
    if args.backend == 'mlx-audio':
        from mlx_audio.stt.utils import load_model
        path = Path(args.model).resolve(strict=True)
        if not path.is_relative_to(args.hf_home.resolve()):
            raise ValueError("Expected benchmark-local conversion")
        with transcriber.NPU_LOCK:
            candidate = load_model(str(path))

        def decode(x):
            return candidate.generate(x, language=None).text
    else:
        kind, decode = transcriber.resolve_backend(args.model)
        if args.backend not in ('registered', kind):
            raise ValueError(f"Expected {kind}")

    rows = [] if args.probe_only else score.load_refs()
    if not args.probe_only and len(rows) != 80:
        raise ValueError("Expected 80 ASCEND clips")
    scores = {key: [] for key in ('mixed', 'zh', 'en')}
    timings, texts = [], []
    for row in rows:
        samples, sr = sf.read(ROOT / 'fixtures/asr' / row['path'], dtype='float32')
        assert sr == 16000
        with transcriber.NPU_LOCK:
            start = time.perf_counter()
            text = decode(samples)
            timings.append((time.perf_counter()-start)*1000)
        texts.append(text)
        scores[row['language']].append(score.cer(row['reference'], text))
    han = ''.join(re.findall(r'[\u3400-\u9fff]', ''.join(texts)))
    result = dict(model=args.model)
    if rows:
        result.update(cer={k: float(np.mean(v)) for k,v in scores.items()},
                  latency_ms=np.percentile(timings, [50,95]).tolist(), han=len(han))
    for key, mode in ([] if args.probe_only else [('traditional','t2s'), ('simplified','s2t')]):
        converter = OpenCC(mode)
        result[key] = sum(converter.convert(c) != c for c in han) / max(len(han), 1)
    errors = total = passed = 0
    for label, audio in segments_for('nonspeech_real'):
        if not Path(label.split('#')[0]).name.startswith(('1-', 'loop_', 'room_')):
            continue
        total += 1
        if voice_gate.has_speech(audio):
            passed += 1
            with transcriber.NPU_LOCK:
                errors += int(bool(decode(audio)))
    if not total:
        raise ValueError("Missing background fixtures")
    result.update(backgrounds=total, gate_passed=passed, hallucinations=errors)
    print(json.dumps(result), flush=True)
    if args.probe_only:
        return
    wavs = []
    for track in ('A', 'B'):
        source = ROOT / 'fixtures/asr/conversation' / f'track_{track}.wav'
        samples, sr = sf.read(source, frames=180*16000, dtype='int16')
        assert sr == 16000 and len(samples) == 180*sr
        wav = args.hf_home / f'smoke_{track}.wav'
        sf.write(wav, samples, sr)
        wavs.append(wav)
    with patch.object(transcriber, 'resolve_backend', return_value=(args.backend, decode)):
        result['turns'] = smoke(wavs, args.model)
    result.update(mlx_mib=mx.get_peak_memory()/2**20,
                  rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/2**20,
                  swap_delta_mib=swap()-before)
    print(json.dumps(result))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hf-home', type=Path, default=ROOT/'.hf_cache-bench')
    parser.add_argument('--backend', default='registered')
    parser.add_argument('--model', default='mlx-community/whisper-large-v3-turbo')
    parser.add_argument('--probe-only', action='store_true')
    options = parser.parse_args()
    os.environ.update(HF_HOME=str(options.hf_home.resolve()), HF_HUB_OFFLINE='1',
                      HF_HUB_DISABLE_TELEMETRY='1', PYANNOTE_METRICS_ENABLED='0')
    run(options)
