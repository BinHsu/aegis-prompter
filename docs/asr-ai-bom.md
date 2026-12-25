# Local ASR bill of materials

[ADR 0018](decisions/0018-swappable-model-provenance-and-opt-in.md) separates screening from admission.
Only the shipping Whisper family is enabled. No alternative has a complete approval row.
A benchmark result alone never makes a model available in settings.

| Model and reference revision | Source, license and origin | Access and conversion | Memory and swap | Offline verification |
| --- | --- | --- | --- | --- |
| [Whisper large-v3-turbo](https://huggingface.co/mlx-community/whisper-large-v3-turbo/tree/a4aaeec0636e6fef84abdcbe3544cb2bf7e9f6fb) (default) | [OpenAI](https://github.com/openai/whisper), USA, MIT. [MLX Whisper](https://pypi.org/project/mlx-whisper/), MLX Contributors, MIT | Public, ungated, no token. MLX community conversion, FP16 inference. | [V71](../REQUIREMENTS.md) measured 1543.3 MB active after warm-up. That measurement did not establish the swap delta for this revision. | The app switches the Hub offline before warm-up. The runtime accepts an existing cache and does not attest its bytes or quantization. Both views show UNVERIFIED. |

## Operator procedure

Keep `ASR_OPT_IN=false` for ordinary use. The default model is fetched during setup if
missing. Existing `mlx-community/whisper-*` and `mlx-community/distil-whisper-*` conversions
use the same decoder. An unrecognized id fails before automatic ASR acquisition.

For a future admitted alternative, install its reviewed loader separately and provision
the exact snapshot under the selected storage root's Hugging Face cache. Set
`ASR_MODEL` to the reviewed repository id, type `true` in `ASR_OPT_IN`, save, and restart
Streamlit. Revert both fields and restart to restore Whisper. Alternative snapshots
are resolved with `local_files_only=True`. A cache miss fails startup. There is no cloud
fallback. Check the model label in settings and alongside live output. UNVERIFIED
means the declared source cannot be independently matched to the runtime artifact.
This label never changes admission or enters the source transcript.

## Review procedure

Publish the exact model and loader sources, revision, origin, license, access conditions,
conversion and quantization, 16 GB memory and swap measurements, and offline evidence here.
Add the corresponding reviewed `LocalASR` entry in `src/model_search.py` in the same change.
The registry is intentionally separate from search and benchmark candidates. Only the
lazy `mlx-audio` adapter is supported for alternatives. It shares weights between tracks
and auto-detects language for each VAD chunk. Warm-up and inference use the same NPU lock
as Whisper. No partial transcripts or script conversions are produced.

## Reproduction

Use a disposable Python 3.12 environment with the app dependencies and the following
bench-only additions. Run from the repository root in a fresh shell. Keep the
benchmark cache separate from the operator's model cache. The preparation step
writes pinned main references in this disposable cache for the offline loaders.

```sh
python -m pip install pyarrow soundfile scipy opencc-python-reimplemented==0.1.7
python -m pip install --no-deps mlx-audio==0.6.13
export HF_HOME="$PWD/.hf_cache-bench" HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_IMPLICIT_TOKEN=1
python tools/fetch_nonspeech_fixtures.py
HF_HUB_OFFLINE=1 python tools/bench_asr_backends.py --hf-home "$HF_HOME"
python tools/prepare_asr_candidate.py small --fetch
HF_HUB_OFFLINE=1 python tools/bench_asr_backends.py --backend mlx-audio --model "$HF_HOME/Qwen--Qwen3-ASR-0.6B"
```

Repeat the last pair separately for large, breeze and cohere using the path printed by
the converter. Only the explicit prefetch steps need network access. The converter
is restricted to STT because automatic domain discovery imports unrelated TTS modules.
The experimental loader takes a local directory only. No app setting enables this path.

The [ESC-50 license](https://github.com/karoldvl/ESC-50/blob/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6/LICENSE)
identifies the full collection as CC BY-NC 3.0. We use three SHA-256-checked recordings
from Karol J. Piczak's ESC-10 subset under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/),
resampled to mono 16 kHz. Original CC0 sources are [dog by nfrae](https://freesound.org/s/100032/),
[rain by cognito perceptu](https://freesound.org/s/17367/) and
[helicopter by senorstudy](https://freesound.org/s/172649/).
Nine 300 ms ASCEND windows without WebRTC speech and their loops supplement this small
sample. They are quiet proxies and may contain speech. No audio is committed.
The probe counts nonempty decodes after WebRTC segmentation and the live neural gate.
Three VAD segments survived the first stage. This smoke check cannot establish R37
on the historical corpus. The independent whole-window trial produced one Whisper
output on 18 quiet inputs before WebRTC segmentation.

## Candidate screening

The 48 GiB Apple Silicon host cannot validate 16 GiB memory pressure. All four upstream
model cards reported Apache-2.0 and ungated access. The exact upstream revisions
are pinned in [the conversion tool](../tools/prepare_asr_candidate.py).
Breeze is MediaTek Research (Taiwan), Cohere is Canadian and Qwen is Alibaba (PRC).
All use the optional MLX Audio STT converter. Alternative weights remain excluded
from the default and opt-in registries pending admission review.

CER is the mean per clip on 40 mixed, 20 Mandarin and 20 English ASCEND clips.
Script shares count individual Han characters changed by OpenCC t2s and s2t
respectively. Shared characters account for the remainder. Scoring uses the original
text. Latency includes first decode, excludes loading in the experimental loader,
and is measured before accelerated replay of three minutes of separate tracks A and B.
MKLDNN is disabled in the harness because this host's CPU gate failed its silence check
with a primitive creation error. Swap is the change in system usage across the run.

| Model | CER mixed / zh / en | p50 / p95 ms | Trad / Simp % | False lines | MLX / RSS peak MiB | Swap Δ MiB | A / B turns |
|---|---|---|---|---|---|---|---|
| Whisper turbo | .214 / .138 / .143 | 950 / 1007 | 5.81 / 22.25 | 0/3 | 2363 / 2563 | 0 | 37 / 36 |
| Breeze FP16 | .291 / .365 / .176 | 1232 / 1454 | 28.94 / .47 | 0/3 | 3752 / 2098 | 0 | 35 / 35 |
| Cohere 8-bit | .110 / .057 / .077 | 108 / 200 | 0 / 28.43 | 0/3 | 2527 / 3597 | 0 | 38 / 36 |
| Qwen 0.6B 8-bit | .083 / .059 / .099 | 112 / 220 | 0 / 27.71 | 0/3 | 1827 / 1729 | 0 | 38 / 36 |
| Qwen 1.7B 8-bit | .077 / .060 / .091 | 228 / 367 | 0 / 28.39 | 0/3 | 3414 / 3487 | 0 | 38 / 36 |

Breeze had the strongest Traditional signal and the largest errors on English-only clips.
Cohere auto-detection worked with language=None. Its low latency and English error rate
warrant a separate review. Neither the short English clips nor the three background
segments establish long-monologue or meeting performance. Raw scoring counts script
differences as errors. No candidate has been promoted.

## Round 1 speech commands

Use the disposable environment and pinned ASCEND preparation in **Reproduction**
above. Finish one row before fetching the next. Read and accept the upstream
NVIDIA licence before preparing S4. Use the anonymous fetcher only for approved
weights. For each row run the preparation once, then the offline command in a
fresh process. Keep only finalists and the baseline after scoring.

| ID | Preparation after the fixtures | Offline screen |
| --- | --- | --- |
| S1 | Whisper ships with fixture preparation | `python tools/screen_speech.py S1` |
| S2 | `python tools/prepare_asr_candidate.py cohere --fetch` | `python tools/screen_speech.py S2` |
| S3 | `python tools/fetch_screen_model.py S3` | `python tools/screen_speech.py S3` |
| S4 | `python tools/fetch_screen_model.py S4` | `python tools/screen_speech.py S4` |
| S5 | `python tools/fetch_screen_model.py S5` | `python tools/screen_speech.py S5` |
| S6 | Install both languages in macOS | `python tools/screen_speech.py S6` |
| S7 | `python tools/prepare_asr_candidate.py large --fetch` | `python tools/screen_speech.py S7` |
| S8 | `python tools/prepare_asr_candidate.py small --fetch` | `python tools/screen_speech.py S8` |
| S9 | `python tools/fetch_screen_model.py S9` | `python tools/screen_speech.py S9` |

S6 only probes installed locales. Missing assets block that row, and even with
both languages installed the single-locale interface still needs a strategy for
mixed turns. No recognition score is inferred from the locale list.

Each successful JSON row reports mean per-clip CER before and after OpenCC
Traditional-to-Simplified conversion on both sides, load including one second
of silence for warm-up, and p50/p95 decode times in seconds. Language counts
show the native label for MLX Audio or adapter label for Whisper, then normalized
labels and skips for the targets expected to need translation. Inspect skips
even if CER is low. CPU is process CPU percent (100 per core), GPU is system
device utilization sampled twice per second or null when unavailable, swap is
system change in MiB, peak is process peak physical footprint in bytes and
share16 is its percentage of 16 GiB. This single-process test cannot establish
combined app and helper memory on a live call.
