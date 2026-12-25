# Bilingual subtitles, phase 1

Design for an optional second line under a live transcript turn. The decision that
permits the line is [`docs/decisions/0017`](../decisions/0017-optional-bilingual-subtitles.md)
(accepted 2026-12-15). This file is the data model, the queue, the backend gates
and the screen.

**The backend-agnostic core is implemented. No translation backend is wired.**
The trial-only Granite adapter and setting were withdrawn after the 2026-12-17
CPU trial returned glossary JSON on one turn and reversed meaning on another (`V115`).
The gate, the turn fields, the worker, the companion file, the pre-flight panel and
the running view are built (`src/translation.py`, `src/dialogue_buffer.py`,
`src/global_state.py`, `src/app.py`), with unit tests against fakes. The panel
reports no local model and offers no switch (`R40`). Start and ordinary
transcription are untouched.

## Decisions locked by the operator, 2026-12-15

| Decision | Where it lands |
|---|---|
| `0017` accepted; `R38` amended; `0003` gains one pointer line | `docs/decisions/0017`, `REQUIREMENTS.md` |
| **v1 is local CPU only.** No external endpoint, no `TRANSLATION_*` setting, no key, no HTTP client, no off-machine translation path, no fallback | *Backends*; the HTTP and SSE parts of *Streaming contract* are kept as reference and are **not built** |
| Participant by default; `Also translate Speaker (You)` selectable | *Screen* |
| The gate reads the `language` code, the duration and the script of the text; no probabilities | *Language gate* |
| Canonical `Meeting_<id>.md`, the logs and the post-meeting prompt stay source-only. When translation actually runs, `history/Meeting_<id>.bilingual.md` keeps every completed turn (both tracks, with a status when there is no translation). Reset does not delete it | *Companion file*, *Privacy and lifecycle*; `docs/decisions/0017` rule 2 |
| LAN browsers may see the translation line; the `R43` cleartext disclosure now says so. No separate local-only screen in v1 | *Screen*; `R43` |
| Placeholder constants confirmed, to be replaced by a benchmark: 1.0 s short-turn cut, `yue` skips, queue depth 4, timeouts 8 s / 8 s / 30 s, length cap 4× source + 200 characters, at most 50 glossary pairs | `src/translation.py` |

## What the operator does

On the pre-flight panel, before Start:

1. Leave **Translate this meeting** off. That is the default, every launch, after
   every Stop, and after Reset.
2. Or turn it on, pick a target of Traditional Chinese or English, and leave
   **Also translate Speaker (You)** off unless this meeting needs both tracks.
3. Press Start. The choice lasts for that meeting.

While the meeting runs, each shown turn keeps the words the model heard. A second
line appears only when a translation is actually produced. A turn the translator
refused shows an English status on that turn. Stop drops the in-memory translation.
`history/Meeting_<id>.md` gains no translation text. When a backend was built and the
service started, `history/Meeting_<id>.bilingual.md` keeps the derived copy.

## Facts

These are already true in this tree or in the installed `mlx_whisper`. They are
not predictions about a translator.

