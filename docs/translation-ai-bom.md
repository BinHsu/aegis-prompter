# Local translation bill of materials

These provisional entries require an explicit choice each meeting and
**Translate this meeting**. The default is Off. Installation alone never
enables translation. All output is labelled **Machine translation — unverified**.
Follow [local pair setup](local-pair-setup.md) and [ADR 0018](decisions/0018-swappable-model-provenance-and-opt-in.md).

| ID and source | Maker, country, licence | Acquisition and format | Peak footprint on 48 GiB / swap change | Status |
| --- | --- | --- | --- | --- |
| [T1 Apple Translation](https://developer.apple.com/documentation/translation/translationsession) | Apple, USA, macOS licence | Built into macOS 26 or newer. OS-managed language assets, version and quantization undisclosed. No Hub token. Install English and Simplified Chinese once, plus Traditional Chinese for that target. | 33,096,856 bytes / 0 MiB, including 6,111,808 bytes for the helper, excluding OS services | not yet confirmed on 16 GB |
| [T2 Gemma 4 E2B](https://huggingface.co/google/gemma-4-E2B-it-qat-q4_0-gguf/tree/675cff42a74c774d6cb76f76d8eacb49b48c9b93) | Google, USA, Apache-2.0 | Public, ungated, no token. Google QAT Q4_0 GGUF, `gemma-4-E2B_q4_0-it.gguf`. Preserve applicable licence and notices if redistributed. | 1,678,299,336 bytes / 0 MiB | not yet confirmed on 16 GB |
| [T6 Hy-MT2 1.8B](https://huggingface.co/tencent/Hy-MT2-1.8B-GGUF/tree/6c541cd9ceb0f6ae60efb2c29fb597a498203db1) | Tencent, **China**, Apache-2.0 | Public, ungated, no token. Publisher Q4_K_M GGUF, `Hy-MT2-1.8B-Q4_K_M.gguf`. Preserve applicable licence and notices if redistributed. | 1,121,863,912 bytes / 0 MiB | not yet confirmed on 16 GB |

## Pair exclusions

S2 with T2 exceeded the 7 GB budget in both directions. Paced replay
measured 7,131,570,144 bytes for Simplified Chinese and 7,156,768,784 bytes
for English. Both components remain available separately. The installer,
preflight and session start refuse this combination. The app never chooses
an alternative automatically.

## Implementation and verification

- T1 compiles the [Swift helper](../tools/apple_translation.swift), source
  SHA-256 `8012f98bf10cc3487a5e76b7185d7f03b4d908c026088c8357daaba7e0ec4515`.
  The installed-source API checks language availability before use. The
  helper never asks the OS to download languages. It takes no glossary.
  Language assets follow the host OS and cannot be pinned independently.
- GGUF entries load only the installed file with the CPU-only
  [llama-cpp-python 0.3.38](https://pypi.org/project/llama-cpp-python/0.3.38/)
  loader and the same instruction as the [screen](../tools/bench_translation.py).
  Both adapters check local file inventories at load. No backend accepts an
  endpoint or substitutes another model. No weights ship with Aegis.
- The [offline screen](translation-screen.md) used the 40 authored meeting
  turns and five glossary turns on an M4 Pro with 48 GiB. The meaning
  column records review of the outputs. Glossary matches count occurrences
  and are scored separately. Delays include complete output for all 45 turns.
  CPU measures the driver and GPU is system-wide. Host services and a
  concurrent video call are outside this screen.

| ID | Meaning preserved | Glossary hits | Load s | p50 / p95 ms | CPU / GPU % | Share of 16 GiB |
| --- | --- | --- | --- | --- | --- | --- |
| T1 | 35/40 | unsupported | 0.36 | 240 / 317 | 0.33 / 10.57 | 0.19% |
| T2 | 37/40 | 5/5 | 0.50 | 194 / 401 | 603.38 / 5.17 | 9.77% |
| T6 | 37/40 | 5/5 | 0.93 | 165 / 273 | 681.90 / 4.25 | 6.53% |

T6 matched T2 on reviewed meaning and glossary hits while reducing the
peak footprint by 0.56 GB and median completion time by 29 ms. The menu
shows its China origin and requires explicit selection every meeting.

## Historical V116 screen

These earlier experiments predated provisional admission. The legacy
measurements below cover 26 turns. The current driver also includes the
40 meeting turns, so the old result counts apply only to the earlier set.
See the current entries above for admission status and pinned artifacts.

| Source | Origin and terms | Artifact and runtime | Decision |
|---|---|---|---|
| [Hy-MT2 CPU](https://huggingface.co/tencent/Hy-MT2-1.8B-GGUF/tree/6c541cd9ceb0f6ae60efb2c29fb597a498203db1) | Tencent, China, Apache-2.0, public | Publisher Q4_K_M, [llama-cpp-python 0.3.38](https://pypi.org/project/llama-cpp-python/0.3.38/), MIT, four CPU threads, GPU offload unsupported | Opt-in only after review. The card lists zh-Hant. Prompt wording changed script output. |
| [Hy-MT2 MLX](https://huggingface.co/tencent/Hy-MT2-1.8B/tree/2518b5470cae9c6752518a7b2d2cdbebcde2e622) | Tencent, China, Apache-2.0, public | Local 4-bit conversion via [MLX LM](https://github.com/ml-explore/mlx-lm), Apple, USA, MIT. Token generation serialized under NPU_LOCK. | Experimental only |
| [OPUS EN-ZH](https://huggingface.co/Helsinki-NLP/opus-mt-en-zh/tree/68e1208cb5c05563fa24b83785b660c65ba7b047), [ZH-EN](https://huggingface.co/Helsinki-NLP/opus-mt-zh-en/tree/badebd2bdd4cdfde141a969df82a0f2c4e3b1dfe) | Helsinki-NLP, Finland, Apache-2.0 and CC BY 4.0 respectively, public | SFconvertbot safetensors revisions, [Transformers](https://github.com/huggingface/transformers) Marian CPU, unquantized, greedy | Single-source baseline. PyTorch rejected the legacy binaries under weights-only loading. No glossary interface. |
| [TranslateGemma](https://huggingface.co/google/translategemma-4b-it/tree/10042cb0e6e7fdce748996a71dc3dc432a4e0c89) | Google, USA, Gemma terms and gated access | GATED/SKIPPED. Anonymous config request returned HTTP 401. No verified terms acceptance or authorized gated access. | No weights downloaded or measurements |

### Historical procedure

Use the app's isolated Python 3.12 environment with pyarrow, soundfile, opencc-python-reimplemented
0.1.7, sentencepiece, sacremoses, Transformers 5.27.1, MLX LM 0.32.2 and the CPU-only
llama-cpp-python build described in V115. The 0.3.38 source archive SHA-256 was
`0570c9736b5e2a239b651da18687238eeba7fc2369dcdfd8cbb009dc1321e23f`.
Disable both forced Metal flags at lines 129–130 in the disposable source tree
before building with GGML_METAL and GGML_METAL_EMBED_LIBRARY off. The CPU driver
also checks llama_supports_gpu_offload() before use.

Run from the repo root. The explicit fetch step populates a separate cache only.
Anonymous downloads include both experimental Tencent backends. Skip setup if those
models are outside the operator's permitted evaluation scope.

```sh
export HF_HOME="$PWD/.hf_cache-bench" HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_IMPLICIT_TOKEN=1
python tools/fetch_translation_models.py
export HF_HUB_OFFLINE=1
python tools/bench_translation.py --hf-home "$HF_HOME" --backend opus
python tools/bench_translation.py --hf-home "$HF_HOME" --backend cpu
python -m mlx_lm convert --hf-path "$HF_HOME/Hy-MT2-1.8B" --mlx-path "$HF_HOME/hy-4bit" -q --q-bits 4
python tools/bench_translation.py --hf-home "$HF_HOME" --backend mlx
```

Each invocation warms Whisper turbo and probes the live neural gate on silence.
MKLDNN is disabled to avoid a CPU primitive error on this host. The control and
paired runs feed the same 45 seconds of ASCEND track A without audio devices.
Translation starts on the first decode and repeats the first test case after
the suite to maintain contention. Ratios compare corresponding segment latencies
including lock waits. Stop at a median ratio of 2 or a sampled swap increase of
4096 MiB. Solo means idle, resident ASR. RSS includes control warm-up and is the
process high-water mark. MLX peaks reset by arm. OPUS emits one complete string.

### Interpretation

Five of 26 turns must be skipped. String checks on the other 21 include nine
mixed turns. They are diagnostic. The CPU model's valid synonyms for train and
Friday missed two literal checks. On the other hand, "Extend the meeting from
Monday to Wednesday" passed while possibly changing postponement into duration.
"We did not approve the contract." retained negation. OPUS returned only the
deployment verb for a mixed prohibition, losing the negation. Its English-source
model also repeated slashes on the mixed budget case. The final prompt specifies
Taiwan and zh-Hant. Earlier CPU prompts produced Simplified characters or left
Friday untranslated. Character share counts only Han characters distinguishable by
OpenCC single-character conversion. No output was rewritten.

MLX LM reported unrecognized dynamic RoPE parameters during conversion and load.
The MLX version used "Move the meeting from Monday to Wednesday" but mixed one
Simplified character into a Traditional prohibition. The paired tail latency also
exceeded 1.9 seconds. TranslateGemma has no measured row.

### Measurements on 48 GiB

| Model / mode | TTFT p50/95 ms | Total p50/95 ms | MLX / RSS peak MiB | Swap Δ MiB | ASR p50/95 ms | Paired / control p50/95 |
|---|---|---|---|---|---|---|
| Hy CPU solo | 63 / 156 | 191 / 326 | 0 / 4370 | 0 | 917 / 945 control | — |
| Hy CPU paired | 76 / 219 | 231 / 468 | 2347 / 4404 | 0 | 918 / 937 | 1.00 / 1.02 |
| Hy MLX solo | 52 / 71 | 102 / 185 | 2817 / 3420 | 0 | 906 / 916 control | — |
| Hy MLX paired | 53 / 964 | 118 / 1909 | 3322 / 3420 | 0 | 984 / 1073 | 1.09 / 1.18 |
| OPUS solo | 32 / 57 | 32 / 57 | 0 / 2945 | 0 | 914 / 938 control | — |
| OPUS paired | 39 / 61 | 39 / 61 | 2347 / 2976 | 0 | 919 / 931 | 1.00 / 1.02 |

| Both modes | Literal checks | Mixed | Glossary occurrences | Absent term inserted | Traditional among distinguishing characters |
|---|---|---|---|---|---|
| Hy CPU | 19/21 | 8/9 | 5/5 | 0/1 | 51/51 |
| Hy MLX | 19/21 | 8/9 | 5/5 | 0/1 | 49/50 |
| OPUS | 8/21 | 4/9 | 0/5 | 0/1 | 0/35 |
