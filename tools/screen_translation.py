"""Screen one installed translation candidate offline. Review meaning from the output rows."""
import argparse
from collections import Counter
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from screen_speech import ResourceMonitor, command
from fetch_screen_model import HOME, SOURCES
from bench_translation import prompt


def fixtures(convert):
    base = ROOT / "fixtures/translation"
    for name in ("meeting_turns", "glossary_cases"):
        for line in (base / (name + ".jsonl")).read_text(encoding="utf8").splitlines():
            row = json.loads(line)
            if row["target"] == "zh-TW":
                row["target"] = "zh-CN"
                for key in ("expected", "forbidden"):
                    row[key] = [convert(term) for term in row[key]]
                row["glossary"] = [[src, convert(dst)] for src, dst in row["glossary"]]
            yield row


class Apple:
    """One native helper with two installed sessions serving the entire run."""
    def __init__(self, stack, helper=None):
        self.process = subprocess.Popen([str(helper or HOME / "apple_translation")], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, text=True, encoding="utf8")
        stack.callback(self.close)
        if self.read().get("status") != "ready":
            raise RuntimeError("Apple helper did not initialize")

    def read(self):
        if not select.select([self.process.stdout], [], [], 60)[0]:
            raise TimeoutError("Apple helper did not respond")
        data = self.process.stdout.readline()
        if not data:
            raise RuntimeError("Apple helper closed output")
        response = json.loads(data)
        if "error" in response:
            raise RuntimeError(response["error"])
        return response

    def __call__(self, row):
        request = dict(text=row["text"], target=row["target"])
        self.process.stdin.write(json.dumps(request) + "\n")
        self.process.stdin.flush()
        return self.read()["text"]

    def peak(self):
        output = command("footprint", "-f", "bytes", "--noCategories", str(self.process.pid))
        match = re.search(r"phys_footprint_peak:\s+(\d+)", output)
        if not match:
            raise RuntimeError("Missing Apple helper footprint")
        return int(match[1])

    def close(self):
        self.process.stdin.close()
        self.process.wait(timeout=10)
        self.process.stdout.close()


def seq2seq(model, row):
    """MADLAD uses an encoder and target prefix, not an instruction chat template."""
    import llama_cpp as ll

    if not ll.llama_model_has_encoder(model.model) or not ll.llama_model_has_decoder(model.model):
        raise RuntimeError("MADLAD needs llama.cpp encoder-decoder support")
    prefix = "<2zh>" if row["target"] == "zh-CN" else "<2en>"
    source = model.tokenize(f"{prefix} {row['text']}".encode(), add_bos=False, special=True)
    if not source or len(source) > 512:
        raise ValueError("Unexpected encoder length")
    memory = ll.llama_get_memory(model.ctx)
    if memory:
        ll.llama_memory_clear(memory, True)
    inputs = (ll.llama_token * len(source))(*source)
    if ll.llama_encode(model.ctx, ll.llama_batch_get_one(inputs, len(source))) != 0:
        raise RuntimeError("MADLAD encoder failed")
    token = ll.llama_model_decoder_start_token(model.model)
    if token < 0:
        token = model.token_bos()
    if token < 0:
        raise RuntimeError("No decoder start token")
    vocab = ll.llama_model_get_vocab(model.model)
    sampler = ll.llama_sampler_init_greedy()
    output = []
    try:
        for _ in range(96):
            current = (ll.llama_token * 1)(token)
            if ll.llama_decode(model.ctx, ll.llama_batch_get_one(current, 1)) != 0:
                raise RuntimeError("MADLAD decoder failed")
            token = ll.llama_sampler_sample(sampler, model.ctx, -1)
            if ll.llama_vocab_is_eog(vocab, token):
                break
            output.append(token)
    finally:
        ll.llama_sampler_free(sampler)
    return model.detokenize(output).decode("utf8", errors="replace")


