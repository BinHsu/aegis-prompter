# Install a reviewed pair

Whisper is the default. Translation starts off for every meeting. Leave these
settings alone to keep ordinary transcription. The optional path below needs
an Apple M4 or newer. An entry marked **not yet confirmed on 16 GB** still
needs a live call test on that machine.

**S2 and T2 cannot run together.** Cohere Transcribe 2.0 with Gemma 4 E2B
reached 7.16 GB in paired replay, above the 7 GB budget. Setup rejects
that combination. If installed separately, preflight explains the limit
and lets you continue with transcription alone. Choose another translator
explicitly to enable subtitles.

1. Install the app using [the Mac setup instructions](../README.md). In
   **Configure**, choose a storage root and save. Keep that folder path.
2. Use a [speech ID](asr-ai-bom.md) and a [translator ID](translation-ai-bom.md). In the app's
   Python environment install the optional loader required by that pair.
   MLX Audio uses the [speech environment](asr-ai-bom.md#reproduction).
   GGUF uses the [CPU-only loader](translation-screen.md). Apple Translation
   needs the macOS developer tools at setup, macOS 26 or later and downloaded
   English and Simplified Chinese languages. Download Traditional Chinese as
   well for that target. Apple Translation has no glossary.
3. In Terminal, from the project folder, replace the example S2 and T1 IDs and
   the storage root in the command below. T2 (Google, USA) and T6 (Tencent, China)
   support a glossary. The installer also accepts one ID
   to add a single component. A missing registry entry stops setup before
   downloads. A benchmark result cannot enable an app model.

   ```sh
   .venv/bin/python tools/install_pair.py S2 T1 --storage-root "/path/to/storage"
   ```

4. In **Configure**, set **Enable reviewed local ASR alternatives** to
   `true` if choosing an alternative. Pick the speech model, save and restart
   the app. Follow the README instructions for routing meeting audio through
   BlackHole and choose the microphone by name.
5. On the preflight page select the translator, tick **Translate this
   meeting**, choose the target and press **Start capture**. Missing models
   never switch to a different translator. The ordinary transcript remains
   source-only. Check the bilingual companion for unverified translations.

## What setup verifies

For a reviewed alternative the installer checks its source revision against the
registry. It fetches or converts the selected artifact in temporary storage,
then publishes it under `AegisPrompter/models/reviewed/ID/revision`. Apple
uses the pinned Swift source digest and compiles a local helper. The menu
checks for files and dependencies without loading weights. On load the app
compares every file to a local SHA-256 inventory, rejecting additions,
deletions, links and changed bytes. This detects changes since setup. A local
receipt cannot independently attest upstream provenance or quantization,
so the UI retains **UNVERIFIED**. The operator's existing Whisper cache uses
its standard layout. Installation never changes opt-in or meeting settings.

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
