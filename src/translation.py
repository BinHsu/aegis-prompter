"""Optional bilingual subtitles, phase 1: a derived, display-only second line under a turn.

Policy lives in `docs/decisions/0017` (accepted 2026-12-15) and the shape in
`docs/design/bilingual-subtitles-v1.md`. The three rules everything here follows:

- **The source is verbatim and primary.** Nothing in this module edits, replaces or reorders a
  transcript line. The translation is a separate field on the same turn, in memory only.
- **Canonical files stay source-only.** Translated text is never written to
  `history/Meeting_<id>.md`, to a log or to the post-meeting prompt, which stay byte-identical to a
  session without translation (**R3**, **R45**, **R49**). The log lines this module emits carry a
  turn id, a status and millisecond timings -- and nothing else.
- **One derived companion.** For a session that actually enabled translation -- a backend was built
  and the service started, not merely asked for -- `BilingualCompanion` writes
  `history/Meeting_<id>.bilingual.md` beside the canonical record: a header that says it is machine
  translation and unverified, then every turn of **both** tracks with its verbatim source line and
  either a labelled translation or the status that explains why there is none. A session without
  translation never creates it. The application never deletes it (**R47**).
- **Nothing here can block capture.** It runs on its own thread, takes no `NPU_LOCK`, and is
  reached from the inference thread through a bounded `put`-style call that never waits.

This module is stdlib only on purpose: importing it loads no model, opens no device and reaches no
network (**R24**, **R25**). v1 is **local CPU only** -- there is no external endpoint code and no
key anywhere in it, by the operator's decision of 2026-12-15.

The registry holds only provisionally reviewed local engines. Preflight checks the selected
installation before offering the switch. The app imports no optional model package until Start.
"""
from dataclasses import dataclass
from typing import Callable
import collections
import datetime
import json
import os
import logging
import queue
import re
import threading
import time

if __package__:
    from .local_artifacts import Artifact
else:
    from local_artifacts import Artifact

logger = logging.getLogger("Translation")

# ---- Roles. Spelled as the transcribers spell them (`global_state.warm_up`) ----
ROLE_SPEAKER = "Speaker (You)"
ROLE_PARTICIPANT = "Participant"

# ---- Target language: the session key `TARGET_LANGUAGE` ----
# Whisper emits one `zh` token and there is no `zh-TW` code (V5). Held for one
# session on `GlobalState.translation`, never in `.env` (`bootstrap.SETTINGS_FIELDS` has no such key
# and a test asserts it stays that way).
TARGET_ZH_TW = "zh-TW"
TARGET_EN = "en"
TARGET_ZH_CN = "zh-CN"
TARGETS = (TARGET_ZH_TW, TARGET_EN, TARGET_ZH_CN)
DEFAULT_TARGET = TARGET_ZH_TW
TARGET_NAMES = {TARGET_ZH_TW: "Traditional Chinese (Taiwan)", TARGET_EN: "English"}
TARGET_NAMES[TARGET_ZH_CN] = "Simplified Chinese (zh-CN, simplified characters only)"
TARGET_LABELS = {TARGET_ZH_CN: "Simplified Chinese", TARGET_ZH_TW: "Traditional Chinese", TARGET_EN: "English"}

# ---- Turn status. `off` is created by the buffer; the rest are decided here ----
STATUS_OFF = "off"
STATUS_PENDING = "pending"
STATUS_STREAMING = "streaming"
STATUS_DONE = "done"
STATUS_SKIPPED_TARGET = "skipped: already target"
STATUS_SKIPPED_UNCERTAIN = "skipped: language uncertain"
STATUS_ERROR = "error"
STATUS_DROPPED = "dropped: translator behind"
# Three statuses that exist for the companion file, so no turn in it is left without an explanation:
# a turn on a track the operator did not select, one still waiting when capture stopped, and one that
# left the 15-turn live window before its translation finished.
STATUS_EXCLUDED = "skipped: track not selected"
STATUS_STOPPED = "stopped: capture ended"
STATUS_EVICTED = "evicted: left the live window"
STATUSES = (STATUS_OFF, STATUS_PENDING, STATUS_STREAMING, STATUS_DONE, STATUS_SKIPPED_TARGET,
            STATUS_SKIPPED_UNCERTAIN, STATUS_ERROR, STATUS_DROPPED, STATUS_EXCLUDED,
            STATUS_STOPPED, STATUS_EVICTED)
# Terminal statuses: nothing further will happen to the turn.
TERMINAL = frozenset(STATUSES) - {STATUS_OFF, STATUS_PENDING, STATUS_STREAMING}

# ---- In-process events, in order, per turn ----
EVENT_SOURCE_DONE = "source_done"
EVENT_TRANSLATION_UPDATE = "translation_update"
EVENT_TRANSLATION_DONE = "translation_done"

# ---- Trial constants. Confirmed by the operator 2026-12-15 as PLACEHOLDERS to benchmark later.
# Each is a number somebody picked, not one anybody measured; none of them is a reason to translate
# a turn the gate says to skip. ----
MIN_DURATION_S = 1.0
QUEUE_DEPTH = 4
FIRST_TOKEN_TIMEOUT_S = 8.0
IDLE_TIMEOUT_S = 8.0
TOTAL_TIMEOUT_S = 30.0
LENGTH_CAP_FACTOR = 4
LENGTH_CAP_EXTRA = 200
MAX_GLOSSARY_PAIRS = 50