| Fact | Where |
|---|---|
| Interface text is English. Content keeps the language it arrived in. One sentence in `0003` forbids translating that content; `0017` proposes to narrow that sentence to a labelled side line. | `docs/decisions/0003`, `R38` |
| Two tracks stay separate: `Speaker (You)` and `Participant`. Advice runs only on `Participant`. | `R2`; `GlobalState._local_rag_worker_loop` |
| A live segment is one string. The transcriber calls `add_entry(role, text)` once per accepted segment. There is no partial transcript. | `transcriber.py` `_inference_thread` |
| The live Whisper call returns only that string. `initial_prompt` is `None` on the live path. | `resolve_backend` |
| `mlx_whisper.transcribe` returns `text`, `segments`, and `language`. Language is one code for the whole call: argmax of `detect_language` on the first 30 s of features, padded, when `language` was not passed. The probability map is not in the return value. | installed `mlx_whisper/transcribe.py` |
| Language codes include `en` (english), `zh` (chinese) and `yue` (cantonese). There is no `zh-TW` code. | installed `mlx_whisper/tokenizer.py` |
| Segments shorter than 0.3 s never reach the model. A segment closes on 0.4 s of silence or at 15 s. | `transcriber.py` `_processing_thread`; `V66` |
| `inference_queue` has no size limit. `audio_queue` holds 3000 frames. The audio callback only does VAD and enqueue. | `Transcriber.__init__`, `_audio_callback` |
| Every Whisper call holds `NPU_LOCK`. One GPU means a second Metal caller waits behind that lock. Removing the lock bought nothing measurable. | `AGENTS.md`; `V57` |
| Warm `mlx-community/whisper-large-v3-turbo` holds **1543.3 MB** of MLX memory. `release_models()` frees it. A second `Transcriber` on the same path does not hold a second copy. RSS is the wrong instrument for MLX. | `V71`; `V55` / `V58` |
| The machine those figures were taken on is described in source as 32 GB, and as not the only machine. | `transcriber.py` `release_models` |
| `AdvisorPipeline` keeps one pending transcript and replaces it. It is the wrong worker for a subtitle that must not drop lines. Its system prompt says never translate. | `advisors.py`; `0017` |
| The running view redraws the transcript from `DialogueBuffer` every 0.5 s, inside `.transcript-box`, last five turns, HTML-escaped. Streamlit re-runs the script; live state sits on `GlobalState`. | `app.py` `_transcript_html`, `_running_live_panes` |
| The buffer's markdown line is `**[HH:MM:SS] {role}**: {text}`. In-memory history is the last 15 turns. The file keeps every source line. | `dialogue_buffer.py` |
| An advisor URL is persisted (`LLM_BASE_URL` and its key and model). The per-meeting LLM toggle defaults off and stays hidden until a URL exists. `points_off_machine` is true when the host is not loopback. | `R28`, `R40`, `R41`; `app.points_off_machine`; `bootstrap.is_local_host` |
| After weights are on disk, `enforce_offline()` sets Hugging Face offline for the process. | `bootstrap.enforce_offline` |
| On code-switched ASCEND clips, turbo's CER was 0.214 mixed, 0.138 zh, 0.145 en. That is transcription error, not language-id confidence. | `V55` |
| `Qwen` `context=` flipped an English sentence into mixed Chinese (`V59`). That package is gone. On the shipping `initial_prompt`, five synthesized English clips had zero language flips (`V74`). Neither measurement is language detection on a short live segment. | `V59`, `V74` |
| The product downloads no PRC-origin weights or loaders (`R50`). `0012` is the survey. | `R50`, `docs/decisions/0012` |
| Remote browsers already receive the running transcript in the clear. | `R43` |
| The application writes a post-meeting prompt and runs nothing else. | `R49`, `postmeeting.py` |

## Hypotheses

Not measured in this repository. A threshold below is a constant to lock in tests
and then replace when a benchmark says so. None of them is a reason to translate
a turn the rule says to skip.

1. A segment under about 1 s, or one whose text contains both Han characters and
   Latin letters, will often get a `language` code that is still the wrong
   description of the turn. The library always returns a winner, and returns no
   score for it.
2. A cross-check of that code against the script of the returned text catches
   most of those cases without any probability. How many is unmeasured, and the
   1.0 s cut is a placeholder.
3. Treating Whisper `zh` as "already Traditional Chinese" is the right skip for
   target `zh-TW`. Script conversion inside the translator would be normalisation,
   which `0003` still forbids.
4. `yue` and every code other than `en` and `zh` should take the uncertain skip
   in v1. Translating them is a later decision.
5. A CPU translation of one turn can finish fast enough, beside the warm ASR
   model and the voice gate, that the bounded queue does not spend the meeting
   in `dropped: translator behind`. No translation model has been timed here.
6. A 16 GB Apple Silicon machine is the tight case. This repo's published MLX
   figures were not labelled as a 16 GB run.
7. A small quantized generic instruction-following model can run on CPU, take the
   glossary in its instruction, and produce Traditional Chinese on request, at a
   quality that is a gist (`R9`). No such model has been named, read or timed
   here. A dedicated translation model that takes no instruction cannot carry the
   glossary. See the Apple Translation exception in gate 3.

## Shape

**Chosen.** One new worker. The turn dict grows translation fields. The existing
0.5 s fragment reads them. Events are in-process method calls.

**Rejected: reuse `AdvisorPipeline`.** It replaces a queued utterance with a newer
one, watches only `Participant`, and is prompted to refuse translation. `0017`
already closes this.

**Rejected: an HTTP SSE server in phase 1.** The screen that exists is the
Streamlit fragment. A second transport would be a second live path. The event
names below are the seam a later overlay would subscribe to. They are not a socket.

**Rejected: a second MLX model on the same GPU.** `V57` is why the first benchmark
is CPU. A Metal translator waits on the same device the lock is protecting, whether
or not it takes `NPU_LOCK`.

## Language gate

