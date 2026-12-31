import threading
import os
import datetime

from advisors import ADVICE_SOURCES, SOURCE_GENERATED, SOURCE_OVERRIDE, SOURCE_RETRIEVED

# What the log calls each kind. The archived transcript is read after the meeting, often by
# someone who was not in it, so the distinction R30 draws on screen has to survive into the file
# -- a generated line quoted back a week later is exactly the case where "which of these was
# pre-written?" stops being obvious.
LOG_LABELS = {
    SOURCE_OVERRIDE: "⚡ Staff override",
    SOURCE_RETRIEVED: "🛡️ Retrieved cue (pre-written)",
    SOURCE_GENERATED: "🤖 Generated — UNVERIFIED",
}


# Translation status of a turn that is not part of the translation track (`docs/decisions/0017`).
# The other statuses live in `translation.py`, which owns the policy; the buffer only needs this one
# because it creates every turn.
TRANSLATION_OFF = "off"


def _empty_slot():
    return {"text": "", "vendor": "", "score": None, "time": "", "is_thinking": False}


class DialogueBuffer:
    def __init__(self, max_history=15):
        """
        🛡️ Core Dialogue Buffer
        max_history: Max number of recent messages to preserve in memory.
        """
        self.max_history = max_history
        # Each entry: {"role", "text", "time"} plus the translation-track keys below. `text` is the
        # verbatim source and the ONLY string the session file, the formatted dialogue and the
        # post-meeting prompt ever see (R3, `docs/decisions/0017`). The translation keys exist in
        # memory for the live display and are never written anywhere.
        self.dialogue = []
        self._provisional = {}  # One display-only source line per input role.
        self._turn_seq = 0  # turn_id counter; restarts at 1 for each session, never reused within one

        # One slot per kind of advisor output, never one shared slot (V24). A single
        # `self.advice` string meant a remote LLM reply arriving seconds later reliably
        # overwrote an already-displayed retrieved cue -- the speaker reads a safe pre-written
        # answer and it is swapped for generated text mid-glance. The merge policy is now
        # explicit and it is "they do not merge": each kind holds its own slot and the renderer
        # shows all of them, labelled (R29, R30, R42).
        self.advice_slots = {source: _empty_slot() for source in ADVICE_SOURCES}
        self.lock = threading.Lock()

        # Session state for persistent saving
        self.session_file = None
        self.session_id = None

    def start_session(self, session_id, history_dir="history", retention=None):
        """Initializes logging array and creates a local markdown file for the session.

        `retention` states whether audio is being kept and where. It is written into the header
        **at Start**, not at Stop, because R45's distinction has to survive a session that ends
        badly: without it, "recorded and later deleted" and "never recorded" are the same file,
        and R4 makes deletion a normal event rather than an anomaly.

        The header also carries the session start to the millisecond. `docs/decisions/0001`
        requires it: a transcript timestamp is only convertible into an offset into a WAV
        against a precise origin, and "jump to this moment" is the whole point of keeping one.
        """
        if not os.path.exists(history_dir):
            os.makedirs(history_dir)

        # Under the lock, because `set_translation` and `add_entry` read these two fields from other
        # threads. `turn_id` restarts at 1 here, while the previous session's entries may still be
        # in the window (this method does not clear it, as it never has). Every entry therefore
        # carries the id of the session that made it, and `set_translation` matches on both -- so
        # a fresh turn 1 can never be confused with a stale turn 1 that is still on screen.
        with self.lock:
            self._provisional.clear()
            self.session_id = session_id
            self._turn_seq = 0
        self.session_file = os.path.join(history_dir, f"Meeting_{session_id}.md")

        started = datetime.datetime.now()
        with open(self.session_file, "w", encoding="utf-8") as f:
            f.write(f"# 🛡️ Staff Officer Meeting Log\n\n")
            f.write(f"- **Date**: {started.strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"- **Session start (precise)**: "
                    f"{started.isoformat(timespec='milliseconds')}\n")
            f.write(f"- **Session ID**: {session_id}\n")
            if retention and retention.get("armed"):
                f.write(f"- **Audio retained**: yes — `{retention.get('directory', '')}`\n")
                for track, path in (retention.get("tracks") or {}).items():
                    f.write(f"  - {track}: `{path}`\n")
            else:
                f.write("- **Audio retained**: no — nothing the transcript dropped can be "
                        "recovered from this session\n")
            f.write("\n---\n\n")
            f.write(f"## 📝 Transcript & Tactical Cues\n\n")

    def finish_session(self, archive_summary=None, prompt_block="", capture_warnings=None):
        """Close the record: what the archive produced, then the post-meeting prompt.

        Separate from the header on purpose: the header states the *intent* while it can still
        be written, and this states the *outcome* -- durations, and any blocks the writer could
        not keep up with. A session that dies without reaching here still says it was armed.

        `prompt_block` is appended last and unconditionally. It costs nothing, sends nothing and
        loads nothing -- writing an instruction into a file is not post-processing, which is why
        it happens without being armed while the work it describes does not happen at all (R15).
        """
        if not self.session_file:
            return
        if capture_warnings:
            self._append("\n---\n\n## Capture warnings\n\n" + "".join(
                f"- **{track}** — {warning}\n" for track, warning in capture_warnings.items()))
        if not archive_summary:
            self._append(prompt_block)
            return
        try:
            with open(self.session_file, "a", encoding="utf-8") as f:
                f.write("\n---\n\n## 🎧 Audio archive\n\n")
                for track, info in archive_summary.items():
                    f.write(f"- **{track}** — `{info.get('path', '')}`\n")
                    f.write(f"  - started {info.get('started_at') or 'never (no frames)'}, "
                            f"{info.get('seconds', 0):.1f} s, "
                            f"{info.get('bytes', 0) / 1_048_576:.1f} MB\n")
                    if info.get("dropped_blocks"):
                        f.write(f"  - ⚠️ **{info['dropped_blocks']} blocks dropped** — this file "
                                f"is not the whole session\n")
                    if info.get("error"):
                        f.write(f"  - ❌ {info['error']}\n")
                f.write("\n")
        except Exception:
            pass
        self._append(prompt_block)

    def _append(self, text):
        """Write a trailing block, or nothing when there is none. Never raises."""
        if not text or not self.session_file:
            return
        try:
            with open(self.session_file, "a", encoding="utf-8") as f:
                f.write(text)
        except Exception:
            pass

    def add_entry(self, role, text):
        """Appends a new transcription entry to memory and persists to the markdown file.

        Returns the new entry's `turn_id`, or `None` when the text was empty and nothing was
        added. The id is what the translation track addresses a turn by (`set_translation`).
        """
        text = text.strip()
        if not text:
            return None

        with self.lock:
            timestamp = datetime.datetime.now().strftime("%H:%M:%S")
            self._provisional.pop(role, None)
            self._turn_seq += 1
            turn_id = self._turn_seq
            self.dialogue.append({
                "role": role, "text": text, "time": timestamp,
                "turn_id": turn_id, "session_id": self.session_id,
                "source_lang": "", "source_script": "",
                "translation": "", "translation_status": TRANSLATION_OFF,
                "translation_error": "",
            })
            
            # Sliding window logic
            if len(self.dialogue) > self.max_history:
                self.dialogue.pop(0)

            # Persist to local markdown
            if self.session_file:
                try:
                    with open(self.session_file, "a", encoding="utf-8") as f:
                        f.write(f"**[{timestamp}] {role}**: {text}\n\n")
                except:
                    pass
            return turn_id

    def set_translation(self, session_id, turn_id, status=None, text=None, error=None,
                        source_lang=None, source_script=None):
        """Update one turn's translation fields. Returns False, changing nothing, when stale.

        **Memory only.** This method opens no file: translated text is display-only and is never
        written to the session record, `history/` or the logs (`docs/decisions/0017`, rule 2).

        Stale means either of two things, and both return False so the caller can stop work:

        - `session_id` is not the live session. `turn_id` restarts at 1 every session, so the id
          alone cannot tell a late result from the previous meeting from a turn of this one.
        - the 15-turn window has already evicted `turn_id`, or the only turn with that id belongs to
          an earlier session that is still in the window (entries carry their own session id).

        A discarded update is never attached to a different turn.
        """
        with self.lock:
            if session_id != self.session_id:
                return False
            for entry in self.dialogue:
                if entry.get("turn_id") == turn_id and entry.get("session_id") == session_id:
                    if status is not None:
                        entry["translation_status"] = status
                    if text is not None:
                        entry["translation"] = text
                    if error is not None:
                        entry["translation_error"] = error
                    if source_lang is not None:
                        entry["source_lang"] = source_lang
                    if source_script is not None:
                        entry["source_script"] = source_script
                    return True
            return False

    def set_advice(self, advice, source=SOURCE_OVERRIDE, vendor="", score=None,
                   is_thinking=False):
        """Fill one advisor slot and persist it, labelled with what produced it.

        `source` must be one of `advisors.ADVICE_SOURCES`; an unknown one is a programming
        error and raises rather than quietly landing somewhere. `is_thinking` marks the slot
        in-flight -- it updates the display and deliberately skips the session log (V25),
        because a pending state is not a proposal anyone made.
        """
        if source not in self.advice_slots:
            raise ValueError(f"unknown advice source: {source!r}")
        with self.lock:
            timestamp = datetime.datetime.now().strftime("%H:%M:%S")
            self.advice_slots[source] = {
                "text": advice,
                "vendor": vendor,
                "score": score,
                "time": timestamp,
                "is_thinking": is_thinking,
            }

            # Append advice to log only when a definitive suggestion is made
            if self.session_file and not is_thinking:
                try:
                    label = LOG_LABELS.get(source, source)
                    with open(self.session_file, "a", encoding="utf-8") as f:
                        f.write(f"> **{label} [{timestamp}]**\n")
                        # Format as blockquote
                        formatted_advice = advice.replace('\n', '\n> ')
                        f.write(f"> {formatted_advice}\n\n")
                        f.write(f"---\n\n")
                except:
                    pass

    def get_advice_slots(self):
        """Snapshot of every advisor slot, keyed by source. Empty slots are present and blank."""
        with self.lock:
            return {source: dict(slot) for source, slot in self.advice_slots.items()}

    def set_provisional(self, role, text):
        with self.lock:
            if text:
                self._provisional[role] = text
            else:
                self._provisional.pop(role, None)

    def live_captions(self):
        """Atomically snapshot finals and the current drafts for the running view only."""
        with self.lock:
            return self.dialogue + [dict(role=role, text=text, provisional=True)
                                    for role, text in self._provisional.items()]

    def get_full_dialogue(self):
        """Returns a snapshot of the raw dialogue dictionaries in memory."""
        with self.lock:
            return list(self.dialogue)
            
    def get_formatted_dialogue(self, max_lines=None):
        """Formats the dialogue into standard text format."""
        with self.lock:
            formatted = []
            
            # Slice window if max_lines is enforced (e.g. for Prompter Auto-Scroll UI)
            target_list = self.dialogue[-max_lines:] if max_lines else self.dialogue
            
            for msg in target_list:
                formatted.append(f"{msg['role']}: {msg['text']}")
            return "\n".join(formatted)

    def get_last_role(self):
        """Retrieves the caller role of the most recent message."""
        with self.lock:
            if not self.dialogue:
                return None
            return self.dialogue[-1]['role']

    def clear(self):
        """Purges memory buffers."""
        with self.lock:
            self.dialogue.clear()
            self._provisional.clear()
            # `_turn_seq` is deliberately NOT reset: `clear()` keeps the session, so restarting the
            # ids would let a late translation of a cleared turn 1 land on the next turn 1. Ids
            # restart only in `start_session`, where the session id changes with them.
            self.advice_slots = {source: _empty_slot() for source in ADVICE_SOURCES}
