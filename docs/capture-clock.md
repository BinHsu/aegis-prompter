# Participant capture check for #10

Use the affected 16 GB M4, macOS 14.2 or newer, the setup environment,
Command Line Tools and the already cached default Whisper large-v3-turbo.
Quit Aegis first so it releases the tap. Allow system audio capture for
the terminal. Use a quiet desktop with notifications off. The tap hears
**all** system audio. The two app modes create temporary WAVs in a private
system temporary directory outside the checkout. If the temporary directory
resolves inside the checkout, the probe stops before capture. Normal exit
removes the files, but abrupt termination can leave them in an
`aegis-probe-*` directory. Avoid private calls and use only a public speech clip.

From the repository root, replace the two paths below. Use the same
210-second conversational clip as the original report. It plays aloud
three times. Keep the output device and volume unchanged.

```bash
clang -fobjc-arc -framework Foundation -framework CoreAudio -o src/native/aegis_tap src/native/aegis_tap.m
HF_HOME="/path/to/storage/AegisPrompter/models" .venv/bin/python tools/probe_capture.py "/path/to/public-speech.wav"
```

The last command compiles the timing reader and runs all modes offline.
Use `--mode idle`, `--mode app-only` or `--mode inference` to repeat one.

| Mode | Work during playback |
| --- | --- |
| idle | Mono 16 kHz PortAudio input, 480 frames per callback |
| app-only | Participant callback, WAV writer, VAD and segment queues with decoding disabled |
| inference | Same pipeline with the default local Whisper backend under the app's NPU lock |

These are headless Participant runs. Streamlit, the microphone, translation
and advisors stay out of the comparison. Model warm-up happens before
measurement. Zero successful inference calls overlapping playback makes
the last run inconclusive. Check permissions, the speech content and cache.

## What to post on #10

Copy the three JSON lines, macOS version, output type and clip duration.
Omit paths, audio and transcripts. Report any errors separately.

- Both readers count blocks arriving within the same afplay window on the
  Mach clock. Native frames count Float32 values divided by channel count.
  The native IOProc reads the same published aggregate alongside PortAudio.
  This second reader can itself affect scheduling.
- Compare each delivered duration with playback time. Allow for whole
  blocks crossing either edge and afplay startup. The temporary archive
  includes about half a second of pre-roll. Check writer drops separately.
- For each clock, deficit equals the first-to-last timestamp span minus the
  duration of all blocks before the last. Positive ADC deficit with stable
  native sample and host clocks points to the downstream delivery path.
  A comparable native deficit warrants investigation at or before the
  aggregate. Arrival jitter alone can reflect scheduling. Clock resets
  can cancel positive jumps, so inspect both jump counts.
- The probe counts timing deviations over 5 ms for comparison. The app
  warns on ADC deviations over two rounded frames, any status flag or
  unavailable timestamps. A gap estimate cannot detect missing audio
  outside the first and last callbacks or prove a specific cause.