The target is the session key `TARGET_LANGUAGE`, with three values: `zh-TW`, `zh-CN` and
`en`. Default `zh-TW`, because `R10` is the Taiwan context. It is set on the
pre-flight panel, committed at Start, held on `GlobalState` for that session, and
read-only until Stop. It is not a `.env` key: it is absent from
`bootstrap.SETTINGS_FIELDS` and from `.env.example`, and a test asserts both.

Whisper never emits `zh-TW`. For single-script turns, the match table is:

| Target | Already that language | Anything else the gate trusts |
|---|---|---|
| `zh-TW` or `zh-CN` | `zh` | `en` is the only code v1 will translate |
| `en` | `en` | `zh` is the only code v1 will translate |

`yue` matches neither row.

**No probabilities are assumed.** `mlx_whisper` is not patched and the gate does
not need a score. It uses three inputs that already exist: the `language` code
in the dict `transcribe` already returns (the transcriber reads one more key from
a result it already holds, and nothing new runs under `NPU_LOCK`), the segment
duration the transcriber already logs, and the script of the returned text. If a
later Whisper release exposes language probabilities, that is a new measurement
and a new record, not a quiet upgrade of this gate.

Script of the text is counted, not guessed. `han` is the number of characters in
the CJK Unified Ideographs blocks, and `latin` is the number of ASCII letters.
The script class is:

| Class | Rule |
|---|---|
| `han` | `han >= 2` and `latin < 2` |
| `latin` | `latin >= 2` and `han < 2` |
| `mixed` | `han >= 2` and `latin >= 2` |
| `none` | everything else, such as digits, punctuation or a single character |

Order, first match wins:

1. Translation off. No translator work, no status line, and no companion file.
   This role's switch off, while the meeting's translation is on: no translator
   work and no second line on screen. The companion still lists the turn, with
   status `skipped: track not selected`.
2. Missing duration, duration under 1.0 s, class `none`, or a missing or
   unsupported language code (anything outside `en` and `zh`) yields
   `skipped: language uncertain`.
3. For `mixed`, a backend explicitly declaring `supports_mixed = True` for both
   targets receives the whole turn with status `pending`. Otherwise report
   `skipped: language uncertain`. A single code matching the target cannot
   establish that every part of a mixed sentence is in that language.
4. If a single script disagrees with the code, report `skipped: language uncertain`.
5. For a matching script and code already in the target, report
   `skipped: already target`. The screen shows the source line alone.
6. Otherwise send the turn to the worker with status `pending`.

With a fixed backend capability the same code, duration and text always give the same
row, so the gate is testable with no model. It errs toward skipping, because a
skip shows a status and a wrong translation of a wrong language does not. The
1.0 s cut is a placeholder to replace when a benchmark says so. Whisper `zh`
cannot be told from Simplified by class, so a Simplified `zh` turn is also
treated as already Chinese (hypothesis 3, and `V90`). Nothing here writes the
code or the class to `Meeting_*.md` or to the `Transcribed in <ms>ms` log line
that other tools parse.

A line `is_acceptable` rejected, or the voice gate rejected, never reaches this
table (`R37`).

## Turn

`add_entry` keeps writing the source line it writes today. New keys live on the
in-memory dict:

| Key | Meaning |
|---|---|
| `turn_id` | Integer, starts at 1 each session, never reused |
| `role`, `text`, `time` | Unchanged. `text` is the only one of these written to the canonical Meeting file. The companion copies `text` and may also hold a translation or a status |
| `source_lang` | Whisper code, or empty when translation is off |
| `source_script` | `han`, `latin`, `mixed` or `none`, memory only |
| `translation` | Text so far. Empty unless a backend produced some. Never written to the canonical Meeting file or the log. Written to the companion when the turn is `done` |
| `translation_status` | `off`, `pending`, `streaming`, `done`, `skipped: already target`, `skipped: language uncertain`, `skipped: track not selected`, `error`, `dropped: translator behind`, `stopped: capture ended`, `evicted: left the live window` |
| `translation_error` | Short English reason for `error`. No copied source paragraph |

`set_translation(session_id, turn_id, ...)` updates the dict under the buffer
lock. It returns false, and the text is discarded, when the session id is not the
live session (`turn_id` restarts at 1 each session, so the id alone cannot tell
a late result from the last meeting from a turn of this one) or when the 15-turn
window has already dropped that `turn_id`. A false return is the worker's signal
to stop reading and close the stream. A discarded result is never attached to a
later turn.

`get_full_dialogue` keeps returning the dicts. Callers that format a prompt
(`get_formatted_dialogue`, the advisor, the post-meeting block) keep using
`role` and `text` only.

## Worker and events

A session with translation off starts no thread and loads no translation weights.

