# 0017 — Optional bilingual subtitles: translation may exist as a derived display track

- **Status:** accepted
- **Decided:** 2026-12-15 by the operator, after it was drafted as proposed the same day
- **Follows from:** R2, R3, R4, R8, R9, R22, R37, R38, R41, R43, R45, R46, R47, R49, R50, V57
- **Narrows:** [`docs/decisions/0003`](0003-interface-language-is-english.md) — one sentence of its Decision
  section, and nothing else in it
- **Relies on:** [`docs/decisions/0012`](0012-the-asr-model-is-whisper-large-v3-turbo-on-supply-chain-grounds.md)
  for the R50 supply-chain exclusion (rule 8)
- **Scope:** Phase 1 only. The live line is a derived track; when translation actually runs, a
  separate companion file keeps it (rule 2, amended later the same day)
- **Design:** [`docs/design/bilingual-subtitles-v1.md`](../design/bilingual-subtitles-v1.md) (the
  backend matrix, data model, queue policy and UI live there, not here)

## Context

`docs/decisions/0003` settled that the interface is English and that content keeps the language it
arrived in. It also wrote one sentence that is broader than the problem it was solving:

> Nothing translates or normalises it; doing so would discard part of what was captured (**R3**).

**R38** repeats it as a requirement: *"nothing may translate or normalise [content]"*.

The sentence was written to stop two things: a Chinese interface, and a pipeline that rewrites what
was said. Neither is in question here. What is in question is a third thing the sentence also
forbids by its wording: showing the operator a **second, clearly labelled line** under a transcript
line, in the language they read, while the first line stays exactly as heard. The operator's case is
an English-speaking meeting read by someone who wants Traditional Chinese beside it (**R8**, **R10**),
and the reverse.

The reason `0003` gives is the test. Translation *replacing* the transcript discards what was said.
Translation *beside* it discards nothing. `0003`'s own reasoning therefore permits the second shape
and only its wording forbids it. This record narrows the wording and leaves the reasoning intact.

## Decision

**Translation is allowed as an optional, parallel, derived display track. It never replaces, edits
or reorders the source transcript.** Eight rules bound it; each is the thing a later reader would
otherwise have to guess.

1. **Off by default.** A fresh install, a reset and an upgrade all start with no translation, no
   translator loaded and nothing downloaded for it. Turning it on is a per-meeting choice on the
   pre-flight panel (**R27**), and it is **fresh each meeting**: the switch is not sticky, is not
   written to `.env`, and reads off at every launch and after every Stop. Pressing Start commits
   whatever the operator set for that meeting and nothing carries to the next one. Because no choice
   persists, there is no sticky state for **R46** to disclose; the panel simply shows the switch off.
2. **The canonical file stays source-only. A companion file exists only when translation
   actually runs.** Amended later on 2026-12-15, after the operator asked that the translation
   also be kept, as a copy or a larger bilingual transcript. The morning wording, quoted rather
   than deleted:

   > Display-only. Translation text is never persisted. … Translated text is not written to any
   > Meeting file, any session record or any log … Persisting translations is out of scope for v1.

   What stands:

   - `history/Meeting_<id>.md`, the operational logs and the post-meeting prompt stay source-only,
     byte-identical to a meeting with translation off (**R3**, **R45**, **R49**). No translation
     text is written to that file or to the logs. Logs may still record a turn id, a status and
     timings, never the translated text. The translation is still a separate field on the turn,
     never merged into the source field.
   - When translation is off, or was asked for but no backend was built, `history/Meeting_<id>.bilingual.md`
     is not created.
   - When a backend is built and the service starts, that companion is created beside the canonical
     file and is not overwritten if it already exists. Its header says it is a derived bilingual
     transcript, `Machine translation — unverified`, names the canonical file, the target language
     and the track scope, and states how many glossary pairs were used without writing the pairs.
   - Every turn that reaches the transcript is included, both tracks, including a track that was
     not selected. A completed turn is appended and flushed, in arrival order, once it and every
     earlier turn are finished: the verbatim source, then either a labelled translation or a status
     (`skipped: already target`, `skipped: language uncertain`, `skipped: track not selected`,
     `dropped: translator behind`, `error`, `stopped: capture ended`, `evicted: left the live
     window`). A turn still pending or streaming is not flushed. A crash keeps the turns already
     flushed. Stop settles whatever is still open and flushes that too. A write failure is logged
     without the translation text and does not stop transcription.
   - Reset deletes `.env` only (**R22**). The companion is an operator artifact under `history/`
     and no application path deletes it (**R47**).
3. **Participant by default.** The default is to translate the `Participant` track only. Translating
   `Speaker (You)` is a separate switch. The tracks stay unmixed (**R2**) and a translation never
   crosses from one track to the other.
4. **Translate a complete mixed turn only when the backend supports it.** Amended
   2026-12-24. An English or Mandarin language code describes the entire segment,
   so it cannot rule out a switch within the sentence. For a segment of at least
   1.0 s containing both Han and Latin text under the design's thresholds, send
   the whole source to a capable translator once, even when the code matches the
   target. Show the result only on the derived track and in the companion (rule 2).
   A single-language turn already in the target gets `skipped: already target`.
   Report `skipped: language uncertain` for short or scriptless turns, missing
   duration, unrecognized or missing language code, a single-script mismatch,
   or mixed text the backend cannot handle. Leave the source untouched.