SCRIPT_HAN = "han"
SCRIPT_LATIN = "latin"
SCRIPT_MIXED = "mixed"
SCRIPT_NONE = "none"

# CJK Unified Ideographs, Extension A, and Compatibility Ideographs. Kana and Hangul are not Han:
# they fall into `none` and the turn is skipped, which is the safe direction.
_HAN_RANGES = ((0x4E00, 0x9FFF), (0x3400, 0x4DBF), (0xF900, 0xFAFF))


def _is_han(ch):
    cp = ord(ch)
    return any(lo <= cp <= hi for lo, hi in _HAN_RANGES)


def _is_latin(ch):
    return ("a" <= ch <= "z") or ("A" <= ch <= "Z")


def script_class(text):
    """`han`, `latin`, `mixed` or `none`, by counting characters rather than guessing.

    Two characters of a script is the threshold, so one stray letter in a Chinese line (a unit, an
    acronym) does not make a turn `mixed`, but a real code-switch does.
    """
    han = sum(1 for ch in text if _is_han(ch))
    latin = sum(1 for ch in text if _is_latin(ch))
    if han >= 2 and latin >= 2:
        return SCRIPT_MIXED
    if han >= 2:
        return SCRIPT_HAN
    if latin >= 2:
        return SCRIPT_LATIN
    return SCRIPT_NONE


def decide(code, duration_s, text, target, *, supports_mixed=False):
    """The deterministic language gate. Returns `(status, script)`.

    Whisper emits a single language code without a confidence score. For a
    mixed segment that code can match the target even though some words still
    need translation. Route the whole turn only to an explicitly capable
    backend, after checking duration and supported source language (ADR 0017).
    Single-script turns still require agreement with the language code.

    A Simplified `zh` turn is also "already Chinese" for target `zh-TW`: script class cannot tell
    the two apart (V90), and converting script inside a translator would be normalisation (R3).
    """
    script = script_class(text or "")
    if duration_s is None or duration_s < MIN_DURATION_S:
        return STATUS_SKIPPED_UNCERTAIN, script
    if code not in ("en", "zh"):
        return STATUS_SKIPPED_UNCERTAIN, script
    if script == SCRIPT_MIXED:
        return (STATUS_PENDING if supports_mixed is True else STATUS_SKIPPED_UNCERTAIN), script
    if script == SCRIPT_NONE:
        return STATUS_SKIPPED_UNCERTAIN, script
    if (code == "en") != (script == SCRIPT_LATIN):
        return STATUS_SKIPPED_UNCERTAIN, script
    if (target in (TARGET_ZH_TW, TARGET_ZH_CN) and code == "zh") or (target == TARGET_EN and code == "en"):
        return STATUS_SKIPPED_TARGET, script
    return STATUS_PENDING, script


# ---- Per-meeting settings: held on GlobalState for one session, never persisted ----

class TranslationSettings:
    """What the operator chose on the pre-flight panel for this meeting.

    Immutable once built. `enabled` defaults to False and nothing reads it from `.env`: the switch
    is fresh every meeting (`docs/decisions/0017`, rule 1).
    """
    __slots__ = ("enabled", "target_language", "translate_speaker", "glossary", "translator")

    def __init__(self, enabled=False, target_language=DEFAULT_TARGET, translate_speaker=False,
                 glossary=(), translator=None):
        if target_language not in TARGETS:
            raise ValueError(f"TARGET_LANGUAGE must be one of {TARGETS}, got {target_language!r}")
        pairs = normalize_glossary(glossary)
        object.__setattr__(self, "translator", translator)
        object.__setattr__(self, "enabled", bool(enabled))
        object.__setattr__(self, "target_language", target_language)
        object.__setattr__(self, "translate_speaker", bool(translate_speaker))
        object.__setattr__(self, "glossary", pairs)

    def __setattr__(self, name, value):
        raise AttributeError("TranslationSettings is read-only for the session")

    def armed_for(self, role):
        """Participant by default; Speaker (You) only when its own switch is on."""
        if not self.enabled:
            return False
        if role == ROLE_PARTICIPANT:
            return True
        return role == ROLE_SPEAKER and self.translate_speaker

    @classmethod
    def from_arming(cls, value):
        """Accept `None`, a `TranslationSettings` or a plain dict (what `begin_capture` passes)."""
        if value is None:
            return cls()
        if isinstance(value, cls):
            return value
        return cls(**value)


def normalize_glossary(pairs):
    """Validate a glossary into a tuple of `{"source", "target"}` dicts, at most 50 pairs.

    Raises `ValueError` rather than truncating: silently dropping the 51st pair is a glossary that
    quietly stops working for one term.
    """
    out = []
    for pair in pairs or ():
        source = str(pair.get("source", "")).strip()
        target = str(pair.get("target", "")).strip()
        if not source or not target:
            raise ValueError("every glossary pair needs a source and a target")
        out.append({"source": source, "target": target})
    if len(out) > MAX_GLOSSARY_PAIRS:
        raise ValueError(f"a glossary holds at most {MAX_GLOSSARY_PAIRS} pairs, got {len(out)}")
    return tuple(out)