A session with it on starts one daemon thread, `translation-worker`, from
`GlobalState` beside the advisor, and stops it in the same shutdown that joins
the transcribers. The thread does not take `NPU_LOCK`. It does not run on the
audio callback. The inference thread's only new work is a `put_nowait` after
`add_entry` has returned.

One bounded queue, depth 4, shared by whichever tracks are armed. Depth 4 is a
hypothesis. The default meeting arms `Participant` only, so a Speaker turn is
not in the queue at all.

When the queue is full the inference thread still returns immediately:

- A new `Participant` item drops the oldest queued item that is not `streaming`,
  preferring a queued `Speaker` item when both tracks are armed.
- A new `Speaker` item drops the oldest queued `Speaker` item. It does not drop
  a queued `Participant` item. If none can be dropped, the new Speaker item is
  the one marked dropped.
- A dropped turn gets `dropped: translator behind` and an empty translation.
- A `streaming` turn is left alone.

The worker handles one item at a time. Deadlines are in *Streaming contract*
below. On timeout or exception: `error`, stop reading that stream, clear the
partial text. There is no other backend to start.

In-process events, in order, per `turn_id`:

| Event | When |
|---|---|
| `source_done` | `add_entry` committed one final string. There is no `source_update` in v1, because the transcriber does not stream tokens |
| `translation_update` | Zero or more. Each one replaces `translation` with the text so far and sets `streaming` |
| `translation_done` | One. Sets `done`, `error`, or a `skipped:` / `dropped:` status. Skips are emitted from the gate without a worker dequeue |

A backend that cannot stream emits one `translation_update` and then
`translation_done`. Local CPU generation yields whatever pieces the library
yields. A backend that returns one plain string is one delta, not one per
character.

## Streaming contract

The **accumulation, deadline, stale-id and logging rules** below apply to every
backend, local included, and are implemented in `src/translation.py`. The
paragraphs marked *not built in v1* describe an external HTTP endpoint, which the
operator ruled out of v1 on 2026-12-15; they are kept so that a later record starts
from a reviewed contract instead of re-deriving it.

**Deadlines and threads.** One supervisor thread owns every deadline, every buffer
write and every status. One pump thread is the only code that calls into the
backend, and it stamps each delta with the clock. So a `next()` that never returns
costs one stuck pump and nothing else: the supervisor errors the turn at the
deadline, further turns wait up to half a second for the pump and are then marked
`dropped: translator behind`, and there is never a second pump. The first-token
deadline is 8 s, the gap between non-empty deltas 8 s and the whole turn 30 s.
An **empty delta is not progress** and never resets a deadline; it is not forwarded
at all. The queue between pump and supervisor is bounded, and a put never outlives
a cancellation. A delayed end-of-stream is judged by the same idle deadline.
`backend.close()` is never called while a backend call is in flight: Stop closes the
door on all writes first, and if the pump is mid-call it closes the backend itself
when that call returns.

**Request** *(not built in v1)*. `POST <TRANSLATION_BASE_URL>/chat/completions`, JSON body with
`model` from `TRANSLATION_MODEL`, `stream: true`, `temperature: 0`, a bounded
`max_tokens`, and `messages`: one system message (the instruction and, when
present, the glossary JSON) and one user message holding the turn's source text
only. Header `Accept: text/event-stream` and a bearer key when one is set. The
same off-machine warning as the advisor applies (`R41`); the key and the turn
text are never logged.

**Framing** *(not built in v1)*. The body is read as bytes and decoded with an incremental UTF-8
decoder, so a Chinese character split across two network chunks is not
corrupted. Lines end in LF, CRLF or CR, and a blank line ends an event. Per
event:

- a line starting `data:` contributes its value, with at most one leading space
  removed; several `data:` lines in one event are joined with `\n`
- a line starting `:` is a comment or keep-alive and is ignored, but it resets
  the idle timer
- `event:`, `id:` and `retry:` lines are ignored

**Payload** *(not built in v1)*.

- `data: [DONE]` (compared after trimming) ends the stream normally.
- Any other event is JSON. Malformed JSON is an `error`: stop reading and close.
- An object with an `error` key is an `error`. Only a short status or reason is
  kept. The server's text is not copied into the turn or the log.
- `choices[0].delta.content` is a string to append. A missing, null or empty
  `content` (the role-only first chunk, a final chunk with only a finish reason)
  appends nothing and is not an error. An empty `choices` array (a usage chunk)
  is ignored.
- `choices[0].finish_reason`: `stop` marks a clean end. `length`, `content_filter`
  or any other non-null value is an `error` (`incomplete translation`), because a
  truncated translation shown as complete is worse than none.

