# Choose a pair for live subtitles

Use an Apple M4 or newer. Whisper remains the default and translation
starts off every meeting. All three choices are **not yet confirmed on
16 GB**. These [paced replay results](pair-results.md) are estimates.

| Priority | Speech and translation | Why choose it |
| --- | --- | --- |
| Accuracy | S8 Qwen3-ASR (Alibaba, **China**) + T2 Gemma (Google, USA) | All S8 pairs tied at 12.290% normalized character error. T2 and T6 each preserved 37/40 meanings. T2 had the lower worst median delay (0.751 vs 0.771 s). |
| Least memory | S8 Qwen3-ASR (Alibaba, **China**) + T1 Apple Translation (USA) | 2.958 GB peak excluding OS services. No glossary. |
| Fastest, no China models | S3 Cohere Nano (Canada) + T2 Gemma (Google, USA) | Lowest worst median delay across both targets, 0.689 s. |

## Before you start

The table gives starting points. The **Speech model** menu (L1) controls
what the app hears. **Translation model** (L2) controls what you read.
Install each model once and mix installed choices between meetings.
S2 with T2 is blocked because it exceeded 7 GB. Use T1 or T6 with S2.

1. Follow [Mac setup](../README.md) on macOS 14.2 or later. Save the
   **Storage root** folder in **Configure** and stop the app.
2. Open Terminal in the project folder. Install the optional speech software
   once. Keep the internet connection on during setup.

   ```sh
   .venv/bin/python -m pip install mlx-audio==0.6.13 mlx-lm==0.32.2 sentencepiece==0.2.3 transformers==5.27.1
   ```

3. Choose one path below. Replace `/path/to/storage` with your saved folder
   and keep the quotes. You can replace S8 with S2 (Cohere) or S3 (Cohere
   Nano) where supported. Review the [speech](asr-ai-bom.md) and
   [translation](translation-ai-bom.md) sources before downloading.

## Quick path — Apple Translation (T1), no manual compilation

On macOS 26 or later, download English and the selected Chinese language
in system language settings. For English output, install Simplified Chinese.
Reinstall T1 after upgrading to the target-aware helper. These
language packs are the only translation data needed. Apple Translation
doesn't support a glossary.

```sh
.venv/bin/python tools/install_pair.py S8 T1 --storage-root "/path/to/storage"
```

The installer uses Apple's Command Line Tools to build a small Swift
helper automatically. Skip the GGUF loader. Go straight to **Start a meeting**.

## Advanced path — use a glossary with T2 or T6

Run the first command once to build the CPU-only GGUF loader with
Apple's Command Line Tools. The second installs the accuracy pick.
Replace S8 with S3 for the speed pick. Replace T2 (Google Gemma) with
T6 (Tencent Hy-MT2, China) to try another glossary translator.

```sh
.venv/bin/python tools/install_cpu_loader.py
.venv/bin/python tools/install_pair.py S8 T2 --storage-root "/path/to/storage"
```

To add only a translator later, omit the speech ID. Installation leaves
both menus and your consent settings unchanged.

## Start a meeting

1. Run `.venv/bin/streamlit run src/app.py`. In **Configure**, enter
   `true` for **Enable reviewed local ASR alternatives**. Choose your
   installed **Speech model**, save and restart the app. Repeat this
   step when changing speech models.
2. In **Staff Mode**, select your microphone by name. Check for **Core
   Audio process tap** on the pre-flight panel. This native tap captures
   the call directly. Keep your usual headphones or speakers selected
   and allow macOS system audio recording when prompted. If the tap is
   missing, check the macOS version and rerun `bash setup_mac.sh` with
   the app stopped to build the capture helper.
3. Pick a **Translation model** and tick **Translate this meeting**.
   Choose **Simplified Chinese** for English speech or **English** for
   Chinese speech. With T2 or T6, enter one `source = target` per line
   in **Glossary** if needed. You can change translators before each call.
4. Press **Start capture**. Check each unverified subtitle against the
   original line above it. The transcript stays source-only. If a
   translator is missing or blocked, transcription stays available
   and the app selects no substitute.

## Check installed files

The installer records SHA-256 hashes and checks them on repeat runs.
Rerun your install command once for older installations to enable faster
loads. The app normally checks the file list, exact sizes and modification
times. This cannot detect edits that preserve those details. The small
Apple executable is always hashed. For a full check on every model load,
launch with the following command.

```sh
AEGIS_VERIFY_SHA256=true .venv/bin/streamlit run src/app.py
```

For the live memory check see [16 GB replay](pair-replay.md).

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
