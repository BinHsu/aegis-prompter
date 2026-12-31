# Repeat the pair test on a 16 GB M4

Install your chosen pair using [local setup](local-pair-setup.md).
Before the call, prepare the public ASCEND audio and voice gate once.
These commands do not fetch the speech or translation models again.

```sh
.venv/bin/python -m pip install pyarrow==26.0.1 soundfile==0.14.0 opencc-python-reimplemented==0.1.7
.venv/bin/python tools/fetch_nonspeech_fixtures.py --replay-only
```

Close the app to avoid loading it twice. Keep a video call and a browser
open during the test. From the project folder run **one** matching command
with the same storage root used during installation.

```sh
.venv/bin/python tools/replay_pair.py S8 T2 --storage-root "/path/to/storage"
.venv/bin/python tools/replay_pair.py S8 T1 --storage-root "/path/to/storage"
.venv/bin/python tools/replay_pair.py S3 T2 --storage-root "/path/to/storage"
```

The tool verifies the installed files against their local receipts.
It reads no app settings and opens no call audio or microphones.
Without `--storage-root`, the separate [benchmark cache](asr-ai-bom.md#round-1-speech-commands)
is used instead. This includes the Whisper baseline.

The command runs the
first 600 seconds of public ASCEND tracks A and B together in real time, once
for Simplified Chinese and once for English. Each target starts in a fresh
process. The video call must remain active throughout. Record the machine,
call condition and JSON rows. For a disconnected lab trial, disable networking
after acquisition. The command sets Hub, Transformers and pyannote offline or
telemetry flags and never requests a download. It does not enforce a firewall.

- Use `--target en` or `--target zh-CN` for one target.
- Use `--wav fixtures/asr/real/mixed/mixed_000.wav` for a single public mono
  16 kHz WAV. Only regular files under `fixtures/asr` are accepted. Never put
  a private recording there. Use `--seconds 30` for a shorter smoke test.
- Use `--paced` for an offline comparison that skips idle gaps. See the
  timing limits below. Use the default real-time run for 16 GB confirmation.
- Use `--accelerated` only to stress the queues. A burst of frames builds a
  backlog, so those delays and drops cannot be treated as live results.

## Paced comparison

`python tools/replay_pair.py S2 T1 --paced` feeds every 30 ms frame through
WebRTC and the application VAD. It schedules both tracks together at segment
boundaries. The scheduler keeps audio-clock spacing while recognition or
translation is active. It advances through the remaining idle gap only when
the previous boundary has cleared the neural gate, both recognition workers
and queues are idle and the subtitle service and translation pump have no
work. It does not drain the recognition or translation queues between turns.

The paced estimate adds the audio interval from the last voiced frame to
the closing frame (`endpoint_s`, normally 13 × 30 ms, zero at the 15 s cap)
to measured processing from that frame's submission through final subtitle
delivery. It preserves real neural gate time, queue contention, decoding and
translation. It compresses audio ingestion and idle time. This changes
thermal behavior, scheduling and utilization. Do not use paced delays or
loads as measurements of a live call. Each row names its `mode` as
`realtime`, `paced` or `stress`.

## Reading a result

- Check `chip`, `ram_bytes`, `duration_s`, `accelerated` and the active call
  before interpreting a row. `pressure_before` and `pressure_after` are macOS
  memory pressure snapshots. `swap` is system change in MiB. `cpu` is driver
  process utilization (100 per core), and `gpu` is device-wide percent.
- `peak` adds the driver and persistent helper process peak physical footprints
  reported by `footprint`, in bytes. Separate peaks can occur at different times.
  This conservative sum excludes OS services and UI overhead. `share16` is the
  percentage of 16 GiB. `under_7GB` checks a strict 7,000,000,000-byte limit.
- `load` includes model initialization, voice gate check and ASR warm-up.
  `delay` is the median and p95 seconds between submission of the last
  WebRTC speech frame in a segment and the final translated line. It includes
  endpointing, queueing, neural gate, recognition and translation. A detected
  endpoint is an estimate of the acoustic endpoint. Each turn also records
  its audio position and ASR delay where available.
- `coverage` is completed translations divided by turns marked pending by
  the app gate. The turn list reports skipped turns, rejected ASR outputs,
  drops and failures. Frames discarded before ASR are outside this denominator.
  The replay uses the app's Transcriber and TranslationService with both
  tracks treated as participants, an empty glossary and an in-memory sink.
  It never writes a transcript or bilingual companion.
- `cer` compares the complete reference turns ending inside the selected
  ASCEND interval to concatenated accepted ASR output, separately per track.
  Each pair of values is raw and script-normalized CER. The final audio may
  include a partial turn. A custom WAV has no associated reference table.
  This score measures recognition only. It cannot establish translation
  meaning or confirm an entire deployment on its own.

## Source text timing and revisions

For the #15 comparison, run one pair at a time with the benchmark cache.
Append `--provisional` to each command for its second pass. This flag
enables the same 600 ms preview interval as the app and requires real time.
To test an earlier start, use `--provisional --early-preview` on S2 T6 and S3 T2.
This adds one gated attempt at 300 ms of voiced frames per segment, then
keeps the 600 ms, 1200 ms and later attempts. Check `early_preview` in the JSON.
For S2 T6 and S3 T2, use `--provisional --preview-agreement` to test two-pass
agreement at the same cadence. Each track shows only the opening words
shared by its last two decoded previews of the same segment. Matching ignores
case and surrounding punctuation, counts Han characters separately and
keeps contractions intact. A lost prefix counts as a deletion. If no words
agree, the final line supplies the first words. Check `preview_agreement` in the JSON.
To test both options, append `--provisional --early-preview --preview-agreement`.
The first pass at 300 ms stays hidden. At 600 ms, the track can show the
shared opening words if both passes succeeded. Skipped attempts cannot
confirm any words.
Whisper uses one greedy pass (`temperature=0.0`) for each preview to avoid
sampled retries on unfinished speech. Its final decode keeps the default
temperature schedule. Both Cohere models use their normal decoder throughout.
Keep the gate enabled for both passes. S2 uses T6 because S2 with T2 exceeds
the 7 GB limit.

```sh
.venv/bin/python tools/replay_pair.py S1 T2 --target en --seconds 600
.venv/bin/python tools/replay_pair.py S2 T6 --target en --seconds 600
.venv/bin/python tools/replay_pair.py S3 T2 --target en --seconds 600
```

Read `source_metrics.A` and `source_metrics.B` separately. Timing pairs are
[p50, p95] in seconds. Empty samples give `null`. Only segments with a final
source line count, even if translation was skipped or failed. Check the
`lines` and `over_8s` counts alongside the timings.

- `first_words_s` measures from the start of the first voiced frame to the
  first source text in memory. The baseline produces only a final line.
  `first_words_over_8s_s` restricts this to segments spanning more than
  eight seconds. The span runs through the end of the last voiced frame
  on the audio clock, including short pauses within a segment.
- `final_text_s` measures from submission of that last voiced frame to
  the final line entering the replay buffer. Neither source measurement
  includes screen refresh or waits for translation.
- `changed_words` compares successive provisional lines and then the last
  revision with the final line. It counts deletions and replacements along
  a minimum edit path, preferring fewer changes to existing words on ties.
  Appending words is free. Punctuation separates words, case is ignored
  and each Han character counts as one word. The `ratio` is total `edits`
  divided by total `final_words`, or `null` without any final words.
  With no revisions it is zero for nonempty text. `changed_words_t2s`
  repeats the calculation after OpenCC converts each line to Simplified
  Chinese. Neither calculation exports source or provisional text.
