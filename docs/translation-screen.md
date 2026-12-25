# Reproduce the translation screen

Use a disposable benchmark environment on Apple Silicon with the app dependencies,
NumPy and `opencc-python-reimplemented==0.1.7`. Run from the project root. The
screen reads authored fixtures, never a meeting file. It starts one candidate in
a fresh process and keeps it loaded across the same 45 turns. It does not select
or install an app backend.

## Prepare one candidate

- **T1** needs macOS 26 or later and Swift. Download English and Simplified
  Chinese once in the macOS translation language settings. Build the helper
  with the following commands. It checks installed status before creating
  sessions. It will never request a language download.
- **T2–T7** use a CPU-only build of `llama-cpp-python==0.3.38`. Run
  `python tools/install_cpu_loader.py` in the disposable environment. The
  pinned source forces Metal on, so the installer verifies its SHA-256
  and disables both forced Metal switches before building.
  T5 additionally requires support for the pinned encoder-decoder GGUF.
  An unavailable format, unsupported architecture or missing decoder is
  a failed row. Never substitute an unrelated model.
- **T8** needs `mlx-lm==0.32.2`. The loader and generation hold the same
  NPU lock as speech.

For T1 only, run

```sh
mkdir -p .hf_cache-bench
swiftc -O tools/apple_translation.swift -o .hf_cache-bench/apple_translation
```

For T2 through T8, use the corresponding ID in place of T2 and run
`python tools/fetch_screen_model.py T2` while online. The fetcher pins the
repo, revision and weight filename. Keep one new candidate at a time. T6 can
also reuse the existing benchmark cache from `tools/fetch_translation_models.py`.

## Run offline

Disconnect networking after acquisition. Use the same command for T1 through
T8, replacing T1 with the candidate ID.

```sh
python tools/screen_translation.py T1 > .hf_cache-bench/T1.json
```

Review the last JSON line. Compare each output to its source and reference.
Record every meaning change by ID with the actual text. Count the 18 English
to Simplified Chinese cases, 18 Chinese to English cases and four mixed cases
separately. The `checks` field counts literal keyword matches and excludes
forbidden terms. Synonyms can miss, and inversions can pass. Only a human
meaning review can establish translation accuracy.

The five glossary turns measure required term occurrences and insertions when
the source is absent. T1 and T5 accept no glossary and return null for these
counts. Every candidate still receives the underlying text. Load and p50/p95
turn completion delays are seconds. Initialization excludes the first
translation, which counts toward the delay distribution. CPU is driver process
percent, GPU is system device percent or null if unavailable, and swap is
system change in MiB. Peak is the sum of process peak physical footprints in
bytes from `footprint` for the driver and any persistent helper, with each
also reported separately. It is an upper bound for these processes because
the peaks may occur at different times. It excludes macOS services. The
`share16` value is a percentage of 16 GiB. The screen cannot replace a
combined live call test.