_PAIR_SPLIT = re.compile(r"\s*(?:=|->|\t)\s*")


def parse_glossary(text):
    """Parse the panel's text box -- one `source = target` per line -- into `(pairs, problems)`.

    Blank lines are ignored. A malformed line is reported with its number and left out of `pairs`,
    so the panel can say what is wrong instead of silently using half a glossary.
    """
    pairs, problems = [], []
    for number, raw in enumerate((text or "").splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        parts = _PAIR_SPLIT.split(line, maxsplit=1)
        if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
            problems.append(f"line {number}: expected `source = target`")
            continue
        pairs.append({"source": parts[0].strip(), "target": parts[1].strip()})
    if len(pairs) > MAX_GLOSSARY_PAIRS:
        problems.append(f"{len(pairs)} pairs; the limit is {MAX_GLOSSARY_PAIRS}")
        pairs = pairs[:MAX_GLOSSARY_PAIRS]
    return pairs, problems


def arming_from_inputs(on, target, translate_speaker, glossary_text):
    """The panel's widgets -> `(arming dict or None, glossary problems)`.

    A pure function so the one place that turns widget state into what `start_recording` receives
    is testable without a browser. `None` is off, which is also what every unchecked box returns.
    """
    if not on:
        return None, []
    pairs, problems = parse_glossary(glossary_text)
    return {"enabled": True, "target_language": target,
            "translate_speaker": bool(translate_speaker), "glossary": pairs}, problems


def build_instruction(target, glossary=()):
    """The translator's system instruction, with the glossary appended as JSON.

    The glossary goes here and **only** here. It is never passed as Whisper `initial_prompt`, which
    can be copied out verbatim as a false line (R37) and which the operator ruled out of the live
    path. Whether a given model obeys the glossary clause is unmeasured, and is one of the gates a
    candidate must pass before it is benchmarked.
    """
    lines = [
        f"You translate meeting speech into {TARGET_NAMES[target]}.",
        "Output only the translation of the user's text: no commentary, no quotation marks, no "
        "notes. Keep names, numbers and units as they are.",
    ]
    glossary = normalize_glossary(glossary)
    if glossary:
        lines.append("Glossary. When a pair's `source` string appears in the text, translate it as "
                     "its `target`. Do not insert a `target` whose `source` is not in the text.")
        lines.append(json.dumps(list(glossary), ensure_ascii=False))
    return "\n".join(lines)


# ---- Backends ----

class TranslatorBackend:
    """What the worker needs from a translator. Local CPU only in v1 -- no network client.

    `translate` returns an iterable of text deltas. A backend that cannot stream yields exactly one.
    It must bound its own blocking reads: the worker can compare timestamps *between* deltas but
    cannot interrupt a call that never returns. `close()` is called once at Stop.
    """

    # Explicit capability for both translation directions, never inferred from the model id.
    supports_mixed = False

    def translate(self, text, target, glossary):  # pragma: no cover - interface only
        raise NotImplementedError

    def close(self):
        return None


@dataclass(frozen=True)
class LocalTranslator:
    """Only reviewed local implementations with public AI-BOM entries belong here."""
    maker: str
    country: str
    license: str
    memory: str
    install: str
    installed: Callable[[], bool]
    load: Callable[[str], TranslatorBackend]
    glossary: bool = True
    artifact: Artifact | None = None

    def label(self, name):
        note = "" if self.glossary else " · no glossary"
        return (f"{name} · {self.maker} ({self.country}) · {self.license} · Memory: "
                f"{self.memory} · not yet confirmed on 16 GB · UNVERIFIED{note}")


def _reviewed_translator(spec, maker, country, license, memory, glossary=True):
    return LocalTranslator(maker, country, license, memory,
                           f"python tools/install_pair.py {spec.key} --storage-root PATH",
                           spec.installed, spec.load, glossary, spec)


LOCAL_TRANSLATORS: dict[str, LocalTranslator] = {
    "T1 Apple Translation": _reviewed_translator(
        Artifact("T1", "b1dce0179148a089daab3b18e6db752c54a0cae55f28ed8c00ebf1a2ab3712f8",
                 "apple_translation"),
        "Apple", "USA", "macOS", "33 MB driver + helper, OS services excluded", glossary=False),
    "T2 Gemma 4 E2B Q4_0": _reviewed_translator(
        Artifact("T2", "675cff42a74c774d6cb76f76d8eacb49b48c9b93",
                 "gemma-4-E2B_q4_0-it.gguf", "llama_cpp"),
        "Google", "USA", "Apache-2.0", "1.68 GB peak on 48 GiB"),
    "T6 Hy-MT2 1.8B Q4_K_M": _reviewed_translator(
        Artifact("T6", "6c541cd9ceb0f6ae60efb2c29fb597a498203db1",
                 "Hy-MT2-1.8B-Q4_K_M.gguf", "llama_cpp"),
        "Tencent", "China", "Apache-2.0", "1.12 GB peak on 48 GiB"),
}


# Pair exclusions apply even when both components qualify on their own.
BLOCKED_PAIRS = {
    ("S2", "T2"): "S2 + T2 reached 7.16 GB in paired replay, above the 7 GB budget.",
}


def pair_refusal(speech_model, translator):
    """Resolve actual registry IDs, including when the caller bypasses preflight."""
    entry = LOCAL_TRANSLATORS.get(translator)
    if not entry or not entry.artifact:
        return None
    if __package__:
        from . import model_search
    else:
        import model_search
    speech = model_search.LOCAL_ASR.get(speech_model)
    if speech and speech.artifact:
        key = speech.artifact.key
    elif speech_model == model_search.FAMILIES[-1]["example"]:
        key = "S1"
    else:
        return None
    return BLOCKED_PAIRS.get((key, entry.artifact.key))


def local_backend_status(settings=None):
    if LOCAL_TRANSLATORS:
        return True, ""
    return False, ("No local CPU translation model is configured. Translation stays off; capture "
                   "and transcription are unaffected.")


def build_local_backend(settings=None):
    """An explicit per-meeting selection is the opt-in. Never substitute a different model."""
    if not settings or not settings.enabled:
        return None
    if pair_refusal(os.getenv("ASR_MODEL", "").strip(), settings.translator):
        return None
    entry = LOCAL_TRANSLATORS.get(settings.translator)
    if not entry or not entry.installed() or (settings.glossary and not entry.glossary):
        return None
    return entry.load(settings.target_language)


# ---- The derived bilingual companion: history/Meeting_<id>.bilingual.md ----

COMPANION_SUFFIX = ".bilingual.md"
MACHINE_LABEL = "Machine translation — unverified"

# What the companion says for each status that carries no translation. English chrome (R38).
STATUS_NOTES = {
    STATUS_SKIPPED_TARGET: "Not translated — already in the target language",
    STATUS_SKIPPED_UNCERTAIN: "Not translated — language uncertain",
    STATUS_DROPPED: "Not translated — translator behind",
    STATUS_ERROR: "Not translated — translator error",
    STATUS_EXCLUDED: "Not translated — track not selected",
    STATUS_STOPPED: "Not translated — capture ended before it finished",
    STATUS_EVICTED: "Not translated — turn left the live window before it finished",
}


def companion_path(session_file):
    """`.../Meeting_<id>.md` -> `.../Meeting_<id>.bilingual.md`. Same directory, same stem."""
    stem = session_file[:-len(".md")] if session_file.endswith(".md") else session_file
    return stem + COMPANION_SUFFIX


class BilingualCompanion:
    """The derived bilingual transcript for one session. Created only when translation is enabled.

    **A separate file, and the canonical one is never touched.** `Meeting_<id>.md` keeps its bytes
    (R3, R45, R49); this holds a copy of every turn -- *both* tracks, including a track the operator
    did not select -- with the verbatim source line and then either a labelled machine translation
    or the status that explains why there is none. A reader of this file can therefore always tell
    "not translated" from "translation missing".

    **Disk I/O never runs on a caller's thread.** `register` and `complete` are called from the ASR
    inference thread (skips, drops) and from the translation threads, so they do dictionary
    updates under one short lock and wake a dedicated writer thread; they never open, write,
    flush or fsync anything, and the lock is never held across I/O. A disk that stalls therefore
    stalls the writer thread and nothing else -- not transcription, not the translation display.

    **Crash-safe.** The writer appends, flushes and fsyncs each batch of finished turns as soon as
    it can, so a crash loses at most the turns still in flight, never ones already finished.
    Entries are written in the order turns arrived: a finished turn waits briefly behind an
    unfinished earlier one rather than appearing out of order, and the translation deadlines bound
    that wait. `close()` settles whatever is still open as `stopped`, lets the writer drain, and
    waits for it for a bounded time -- a stalled disk cannot hang Stop, and if it did not finish the
    copy says so in `error` and the remainder is abandoned rather than written late.

    **Memory is released as it is written.** A turn's source and translation are dropped the moment
    they reach disk, so a long meeting holds only the turns still in flight.

    **Never breaks capture, never leaks.** Any failure to write is caught, logged as one generic
    line (no text, no path, no exception name) and recorded in `error`; the file is left as it is.
    Nothing is written after `close()` returns.
    """

    def __init__(self, path, session_id, settings, canonical_name):
        self.path = path
        self.session_id = session_id
        self.settings = settings
        self.canonical_name = canonical_name
        self.error = ""
        self._cv = threading.Condition()
        self._records = {}                  # turn_id -> dict, only turns not yet written
        self._order = collections.deque()   # turn ids in arrival order, only those not yet written
        self._closing = False
        self._abandon = False
        self._failed = False
        self._thread = None

    @classmethod
    def create(cls, path, session_id, settings, canonical_name):
        """Create the file with its header and start the writer. Refuses to overwrite: an existing
        file is the operator's, so this raises `FileExistsError` rather than clobbering it. Called
        from Start, never from the audio or inference threads."""
        self = cls(path, session_id, settings, canonical_name)
        scope = ("Participant and Speaker (You)" if settings.translate_speaker
                 else "Participant only")
        header = [
            f"# 🌐 Bilingual transcript (derived) — {MACHINE_LABEL}",
            "",
            f"- **Canonical verbatim record**: `{canonical_name}` — it is never changed by this "
            f"file, and it contains no translation.",
            f"- **Session ID**: {session_id}",
            f"- **Target language**: {settings.target_language} "
            f"({TARGET_LABELS[settings.target_language]})",
            f"- **Track scope**: {scope}. Every turn of both tracks is listed below; a track that "
            f"was not selected is shown as such.",
            f"- **Glossary**: {len(settings.glossary)} pair(s) used. The pairs are not recorded here.",
            f"- Each turn shows its source line exactly as transcribed, then either the "
            f"{MACHINE_LABEL.lower()} or the reason there is none. Treat the translation as a gist "
            f"aid, never as what was said.",
            "",
            "---",
            "",
        ]
        with open(path, "x", encoding="utf-8") as handle:
            handle.write("\n".join(header))
            handle.flush()
            os.fsync(handle.fileno())
        self._thread = threading.Thread(target=self._run, name="translation-companion",
                                        daemon=True)
        self._thread.start()
        return self

    # -- callers (any thread): memory only, never I/O --

    def register(self, turn_id, role, time_label, text):
        """A transcript turn exists. Called once per turn."""
        with self._cv:
            if self._closing:
                return
            self._records[turn_id] = {"role": role, "time": time_label, "text": text,
                                      "status": None, "translation": "", "error": ""}
            self._order.append(turn_id)

    def complete(self, turn_id, status, translation="", error=""):
        """The turn reached a final state. The first one wins; later calls are ignored."""
        with self._cv:
            record = self._records.get(turn_id)
            if self._closing or record is None or record["status"] is not None:
                return
            record["status"], record["translation"], record["error"] = status, translation, error
            self._cv.notify()

    def close(self, timeout=5.0):
        """Settle every open turn as `stopped`, drain, and refuse all further writes.

        Waits at most `timeout` seconds for the writer. If the disk has not finished by then, the
        remainder is abandoned (never written later) and `error` says the copy may be incomplete.
        """
        with self._cv:
            if self._closing:
                return
            for turn_id in self._order:
                record = self._records[turn_id]
                if record["status"] is None:
                    record["status"] = STATUS_STOPPED
            self._closing = True
            self._cv.notify_all()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=timeout)
            if thread.is_alive():
                with self._cv:
                    self._abandon = True
                    if not self.error:
                        self.error = ("The bilingual copy may be incomplete: the disk had not "
                                      "finished writing when capture stopped.")
                    self._cv.notify_all()
                logger.error("[Translation] companion did not finish before Stop")

    # -- the writer thread: the only code that touches the file after the header --

    def _take(self):
        """Pop the finished prefix and render it. Caller holds the condition's lock."""
        chunks = []
        while self._order and self._records[self._order[0]]["status"] is not None:
            turn_id = self._order.popleft()
            chunks.append(self._render(self._records.pop(turn_id), turn_id))
        return "".join(chunks)

    def _run(self):
        while True:
            with self._cv:
                while not self._abandon and not (
                        self._closing or (self._order
                                          and self._records[self._order[0]]["status"] is not None)):
                    self._cv.wait()
                if self._abandon:
                    self._records.clear()
                    self._order.clear()
                    return
                payload = self._take()
                finished = self._closing and not self._order
            # Outside the lock: a stalled disk blocks this thread and nothing that calls us.
            if payload and not self._failed:
                try:
                    with open(self.path, "a", encoding="utf-8") as handle:
                        handle.write(payload)
                        handle.flush()
                        os.fsync(handle.fileno())
                except Exception:
                    with self._cv:
                        self._failed = True
                        self.error = ("The bilingual copy could not be written; transcription is "
                                      "unaffected.")
                    logger.error("[Translation] companion write failed")
            if finished:
                return

    @staticmethod
    def _render(r, turn_id):
        lines = [f"**[{r['time']}] {r['role']}** (turn {turn_id})", f"Source: {r['text']}"]
        if r["status"] == STATUS_DONE and r["translation"]:
            body = r["translation"].replace("\n", "\n> ")
            lines.append(f"> {MACHINE_LABEL}: {body}")
        else:
            note = STATUS_NOTES.get(r["status"], f"Not translated — {r['status']}")
            if r["status"] == STATUS_ERROR and r["error"]:
                note += f" ({r['error']})"
            lines.append(f"> {note}")
        return "\n".join(lines) + "\n\n"