def load(key, stack, *, installed=None):
    if key == "T1":
        return Apple(stack, installed)
    folder = installed or HOME / key
    if key == "T6" and installed is None and not folder.exists():
        folder = HOME / "Hy-MT2-1.8B-GGUF"
    path = (folder / SOURCES[key][2]).resolve(strict=True)
    if not path.is_relative_to(installed or HOME):
        raise ValueError("Expected a benchmark-local artifact")
    if key == "T8":
        from mlx_lm import generate, load as load_mlx
        from transcriber import NPU_LOCK
        with NPU_LOCK:
            model, tokenizer = load_mlx(str(folder))

        def translate(row):
            text = tokenizer.apply_chat_template([{"role": "user", "content": prompt(row)}],
                                                 tokenize=False, add_generation_prompt=True,
                                                 enable_thinking=False)
            with NPU_LOCK:
                return generate(model, tokenizer, prompt=text, max_tokens=96, verbose=False)
        return translate

    from llama_cpp import Llama, llama_supports_gpu_offload
    if llama_supports_gpu_offload():
        raise RuntimeError("Expected a CPU-only llama.cpp build")
    model = Llama(model_path=str(path), n_gpu_layers=0, n_threads=4, n_ctx=1024,
                  verbose=False, seed=7)
    stack.callback(model.close)
    if key == "T5":
        return lambda row: seq2seq(model, row)

    def chat(row):
        result = model.create_chat_completion(messages=[{"role": "user", "content": prompt(row)}],
                                              temperature=0, max_tokens=96)
        return result["choices"][0]["message"]["content"] or ""
    return chat


def evaluate(rows, translate, glossary):
    import translation as tr
    outputs, times = [], []
    totals = {}
    hits = possible = inserted = absent = 0
    for row in rows:
        start = time.monotonic()
        answer = translate(row).strip()
        elapsed = time.monotonic() - start
        times.append(elapsed)
        folded = answer.casefold()
        missing = [term for term, n in Counter(row["expected"]).items()
                   if folded.count(term.casefold()) < n]
        forbidden = [term for term in row["forbidden"] if term.casefold() in folded]
        group = ("glossary" if row["glossary"] else
                 "mixed" if tr.script_class(row["text"]) == tr.SCRIPT_MIXED else row["target"])
        if group != "glossary" or glossary:
            passed = bool(answer) and not missing and not forbidden
            counts = totals.setdefault(group, [0, 0])
            counts[0] += int(passed)
            counts[1] += 1
        if glossary:
            for src, dst in row["glossary"]:
                if dst in row["expected"]:
                    n = row["text"].count(src)
                    possible += n
                    hits += min(n, answer.count(dst))
                elif src not in row["text"]:
                    absent += 1
                    inserted += int(dst in answer)
        outputs.append(dict(id=row["id"], source=row["text"], reference=row.get("reference"),
                            target=row["target"], text=answer, seconds=elapsed,
                            missing=missing, forbidden=forbidden, group=group))
    return dict(outputs=outputs, checks=totals, glossary=[hits, possible] if glossary else None,
                false_insertions=[inserted, absent] if glossary else None), times


def screen(key):
    import numpy as np
    from opencc import OpenCC

    rows = list(fixtures(OpenCC("t2s").convert))
    with ExitStack() as stack, ResourceMonitor() as monitor:
        start = time.monotonic()
        translate = load(key, stack)
        load_s = time.monotonic() - start
        report, times = evaluate(rows, translate, key not in ("T1", "T5"))
        metrics = monitor.finish()
        helper = translate.peak() if key == "T1" else 0
        metrics["driver_peak"] = metrics["peak"]
        metrics["helper_peak"] = helper
        metrics["peak"] += helper
        metrics["share16"] = 100 * metrics["peak"] / 2**34
    return dict(model=key, load=load_s, delay=np.percentile(times, [50, 95]).tolist(),
                **metrics, **report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", choices=[f"T{n}" for n in range(1, 9)])
    args = parser.parse_args()
    os.environ.update(HF_HOME=str(HOME), HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                      HF_HUB_DISABLE_IMPLICIT_TOKEN="1", TRANSFORMERS_OFFLINE="1")
    print(json.dumps(screen(args.candidate), ensure_ascii=False, allow_nan=False))
