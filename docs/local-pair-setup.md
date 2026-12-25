# Choose a pair for live subtitles

Use an Apple M4 or newer. Whisper remains the default and translation
starts off every meeting. All three choices are **not yet confirmed on
16 GB**. These [paced replay results](pair-results.md) are estimates.

| Priority | Speech and translation | Why choose it |
| --- | --- | --- |
| Accuracy | S8 Qwen3-ASR (Alibaba, **China**) + T2 Gemma (Google, USA) | All S8 pairs tied at 12.290% normalized character error. T2 and T6 each preserved 37/40 meanings. T2 had the lower worst median delay (0.751 vs 0.771 s). |
| Least memory | S8 Qwen3-ASR (Alibaba, **China**) + T1 Apple Translation (USA) | 2.958 GB peak excluding OS services. No glossary. |
| Fastest, no China models | S3 Cohere Nano (Canada) + T2 Gemma (Google, USA) | Lowest worst median delay across both targets, 0.689 s. |

## Set up once

1. Follow the [Mac setup instructions](../README.md). In **Configure** save
   your **Storage root**. Use this same folder in every command below.
2. With the app stopped, open Terminal in the project folder. Install the
   optional speech packages in the app environment.

   ```sh
   .venv/bin/python -m pip install mlx-audio==0.6.13 mlx-lm==0.32.2 sentencepiece==0.2.3 transformers==5.27.1
   ```

3. For **T2**, run `.venv/bin/python tools/install_cpu_loader.py` once. It
   builds the pinned CPU-only llama-cpp-python 0.3.38 loader. For **T1**,
   use macOS 26 or later and download English and Simplified Chinese in
   macOS language settings. Download Traditional Chinese too if needed.
   Both options require Apple's command line developer tools at setup.

## Install one pair

Run only the command for your choice. Replace `/path/to/storage` with
your folder and keep the quotes. The installer checks the pinned
[speech](asr-ai-bom.md) and [translation](translation-ai-bom.md) revisions.
It leaves your model choices and opt-in unchanged.

**Accuracy**

```sh
.venv/bin/python tools/install_pair.py S8 T2 --storage-root "/path/to/storage"
```

**Least memory**

```sh
.venv/bin/python tools/install_pair.py S8 T1 --storage-root "/path/to/storage"
```

**Fastest**

```sh
.venv/bin/python tools/install_pair.py S3 T2 --storage-root "/path/to/storage"
```

## Start a meeting

1. Launch `.venv/bin/streamlit run src/app.py`. In **Configure** type
   `true` for **Enable reviewed local ASR alternatives**. Choose S8 or S3
   under **Speech model**, save and restart the app.
2. In **Staff Mode**, select your microphone by name. Allow macOS system
   audio capture when prompted. If the app reports BlackHole instead,
   use Audio MIDI Setup to create a Multi-Output Device containing your
   headphones and BlackHole 2ch. Choose that device as the call's output.
3. Choose T1 or T2 in **Translation model**. Tick **Translate this meeting**.
   Choose **Simplified Chinese** to read English speech or **English** to
   read Chinese speech. Press **Start capture**. Check the original line
   above each unverified subtitle. The ordinary transcript stays source-only.

S2 with T2 exceeded 7 GB and is blocked. A missing or blocked translator
leaves transcription available. No substitute is selected. For the live
memory check see [16 GB replay](pair-replay.md).

## What the controls look like

These screenshots show the app's isolated renderers with public meeting
fixtures. The running views replay Apple Translation output. They do not
demonstrate live capture or 16 GB performance.

- [Speech menu in Configure](screenshots/speech-menu.png)
- [Translation menu before Start](screenshots/translation-menu.png)
- [Simplified Chinese subtitles](screenshots/running-zh-CN.png)
- [English subtitles](screenshots/running-en.png)

Check the source above each subtitle. In the Simplified Chinese replay,
fixture 5 uses “review” for a scheduled review meeting. Apple renders it
as “comment” (评论). The original sentence stays visible for comparison.