# ---- Worker ----

# How long the supervisor waits for the pump to be free before it gives up on a turn. Real seconds,
# not the injected clock: it bounds how long a stuck backend can hold a queued turn.
PUMP_GRACE_S = 0.5
# Real-time poll between checks of the (injectable) clock. Small, so a test that advances a fake
# clock sees the deadline fire promptly.
_POLL_S = 0.02


class _Item:
    __slots__ = ("role", "turn_id", "text", "queued_at")

    def __init__(self, role, turn_id, text, queued_at):
        self.role = role
        self.turn_id = turn_id
        self.text = text
        self.queued_at = queued_at


# Most results the pump may have waiting for the supervisor. Bounded so a backend that floods the
# run -- millions of tiny deltas -- can never grow memory without limit; the pump simply waits.
RESULTS_MAXSIZE = 64


class _Run:
    """One attempt to translate one turn, shared between the supervisor and the pump."""
    __slots__ = ("item", "results", "cancelled")

    def __init__(self, item):
        self.item = item
        self.results = queue.Queue(maxsize=RESULTS_MAXSIZE)
        self.cancelled = threading.Event()

    def put(self, message):
        """Hand one message to the supervisor. Waits while the queue is full, but never past a
        cancellation: a run nobody is reading any more must not pin the pump on a full queue."""
        while not self.cancelled.is_set():
            try:
                self.results.put(message, timeout=_POLL_S)
                return True
            except queue.Full:
                continue
        return False