**Accumulation.** `translation` is the concatenation of every delta in arrival
order. Each `translation_update` carries the whole accumulated text, so a missed
paint never leaves a gap, and the screen never has to merge. Nothing is trimmed
mid-stream. Leading and trailing whitespace is stripped once, at `done`. A
translation that is empty after that is an `error` (`empty translation`). A hard
cap on accumulated length (placeholder: 4 times the source length plus 200
characters) is an `error`, so a model that loops cannot fill the screen.

**Ends.** The HTTP, `[DONE]` and plain-JSON rows are *not built in v1*; the rest apply to all backends.

| Case | Result |
|---|---|
| `[DONE]` after at least one non-empty delta | `done` |
| EOF with no `[DONE]` but a `finish_reason` of `stop` was seen | `done`, since some servers omit the sentinel |
| EOF with neither | `error` (`stream ended early`) |
| HTTP status outside 2xx | `error` with the status code only. The response body is not read into the turn or the log |
| Content type is plain JSON, not an event stream | One `translation_update` from `choices[0].message.content`, then `done`. Same endpoint, so this is not a fallback |
| No first byte within 8 s, or no chunk or comment within 8 s afterwards, or 30 s in total | `error` (`timeout`), connection closed. All three are placeholders |

On every `error` the partial `translation` is cleared, so a half-sentence is not
left looking like a result. The connection is closed on every exit path. Nothing
retries and nothing starts the other backend.

**Stale id.** Before each `translation_update` the worker calls
`set_translation(session_id, turn_id, ...)`. A false return closes the stream at
once and discards what arrived, with no `error` status, because there is no turn
to put one on.

Log lines for a turn carry **the turn id, the status and millisecond timings
(`queued_ms`, `first_token_ms`, `done_ms`) and nothing else**: no role, no reason
text, no exception name, no translation, no glossary. Any of those can quote the
transcript. The existing `Transcribed in` line stays byte-compatible.

## Backends

There is one backend in v1, and it is local CPU. The product never switches
after Start, and never because the chosen one failed.

| | CPU local | MLX / Ollama on this GPU | External OpenAI-compatible |
|---|---|---|---|
| When | First benchmark, and the only backend v1 can ship | Out of v1 | **Not built in v1** (operator, 2026-12-15) |
| Weights | Must clear `R50` the way `0012` did, read from the card before the benchmark, not from memory | Same rule, and a second resident MLX model is the contention `V57` describes | The product downloads nothing. The operator's endpoint is their call (`R4`, `R31`), as with the advisor |
| Device | CPU. The worker must not call into MLX | Shares the GPU with `mlx_whisper` | Their host |
| Arming | The local choice is hidden until the chosen weights are on disk, and the control names what is missing (`R40`). Download is a button with progress (`R23`), and it happens while the process may still use the network. **Missing translation weights never block Start or ordinary ASR**: the meeting runs with translation off and the panel says why. `enforce_offline()` is unchanged | Not offered | Not built. No setting, no key, no client. A later record would have to add them |
| Off-machine | No | No, if the server is loopback | Would need the `points_off_machine` warning (`R41`) |
| Failure | The turn shows `error` | Would show `error` | Would show `error`; never a fallback |

**Recommendation.** Benchmark a small, quantized, generic instruction-following
model on CPU first. Do not put a model id into the default settings in the same
change as the switch. A candidate is read off its card and checked before it is
timed, and each of these is a gate, not a preference:

1. **License.** The license text is read from the card and recorded in the
   benchmark entry. A license that restricts use of the output or conflicts with
   this repository's MIT licence is not benchmarked.
2. **Provenance.** It clears `R50` the way `0012` did, for the weights and for
   the CPU loader package, which is a new dependency and goes through the
   supply-chain audit before anything runs.
3. **Glossary support.** Apple Translation is eligible without glossary
   support because its installed-language API accepts no instructions. Label it
   "no glossary" and hide the glossary editor when selected. The operator
   downloads language packs separately. Inference uses installed languages only.

   For other candidates the backend takes a system instruction, so the glossary pairs can
   ride in it. A dedicated translation model that takes no instruction cannot
   carry the glossary and fails this gate. The check is behavioural: with a pair
   whose source is in the turn the output uses the target, and with a pair whose
   source is absent the target does not appear.

   **Gate 3 amendment draft — pending approval, unimplemented.** The instruction
   requirement above remains in force. The proposed alternative would select
   longest non-overlapping literal source matches first, breaking equal-length
   ties left to right. Escape literal token collisions and assign each occurrence
   a unique protected token bound to its target. Before substitution, compare
   the complete output token multiset with the issued tokens for exact identity
   and multiplicity. Fail the entire turn on any missing, duplicated, altered,
   invented or misbound token. Discard the candidate output on failure.
   Only after validation, replace each token with its bound target in one pass
   and restore escaped literals. Preserve the original transcript.

   Test absent terms, repeats, overlapping names, collisions and reordered
   clauses in both directions. Check binding in context and score meaning
   separately, since token counts alone cannot detect swapped roles.
   OpenCC remains excluded under `R3` and decision `0003`.