5. **Local first, and CPU first.** The first backend benchmarked is a local model on CPU, because
   inference on this machine is serialised through `NPU_LOCK` and one GPU (**V57**), and a
   translator contending with `mlx_whisper` would move the queue rather than remove it. A local
   backend must not take `NPU_LOCK` in a way that delays ASR, and a translation worker must never
   block the audio callback or the transcriber's queue. The exact backend is chosen by the operator
   from the matrix in the design document.
6. **External translation is not built in v1; if it is ever added it is a separate, explicit
   opt-in, with its own arming.** The operator decided on 2026-12-15 that v1 is local CPU only: no
   endpoint setting, no key, no HTTP client, and no off-machine translation path at all. A later
   record would have to introduce one. The rule it would have to meet, kept here so it is not
   re-derived: an OpenAI-compatible endpoint may translate only when the operator has configured it for translation specifically, and the
   pre-flight panel states that meeting text leaves the machine, using the same off-machine verdict
   the advisor slots use (`app.points_off_machine`) and the warning kind **R41** already names. It
   is a **different switch** from the advisor's LLM slot: arming one never arms the other, and an
   endpoint typed for advice is not reused for translation by default. **R4** stays as the
   rationale — whatever leaves the machine leaves because someone chose to send it — and **R50**
   applies to every weight and loader package the product itself downloads for this.
7. **No automatic fallback between backends.** If the chosen backend is slow, unreachable or
   erroring, the turn shows an error status and the operator sees it. The product does not quietly
   retry on the other backend, and in particular **never falls from local to external**: that would
   turn an offline setting into an off-machine one with no one choosing it.
8. **No PRC-hosted translation service and no PRC-origin weights in v1.** **R50** binds anything
   the product downloads or imports by default, and `docs/decisions/0012` is the survey and the
   reasoning, including the operator's clarification that the rule's intent is to reduce this
   exposure, not to tick a box. v1 therefore excludes PRC-hosted translation endpoints and any
   translation model whose weights or loader package originate from a PRC vendor or maintainer, from
   the shipped default and from the benchmark candidate list alike. An external endpoint the operator
   types in themselves stays their call under **R4** and **R31**, as with the advisor slot, and the
   product asserts no vendor there. Candidates in the design document must show provenance against
   `0012`'s standard before they are benchmarked.

## What this does not change

- **`0003`'s interface rule.** The interface stays English. A translation is content, rendered in the
  content pane; the labels around it are still English chrome.
- **R37.** Non-speech must not become an utterance, and a translation line must not be generated for
  a line the gate rejected. A translator sits strictly downstream of the transcript and can add
  nothing to it.
- **R9.** Live quality is still not a goal. A machine translation is a gist aid, shown as such, and
  the post-meeting pass (**R49**) remains the place a human reads the result.
- **The glossary and ASR.** Any glossary for translation goes in the translator's prompt. It does not
  go into the ASR prompt, where the operator has already ruled context biasing out of the live path.
- **`AdvisorPipeline`.** The translator is its own worker. The advisor pipeline coalesces and drops
  older utterances by design and watches only `Participant`, which is the wrong behaviour for a
  subtitle track, so it is not reused.

## What acceptance changed

Accepted 2026-12-15, and the three follow-ups this record had asked for were done in the same change:

| File | Change |
|---|---|
| `docs/decisions/0003-…` | One line added, `Narrowed by: 0017`, and nothing else |
| `REQUIREMENTS.md` **R38** | Rewritten by the operator's decision, quoting the old clause |
| `REQUIREMENTS.md` **R43** | One exception added: the translation line may be shown to LAN browsers, and the cleartext disclosure now says so |

**R43 was not named in the draft and is here because the draft missed it.** The translation is not
in the transcript, and **R43** forbade rendering anything to a remote browser that is not. The
operator approved showing it to LAN browsers, so the requirement carries the exception rather than
the implementation quietly breaking it.

## Alternatives considered

| Option | Why not |
|---|---|
| Leave `0003` untouched and treat translation as "not content" | It *is* content — it is rendered in the transcript pane. Calling it chrome would be the quiet reinterpretation this repository rejects |
| Replace the source line with the translation when the languages differ | Discards what was said. This is exactly what `0003` was written to prevent, and **R3** with it |
| Reuse `AdvisorPipeline` for translation | Single-slot coalescing mailbox: it drops utterances, which for subtitles reads as missing lines |
| On by default, local only | Loads a model on every Start and contends with ASR for a feature most meetings do not use. Off was never neutral for the gate (`0015`), but here it is: nothing is invented without it |
| Automatic fallback from local to external when local is slow | Silent change from offline to off-machine. Rule 7 |
| Keep the translation only in memory for the meeting | That was rule 2 on the morning of 2026-12-15. The operator replaced it the same day: the canonical file stays untouched, and a companion file keeps the derived copy |

## Open and not decided here

Tracked in `STATE.md` until the operator answers, and then in a record that supersedes or amends this
one:

- Which local backend, and whether it fits beside `mlx_whisper` and the voice gate on a 16 GB machine
  (design document, candidate gates; **not measured** — the CPU benchmark in rule 5 is the first
  work after a model is chosen and its download is authorized).
- Whether an overlay or floating bar is ever wanted; the design document defers it.

**Closed by the operator on 2026-12-15, so no longer open:** the canonical transcript stays
source-only, and a companion file keeps the translation when translation actually runs (rule 2,
amended later the same day); v1 builds no external endpoint (rule 6); the placeholder constants —
1.0 s, queue depth 4, the 8 s and 30 s timeouts, the 4× + 200 length cap, 50 glossary pairs — stand
until a benchmark replaces them.
