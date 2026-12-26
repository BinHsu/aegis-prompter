# Full-app capture isolation on Apple Silicon

From the updated checkout on the configured 16 GB M4, use the same public 210 s ASCEND WAV, warmed Whisper, built-in output, fixed volume, quiet room, no other audio/readers. Set CLIP to the actual file. T2 is an example, match the installed translator across runs (T1/T2/T6).

```bash
unset AEGIS_V52_FEED
CLIP="$HOME/Downloads/ASCEND.wav"
T=T2
ui() { .venv/bin/python -m streamlit run src/app.py --server.address localhost -- --isolate-clip "$CLIP" "$@"; }
engine() { .venv/bin/python tools/isolate_capture.py --isolate-clip "$CLIP" "$@"; }
```

Run each ui command separately. One visible localhost Staff tab, archive on, advisors off, same mic. Start twice per command, first translation Off, then select $T and check Translate this meeting (default target, Participant only, empty glossary). Playback starts automatically after 5 s. Wait 10 s after terminal playback end, press Stop each time. Ctrl+C server after each pair.

```bash
ui
ui --no-speaker-input
ui --no-live-refresh
ui --no-speaker-input --no-live-refresh
```

Headless, one command per run, automatic stop.

```bash
engine
engine --translator "$T"
engine --no-speaker-input
engine --no-speaker-input --translator "$T"
```

Keep only CAPTURE_ISOLATION lines. Require afplay_exit=0, playback_finished_before_stop=true, tap and Participant stream open, translations_completed>0 for on. Compare playback.frames/sample_rate to window_end_s minus window_start_s. Compare session.frames separately to writer.wav_frames. Repeat failing and nearest passing runs in reverse order.

## Refresh-on regression check for #10

For the single 210 s check, use the same clip and settings as above. Replace
the WAV path if necessary. Leave both inputs and the 0.5 s running view on.

```bash
unset AEGIS_V52_FEED
.venv/bin/python -m streamlit run src/app.py --server.address localhost -- --isolate-clip "$HOME/Downloads/ASCEND.wav"
```

Use one visible local Staff tab, local Whisper, T2 with translation enabled
for Participant, archive on and advisors off. Start once. Wait 10 s after
playback ends before Stop. Check the validity conditions above and require
`Participant.window_end_s - Participant.window_start_s - Participant.playback.frames / Participant.sample_rate < 1`
in seconds. Confirm `refresh=true`, both streams open, zero queue and writer
drops, `transport_drops=0` and `transport_failed=false` on both tracks.

Each live input has its own PortAudio process and interpreter lock.
The callback copies float32 samples, ADC time, flags and monotonic arrival
into a bounded queue. A separate sender can wait for the app without
blocking capture. The app drains these blocks into its existing archive
and VAD paths. Arrival times are measured in the child before transfer.
A transport failure or overflow makes the comparison invalid because
only delivered blocks reach the app counters and WAV.

## Reading the results

These 12 runs change one factor per comparison. Keep the original app settings fixed.
Use the Staff URL printed by Streamlit with `/?role=staff` appended.
First confirm the original failure with both streams. Compare translation within each pair,
then compare Speaker enabled and suppressed, then compare the same workload across UI,
UI without its 0.5 s running timer, and headless. The last two still use the same engine.
Do not start the standalone probe alongside these runs.

The app still saves normal meeting files, retained audio and any bilingual copy locally.
Use public material only. Audio retention is sticky. Restore the original setting afterwards.
Speaker suppression skips its input stream and WAV entirely. Confirm
`Speaker.stream_opened=false`, zero frames and zero decodes. A missing Participant,
different backend, failed player, early Stop or translation fallback invalidates a comparison.
An early Stop cancels pending playback. If afplay already started, let it finish before repeating.

The monotonic interval includes afplay startup and drain. It is a process-time reference,
not a sample-accurate acoustic clock. Each callback counts as a whole block at arrival.
Inspect first and last arrivals for edge loss, including a completely empty window.
Compare with the matched control before interpreting small timing differences.
A large playback deficit with ADC gaps or overflow flags suggests upstream loss.
Continuous ADC with short delivery calls for checking stream lifetime and scheduling.
Session totals include pre-roll and tail. For each active track require a requested,
drained writer, no errors or drops, and equal session, written and finalized WAV frame
counts. Equality alone cannot prove complete delivery. Check audio queue drops and
decode counts separately. A short capture remains incomplete even with a clean writer.