4. **Target script.** It can be asked for Traditional Chinese and mostly returns
   it. Measured, not assumed (`V90`).
5. **Size.** It fits beside warm ASR and the voice gate on a 16 GB machine
   (`V71`), measured as below.

If no candidate passes, v1 ships with no backend, and the panel keeps saying so. That is
an acceptable outcome. Ollama is not the local candidate:
the product would not control which weights the operator pulls, and a local
server on Metal collides with the row above.

The benchmark records, on the machine it actually runs on:

- `mlx.core.get_peak_memory()` with ASR warm and the voice gate loaded, translation
  off and on
- RSS of the process for the CPU model, because that allocator is not MLX
- `lock` and `npu` from the transcriber's existing segment line, dual-track,
  translation off against translation on
- time from `source_done` to first `translation_update`, and to `translation_done`,
  for English turns and for Chinese turns
- the fraction of turns that land on `dropped: translator behind`

A result that moves the ASR `lock` line, or that fills the queue for an ordinary
hearing, fails the candidate. There is no automatic promotion to the external row.

## Glossary

Per meeting, not stored, empty by default. The panel edits a list of pairs
`source` / `target`, at most 50. The worker receives:

```json
[{"source": "teleprompter", "target": "<gloss in the target language>"}]
```

That JSON is appended to the translator instruction only. It is not passed as
Whisper `initial_prompt`. The instruction says to use a pair when the source
string is in the turn, and not to insert a target that was not. Whether a model
obeys that is unmeasured (`V59` is why the live ASR path still has no prompt).

The glossary pairs stay on the machine with the turn. They are held in the
session's settings and are gone at Stop. The companion header records how many
pairs were used and does not write the pairs.

## Screen

Phase 1 stays inside `.transcript-box`. Last five turns, same poll.

A turn with `off`, `skipped: already target`, or no translation fields renders
as it does now: role, then source text.

Any other status renders a second block under the source:

- `pending` — English chip `Translating…`
- `streaming` or `done` — English label `Machine translation — unverified`, then
  the translation, escaped the same way the source is
- `skipped: language uncertain` — chip `Not translated — language uncertain`
- `dropped: translator behind` — chip `Not translated — translator behind`
- `error` — chip `Not translated — translator error`, plus `translation_error`

The label is English chrome (`R38`). The translation text is content. The block
uses its own class, not `advice-generated`, so it is not one of the three advisor
kinds (`R42`) and it does not sit in the advisor column. Role colour stays on
the role line (`turn-me` / `turn-them`).

The pre-flight panel gains, under the existing per-meeting controls:

| Control | Default | Stored |
|---|---|---|
| Translate this meeting | off | no |
| Target language | Traditional Chinese | no |
| Also translate Speaker (You) | off | no |
| Backend | local, if weights exist; otherwise the whole panel is replaced by one sentence naming what is missing | no |
| Glossary | empty | no |

Turning the switch on shows one warning: the translation is unverified, and it is
saved only in the separate `Meeting_<id>.bilingual.md` copy, labelled beside each
verbatim source line. The transcript `Meeting_<id>.md`, the logs and the
post-meeting prompt never contain it. **Every browser viewing the transcript, LAN
devices over plain HTTP included, sees the translation line unencrypted** (`R43`,
amended 2026-12-15). The running view repeats that while translation is on, and
names the companion path when the file exists. If the companion could not be
created, the running view says this meeting's translation is shown on screen only
and transcription is unaffected. The remote waiting page says a translation line
would be shown there in the clear. v1 builds no second running view that hides the
line from remote clients. Start is never made unavailable by anything on the
translation controls.

Translation off: the panel does not offer a download and does not load a model,
and no companion file is created.

## Phase 2, not this design

No `/overlay` route, no always-on-top window, no WebSocket, no change to the
poll interval. Phase 2 may subscribe to `source_done` / `translation_update` /
`translation_done`. Persistence of the translation is the companion file in
rule 2 of `0017`. Phase 2 does not add another store, and it does not write
into the canonical Meeting file, the logs or the post-meeting prompt.

## Companion file