class TranslationWorker:
    """One bounded FIFO, one supervisor thread, one pump thread -- for one session.

    **Why two threads.** A backend's `next()` can block forever, and a deadline that is only checked
    *between* deltas never fires on a call that never returns. So the **pump** is the only code that
    ever calls into the backend, and it hands each delta to the **supervisor** stamped with the
    clock. The supervisor owns every deadline, every buffer write and every status, and it never
    calls the backend. A stalled backend therefore costs one stuck pump thread and nothing else.

    **Bounded when stuck.** There is exactly one pump for the life of the session, never one per
    blocked turn. While it is occupied by an abandoned call, new turns wait up to `PUMP_GRACE_S` and
    are then marked `dropped: translator behind`; the queue stays bounded and the inference thread
    is never involved. When the stuck call finally returns, the pump sees it was abandoned, closes
    its stream and becomes free again.

    **Stop.** `stop()` closes the door under the write lock, so nothing -- not a late delta, not a
    queued turn -- writes to the buffer afterwards. `backend.close()` is never called while a
    backend call is in flight: if the pump is busy, *it* calls `close()` the moment that call
    returns.

    Never takes `NPU_LOCK` and is never on the audio callback. The inference thread's only new work
    is `submit`, which never waits.

    Drop policy when the queue is full, `QUEUE_DEPTH` deep:

    - a new `Participant` turn evicts the oldest queued `Speaker` turn if there is one, else the
      oldest queued turn;
    - a new `Speaker` turn evicts the oldest queued `Speaker` turn, and never a `Participant` one;
      if there is none, the new turn itself is the one dropped;
    - the turn being translated right now is not in the queue and is never touched.

    **Logs carry a turn id, a status and millisecond timings -- nothing else.** No role, no reason
    text, no exception name, no translation, no glossary: any of those can quote the transcript.
    """

    def __init__(self, buffer, backend, settings, session_id, clock=time.monotonic,
                 on_event=None, depth=QUEUE_DEPTH, autostart=True, pump_grace_s=PUMP_GRACE_S,
                 on_terminal=None):
        self.buffer = buffer
        self._on_terminal = on_terminal
        self.backend = backend
        self.settings = settings
        self.session_id = session_id
        self._clock = clock
        self._on_event = on_event
        self.depth = depth
        self._pump_grace_s = pump_grace_s
        self._queue = collections.deque()
        self._cond = threading.Condition()
        self._write_lock = threading.Lock()
        self._closed = False
        self._thread = None
        self._pump = None
        self._pump_jobs = queue.Queue()
        self._pump_idle = threading.Event()
        self._pump_idle.set()
        self._close_when_idle = False
        self._backend_closed = False
        self._pump_lock = threading.Lock()
        if autostart:
            self._thread = threading.Thread(target=self._run, name="translation-worker",
                                            daemon=True)
            self._thread.start()

    # -- producer side (inference thread) --

    def submit(self, role, turn_id, text):
        """Queue a turn. Never blocks. Returns `True` if it is queued, `False` if it was dropped."""
        item = _Item(role, turn_id, text, self._clock())
        victim = None
        queued = True
        with self._cond:
            if self._closed:
                return False
            if len(self._queue) >= self.depth:
                speakers = [i for i in self._queue if i.role == ROLE_SPEAKER]
                if role == ROLE_PARTICIPANT:
                    victim = speakers[0] if speakers else self._queue[0]
                elif speakers:
                    victim = speakers[0]
                else:
                    victim, queued = item, False
                if victim is not item:
                    self._queue.remove(victim)
            if queued:
                self._queue.append(item)
                self._cond.notify()
        if victim is not None:
            self._finish(victim, STATUS_DROPPED)
        return queued

    def pending(self):
        with self._cond:
            return len(self._queue)

    # -- guarded writes: the only path to the buffer --

    def _write(self, item, **fields):
        """`set_translation`, unless Stop has closed the door. Returns whether it landed."""
        with self._write_lock:
            if self._closed:
                return False
            return self.buffer.set_translation(self.session_id, item.turn_id, **fields)

    def _emit(self, event, turn_id, status):
        if self._on_event is not None:
            try:
                self._on_event(event, self.session_id, turn_id, status)
            except Exception:
                logger.error("[Translation] event listener failed")

    def _terminal(self, item, status, translation="", error=""):
        """Tell the owner of the companion that this turn is finished, unless Stop got there first.

        Independent of whether the live window still holds the turn: the companion keeps its own
        copy of every turn, so an evicted turn's real outcome is still recorded.
        """
        if self._on_terminal is not None and not self._closed:
            try:
                self._on_terminal(item.turn_id, status, translation, error)
            except Exception:
                logger.error("[Translation] terminal listener failed")

    def _finish(self, item, status, error=""):
        """Terminal state. Clears any partial text so half a sentence never lingers."""
        applied = self._write(item, status=status, text="", error=error)
        if applied:
            self._emit(EVENT_TRANSLATION_DONE, item.turn_id, status)
            logger.info("[Translation] turn %s status=%s", item.turn_id, status)
        self._terminal(item, status, "", error)
        return applied

    # -- supervisor thread --

    def _run(self):
        while True:
            with self._cond:
                while not self._queue and not self._closed:
                    self._cond.wait(timeout=0.2)
                if self._closed:
                    return
                item = self._queue.popleft()
            try:
                self.handle(item)
            except Exception:  # the supervisor must outlive one bad turn
                logger.error("[Translation] turn %s status=%s", item.turn_id, STATUS_ERROR)
                self._finish(item, STATUS_ERROR, error="translator failed")

    def run_pending(self):
        """Process everything queued, on the calling thread. For tests with `autostart=False`."""
        while True:
            with self._cond:
                if not self._queue:
                    return
                item = self._queue.popleft()
            self.handle(item)

    def handle(self, item):
        """Translate one turn under the first-token, idle and total deadlines."""
        if not self._pump_idle.wait(timeout=self._pump_grace_s):
            self._finish(item, STATUS_DROPPED)  # the pump is stuck on an abandoned call
            return
        # Stamped BEFORE the pump can run: the pump stamps every delta with the same clock, and a
        # `started` taken after it could be later than the first delta's stamp.
        started = self._clock()
        run = _Run(item)
        self._start_pump_job(run)
        cap = len(item.text) * LENGTH_CAP_FACTOR + LENGTH_CAP_EXTRA
        parts = []
        first_token_ms = None
        last = started  # last NON-EMPTY delta; empty ones are not progress and never reset it

        def fail(reason):
            run.cancelled.set()
            self._finish(item, STATUS_ERROR, error=reason)

        while True:
            if self._closed:
                run.cancelled.set()
                return
            limit = FIRST_TOKEN_TIMEOUT_S if first_token_ms is None else IDLE_TIMEOUT_S
            try:
                kind, value, stamp = run.results.get(timeout=_POLL_S)
            except queue.Empty:
                now = self._clock()
                if now - last > limit or now - started > TOTAL_TIMEOUT_S:
                    fail("timeout")
                    return
                continue
            # Judged by when the delta ARRIVED (the pump stamps it), not by when this thread got
            # around to reading it, so a fast backend is never penalised for a slow supervisor.
            if stamp - last > limit or stamp - started > TOTAL_TIMEOUT_S:
                fail("timeout")
                return
            if kind == "exc":
                fail("translator failed")
                return
            if kind == "eof":
                break
            if not isinstance(value, str):
                fail("malformed backend output")
                return
            if not value:
                continue
            last = stamp
            if first_token_ms is None:
                first_token_ms = (stamp - started) * 1000
            parts.append(value)
            so_far = "".join(parts)
            if len(so_far) > cap:
                fail("translation too long")
                return
            if not self._write(item, status=STATUS_STREAMING, text=so_far):
                run.cancelled.set()
                # Stale or stopped: no live turn to put a status on. Stopped is the service's to
                # record; a turn that left the window is evicted, and the work is abandoned.
                self._terminal(item, STATUS_EVICTED)
                return
            self._emit(EVENT_TRANSLATION_UPDATE, item.turn_id, STATUS_STREAMING)

        final = "".join(parts).strip()
        if not final:
            self._finish(item, STATUS_ERROR, error="empty translation")
            return
        landed = self._write(item, status=STATUS_DONE, text=final, error="")
        # Finished work is kept: even if the window just evicted the turn, the companion has it.
        self._terminal(item, STATUS_DONE, final)
        if landed:
            self._emit(EVENT_TRANSLATION_DONE, item.turn_id, STATUS_DONE)
            logger.info("[Translation] turn %s status=%s queued_ms=%.0f first_token_ms=%s "
                        "done_ms=%.0f", item.turn_id, STATUS_DONE,
                        (started - item.queued_at) * 1000,
                        "-" if first_token_ms is None else f"{first_token_ms:.0f}",
                        (self._clock() - started) * 1000)

    # -- pump thread: the only code that calls into the backend --

    def _start_pump_job(self, run):
        with self._pump_lock:
            if self._pump is None:
                self._pump = threading.Thread(target=self._pump_loop, name="translation-pump",
                                              daemon=True)
                self._pump.start()
            self._pump_idle.clear()
            self._pump_jobs.put(run)

    def _pump_loop(self):
        while True:
            run = self._pump_jobs.get()
            if run is None:
                return
            stream = None
            try:
                produced = self.backend.translate(run.item.text, self.settings.target_language,
                                                  self.settings.glossary)
                # A backend that cannot stream may return one plain string. Iterating a `str`
                # would yield single characters -- many updates, none of them a translation -- so
                # a bare string is exactly one delta.
                stream = iter([produced] if isinstance(produced, str) else produced)
                while not run.cancelled.is_set():
                    try:
                        delta = next(stream)
                    except StopIteration:
                        break
                    if delta == "":
                        # An empty delta is not progress and is not forwarded: it cannot reset a
                        # deadline and cannot flood the queue. The supervisor's own clock check
                        # is what ends a backend that only ever emits these.
                        continue
                    if not run.put(("delta", delta, self._clock())):
                        break
                run.put(("eof", None, self._clock()))
            except Exception:
                run.put(("exc", None, self._clock()))
            finally:
                closer = getattr(stream, "close", None)
                if closer is not None:
                    try:
                        closer()
                    except Exception:
                        pass
                self._pump_idle.set()
            if self._close_when_idle:
                self._close_backend_once()
                return

    def _close_backend_once(self):
        with self._pump_lock:
            if self._backend_closed:
                return
            self._backend_closed = True
        try:
            self.backend.close()
        except Exception:
            logger.error("[Translation] backend close failed")

    def stop(self, join_timeout=5.0):
        """Stop the session's translation: no more writes, queue discarded, backend released.

        `backend.close()` runs only when no backend call is in flight. If the pump is stuck inside
        one, the pump closes the backend itself when that call returns, so Stop never races it.
        """
        with self._write_lock:
            self._closed = True  # from here on no write can land, whoever tries
        with self._cond:
            self._queue.clear()
            self._cond.notify_all()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=join_timeout)
        self._close_when_idle = True
        if self._pump_idle.is_set():
            self._pump_jobs.put(None)
            if self._pump is not None and self._pump is not threading.current_thread():
                self._pump.join(timeout=join_timeout)
            self._close_backend_once()
        # else: the pump is mid-call; it sees `_close_when_idle` and closes after the call returns.


