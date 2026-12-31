# Does S4 produce stable words sooner?

**No.** Both settings improved first-word p95 over the combined previews
on both tracks, but even the best p95 was 1.610 s, above the 1.5 s limit.
At 320 ms, changed words stayed below 10% on both tracks. CER still
exceeded S3 by 6.73 percentage points on A and 13.53 on B. Reducing the
delay to 80 ms raised CER on both tracks and pushed changes on A to 16.69%.

Only segments with a nonempty final line contribute to timing. S4 returned
13 to 18 fewer lines on A and two fewer on B than the earlier runs.
The timing samples therefore differ. CER still uses the full reference.

## Reproduce the replay

Use the [speech benchmark environment](asr-ai-bom.md#reproduction) with MLX Audio
0.6.13 and the [public ASCEND fixtures](pair-replay.md). Follow the
[S4 licence and fetch instructions](asr-ai-bom.md#round-1-speech-commands)
before downloading the pinned weights. From the repository root, prepare once:

```sh
.venv/bin/python tools/fetch_nonspeech_fixtures.py --replay-only
.venv/bin/python tools/fetch_screen_model.py S4
```

Run each command separately, offline, with the benchmark packages in
`.hf_cache-bench/extras`. Each process replays both tracks together for
600 seconds on the audio clock.

```sh
PYTHONPATH=.hf_cache-bench/extras .venv/bin/python tools/replay_stream.py --delay-ms 80
PYTHONPATH=.hf_cache-bench/extras .venv/bin/python tools/replay_stream.py --delay-ms 320
```

The delay setting includes one 80 ms encoder frame. The two settings use
zero and three future frames respectively. Neither setting specifies the
time to the first visible word.

## How audio reaches the model

The replay submits paired 30 ms frames on a shared clock and adds one
second of silence to flush the last segment. WebRTC VAD (mode 3) selects
voiced frames. Each track feeds new samples to its own MLX Audio session
and appends the text returned by each step. The sessions share weights.
All model calls hold the application’s NPU lock.

The same boundary rule as the pair replay ends a segment after 13 silent
frames or 15 seconds of voiced frames. Segments need at least 300 ms of
voiced audio and must pass the neural speech gate to contribute a final
line. The gate runs at the boundary, so earlier text can appear before
that decision. Each session resets independently at its own boundary.
An appended token can extend a partial word and count as a replacement.

## Reading the tables

Times are median / p95 seconds to an in-memory update, excluding display
refresh. First words start at speech onset. Final text starts at the last
voiced frame. Following [PR #14](https://github.com/BinHsu/aegis-prompter/pull/14),
changed words count replacements and deletions across successive updates
through the final line, divided by the total number of final words. Adding
words costs nothing. Each Han character counts as a word. CER compares the
concatenated final text against complete reference turns on that track.
Percentages show raw / Simplified Chinese (OpenCC t2s).

The comparison rows come from the combined preview runs in
[PR #19](https://github.com/BinHsu/aegis-prompter/pull/19). Both experiments
used a 48 GiB M4 Pro. Peak memory is decimal GB for the entire two-track run.
The earlier pairs included translation. S4 measures recognition alone, so
the difference in peak memory cannot be attributed to the recognizer alone.

### Track A

| Model | Lines | First words (s) | Final text (s) | Changed words | CER | Peak GB |
|---|---:|---:|---:|---:|---:|---:|
| S2T6 | 102 | 1.400 / 3.508 | 0.586 / 0.766 | 6.52% / 6.52% | 16.15% / 16.15% | 7.044 |
| S3T2 | 102 | 1.338 / 2.646 | 0.521 / 0.610 | 10.94% / 10.94% | 18.00% / 18.00% | 5.330 |
| S4 80 ms | 89 | 1.104 / 1.751 | 0.503 / 0.636 | 16.69% / 16.69% | 29.05% / 29.05% | 3.544 |
| S4 320 ms | 84 | 1.163 / 2.059 | 0.522 / 0.636 | 6.52% / 6.52% | 24.73% / 24.73% | 3.514 |

### Track B

| Model | Lines | First words (s) | Final text (s) | Changed words | CER | Peak GB |
|---|---:|---:|---:|---:|---:|---:|
| S2T6 | 125 | 1.954 / 3.836 | 0.619 / 0.795 | 13.58% / 13.58% | 11.18% / 11.18% | 7.044 |
| S3T2 | 125 | 1.906 / 3.424 | 0.545 / 0.669 | 23.72% / 23.72% | 15.84% / 15.84% | 5.330 |
| S4 80 ms | 123 | 0.804 / 1.639 | 0.518 / 0.618 | 9.07% / 9.07% | 34.18% / 34.18% | 3.544 |
| S4 320 ms | 123 | 0.973 / 1.610 | 0.525 / 0.626 | 3.52% / 3.52% | 29.37% / 29.37% | 3.514 |