Written only when a backend was built and the translation service starts.
Translation off, or a meeting that asked for translation but got no backend,
creates no file. The path is the canonical file's directory and stem plus
`.bilingual.md`: `history/Meeting_<id>.md` becomes
`history/Meeting_<id>.bilingual.md`. Create refuses to overwrite an existing
file.

The header says the file is a derived bilingual transcript and
`Machine translation — unverified`. It names the canonical file and says that
file is never changed and contains no translation. It records the session id,
the target language, the track scope (`Participant only`, or `Participant and
Speaker (You)`), and the glossary pair count. It does not record the pairs.

Every turn that reaches the transcript is listed, both tracks, including a
track that was not selected. The screen still shows no second line for that
track. The companion line is the verbatim source, then either a labelled
translation or a status:

- `done` — `Machine translation — unverified`, then the translation
- `skipped: already target` — `Not translated — already in the target language`
- `skipped: language uncertain` — `Not translated — language uncertain`
- `skipped: track not selected` — `Not translated — track not selected`
- `dropped: translator behind` — `Not translated — translator behind`
- `error` — `Not translated — translator error`
- `stopped: capture ended` — `Not translated — capture ended before it finished`
- `evicted: left the live window` — `Not translated — turn left the live window before it finished`

A finished turn is appended, flushed and synced, in arrival order, once it and
every earlier turn are finished. A turn that is still pending or streaming is
not flushed. A crash keeps the turns already flushed. Stop marks whatever is
still open as `stopped: capture ended` and flushes that too. If the disk has
not finished within the wait, the remainder is left unwritten and the copy
says it may be incomplete. Callers do not write the file themselves. A write
failure is one generic log line — no translation text, no path, no exception
name — and transcription continues. An `error` status also keeps the short
English reason when there is one.
The archive shows the companion beside the session and does not treat it as a
session of its own.

## Privacy and lifecycle

- Off, or asked for but no backend was built: no companion file.
- Local: the turn text and the glossary stay on the machine. A finished turn's
  translation or status is what the companion flushes. Glossary pairs are not
  in that file. In-memory text for a turn still in flight is dropped at Stop
  or when the 15-turn window drops the turn; the companion keeps the status
  for a turn that left the window or was still open at Stop.
- Nothing is sent off the machine: v1 has no external path.
- Stop joins the worker and discards the queue. The companion settles open
  turns and flushes them. A local model is released by its own holder if the
  benchmark found one. ASR still uses `release_models()`. A crash that skips
  Stop leaves the canonical Meeting file as it does today: source lines only,
  header already written (`R45`). The companion keeps the turns already flushed.
- Reset deletes `.env` only (`R22`). A per-meeting switch was never in it.
  The companion under `history/` and translation weights under the storage
  root are the operator's files (`R47`). The app does not delete them.

## Failure cases

| Case | Result |
|---|---|
| Short turn, unsupported mixed or script-less text, a code that disagrees with the script, `yue`, unknown or missing code | `skipped: language uncertain`. Backend not called |
| Mixed text with a capable backend, supported code and at least 1.0 s | Send the entire turn once to the selected target, even when the code matches |
| Single-script `zh` with target Traditional Chinese, or single-script `en` with target English | Screen shows the source line alone. Companion status `skipped: already target` |
| English turn, target Traditional Chinese, Participant armed | Translated. Speaker is not, unless its switch is on. An unselected track is `skipped: track not selected` in the companion and has no second line on screen |
| Backend timeout, HTTP error, empty string, malformed stream, truncated or filtered finish | `error`, partial text cleared. Other backend not called. Source unchanged |
| Queue over depth | `dropped: translator behind` on the turn the policy names. Inference thread did not block |
| Turn aged out of the 15-line window, or the session ended, before the worker finished | In-memory result discarded, stream closed. The companion records `evicted: left the live window` or `stopped: capture ended` on that turn. No write to a different turn or session |
| No local model installed, or its weights missing | The panel is one sentence naming what is missing (`R40`). Start and ordinary ASR are unaffected |
| A session asked for translation and the backend cannot be built | Start succeeds; the running view shows a warning; no thread is created; ASR keeps running |
| Advisor LLM armed, translation off | Advisor path unchanged, including its "never translate" prompt |
| Translation armed, advisor off | No advisor thread is created for the sake of translation |

## Must still work

- `R2` — a translation never changes `role`, and never merges the two tracks.
- `R3`, `R45`, `R49` — the canonical Meeting file, its archive header, and the
  post-meeting prompt stay source-only. A test diffs that file against a session
  that had translation on. The companion is a different file and is created only
  when a backend was built.
