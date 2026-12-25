"""Optional bilingual subtitles, phase 1 core (`docs/decisions/0017`, `docs/design/bilingual-subtitles-v1.md`).

Everything here runs against fakes: a fake clock, a fake streaming or non-streaming backend, no
weights, no network, no MLX and no audio device. `translation.py` is stdlib only, so none of this
needs the heavy stack.

The checks that matter most are the ones that can fail silently in production -- a status that
never appears, a late result landing on the wrong turn, translated text reaching a file or a log.
Each of those has a test that asserts the *absence*, and was exercised against a deliberately
broken implementation before being trusted (see the report that accompanies this change).
"""
import builtins
import inspect
import json
from pathlib import Path
import logging
import os
import re
import sys
import threading
import time

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "src"))

import bootstrap  # noqa: E402
import translation as tr  # noqa: E402
from dialogue_buffer import DialogueBuffer  # noqa: E402


# ---------------------------------------------------------------- helpers

class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t

    def advance(self, dt):
        self.t += dt


def wait_for(predicate, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


class Backend(tr.TranslatorBackend):
    """A scripted backend. `script(text, calls)` is a generator function run on the pump thread."""

    def __init__(self, script):
        self.script = script
        self.calls = 0
        self.active = 0
        self.closed = 0
        self.closed_while_active = False
        self.stream_closed = 0
        self._lock = threading.Lock()

    def translate(self, text, target, glossary):
        with self._lock:
            self.calls += 1
            self.active += 1
        backend = self

        def gen():
            try:
                yield from backend.script(text, backend.calls)
            finally:
                with backend._lock:
                    backend.active -= 1
                    backend.stream_closed += 1
        return gen()

    def close(self):
        with self._lock:
            if self.active:
                self.closed_while_active = True
            self.closed += 1


def say(*deltas):
    def script(text, calls):
        yield from deltas
    return script


@pytest.fixture
def env(tmp_path):
    buffer = DialogueBuffer(max_history=15)
    buffer.start_session("S1", history_dir=str(tmp_path / "history"))
    return buffer, str(tmp_path / "history")


def settings(**kw):
    kw.setdefault("enabled", True)
    return tr.TranslationSettings(**kw)


_WORKERS = []


@pytest.fixture(autouse=True)
def _stop_every_worker():
    """Idle pump threads wait on a queue forever; stop whatever a test built so none leak."""
    yield
    while _WORKERS:
        _WORKERS.pop().stop(join_timeout=1.0)


def worker_for(buffer, backend, clock=None, events=None, **kw):
    kw.setdefault("autostart", False)
    kw.setdefault("pump_grace_s", 0.3)
    w = _worker_for(buffer, backend, clock, events, **kw)
    _WORKERS.append(w)
    return w


def _worker_for(buffer, backend, clock=None, events=None, **kw):
    return tr.TranslationWorker(
        buffer, backend, kw.pop("settings", settings()), buffer.session_id,
        clock=clock or Clock(),
        on_event=(lambda *e: events.append(e)) if events is not None else None, **kw)


def add_turn(buffer, role="Participant", text="hello there everyone"):
    return buffer.add_entry(role, text)


def entry(buffer, turn_id):
    return next(e for e in buffer.get_full_dialogue() if e["turn_id"] == turn_id)


# ---------------------------------------------------------------- script class and the gate

@pytest.mark.parametrize("text,expected", [
    ("hello world", tr.SCRIPT_LATIN),
    ("今天開會", tr.SCRIPT_HAN),
    ("我們用 Python 寫", tr.SCRIPT_MIXED),
    ("12345 !!", tr.SCRIPT_NONE),
    ("", tr.SCRIPT_NONE),
    ("好", tr.SCRIPT_NONE),            # one Han character is not enough to call a script
    ("a", tr.SCRIPT_NONE),
    ("今天開會 ok", tr.SCRIPT_MIXED),  # four Han and two Latin letters is a real code-switch
    ("今天開會 k", tr.SCRIPT_HAN),     # one stray Latin letter is not
    ("こんにちは", tr.SCRIPT_NONE),     # kana is not Han: skipped, the safe direction
])
def test_script_class(text, expected):
    assert tr.script_class(text) == expected


GATE_ROWS = [
    # code, duration, text, target, expected status
    ("en", 3.0, "please open the budget", "zh-TW", tr.STATUS_PENDING),
    ("zh", 3.0, "請打開預算表", "en", tr.STATUS_PENDING),
    ("zh", 3.0, "請打開預算表", "zh-TW", tr.STATUS_SKIPPED_TARGET),
    ("en", 3.0, "please open the budget", "en", tr.STATUS_SKIPPED_TARGET),
    ("en", 0.99, "please open the budget", "zh-TW", tr.STATUS_SKIPPED_UNCERTAIN),
    ("en", 1.0, "please open the budget", "zh-TW", tr.STATUS_PENDING),
    ("yue", 3.0, "請打開預算表", "zh-TW", tr.STATUS_SKIPPED_UNCERTAIN),
    ("yue", 3.0, "please open the budget", "en", tr.STATUS_SKIPPED_UNCERTAIN),
    ("ja", 3.0, "please open the budget", "zh-TW", tr.STATUS_SKIPPED_UNCERTAIN),
    (None, 3.0, "please open the budget", "zh-TW", tr.STATUS_SKIPPED_UNCERTAIN),
    ("", 3.0, "please open the budget", "zh-TW", tr.STATUS_SKIPPED_UNCERTAIN),
    ("en", 3.0, "我們用 Python 寫程式", "zh-TW", tr.STATUS_SKIPPED_UNCERTAIN),   # mixed
    ("zh", 3.0, "我們用 Python 寫程式", "en", tr.STATUS_SKIPPED_UNCERTAIN),      # mixed
    ("en", 3.0, "12345 67890", "zh-TW", tr.STATUS_SKIPPED_UNCERTAIN),            # no script
    ("en", 3.0, "請打開預算表", "zh-TW", tr.STATUS_SKIPPED_UNCERTAIN),            # code vs script
    ("zh", 3.0, "please open the budget", "en", tr.STATUS_SKIPPED_UNCERTAIN),    # code vs script
    ("en", None, "please open the budget", "zh-TW", tr.STATUS_SKIPPED_UNCERTAIN),  # no duration
]


@pytest.mark.parametrize("code,duration,text,target,expected", GATE_ROWS)
def test_the_gate_table(code, duration, text, target, expected):
    status, script = tr.decide(code, duration, text, target)
    assert status == expected
    assert script == tr.script_class(text)


def test_the_gate_takes_no_probability():
    """The kickoff's contract: `mlx_whisper` returns no score, so none may be assumed."""
    params = inspect.signature(tr.decide).parameters
    assert list(params) == ["code", "duration_s", "text", "target", "supports_mixed"]
    assert params["supports_mixed"].default is False


def test_the_gate_is_deterministic():
    args = ("en", 2.5, "please open the budget", "zh-TW")
    assert len({tr.decide(*args) for _ in range(50)}) == 1


# ---------------------------------------------------------------- settings: TARGET_LANGUAGE, off by default

def test_translation_is_off_by_default_and_the_target_defaults_to_traditional_chinese():
    s = tr.TranslationSettings()
    assert s.enabled is False
    assert s.target_language == tr.TARGET_ZH_TW == "zh-TW"
    assert tr.TranslationSettings.from_arming(None).enabled is False


def test_an_unknown_target_is_refused():
    with pytest.raises(ValueError):
        tr.TranslationSettings(enabled=True, target_language="fr")


def test_settings_are_read_only_for_the_session():
    s = settings()
    with pytest.raises(AttributeError):
        s.enabled = False


def test_participant_is_default_and_speaker_needs_its_own_switch():
    assert settings().armed_for(tr.ROLE_PARTICIPANT)
    assert not settings().armed_for(tr.ROLE_SPEAKER)
    assert settings(translate_speaker=True).armed_for(tr.ROLE_SPEAKER)
    assert not tr.TranslationSettings().armed_for(tr.ROLE_PARTICIPANT)
    assert not settings().armed_for("someone else")


def test_the_session_key_is_not_a_dotenv_setting():
    """Off every meeting means never stored: no field, no `.env.example` line."""
    keys = {f.key for f in bootstrap.SETTINGS_FIELDS} | set(bootstrap.PERSISTED_KEYS)
    assert not [k for k in keys if "TRANSLAT" in k.upper() or "TARGET_LANG" in k.upper()]
    with open(os.path.join(REPO, ".env.example"), encoding="utf-8") as fh:
        template = fh.read().upper()
    assert "TARGET_LANGUAGE" not in template and "TRANSLATION" not in template


def test_there_is_no_external_translation_code_or_key_in_v1():
    """v1 is local CPU only. No endpoint setting, no HTTP client, no key."""
    source = inspect.getsource(tr)
    for forbidden in ("TRANSLATION_BASE_URL", "TRANSLATION_API_KEY", "TRANSLATION_MODEL",
                      "requests", "httpx", "urllib", "socket", "stream\": true"):
        assert forbidden not in source, forbidden


def test_empty_registry_explains_unavailable_backend(monkeypatch):
    monkeypatch.setattr(tr, "LOCAL_TRANSLATORS", {})
    available, notice = tr.local_backend_status({})
    assert available is False and "No local CPU translation model" in notice
    assert tr.build_local_backend(settings()) is None


# ---------------------------------------------------------------- glossary

def test_glossary_parsing_reports_bad_lines_and_keeps_good_ones():
    pairs, problems = tr.parse_glossary("teleprompter = 提詞機\n\nbad line\n budget -> 預算 \n= x")
    assert pairs == [{"source": "teleprompter", "target": "提詞機"},
                     {"source": "budget", "target": "預算"}]
    assert len(problems) == 2 and "line 3" in problems[0] and "line 5" in problems[1]


def test_glossary_is_capped_at_fifty_pairs():
    text = "\n".join(f"s{i} = t{i}" for i in range(60))
    pairs, problems = tr.parse_glossary(text)
    assert len(pairs) == 50 and any("limit is 50" in p for p in problems)
    ok = [{"source": f"s{i}", "target": f"t{i}"} for i in range(50)]
    assert len(tr.normalize_glossary(ok)) == 50
    with pytest.raises(ValueError):
        tr.normalize_glossary(ok + [{"source": "x", "target": "y"}])
    with pytest.raises(ValueError):
        tr.normalize_glossary([{"source": "x", "target": ""}])


def test_the_glossary_goes_into_the_instruction_as_json_and_nowhere_else():
    pairs = [{"source": "teleprompter", "target": "提詞機"}]
    text = tr.build_instruction("zh-TW", pairs)
    assert "Traditional Chinese" in text and '"source": "teleprompter"' in text
    assert "提詞機" in text and "Do not insert" in text
    assert "提詞機" not in tr.build_instruction("zh-TW", [])
    # Never reaches the ASR prompt path.
    transcriber_src = open(os.path.join(REPO, "src", "transcriber.py"), encoding="utf-8").read()
    assert "glossary" not in transcriber_src.lower()


# ---------------------------------------------------------------- buffer: turns, memory-only, isolation

def test_turn_ids_restart_each_session_and_empty_text_adds_nothing(tmp_path):
    b = DialogueBuffer()
    assert b.add_entry("Participant", "   ") is None
    b.start_session("A", history_dir=str(tmp_path))
    assert [b.add_entry("Participant", "one"), b.add_entry("Participant", "two")] == [1, 2]
    b.start_session("B", history_dir=str(tmp_path))
    assert b.add_entry("Participant", "three") == 1


def test_a_new_turn_starts_off_with_the_translation_fields_empty(env):
    buffer, _ = env
    tid = add_turn(buffer)
    e = entry(buffer, tid)
    assert (e["translation"], e["translation_status"], e["translation_error"],
            e["source_lang"], e["source_script"]) == ("", "off", "", "", "")


def test_a_new_session_on_a_reused_buffer_cannot_be_hit_by_the_old_sessions_turn_ids(tmp_path):
    """Isolation: `start_session` resets the counter but leaves the old entries in the window.

    Without the per-entry session id, old turn 1 and new turn 1 are indistinguishable and a late
    result from the previous meeting lands on whichever comes first.
    """
    b = DialogueBuffer(max_history=15)
    b.start_session("OLD", history_dir=str(tmp_path / "h"))
    old = b.add_entry("Participant", "old meeting line")
    assert old == 1
    b.start_session("NEW", history_dir=str(tmp_path / "h"))   # no explicit clear()
    new = b.add_entry("Participant", "new meeting line")
    assert new == 1 and len(b.get_full_dialogue()) == 2        # both turn_id 1 are in the window

    # A late result from the old session is refused outright...
    assert b.set_translation("OLD", 1, status="done", text="LATE OLD RESULT") is False
    assert [e["translation"] for e in b.get_full_dialogue()] == ["", ""]
    # ...and a fresh update for the new session lands on the NEW turn only.
    assert b.set_translation("NEW", 1, status="done", text="fresh") is True
    by_text = {e["text"]: e for e in b.get_full_dialogue()}
    assert by_text["new meeting line"]["translation"] == "fresh"
    assert by_text["old meeting line"]["translation"] == ""
    assert by_text["old meeting line"]["translation_status"] == "off"


def test_the_session_check_is_per_entry_not_just_per_buffer(tmp_path):
    """A same-id update for the live session must skip an old-session entry that shares the id."""
    b = DialogueBuffer()
    b.start_session("OLD", history_dir=str(tmp_path))
    b.add_entry("Participant", "old")
    b.start_session("NEW", history_dir=str(tmp_path))
    # Nothing has been added in NEW yet, so NEW turn 1 does not exist: the only turn 1 in the
    # window belongs to OLD and must not be written.
    assert b.set_translation("NEW", 1, status="done", text="wrong turn") is False
    assert b.get_full_dialogue()[0]["translation"] == ""


def test_clear_keeps_the_counter_so_a_late_result_cannot_land_on_a_newer_turn(tmp_path):
    """Same session, `clear()` in between: the id of a cleared turn is never handed out again."""
    b = DialogueBuffer()
    b.start_session("S", history_dir=str(tmp_path))
    old = b.add_entry("Participant", "line before the clear")
    b.clear()
    new = b.add_entry("Participant", "line after the clear")
    assert new != old and new > old                       # ids stay monotonic within a session
    assert b.set_translation("S", old, status="done", text="LATE RESULT FOR THE CLEARED TURN") is False
    only = b.get_full_dialogue()
    assert [e["turn_id"] for e in only] == [new]
    assert only[0]["translation"] == "" and only[0]["translation_status"] == "off"
    assert b.set_translation("S", new, status="done", text="fresh") is True
    # `start_session` is still where ids restart, together with the session id.
    b.start_session("T", history_dir=str(tmp_path))
    assert b.add_entry("Participant", "next meeting") == 1


def test_set_translation_refuses_an_evicted_turn_and_a_wrong_session(tmp_path):
    b = DialogueBuffer(max_history=2)
    b.start_session("S", history_dir=str(tmp_path))
    for text in ("a", "b", "c"):
        b.add_entry("Participant", text)
    assert b.set_translation("S", 1, status="done", text="x") is False   # aged out of the window
    assert b.set_translation("OTHER", 3, status="done", text="x") is False
    assert b.set_translation("S", 3, status="done", text="x") is True


def test_set_translation_touches_no_file(env, monkeypatch):
    buffer, _ = env
    tid = add_turn(buffer)
    real_open = builtins.open

    def boom(*a, **k):
        raise AssertionError("set_translation must be memory-only")
    monkeypatch.setattr(builtins, "open", boom)
    try:
        assert buffer.set_translation(buffer.session_id, tid, status="done", text="譯文")
    finally:
        monkeypatch.setattr(builtins, "open", real_open)


def _normalise(text):
    text = re.sub(r"\d{4}-\d\d-\d\d[ T][\d:.]+", "<ts>", text)
    return re.sub(r"\d\d:\d\d:\d\d", "<t>", text)


def test_meeting_file_and_formatted_dialogue_are_identical_with_translation_filled(tmp_path):
    """R3, R49: a session with translation on writes byte-for-byte the file a session without does."""
    results = {}
    for name, translate in (("plain", False), ("translated", True)):
        b = DialogueBuffer()
        b.start_session("SAME", history_dir=str(tmp_path / name))
        ids = [b.add_entry("Participant", "Please open the budget."),
               b.add_entry("Speaker (You)", "好的，我們開始。")]
        if translate:
            b.set_translation("SAME", ids[0], status="done", text="請打開預算。", source_lang="en")
            b.set_translation("SAME", ids[1], status="streaming", text="OK, let's start.")
        b.finish_session(prompt_block="\n## prompt\n")
        with open(os.path.join(str(tmp_path / name), "Meeting_SAME.md"), encoding="utf-8") as fh:
            results[name] = (_normalise(fh.read()), b.get_formatted_dialogue(),
                             b.get_formatted_dialogue(max_lines=1))
    assert results["plain"] == results["translated"]
    assert "請打開預算" not in results["translated"][0]
    assert "Machine translation" not in results["translated"][0]


# ---------------------------------------------------------------- worker: streaming, non-streaming, errors

def test_streaming_updates_carry_the_whole_text_so_far_and_end_in_done(env):
    buffer, _ = env
    events = []
    tid = add_turn(buffer)
    buffer.set_translation(buffer.session_id, tid, status=tr.STATUS_PENDING)
    w = worker_for(buffer, Backend(say("請打", "開預", "算。 ")), events=events)
    w.submit("Participant", tid, "open the budget")
    w.run_pending()
    e = entry(buffer, tid)
    assert (e["translation_status"], e["translation"]) == ("done", "請打開預算。")   # stripped once
    kinds = [(k, status) for k, _sid, t, status in events if t == tid]
    assert kinds == [(tr.EVENT_TRANSLATION_UPDATE, "streaming")] * 3 + [
        (tr.EVENT_TRANSLATION_DONE, "done")]


def test_partial_text_is_visible_mid_stream_and_not_trimmed_until_done(tmp_path):
    buffer = DialogueBuffer()
    buffer.start_session("S", history_dir=str(tmp_path))
    tid = add_turn(buffer)
    hold = threading.Event()

    def script(text, calls):
        yield " 請打"
        hold.wait(5)
        yield "開 "
    w = tr.TranslationWorker(buffer, Backend(script), settings(), "S", clock=Clock(),
                             pump_grace_s=0.3)
    try:
        w.submit("Participant", tid, "x")
        assert wait_for(lambda: entry(buffer, tid)["translation"] == " 請打")   # untrimmed
        assert entry(buffer, tid)["translation_status"] == "streaming"
        hold.set()
        assert wait_for(lambda: entry(buffer, tid)["translation_status"] == "done")
        assert entry(buffer, tid)["translation"] == "請打開"                    # stripped once
    finally:
        hold.set()
        w.stop()


def test_a_non_streaming_backend_is_exactly_one_update_then_done(env):
    buffer, _ = env
    events = []
    tid = add_turn(buffer)
    w = worker_for(buffer, Backend(say("請打開預算。")), events=events)
    w.submit("Participant", tid, "x")
    w.run_pending()
    assert [(k, s) for k, _sid, t, s in events if t == tid] == [
        (tr.EVENT_TRANSLATION_UPDATE, "streaming"), (tr.EVENT_TRANSLATION_DONE, "done")]
    assert entry(buffer, tid)["translation"] == "請打開預算。"


def test_empty_deltas_are_ignored_and_an_all_empty_translation_is_an_error(env):
    buffer, _ = env
    t1, t2 = add_turn(buffer), add_turn(buffer, text="second turn here")
    w = worker_for(buffer, Backend(lambda text, calls: iter(["", "", ""] if calls == 1
                                                           else ["", "ok", ""])))
    w.submit("Participant", t1, "x")
    w.submit("Participant", t2, "y")
    w.run_pending()
    e1, e2 = entry(buffer, t1), entry(buffer, t2)
    assert (e1["translation_status"], e1["translation"], e1["translation_error"]) == (
        "error", "", "empty translation")
    assert (e2["translation_status"], e2["translation"]) == ("done", "ok")


def test_a_backend_exception_is_an_error_status_with_no_exception_text_anywhere(env, caplog):
    buffer, _ = env
    tid = add_turn(buffer, text="the secret source sentence")
    caplog.set_level(logging.DEBUG)

    def script(text, calls):
        yield "partial"
        raise RuntimeError("leaked: the secret source sentence")
    w = worker_for(buffer, Backend(script))
    w.submit("Participant", tid, "the secret source sentence")
    w.run_pending()
    e = entry(buffer, tid)
    assert (e["translation_status"], e["translation"]) == ("error", "")   # partial cleared
    blob = e["translation_error"] + " ".join(r.getMessage() for r in caplog.records)
    assert "secret" not in blob and "RuntimeError" not in blob and "leaked" not in blob


def test_a_non_string_delta_is_an_error(env):
    buffer, _ = env
    tid = add_turn(buffer)
    w = worker_for(buffer, Backend(lambda text, calls: iter([b"bytes"])))
    w.submit("Participant", tid, "x")
    w.run_pending()
    assert entry(buffer, tid)["translation_status"] == "error"


def test_a_runaway_translation_is_capped(env):
    buffer, _ = env
    tid = add_turn(buffer, text="short")
    cap = len("short") * tr.LENGTH_CAP_FACTOR + tr.LENGTH_CAP_EXTRA
    w = worker_for(buffer, Backend(lambda text, calls: iter(["x" * (cap + 1)])))
    w.submit("Participant", tid, "short")
    w.run_pending()
    e = entry(buffer, tid)
    assert (e["translation_status"], e["translation"]) == ("error", "")
    ok = worker_for(buffer, Backend(lambda text, calls: iter(["x" * cap])))
    t2 = add_turn(buffer, text="short")
    ok.submit("Participant", t2, "short")
    ok.run_pending()
    assert entry(buffer, t2)["translation_status"] == "done"


def test_an_error_never_constructs_or_calls_a_second_backend(env):
    """No fallback: one backend object per worker, called once for the one failing turn."""
    buffer, _ = env
    tid = add_turn(buffer)
    backend = Backend(lambda text, calls: iter([]))     # empty -> error
    w = worker_for(buffer, backend)
    w.submit("Participant", tid, "x")
    w.run_pending()
    assert entry(buffer, tid)["translation_status"] == "error"
    assert backend.calls == 1


# ---------------------------------------------------------------- deadlines, including a stalled next()

def _stalling(block, first=None):
    def script(text, calls):
        if first:
            yield first
        block.wait(10)
        yield "late"
    return script


def test_first_token_deadline_fires_on_a_next_that_never_returns(env):
    buffer, _ = env
    clock, block = Clock(), threading.Event()
    tid = add_turn(buffer)
    w = tr.TranslationWorker(buffer, Backend(_stalling(block)), settings(), buffer.session_id,
                             clock=clock, pump_grace_s=0.2)
    try:
        w.submit("Participant", tid, "x")
        time.sleep(0.1)
        clock.advance(tr.FIRST_TOKEN_TIMEOUT_S + 0.5)
        assert wait_for(lambda: entry(buffer, tid)["translation_status"] == "error")
        assert entry(buffer, tid)["translation"] == ""
        assert entry(buffer, tid)["translation_error"] == "timeout"
    finally:
        block.set()
        w.stop()


def test_idle_deadline_fires_after_a_delta_and_clears_the_partial(env):
    buffer, _ = env
    clock, block = Clock(), threading.Event()
    tid = add_turn(buffer)
    w = tr.TranslationWorker(buffer, Backend(_stalling(block, first="par")), settings(),
                             buffer.session_id, clock=clock, pump_grace_s=0.2)
    try:
        w.submit("Participant", tid, "x")
        assert wait_for(lambda: entry(buffer, tid)["translation"] == "par")
        clock.advance(tr.IDLE_TIMEOUT_S + 0.5)
        assert wait_for(lambda: entry(buffer, tid)["translation_status"] == "error")
        assert entry(buffer, tid)["translation"] == ""
    finally:
        block.set()
        w.stop()


def test_empty_deltas_do_not_reset_the_first_token_deadline(env):
    buffer, _ = env
    clock, block = Clock(), threading.Event()
    tid = add_turn(buffer)

    def script(text, calls):
        for _ in range(3):
            clock.advance(3.0)       # 9 s of "activity" that never carries a character
            yield ""
        block.wait(10)
        yield "late"
    w = tr.TranslationWorker(buffer, Backend(script), settings(), buffer.session_id, clock=clock,
                             pump_grace_s=0.2)
    try:
        w.submit("Participant", tid, "x")
        assert wait_for(lambda: entry(buffer, tid)["translation_status"] == "error")
        assert entry(buffer, tid)["translation_error"] == "timeout"
    finally:
        block.set()
        w.stop()


def test_total_deadline_fires_even_when_every_gap_is_short(env):
    buffer, _ = env
    clock = Clock()
    tid = add_turn(buffer)

    def script(text, calls):
        for _ in range(10):
            clock.advance(5.0)       # never idle for 8 s, but 30 s in total is crossed
            yield "x"
    w = worker_for(buffer, Backend(script), clock=clock)
    w.submit("Participant", tid, "x")
    w.run_pending()
    e = entry(buffer, tid)
    assert (e["translation_status"], e["translation"], e["translation_error"]) == (
        "error", "", "timeout")


def test_a_delayed_eof_is_judged_by_the_idle_deadline(env):
    buffer, _ = env
    clock = Clock()
    tid = add_turn(buffer)

    def script(text, calls):
        yield "complete sentence"
        clock.advance(tr.IDLE_TIMEOUT_S + 1)   # the stream then sits open for 9 s before it ends
    w = worker_for(buffer, Backend(script), clock=clock)
    w.submit("Participant", tid, "x")
    w.run_pending()
    e = entry(buffer, tid)
    assert (e["translation_status"], e["translation"]) == ("error", "")


def test_a_stuck_backend_costs_one_pump_thread_not_one_per_turn(env):
    """Bounded: five turns against a wedged backend never create a second pump thread."""
    buffer, _ = env
    clock, block = Clock(), threading.Event()
    w = tr.TranslationWorker(buffer, Backend(_stalling(block)), settings(), buffer.session_id,
                             clock=clock, pump_grace_s=0.1)
    ids = [add_turn(buffer, text=f"turn number {i}") for i in range(5)]
    try:
        before = sum(1 for t in threading.enumerate() if t.name.startswith("translation-"))
        pumps_before = sum(1 for t in threading.enumerate() if t.name == "translation-pump")
        w.submit("Participant", ids[0], "x")
        time.sleep(0.1)
        clock.advance(tr.FIRST_TOKEN_TIMEOUT_S + 1)
        assert wait_for(lambda: entry(buffer, ids[0])["translation_status"] == "error")
        for tid in ids[1:]:
            w.submit("Participant", tid, "x")
            clock.advance(0.0)
        assert wait_for(lambda: all(entry(buffer, t)["translation_status"] == tr.STATUS_DROPPED
                                    for t in ids[1:]))
        after = [t for t in threading.enumerate() if t.name.startswith("translation-")]
        assert len(after) - before <= 2                        # one supervisor + one pump
        assert sum(1 for t in after if t.name == "translation-pump") - pumps_before == 1
        assert w.backend.calls == 1                             # nothing else reached the backend
    finally:
        block.set()
        w.stop()


def test_the_pump_recovers_when_the_stuck_call_finally_returns(env):
    buffer, _ = env
    clock, block = Clock(), threading.Event()

    def script(text, calls):
        if calls == 1:
            block.wait(10)
            yield "abandoned"
        else:
            yield "fine"
    w = tr.TranslationWorker(buffer, Backend(script), settings(), buffer.session_id,
                             clock=clock, pump_grace_s=1.0)
    first, second = add_turn(buffer), add_turn(buffer, text="second turn here")
    try:
        w.submit("Participant", first, "x")
        time.sleep(0.1)
        clock.advance(tr.FIRST_TOKEN_TIMEOUT_S + 1)
        assert wait_for(lambda: entry(buffer, first)["translation_status"] == "error")
        block.set()                       # the wedged call returns, is cancelled and closed
        w.submit("Participant", second, "y")
        assert wait_for(lambda: entry(buffer, second)["translation_status"] == "done")
        assert entry(buffer, first)["translation"] == ""   # the abandoned delta never landed
    finally:
        block.set()
        w.stop()


# ---------------------------------------------------------------- stop: no late writes, no concurrent close

def test_stop_discards_the_queue_and_nothing_writes_afterwards(env):
    buffer, _ = env
    block = threading.Event()
    w = tr.TranslationWorker(buffer, Backend(_stalling(block, first="par")), settings(),
                             buffer.session_id, clock=Clock(), pump_grace_s=0.2)
    ids = [add_turn(buffer, text=f"turn number {i}") for i in range(3)]
    for tid in ids:
        w.submit("Participant", tid, "x")
    assert wait_for(lambda: entry(buffer, ids[0])["translation"] == "par")
    w.stop(join_timeout=2.0)
    snapshot = [dict(e) for e in buffer.get_full_dialogue()]
    block.set()                                     # the backend now produces a late delta
    time.sleep(0.3)
    assert [dict(e) for e in buffer.get_full_dialogue()] == snapshot
    assert w._write(tr._Item("Participant", ids[0], "x", 0), status="done", text="late") is False
    assert w.submit("Participant", ids[1], "x") is False


def test_backend_close_is_never_concurrent_with_an_active_call(env):
    buffer, _ = env
    block = threading.Event()
    backend = Backend(_stalling(block, first="par"))
    w = tr.TranslationWorker(buffer, backend, settings(), buffer.session_id, clock=Clock(),
                             pump_grace_s=0.2)
    tid = add_turn(buffer)
    w.submit("Participant", tid, "x")
    assert wait_for(lambda: entry(buffer, tid)["translation"] == "par")
    w.stop(join_timeout=1.0)
    assert backend.closed == 0, "close() must wait for the in-flight call"
    block.set()
    assert wait_for(lambda: backend.closed == 1)
    assert backend.closed_while_active is False


def test_an_idle_worker_closes_its_backend_exactly_once_on_stop(env):
    buffer, _ = env
    backend = Backend(say("ok"))
    w = tr.TranslationWorker(buffer, backend, settings(), buffer.session_id, clock=Clock())
    tid = add_turn(buffer)
    w.submit("Participant", tid, "x")
    assert wait_for(lambda: entry(buffer, tid)["translation_status"] == "done")
    w.stop()
    w.stop()
    assert backend.closed == 1 and backend.closed_while_active is False


def test_a_late_result_from_a_previous_session_is_discarded_and_the_stream_closed(tmp_path):
    """Stale session: Stop/Start on a reused buffer while a translation is still in flight."""
    buffer = DialogueBuffer()
    buffer.start_session("OLD", history_dir=str(tmp_path / "h"))
    old = buffer.add_entry("Participant", "old meeting line")
    release = threading.Event()
    backend = Backend(_stalling(release, first="old-partial"))
    w = tr.TranslationWorker(buffer, backend, settings(), "OLD", clock=Clock(), pump_grace_s=0.2)
    try:
        w.submit("Participant", old, "old meeting line")
        assert wait_for(lambda: entry(buffer, old)["translation"] == "old-partial")
        buffer.start_session("NEW", history_dir=str(tmp_path / "h"))   # no clear()
        new = buffer.add_entry("Participant", "new meeting line")
        assert new == old == 1
        release.set()
        assert wait_for(lambda: backend.stream_closed == 1)             # stale -> stream closed
        time.sleep(0.2)
        by_text = {e["text"]: e for e in buffer.get_full_dialogue()}
        assert by_text["new meeting line"]["translation"] == ""
        assert by_text["new meeting line"]["translation_status"] == "off"
        assert "late" not in by_text["new meeting line"]["translation"]
    finally:
        release.set()
        w.stop()


def test_a_turn_that_ages_out_mid_stream_stops_the_stream_and_writes_nothing_elsewhere(tmp_path):
    buffer = DialogueBuffer(max_history=2)
    buffer.start_session("S", history_dir=str(tmp_path))
    first = buffer.add_entry("Participant", "first line here")
    release = threading.Event()
    backend = Backend(_stalling(release, first="p"))
    w = tr.TranslationWorker(buffer, backend, settings(), "S", clock=Clock(), pump_grace_s=0.2)
    try:
        w.submit("Participant", first, "first line here")
        assert wait_for(lambda: entry(buffer, first)["translation"] == "p")
        buffer.add_entry("Participant", "second line here")
        buffer.add_entry("Participant", "third line here")             # evicts the first
        release.set()
        assert wait_for(lambda: backend.stream_closed == 1)
        assert all(e["translation"] == "" for e in buffer.get_full_dialogue())
    finally:
        release.set()
        w.stop()


# ---------------------------------------------------------------- queue policy

def _filled(buffer, roles, depth=4):
    w = worker_for(buffer, Backend(say("x")), depth=depth)
    ids = []
    for i, role in enumerate(roles):
        tid = add_turn(buffer, role=role, text=f"queued turn {i} here")
        buffer.set_translation(buffer.session_id, tid, status=tr.STATUS_PENDING)
        assert w.submit(role, tid, "x") is True
        ids.append(tid)
    return w, ids


def test_a_new_participant_turn_evicts_the_oldest_queued_speaker_turn(env):
    buffer, _ = env
    w, ids = _filled(buffer, ["Participant", "Speaker (You)", "Participant", "Speaker (You)"])
    new = add_turn(buffer, text="newest participant")
    assert w.submit("Participant", new, "x") is True
    assert entry(buffer, ids[1])["translation_status"] == tr.STATUS_DROPPED
    assert entry(buffer, ids[3])["translation_status"] == tr.STATUS_PENDING
    assert w.pending() == 4


def test_a_new_participant_turn_with_no_speaker_queued_evicts_the_oldest(env):
    buffer, _ = env
    w, ids = _filled(buffer, ["Participant"] * 4)
    new = add_turn(buffer, text="newest participant")
    assert w.submit("Participant", new, "x") is True
    assert entry(buffer, ids[0])["translation_status"] == tr.STATUS_DROPPED
    assert entry(buffer, ids[0])["translation"] == ""


def test_a_new_speaker_turn_never_evicts_a_participant_turn(env):
    buffer, _ = env
    w, ids = _filled(buffer, ["Participant"] * 4)
    new = add_turn(buffer, role="Speaker (You)", text="my own words here")
    assert w.submit("Speaker (You)", new, "x") is False        # the new turn itself is dropped
    assert entry(buffer, new)["translation_status"] == tr.STATUS_DROPPED
    assert all(entry(buffer, t)["translation_status"] == tr.STATUS_PENDING for t in ids)


def test_a_new_speaker_turn_evicts_the_oldest_queued_speaker_turn(env):
    buffer, _ = env
    w, ids = _filled(buffer, ["Participant", "Speaker (You)", "Speaker (You)", "Participant"])
    new = add_turn(buffer, role="Speaker (You)", text="my own words here")
    assert w.submit("Speaker (You)", new, "x") is True
    assert entry(buffer, ids[1])["translation_status"] == tr.STATUS_DROPPED
    assert entry(buffer, ids[2])["translation_status"] == tr.STATUS_PENDING


def test_the_queue_depth_is_four_and_the_in_flight_turn_is_not_in_it(env):
    buffer, _ = env
    assert tr.QUEUE_DEPTH == 4
    block, seen = threading.Event(), []
    tid = add_turn(buffer)
    w = tr.TranslationWorker(buffer, Backend(_stalling(block, first="p")), settings(),
                             buffer.session_id, clock=Clock(), pump_grace_s=0.2)
    try:
        w.submit("Participant", tid, "x")
        assert wait_for(lambda: entry(buffer, tid)["translation"] == "p")   # now in flight
        for i in range(6):
            n = add_turn(buffer, text=f"extra turn {i} here")
            seen.append(w.submit("Participant", n, "x"))
        assert w.pending() == 4                                           # in-flight not counted
        assert entry(buffer, tid)["translation_status"] == tr.STATUS_STREAMING   # untouched
    finally:
        block.set()
        w.stop()


def test_submit_never_blocks_the_caller_even_with_a_wedged_backend(env):
    buffer, _ = env
    block = threading.Event()
    w = tr.TranslationWorker(buffer, Backend(_stalling(block)), settings(), buffer.session_id,
                             clock=Clock(), pump_grace_s=0.2)
    ids = [add_turn(buffer, text=f"turn number {i}") for i in range(30)]
    try:
        started = time.monotonic()
        for tid in ids:
            w.submit("Participant", tid, "x")
        assert time.monotonic() - started < 1.0
    finally:
        block.set()
        w.stop()


# ---------------------------------------------------------------- service: the seam from a finished turn

def make_service(buffer, backend=None, **kw):
    events = []
    cfg = kw.pop("settings", settings())
    svc = tr.TranslationService(buffer, backend or Backend(say("譯")), cfg, buffer.session_id,
                                clock=Clock(), on_event=lambda *e: events.append(e),
                                autostart=False, **kw)
    return svc, events


def test_the_service_records_language_and_script_and_queues_only_pending_turns(env):
    buffer, _ = env
    svc, events = make_service(buffer)
    t_en = add_turn(buffer, text="please open the budget")
    t_zh = add_turn(buffer, text="請打開預算表")
    t_short = add_turn(buffer, text="ok sure thing")
    t_yue = add_turn(buffer, text="請打開預算表")
    assert svc.on_turn("Participant", t_en, "please open the budget", "en", 2.0) == tr.STATUS_PENDING
    assert svc.on_turn("Participant", t_zh, "請打開預算表", "zh", 2.0) == tr.STATUS_SKIPPED_TARGET
    assert svc.on_turn("Participant", t_short, "ok sure thing", "en", 0.4) == tr.STATUS_SKIPPED_UNCERTAIN
    assert svc.on_turn("Participant", t_yue, "請打開預算表", "yue", 2.0) == tr.STATUS_SKIPPED_UNCERTAIN
    e = entry(buffer, t_en)
    assert (e["source_lang"], e["source_script"], e["translation_status"]) == (
        "en", "latin", "pending")
    assert entry(buffer, t_yue)["source_lang"] == "yue"
    assert svc.worker.pending() == 1                       # only the pending turn is queued
    svc.worker.run_pending()
    assert entry(buffer, t_en)["translation"] == "譯"
    assert entry(buffer, t_zh)["translation"] == ""        # skipped: verbatim single track
    assert [k for k, _s, t, st in events if t == t_en][0] == tr.EVENT_SOURCE_DONE
    skipped = [(k, st) for k, _s, t, st in events if t == t_zh]
    assert skipped == [(tr.EVENT_SOURCE_DONE, "off"), (tr.EVENT_TRANSLATION_DONE,
                                                      tr.STATUS_SKIPPED_TARGET)]


def test_an_unarmed_role_is_recorded_as_excluded_and_never_queued(env):
    """The companion lists every turn of both tracks, so an unselected track gets a status, not
    silence. The screen shows nothing for it (no chip), and nothing reaches the worker."""
    buffer, _ = env
    svc, events = make_service(buffer)                     # Participant only
    tid = add_turn(buffer, role="Speaker (You)", text="please open the budget")
    assert svc.on_turn("Speaker (You)", tid, "please open the budget", "en", 3.0) == (
        tr.STATUS_EXCLUDED)
    e = entry(buffer, tid)
    assert (e["translation_status"], e["translation"]) == (tr.STATUS_EXCLUDED, "")
    assert e["source_lang"] == "en" and svc.worker.pending() == 0
    svc2, _ = make_service(buffer, settings=settings(translate_speaker=True))
    assert svc2.on_turn("Speaker (You)", tid, "please open the budget", "en", 3.0) == "pending"


def test_a_turn_id_of_none_is_ignored(env):
    buffer, _ = env
    svc, _ = make_service(buffer)
    assert svc.on_turn("Participant", None, "x", "en", 3.0) is None


# ---------------------------------------------------------------- logs: id, status, ms only

def test_logs_carry_ids_statuses_and_timings_and_nothing_else(env, caplog):
    buffer, _ = env
    caplog.set_level(logging.DEBUG)
    glossary = [{"source": "budget", "target": "預算極機密"}]
    cfg = settings(glossary=glossary, translate_speaker=True)
    events = []
    clock = Clock()
    w = tr.TranslationWorker(buffer, Backend(lambda t, c: iter(["預算極機密翻譯"])), cfg,
                             buffer.session_id, clock=clock, autostart=False, pump_grace_s=0.3,
                             on_event=lambda *e: events.append(e))
    svc = tr.TranslationService(buffer, Backend(say("x")), cfg, buffer.session_id, clock=clock,
                                autostart=False)
    svc.worker = w
    sources = ["The budget is the confidential budget plan", "okay then sure"]
    t1 = add_turn(buffer, text=sources[0])
    t2 = add_turn(buffer, role="Speaker (You)", text=sources[1])
    svc.on_turn("Participant", t1, sources[0], "en", 2.0)
    svc.on_turn("Speaker (You)", t2, sources[1], "en", 0.2)      # skipped: short
    w.run_pending()
    # The error and drop paths log through `_finish`, which the `done` path does not use.
    t3 = add_turn(buffer, text="the confidential failing sentence")
    bad = tr.TranslationWorker(buffer, Backend(lambda t, c: iter([])), cfg, buffer.session_id,
                               clock=clock, autostart=False, pump_grace_s=0.3, depth=1)
    bad.submit("Participant", t3, "x")
    t4 = add_turn(buffer, role="Speaker (You)", text="the confidential dropped sentence")
    bad.submit("Speaker (You)", t4, "x")                          # depth 1, Participant queued
    bad.run_pending()
    bad.stop()
    text = "\n".join(r.getMessage() for r in caplog.records if r.name == "Translation")
    assert text, "the worker should log something"
    for secret in ("confidential", "預算極機密", "翻譯", "budget", "okay then", "Participant",
                   "Speaker", "Error", "Exception"):
        assert secret not in text, secret
    assert re.search(r"turn \d+ status=done queued_ms=\d+ first_token_ms=\d+ done_ms=\d+", text)
    assert "status=skipped: language uncertain" in text
    assert f"turn {t3} status=error" in text and f"turn {t4} status=dropped: translator behind" in text
    for record in caplog.records:
        assert "預算極機密" not in record.getMessage()


# ---------------------------------------------------------------- the module imports nothing heavy

def test_the_module_loads_no_model_package():
    heavy = ("mlx", "mlx_whisper", "torch", "sounddevice", "webrtcvad", "sentence_transformers")
    src = inspect.getsource(tr)
    imports = re.findall(r"^\s*(?:import|from)\s+([\w.]+)", src, re.M)
    assert not [m for m in imports if m.split(".")[0] in heavy]


# ---------------------------------------------------------------- pump: bounded results, plain string

def test_a_plain_string_return_is_one_delta_not_one_per_character(env):
    buffer, _ = env
    events = []
    tid = add_turn(buffer)

    class OneString(tr.TranslatorBackend):
        def translate(self, text, target, glossary):
            return "請打開預算。"            # a bare str, not an iterable of deltas
    w = worker_for(buffer, OneString(), events=events)
    w.submit("Participant", tid, "x")
    w.run_pending()
    updates = [e for e in events if e[0] == tr.EVENT_TRANSLATION_UPDATE]
    assert len(updates) == 1
    assert entry(buffer, tid)["translation"] == "請打開預算。"
    assert entry(buffer, tid)["translation_status"] == "done"


def test_a_flood_of_empty_deltas_is_not_forwarded_and_cannot_grow_the_queue(env):
    """Empty deltas are filtered at the pump; the run's queue is bounded either way."""
    buffer, _ = env
    clock = Clock()
    tid = add_turn(buffer)
    produced = []

    def script(text, calls):
        i = 0
        while True:                          # unbounded: only cancellation can end this stream
            produced.append(i)
            if i == 1000:
                clock.advance(tr.FIRST_TOKEN_TIMEOUT_S + 1)
            i += 1
            yield ""
    w = tr.TranslationWorker(buffer, Backend(script), settings(), buffer.session_id, clock=clock,
                             pump_grace_s=0.2)
    try:
        w.submit("Participant", tid, "x")
        assert wait_for(lambda: entry(buffer, tid)["translation_status"] == "error")
        assert entry(buffer, tid)["translation_error"] == "timeout"
        # The stream never ends by itself, so the pump becoming idle proves cancellation stopped it.
        assert wait_for(lambda: w._pump_idle.is_set())
        n = len(produced)
        time.sleep(0.1)
        assert len(produced) == n
    finally:
        w.stop()


def test_the_results_queue_is_bounded_and_a_cancelled_run_does_not_pin_the_pump(env):
    """A backend that floods non-empty deltas against a supervisor that has stopped reading."""
    buffer, _ = env
    item = tr._Item("Participant", 1, "x", 0)
    run = tr._Run(item)
    assert run.results.maxsize == tr.RESULTS_MAXSIZE > 0
    for i in range(tr.RESULTS_MAXSIZE):
        assert run.put(("delta", "x", 0.0)) is True
    # Full: the next put waits, and ends the moment the run is cancelled instead of blocking forever.
    threading.Timer(0.15, run.cancelled.set).start()
    started = time.monotonic()
    assert run.put(("delta", "overflow", 0.0)) is False
    assert 0.1 < time.monotonic() - started < 2.0
    assert run.results.qsize() == tr.RESULTS_MAXSIZE


def test_a_non_empty_flood_ends_when_the_supervisor_gives_up(env):
    buffer, _ = env
    clock = Clock()
    tid = add_turn(buffer, text="tiny")
    produced = []

    def script(text, calls):
        i = 0
        while True:
            produced.append(i)
            i += 1
            yield "x"                       # never stops; the length cap must end the run
    w = tr.TranslationWorker(buffer, Backend(script), settings(), buffer.session_id, clock=clock,
                             pump_grace_s=0.5)
    try:
        w.submit("Participant", tid, "tiny")
        assert wait_for(lambda: entry(buffer, tid)["translation_status"] == "error")
        assert entry(buffer, tid)["translation_error"] == "translation too long"
        assert wait_for(lambda: w._pump_idle.is_set())      # the pump is not left pinned
        n = len(produced)
        time.sleep(0.2)
        assert len(produced) == n                            # and it has really stopped
    finally:
        w.stop()


def test_started_is_taken_before_the_pump_can_stamp_a_delta(env):
    """The clock race: a fast backend's first delta must never be stamped earlier than `started`."""
    buffer, _ = env
    stamps = []

    class Spy:
        t = 0.0

        def __call__(self):
            Spy.t += 1.0
            stamps.append(Spy.t)
            return Spy.t
    clock = Spy()
    tid = add_turn(buffer)
    w = worker_for(buffer, Backend(say("a")), clock=clock)
    w.submit("Participant", tid, "x")
    w.run_pending()
    # With `started` taken first it is the smallest stamp the run's own work produced after the
    # submit (the first value is `queued_at`), so no delta can look like it arrived before the start.
    assert entry(buffer, tid)["translation_status"] == "done"
    assert stamps == sorted(stamps)


# ---------------------------------------------------------------- the derived bilingual companion

@pytest.fixture(autouse=True)
def _close_every_companion(monkeypatch):
    """Each companion owns a writer thread; close whatever a test created so none leak."""
    made = []
    original = tr.BilingualCompanion.create.__func__

    def tracked(path, session_id, cfg, canonical_name):
        comp = original(tr.BilingualCompanion, path, session_id, cfg, canonical_name)
        made.append(comp)
        return comp
    monkeypatch.setattr(tr.BilingualCompanion, "create", staticmethod(tracked))
    yield
    for comp in made:
        comp.close(timeout=1.0)


def companion_for(tmp_path, **settings_kw):
    cfg = settings(**settings_kw)
    path = str(tmp_path / "Meeting_S1.bilingual.md")
    comp = tr.BilingualCompanion.create(path, "S1", cfg, "Meeting_S1.md")
    return comp, path, cfg


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def test_companion_path_sits_beside_the_canonical_file():
    assert tr.companion_path("/h/Meeting_2026-12-15_101500.md") == (
        "/h/Meeting_2026-12-15_101500.bilingual.md")


def test_the_header_names_the_provenance_the_target_and_the_track_scope(tmp_path):
    comp, path, _ = companion_for(tmp_path, target_language="zh-TW",
                                  glossary=[{"source": "secret-term", "target": "機密詞"}])
    head = read(path)
    assert "Machine translation — unverified" in head
    assert "`Meeting_S1.md`" in head and "never changed" in head
    assert "zh-TW (Traditional Chinese)" in head
    assert "Participant only" in head
    assert "1 pair(s)" in head and "secret-term" not in head and "機密詞" not in head
    other = tmp_path / "b"
    other.mkdir()
    _comp2, path2, _ = companion_for(other, translate_speaker=True, target_language="en")
    assert "Participant and Speaker (You)" in read(path2) and "en (English)" in read(path2)


def test_create_never_overwrites_an_existing_file(tmp_path):
    path = tmp_path / "Meeting_S1.bilingual.md"
    path.write_text("the operator's own notes", encoding="utf-8")
    with pytest.raises(FileExistsError):
        tr.BilingualCompanion.create(str(path), "S1", settings(), "Meeting_S1.md")
    assert path.read_text(encoding="utf-8") == "the operator's own notes"


def test_a_finished_turn_is_on_disk_before_anything_else_happens(tmp_path):
    """Crash safety: read the file while the companion is still open and nothing has closed it."""
    comp, path, _ = companion_for(tmp_path)
    comp.register(1, "Participant", "10:00:01", "Please open the budget.")
    comp.complete(1, tr.STATUS_DONE, "請打開預算。")
    # Written by the writer thread, without any close() or flush call by the test.
    assert wait_for(lambda: "Source: Please open the budget." in read(path), timeout=3.0)
    on_disk = read(path)
    assert "**[10:00:01] Participant** (turn 1)" in on_disk
    assert "Source: Please open the budget." in on_disk
    assert "> Machine translation — unverified: 請打開預算。" in on_disk


def test_entries_are_in_arrival_order_and_a_finished_turn_waits_behind_an_open_one(tmp_path):
    comp, path, _ = companion_for(tmp_path)
    for tid, text in ((1, "first"), (2, "second"), (3, "third")):
        comp.register(tid, "Participant", "10:00:0%d" % tid, text)
    comp.complete(3, tr.STATUS_SKIPPED_TARGET)
    comp.complete(2, tr.STATUS_DONE, "二")
    time.sleep(0.2)
    assert "Source:" not in read(path).split("---", 1)[1]          # turn 1 still open: nothing yet
    comp.complete(1, tr.STATUS_DONE, "一")
    assert wait_for(lambda: "Source: third" in read(path), timeout=3.0)
    body = read(path)
    assert body.index("Source: first") < body.index("Source: second") < body.index("Source: third")


def test_every_status_has_an_english_note_and_a_source_line(tmp_path):
    comp, path, _ = companion_for(tmp_path)
    cases = [(tr.STATUS_SKIPPED_TARGET, "already in the target language"),
             (tr.STATUS_SKIPPED_UNCERTAIN, "language uncertain"),
             (tr.STATUS_DROPPED, "translator behind"),
             (tr.STATUS_EXCLUDED, "track not selected"),
             (tr.STATUS_STOPPED, "capture ended before it finished"),
             (tr.STATUS_EVICTED, "left the live window")]
    for i, (status, note) in enumerate(cases, start=1):
        comp.register(i, "Participant", "10:00:00", f"source line {i}")
        comp.complete(i, status)
    comp.register(99, "Participant", "10:00:00", "source line err")
    comp.complete(99, tr.STATUS_ERROR, error="timeout")
    comp.close()
    body = read(path)
    for i, (status, note) in enumerate(cases, start=1):
        assert f"Source: source line {i}\n> Not translated — " in body and note in body
    assert "> Not translated — translator error (timeout)" in body
    assert body.count("Machine translation — unverified:") == 0       # no translation was invented


def test_source_is_verbatim_and_a_multiline_translation_stays_quoted(tmp_path):
    comp, path, _ = companion_for(tmp_path)
    source = "Use **bold** and `code` & <tags> as said."
    comp.register(1, "Speaker (You)", "10:00:00", source)
    comp.complete(1, tr.STATUS_DONE, "第一行\n第二行")
    comp.close()
    body = read(path)
    assert f"Source: {source}\n" in body
    assert "> Machine translation — unverified: 第一行\n> 第二行" in body


def test_complete_is_first_wins_and_unknown_turns_are_ignored(tmp_path):
    comp, path, _ = companion_for(tmp_path)
    comp.register(1, "Participant", "10:00:00", "only line")
    comp.complete(1, tr.STATUS_DONE, "first answer")
    comp.complete(1, tr.STATUS_ERROR, error="second answer")
    comp.complete(42, tr.STATUS_DONE, "never registered")
    comp.close()
    body = read(path)
    assert "first answer" in body and "second answer" not in body and "never registered" not in body
    assert body.count("Source: only line") == 1


def test_close_settles_open_turns_as_stopped_and_refuses_later_writes(tmp_path):
    comp, path, _ = companion_for(tmp_path)
    comp.register(1, "Participant", "10:00:00", "finished one")
    comp.register(2, "Participant", "10:00:01", "still open")
    comp.complete(1, tr.STATUS_DONE, "完成")
    comp.close()
    frozen = read(path)
    assert "Source: still open\n> Not translated — capture ended before it finished" in frozen
    comp.register(3, "Participant", "10:00:02", "too late")
    comp.complete(2, tr.STATUS_DONE, "LATE")
    comp.close()
    assert read(path) == frozen                       # nothing after close, however it is asked


def test_a_write_failure_is_contained_generic_and_does_not_raise(tmp_path, caplog, monkeypatch):
    comp, path, _ = companion_for(tmp_path)
    caplog.set_level(logging.DEBUG)
    real_open = builtins.open

    def broken(file, mode="r", *a, **k):
        if str(file) == path and "a" in mode:
            raise OSError("disk full: the secret source sentence")
        return real_open(file, mode, *a, **k)
    monkeypatch.setattr(builtins, "open", broken)
    comp.register(1, "Participant", "10:00:00", "the secret source sentence")
    comp.complete(1, tr.STATUS_DONE, "秘密譯文")                       # must not raise
    comp.register(2, "Participant", "10:00:01", "later line")
    comp.complete(2, tr.STATUS_DONE, "後續")
    comp.close()
    monkeypatch.setattr(builtins, "open", real_open)
    assert comp.error and "unaffected" in comp.error
    blob = comp.error + " ".join(r.getMessage() for r in caplog.records)
    for leak in ("secret", "秘密", "disk full", "OSError", path):
        assert leak not in blob, leak
    assert "Source: later line" not in read(path)       # no half-working retries after a failure


# ---- service: every turn of both tracks, every ending, nothing late ----

def svc_with_companion(buffer, tmp_path, backend=None, autostart=False, **kw):
    cfg = kw.pop("settings", settings())
    comp = tr.BilingualCompanion.create(str(tmp_path / "Meeting_S1.bilingual.md"), "S1", cfg,
                                        "Meeting_S1.md")
    svc = tr.TranslationService(buffer, backend or Backend(say("譯")), cfg, buffer.session_id,
                                clock=Clock(), autostart=autostart, companion=comp, **kw)
    return svc, comp, str(tmp_path / "Meeting_S1.bilingual.md")


def test_the_companion_lists_every_turn_of_both_tracks_with_a_status_each(env, tmp_path):
    buffer, _ = env
    svc, comp, path = svc_with_companion(buffer, tmp_path)
    plan = [("Participant", "please open the budget", "en", 2.0),      # translated
            ("Participant", "請打開預算表", "zh", 2.0),                  # already target
            ("Participant", "ok sure thing", "en", 0.4),               # too short
            ("Speaker (You)", "my own words here", "en", 2.0)]         # track not selected
    ids = []
    for role, text, code, dur in plan:
        tid = add_turn(buffer, role=role, text=text)
        ids.append(tid)
        svc.on_turn(role, tid, text, code, dur)
    svc.worker.run_pending()
    svc.shutdown()
    body = read(path)
    for _role, text, _c, _d in plan:
        assert f"Source: {text}\n" in body
    assert "> Machine translation — unverified: 譯" in body
    assert "already in the target language" in body and "language uncertain" in body
    assert "track not selected" in body
    assert body.count("(turn ") == 4


def test_a_turn_still_open_at_stop_gets_stopped_in_the_file_and_on_screen(env, tmp_path):
    buffer, _ = env
    block = threading.Event()
    backend = Backend(_stalling(block, first="par"))
    cfg = settings()
    comp = tr.BilingualCompanion.create(str(tmp_path / "Meeting_S1.bilingual.md"), "S1", cfg,
                                        "Meeting_S1.md")
    svc = tr.TranslationService(buffer, backend, cfg, buffer.session_id, clock=Clock(),
                                companion=comp)
    ids = [add_turn(buffer, text=f"turn number {i}") for i in range(3)]
    for tid in ids:
        svc.on_turn("Participant", tid, entry(buffer, tid)["text"], "en", 2.0)
    assert wait_for(lambda: entry(buffer, ids[0])["translation"] == "par")
    svc.shutdown()
    body = read(comp.path)
    assert body.count("capture ended before it finished") == 3        # in flight + two queued
    assert "par" not in body.split("---", 1)[1].replace("Source: turn", "")  # partial never written
    assert [entry(buffer, t)["translation_status"] for t in ids] == [tr.STATUS_STOPPED] * 3
    assert [entry(buffer, t)["translation"] for t in ids] == [""] * 3
    frozen = read(comp.path)
    block.set()                                       # the wedged backend now returns a late delta
    time.sleep(0.3)
    assert read(comp.path) == frozen                  # no late write to the file
    assert [entry(buffer, t)["translation"] for t in ids] == [""] * 3   # nor to the screen


def test_a_turn_that_leaves_the_window_mid_translation_is_recorded_as_evicted(tmp_path):
    buffer = DialogueBuffer(max_history=2)
    buffer.start_session("S1", history_dir=str(tmp_path / "h"))
    block = threading.Event()
    cfg = settings()
    comp = tr.BilingualCompanion.create(str(tmp_path / "Meeting_S1.bilingual.md"), "S1", cfg,
                                        "Meeting_S1.md")
    svc = tr.TranslationService(buffer, Backend(_stalling(block, first="p")), cfg, "S1",
                                clock=Clock(), companion=comp)
    try:
        first = add_turn(buffer, text="first line here")
        svc.on_turn("Participant", first, "first line here", "en", 2.0)
        assert wait_for(lambda: entry(buffer, first)["translation"] == "p")
        for text in ("second line here", "third line here"):
            tid = add_turn(buffer, role="Speaker (You)", text=text)
            svc.on_turn("Speaker (You)", tid, text, "en", 2.0)          # excluded, evicts turn 1
        block.set()
        assert wait_for(lambda: "left the live window" in read(comp.path))
        assert "Source: first line here\n> Not translated — turn left the live window" in read(
            comp.path)
    finally:
        block.set()
        svc.shutdown()
    assert "capture ended" not in read(comp.path).split("first line here", 1)[1].split("(turn 2")[0]


def test_a_failed_translation_is_recorded_without_breaking_the_rest(env, tmp_path):
    buffer, _ = env
    svc, comp, path = svc_with_companion(buffer, tmp_path,
                                         backend=Backend(lambda t, c: iter([])))   # empty -> error
    tid = add_turn(buffer)
    svc.on_turn("Participant", tid, "hello there everyone", "en", 2.0)
    svc.worker.run_pending()
    svc.shutdown()
    assert "> Not translated — translator error (empty translation)" in read(path)


# ---- the writer is off every caller's thread; memory is released; Stop is bounded ----

@pytest.fixture
def stalled_disk(monkeypatch):
    """Make appends to `.bilingual.md` block until released, as a hung or slow disk would."""
    gate, entered = threading.Event(), threading.Event()
    real_open = builtins.open

    def slow(file, mode="r", *a, **k):
        if str(file).endswith(tr.COMPANION_SUFFIX) and "a" in mode:
            entered.set()
            gate.wait(10)
        return real_open(file, mode, *a, **k)
    monkeypatch.setattr(builtins, "open", slow)
    yield gate, entered
    gate.set()
    monkeypatch.setattr(builtins, "open", real_open)


def test_callers_never_wait_on_a_stalled_disk(tmp_path, stalled_disk):
    """`register` and `complete` are called from the ASR inference thread. They must return at once
    even while the writer is blocked inside a hung write."""
    gate, entered = stalled_disk
    comp, path, _ = companion_for(tmp_path)
    comp.register(1, "Participant", "10:00:00", "first")
    comp.complete(1, tr.STATUS_DONE, "一")
    assert entered.wait(3), "the writer should now be blocked inside the append"
    started = time.monotonic()
    for i in range(2, 202):
        comp.register(i, "Participant", "10:00:00", f"line {i}")
        comp.complete(i, tr.STATUS_SKIPPED_TARGET)
    assert time.monotonic() - started < 0.5, "a caller was held up by the stalled writer"
    gate.set()
    comp.close()
    assert read(path).count("(turn ") == 201                  # nothing was lost once the disk woke


def test_the_asr_side_call_on_turn_does_not_touch_the_disk_or_wait_for_it(env, tmp_path,
                                                                           stalled_disk):
    """The skip and exclusion paths complete on the inference thread itself; none may do I/O."""
    gate, entered = stalled_disk
    buffer, _ = env
    svc, comp, path = svc_with_companion(buffer, tmp_path)
    t0 = add_turn(buffer, text="warm up the writer")
    svc.on_turn("Participant", t0, "warm up the writer", "zh", 2.0)         # skip: already target
    # `zh` text is needed for a real skip; the point is only to get the writer blocked:
    tid = add_turn(buffer, text="請打開預算表")
    svc.on_turn("Participant", tid, "請打開預算表", "zh", 2.0)
    assert entered.wait(3)
    started = time.monotonic()
    for i in range(100):
        t = add_turn(buffer, role="Speaker (You)", text=f"my own words {i}")
        svc.on_turn("Speaker (You)", t, f"my own words {i}", "en", 2.0)      # excluded
        t = add_turn(buffer, text="ok sure thing")
        svc.on_turn("Participant", t, "ok sure thing", "en", 0.3)            # too short
    assert time.monotonic() - started < 1.0
    gate.set()
    svc.shutdown()


def test_completion_is_durable_before_stop_not_only_at_stop(tmp_path):
    comp, path, _ = companion_for(tmp_path)
    comp.register(1, "Participant", "10:00:00", "durable line")
    comp.complete(1, tr.STATUS_DONE, "持久")
    assert wait_for(lambda: "持久" in read(path), timeout=3.0)    # no close() has been called
    comp.register(2, "Participant", "10:00:01", "still open")           # not finished: not written
    time.sleep(0.15)
    assert "still open" not in read(path)


def test_written_turns_release_their_text(tmp_path):
    comp, path, _ = companion_for(tmp_path)
    for i in range(1, 501):
        comp.register(i, "Participant", "10:00:00", "x" * 1000)
        comp.complete(i, tr.STATUS_DONE, "y" * 1000)
    assert wait_for(lambda: read(path).count("(turn ") == 500, timeout=5.0)
    assert wait_for(lambda: len(comp._records) == 0 and len(comp._order) == 0, timeout=3.0)
    comp.register(501, "Participant", "10:00:00", "open one")
    assert len(comp._records) == 1 and list(comp._order) == [501]    # only what is still in flight


def test_stop_waits_a_bounded_time_for_a_stalled_disk_and_then_abandons_the_rest(tmp_path,
                                                                                 stalled_disk):
    gate, entered = stalled_disk
    comp, path, _ = companion_for(tmp_path)
    comp.register(1, "Participant", "10:00:00", "before the stall")
    comp.complete(1, tr.STATUS_DONE, "一")
    assert entered.wait(3)
    comp.register(2, "Participant", "10:00:01", "queued behind the stall")
    started = time.monotonic()
    comp.close(timeout=0.3)
    assert time.monotonic() - started < 2.0, "Stop must not hang on a stalled disk"
    assert "may be incomplete" in comp.error
    gate.set()                                  # the disk wakes up after Stop
    time.sleep(0.4)
    body = read(path)
    assert "queued behind the stall" not in body             # abandoned, never written late
    comp.register(3, "Participant", "10:00:02", "after stop")
    comp.complete(3, tr.STATUS_DONE, "x")
    time.sleep(0.2)
    assert "after stop" not in read(path)


def test_the_listing_filter_excludes_only_the_bilingual_copy(tmp_path):
    import postmeeting
    (tmp_path / "Meeting_2026-12-15_100000.md").write_text("canonical", encoding="utf-8")
    (tmp_path / "Meeting_2026-12-15_100000.bilingual.md").write_text("derived", encoding="utf-8")
    (tmp_path / "Meeting_2026-12-15_110000.md").write_text("another", encoding="utf-8")
    (tmp_path / "notes.md").write_text("x", encoding="utf-8")
    sessions = postmeeting.list_sessions(str(tmp_path))
    assert sorted(s["session_id"] for s in sessions) == ["2026-12-15_100000", "2026-12-15_110000"]
    assert all(not s["path"].endswith(".bilingual.md") for s in sessions)


def test_eval_fixtures_follow_the_gate():
    seen = set()
    for filename in ("eval_turns.jsonl", "glossary_cases.jsonl"):
        for line in (Path(REPO) / "fixtures" / "translation" / filename).read_text().splitlines():
            case = json.loads(line)
            assert case["id"] not in seen
            seen.add(case["id"])
            script = tr.script_class(case["text"])
            code = "en" if script == tr.SCRIPT_LATIN else "zh"
            status, _ = tr.decide(code, case["duration_s"], case["text"], case["target"],
                                  supports_mixed=True)
            assert (status != tr.STATUS_PENDING) == case["skip"], case["id"]
    assert 25 <= len(seen) <= 30


@pytest.mark.parametrize("target", ["en", "zh-TW"])
@pytest.mark.parametrize("code", ["zh", "en"])
def test_capable_backend_gets_one_whole_mixed_turn(env, target, code):
    buffer, directory = env
    source = "Please send the \u5831\u544a before Friday."
    calls = []

    def record(text, count):
        calls.append(text)
        yield "derived result"

    backend = Backend(record)
    backend.supports_mixed = True
    svc, _ = make_service(buffer, backend, settings=settings(target_language=target))
    tid = add_turn(buffer, text=source)
    canonical, = Path(directory).glob("Meeting_*.md")
    original = canonical.read_bytes()
    assert svc.on_turn("Participant", tid, source, code, 1.0) == tr.STATUS_PENDING
    svc.worker.run_pending()
    assert calls == [source]
    assert entry(buffer, tid)["text"] == source
    assert entry(buffer, tid)["source_script"] == tr.SCRIPT_MIXED
    assert entry(buffer, tid)["translation"] == "derived result"
    assert canonical.read_bytes() == original


@pytest.mark.parametrize("capability,code,duration", [
    (False, "zh", 1.0), ("true", "en", 3.0), (True, "yue", 2.0),
    (True, None, 2.0), (True, "en", 0.99), (True, "zh", None),
])
def test_mixed_turns_fail_closed(env, capability, code, duration):
    buffer, _ = env
    backend = Backend(say("unused"))
    backend.supports_mixed = capability
    svc, _ = make_service(buffer, backend)
    source = "Please send the \u5831\u544a."
    tid = add_turn(buffer, text=source)
    assert svc.on_turn("Participant", tid, source, code, duration) == tr.STATUS_SKIPPED_UNCERTAIN
    assert svc.worker.pending() == backend.calls == 0


def test_simplified_target_gate_instruction_and_companion(tmp_path):
    from tools import screen_translation
    target = "zh-CN"
    assert "Simplified Chinese" in tr.build_instruction(target)
    assert "Simplified Chinese" in screen_translation.prompt(
        {"glossary": [], "target": target, "text": "hello"})
    assert tr.decide("zh", 3, "\u4f60\u597d", target)[0] == tr.STATUS_SKIPPED_TARGET
    assert tr.decide("en", 3, "hello", target)[0] == tr.STATUS_PENDING
    _comp, path, _ = companion_for(tmp_path, target_language=target)
    assert "zh-CN (Simplified Chinese)" in read(path)