class TranslationService:
    """The seam between a finished transcript turn and the worker: gate, record, enqueue.

    `on_turn` is what the transcriber's inference thread calls after `add_entry` returns. It does a
    few dictionary writes and at most one non-blocking `submit`; a failure inside it is logged by
    the caller and cannot reach the transcript.

    **It sees every turn of both tracks**, not just the armed one. A track the operator did not
    select is recorded as `skipped: track not selected` and listed in the companion with its source
    line, so the derived file is a complete transcript rather than the translated half of one.

    Owns the optional `BilingualCompanion` and settles it: every finished turn is handed over as it
    finishes, and `shutdown` marks whatever is still open as stopped. Nothing is written after
    `shutdown`, whichever thread tries.
    """

    def __init__(self, buffer, backend, settings, session_id, clock=time.monotonic,
                 on_event=None, depth=QUEUE_DEPTH, autostart=True, companion=None):
        self.buffer = buffer
        self.settings = settings
        self.session_id = session_id
        self.supports_mixed = getattr(backend, "supports_mixed", False) is True
        self.companion = companion
        self._on_event = on_event
        self._lock = threading.Lock()
        self._open = set()      # turn ids registered here and not yet finished
        self._closed = False
        self.worker = TranslationWorker(buffer, backend, settings, session_id, clock=clock,
                                        on_event=on_event, depth=depth, autostart=autostart,
                                        on_terminal=self._terminal)

    @property
    def companion_error(self):
        return self.companion.error if self.companion is not None else ""

    def _time_label(self, turn_id):
        for entry in self.buffer.get_full_dialogue():
            if entry.get("turn_id") == turn_id and entry.get("session_id") == self.session_id:
                return entry.get("time", "")
        return datetime.datetime.now().strftime("%H:%M:%S")

    def _terminal(self, turn_id, status, translation="", error=""):
        with self._lock:
            if self._closed or turn_id not in self._open:
                return
            self._open.discard(turn_id)
        if self.companion is not None:
            self.companion.complete(turn_id, status, translation, error)

    def on_turn(self, role, turn_id, text, source_lang, duration_s):
        """Gate one accepted transcript turn. Returns the status it was given, or `None` if untouched.

        Turns that `is_acceptable` or the voice gate rejected never reach `add_entry` and so never
        reach here (R37). A turn on a track that is not armed is recorded as excluded rather than
        ignored, so the companion can say so.
        """
        if turn_id is None:
            return None
        with self._lock:
            if self._closed:
                return None
            self._open.add(turn_id)
        if self.companion is not None:
            self.companion.register(turn_id, role, self._time_label(turn_id), text)
        if self._on_event is not None:
            self._on_event(EVENT_SOURCE_DONE, self.session_id, turn_id, STATUS_OFF)

        if not self.settings.armed_for(role):
            status, script = STATUS_EXCLUDED, script_class(text or "")
        else:
            status, script = decide(source_lang, duration_s, text, self.settings.target_language,
                                    supports_mixed=self.supports_mixed)
        applied = self.buffer.set_translation(self.session_id, turn_id, status=status,
                                              source_lang=source_lang or "",
                                              source_script=script)
        if status == STATUS_PENDING:
            if applied:
                if not self.worker.submit(role, turn_id, text):
                    # Dropped (it already has its status and its companion entry) or the worker is
                    # closed; a closed worker is settled by `shutdown`.
                    pass
            else:
                self._terminal(turn_id, STATUS_EVICTED)
            return status
        if self._on_event is not None:
            self._on_event(EVENT_TRANSLATION_DONE, self.session_id, turn_id, status)
        logger.info("[Translation] turn %s status=%s", turn_id, status)
        self._terminal(turn_id, status)
        return status

    def shutdown(self):
        """Stop the worker, then settle every open turn as stopped. Nothing writes afterwards."""
        self.worker.stop()          # closes the door on the worker's own writes first
        with self._lock:
            self._closed = True
            left = sorted(self._open)
            self._open.clear()
        for turn_id in left:
            self.buffer.set_translation(self.session_id, turn_id, status=STATUS_STOPPED, text="")
            if self.companion is not None:
                self.companion.complete(turn_id, STATUS_STOPPED)
        if self.companion is not None:
            self.companion.close()