- `R22`, `R47` — Reset deletes `.env` only. It leaves `Meeting_<id>.bilingual.md`
  in place.
- `R8`, `R9`, `R10` — both languages still transcribe; the new line is a gist;
  Traditional Chinese is the default target, not a rewritten source.
- `R37` — rejected audio still produces no line and therefore no translation.
- `R38` — new chrome is English. Acceptance of `0017` is what changes the
  content sentence, not this design's mere existence.
- `R50` — no new default weight until a card has been read and a benchmark written
  into `REQUIREMENTS.md`.
- Audio callback, `NPU_LOCK` scope, `inference_queue` behaviour for ASR, advisor
  coalescing, `enforce_offline()`, and `release_models()` stay as they are.
- `Transcribed in <ms>ms` log shape stays parseable.
- `python tools/check_state.py` stays green. v1 adds no `.env` key, so
  `.env.example` and `bootstrap.SETTINGS_FIELDS` do not change, and a test says so.

## Verification

Implemented in `tests/unit/test_translation.py` and `tests/unit/test_translation_wiring.py`,
all against a fake clock and fake backends. Items marked *not built in v1* belong to the
external endpoint and have no test because they have no code. The same files cover the
companion: translation off creates no file; a request with no backend creates no file;
with a backend the canonical Meeting file stays source-only while the companion has the
header and every turn of both tracks; logs and the post-meeting prompt contain no
translation text; create does not overwrite; finished turns flush in arrival order;
Stop settles open turns; a write failure does not stop transcription; Reset leaves the
file in place.

Unit, with a fake clock and a fake backend, no weights and no network:

- Gate table for the rows above, from code, duration, text and backend capability: each script
  class, `en` with Han text, `zh` with Latin text, `yue`, a missing code, 0.99 s
  against 1.0 s. No fake probability is supplied anywhere.
- `TARGET_LANGUAGE` is absent from `bootstrap.SETTINGS_FIELDS` and `.env.example`,
  is read-only after Start, and is back to its default on the next launch.
- The accumulator, fed through a fake backend (no network): whole text so far on every
  update and untrimmed until `done`; a backend returning one plain string is one
  update, not one per character; empty deltas are ignored and an all-empty result is
  an `error`; the length cap; a non-string delta; an exception leaves no exception
  name or source text in the status or the log.
- Deadlines, with a fake clock and a backend whose `next()` never returns: first
  token, idle gap, total, a delayed end-of-stream, and empty deltas that do not
  reset the first-token deadline. Each ends in `error`, clears the partial text and
  leaves **one** pump thread however many turns arrive. The pump recovers when the
  stuck call returns, and a flood of empty or non-empty deltas cannot grow the queue.
- Stop: no write lands afterwards, the queue is discarded, and `backend.close()` runs
  once and never while a backend call is active.
- *Not built in v1:* SSE framing (chunk boundaries inside a multibyte character or a
  line, CRLF/LF/CR, comment lines, multi-line `data:`, `[DONE]`, EOF without it,
  `finish_reason`, malformed JSON, an `error` object, a plain JSON response) and HTTP
  errors.
- A false `set_translation` (aged-out `turn_id`, or an old session id after Stop
  and Start) closes the stream and sets no status on any other turn.
- A local backend that yields pieces drives the same events and the same
  accumulator.
- Translation weights absent: Start is enabled, ASR runs, and the panel names
  the missing file.
- `put_nowait` on a full queue returns, and the dropped id is the one the policy
  names.
- Meeting writer output is identical with translation fields filled.
- Log capture contains status and timings and does not contain the translation
  string.
- An `error` result calls the one backend once and constructs nothing else.
- The module imports no HTTP or socket library, and no `TRANSLATION_*` name exists
  anywhere in it.
- HTML for a `done` turn contains the source and the translation label; HTML for
  `skipped: already target` contains the source and no translation label.

Benchmark, only once the operator has chosen a candidate and authorized its download,
as its own measured entry. Nothing here ran a model.

`bash run_tests.sh` is the regression run for the code change. This document's
whitespace check is `git diff --no-index --check -- /dev/null docs/design/bilingual-subtitles-v1.md`.

## Open, for the operator

- Whether to approve the Gate 3 draft and separately authorize a CPU trial
  after screening the Helsinki EN↔ZH pair with CTranslate2. The Granite trial
  excluded active ASR, so Gate 5 remains open (`V115`).
- Everything else that was open on 2026-12-15 (acceptance, the placeholder constants,
  `yue`, LAN visibility, no external endpoint in v1) was decided that day and is
  recorded in *Decisions locked by the operator*.
