"""Where the translation track meets the rest of the product: the transcriber, `GlobalState`, the
pre-flight panel and the running view. No weights, no network, no device -- the audio stack is
replaced with mocks the way `test_rag_gate.py` does it, because this machine's venv cannot always
import it.

What each group protects:

- **Transcriber** -- the listener sees every accepted turn and cannot break one; a rejected turn
  (R37) never reaches it; the language code is read from the result `mlx_whisper` already returns.
- **GlobalState** -- translation off means no thread and no backend; a session that asks for it
  without a backend still starts (**R24**, **R25**); Stop leaves nothing behind.
- **Screens** -- off by default, never stored, hidden with a reason when nothing can run it, and
  English chrome around content that is escaped.
"""
import logging
import os
import sys
import tempfile
import threading
import time
from unittest.mock import MagicMock

import numpy as np
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(REPO, "src")
sys.path.insert(0, SRC)

import bootstrap  # noqa: E402
import translation as tr  # noqa: E402


def wait_for(predicate, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


class FakeBackend(tr.TranslatorBackend):
    def __init__(self, reply="譯文"):
        self.reply = reply
        self.closed = 0

    def translate(self, text, target, glossary):
        yield self.reply

    def close(self):
        self.closed += 1


@pytest.fixture
def audio_stack(monkeypatch):
    """`transcriber` and `global_state` imported over mocked audio packages, then removed again."""
    for name in ("webrtcvad", "sounddevice", "mlx_whisper"):
        monkeypatch.setitem(sys.modules, name, MagicMock())
    for name in ("transcriber", "global_state", "local_advisor"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    import transcriber
    import global_state
    global_state.GlobalState._instance = None
    yield transcriber, global_state
    global_state.GlobalState._instance = None
    for name in ("transcriber", "global_state"):
        sys.modules.pop(name, None)


# ---------------------------------------------------------------- transcriber

def test_the_backend_keeps_the_language_code_whisper_already_returned(audio_stack, monkeypatch):
    transcriber, _ = audio_stack
    fake = sys.modules["mlx_whisper"]
    fake.transcribe.return_value = {"text": " hello there ", "language": "en", "segments": []}
    kind, call = transcriber.resolve_backend("mlx-community/whisper-large-v3-turbo")
    assert call.last_language is None                    # nothing yet
    assert call(np.zeros(16000, dtype=np.float32)) == "hello there"   # still `callable -> text`
    assert call.last_language == "en"
    fake.transcribe.return_value = {"text": "你好", "language": "zh"}
    call(np.zeros(16000, dtype=np.float32))
    assert call.last_language == "zh"


class _Buf:
    """Records what the transcriber hands the buffer, and returns turn ids like the real one."""

    def __init__(self):
        self.entries = []

    def add_entry(self, role, text):
        self.entries.append((role, text))
        return len(self.entries)


def _transcriber(audio_stack, monkeypatch, text, language, buffer):
    transcriber, _ = audio_stack
    monkeypatch.setattr(transcriber, "NPU_LOCK", threading.Lock())

    def backend(audio):
        return text
    backend.last_language = language
    monkeypatch.setattr(transcriber, "resolve_backend", lambda model_path: ("stub", backend))
    return transcriber.Transcriber(device_idx=None, role="Participant", buffer_instance=buffer)


def _run_once(t, seconds=2.0):
    audio = np.zeros(int(t.sample_rate * seconds), dtype=np.float32)
    t.is_running = True
    thread = threading.Thread(target=t._inference_thread, daemon=True)
    thread.start()
    t.inference_queue.put((audio, time.monotonic()))
    wait_for(lambda: t.inference_queue.empty())
    time.sleep(0.3)
    t.is_running = False
    thread.join(timeout=5)


def test_the_listener_gets_role_turn_text_language_and_duration(audio_stack, monkeypatch):
    buf = _Buf()
    t = _transcriber(audio_stack, monkeypatch, "please open the budget", "en", buf)
    seen = []
    t.turn_listener = lambda *a: seen.append(a)
    _run_once(t, seconds=2.0)
    assert buf.entries == [("Participant", "please open the budget")]
    assert seen == [("Participant", 1, "please open the budget", "en", pytest.approx(2.0))]


def test_with_no_listener_the_transcript_path_is_what_it_was(audio_stack, monkeypatch):
    buf = _Buf()
    t = _transcriber(audio_stack, monkeypatch, "please open the budget", "en", buf)
    assert t.turn_listener is None
    _run_once(t)
    assert buf.entries == [("Participant", "please open the budget")]


def test_a_listener_that_raises_cannot_lose_the_line_and_its_message_is_not_logged(
        audio_stack, monkeypatch, caplog):
    buf = _Buf()
    t = _transcriber(audio_stack, monkeypatch, "the secret sentence", "en", buf)
    caplog.set_level(logging.INFO)

    def boom(*args):
        raise RuntimeError("leaked: the secret sentence")
    t.turn_listener = boom
    _run_once(t)
    assert buf.entries == [("Participant", "the secret sentence")]       # transcript intact
    messages = " ".join(r.getMessage() for r in caplog.records if "listener" in r.getMessage())
    assert "turn listener failed" in messages
    assert "leaked" not in messages and "RuntimeError" not in messages


def test_a_rejected_turn_never_reaches_the_listener(audio_stack, monkeypatch):
    """R37: whatever `is_acceptable` drops produces no line and therefore no translation."""
    from text_filters import is_acceptable
    rejected = next(c for c in ("", " ", ".", "。", "...") if not is_acceptable(c))
    buf = _Buf()
    t = _transcriber(audio_stack, monkeypatch, rejected, "en", buf)
    seen = []
    t.turn_listener = lambda *a: seen.append(a)
    _run_once(t)
    assert buf.entries == [] and seen == []


# ---------------------------------------------------------------- GlobalState

@pytest.fixture
def state(audio_stack, tmp_path):
    _, gs = audio_stack
    s = gs.GlobalState()
    s.transcriber_me = MagicMock()
    s.transcriber_me.turn_listener = None
    s.transcriber_other = MagicMock()
    s.transcriber_other.turn_listener = None
    s.transcriber_other.device_idx = 0
    s.is_warm = True
    s._start_system_audio = lambda: None
    real_start = s.buffer.start_session
    s.buffer.start_session = lambda sid, history_dir="history", retention=None: real_start(
        sid, history_dir=str(tmp_path / "history"), retention=retention)
    s.history_dir = str(tmp_path / "history")
    yield s
    s.is_running = False


def _threads(prefix="translation-"):
    return [t for t in threading.enumerate() if t.name.startswith(prefix)]


def test_translation_off_means_no_thread_no_backend_and_no_listener(state):
    calls = []
    state.translation_backend_factory = lambda settings: calls.append(settings)
    before = len(_threads())
    assert state.start_recording(enable_rag=False) is True
    assert calls == [] and state.translation is None and state.translation_service is None
    assert len(_threads()) == before
    assert state.transcriber_me.turn_listener is None
    assert state.transcriber_other.turn_listener is None
    state.stop_recording()


def test_a_session_that_asks_without_a_backend_still_starts_and_says_why(state):
    """R24/R25: Start is never blocked, and ordinary transcription is untouched."""
    state.translation_backend_factory = lambda settings: None       # nothing wired
    assert state.start_recording(enable_rag=False,
                                 translation_settings={"enabled": True}) is True
    assert state.is_running is True
    assert state.translation is None and state.translation_service is None
    assert "no local translation model" in state.translation_notice
    assert state.transcriber_other.turn_listener is None
    state.stop_recording()
    assert state.translation_notice == ""


def test_a_backend_that_fails_to_build_cannot_fail_start(state):
    def factory(settings):
        raise OSError("weights file is missing")
    state.translation_backend_factory = factory
    assert state.start_recording(enable_rag=False,
                                 translation_settings={"enabled": True}) is True
    assert state.translation_service is None and state.translation_notice
    state.stop_recording()


def test_an_armed_session_translates_a_turn_end_to_end_and_never_writes_it(state):
    backend = FakeBackend("請打開預算。")
    state.translation_backend_factory = lambda settings: backend
    state.start_recording(enable_rag=False, translation_settings={
        "enabled": True, "target_language": "zh-TW", "translate_speaker": False,
        "glossary": [{"source": "budget", "target": "預算"}]})
    assert state.translation.target_language == "zh-TW"
    assert state.translation_service is not None
    listener = state.transcriber_other.turn_listener
    assert listener is not None and state.transcriber_me.turn_listener is not None

    text = "Please open the budget."
    turn = state.buffer.add_entry("Participant", text)
    listener("Participant", turn, text, "en", 2.4)
    me_turn = state.buffer.add_entry("Speaker (You)", "Sure, one moment please.")
    state.transcriber_me.turn_listener("Speaker (You)", me_turn, "Sure, one moment please.",
                                       "en", 2.0)           # Speaker is not armed

    def done():
        return next(e for e in state.buffer.get_full_dialogue()
                    if e["turn_id"] == turn)["translation_status"] == "done"
    assert wait_for(done)
    by_id = {e["turn_id"]: e for e in state.buffer.get_full_dialogue()}
    assert by_id[turn]["translation"] == "請打開預算。"
    assert by_id[me_turn]["translation_status"] == tr.STATUS_EXCLUDED
    assert by_id[me_turn]["translation"] == ""

    state.stop_recording()
    with open(state.buffer.session_file, encoding="utf-8") as fh:
        record = fh.read()
    assert text in record and "請打開預算" not in record     # source verbatim, translation absent
    assert "Machine translation" not in record


def test_stop_joins_the_worker_releases_the_backend_and_returns_to_off(state):
    backend = FakeBackend()
    state.translation_backend_factory = lambda settings: backend
    before = len(_threads())
    state.start_recording(enable_rag=False, translation_settings={"enabled": True})
    assert wait_for(lambda: len(_threads()) >= before + 1)
    state.stop_recording()
    assert wait_for(lambda: len(_threads()) == before)         # supervisor and pump both gone
    assert backend.closed == 1
    assert state.translation is None and state.translation_service is None
    assert state.transcriber_me.turn_listener is None
    assert state.transcriber_other.turn_listener is None


def test_the_next_meeting_starts_off_again(state):
    state.translation_backend_factory = lambda settings: FakeBackend()
    state.start_recording(enable_rag=False, translation_settings={"enabled": True,
                                                                  "translate_speaker": True})
    assert state.transcriber_me.turn_listener is not None
    state.stop_recording()
    state.start_recording(enable_rag=False)                    # no translation_settings this time
    assert state.translation is None and state.translation_service is None
    assert state.transcriber_me.turn_listener is None
    state.stop_recording()


def test_the_session_id_is_the_buffers_so_late_results_cannot_cross_meetings(state):
    state.translation_backend_factory = lambda settings: FakeBackend()
    state.start_recording(enable_rag=False, translation_settings={"enabled": True})
    assert state.translation_service.session_id == state.buffer.session_id == state.session_id
    state.stop_recording()


@pytest.mark.parametrize("error_type", [RuntimeError, KeyboardInterrupt])
def test_worker_start_failure_releases_unclaimed_resources(state, monkeypatch, error_type):
    backend = FakeBackend()
    state.translation_backend_factory = lambda settings: backend
    writers = []
    start = threading.Thread.start
    error = error_type("worker unavailable")

    def start_thread(thread):
        if thread.name == "translation-worker":
            raise error
        if thread.name == "translation-companion":
            writers.append(thread)
        return start(thread)

    monkeypatch.setattr(threading.Thread, "start", start_thread)
    if error_type is KeyboardInterrupt:
        with pytest.raises(KeyboardInterrupt) as caught:
            state.start_recording(enable_rag=False, translation_settings={"enabled": True})
        assert caught.value is error
        state.transcriber_me.start.assert_not_called()
    else:
        assert state.start_recording(enable_rag=False, translation_settings={"enabled": True})
        state.transcriber_me.start.assert_called_once()
        assert state.translation_notice and state.transcriber_me.turn_listener is None
    assert state.translation is None and state.translation_service is None
    assert len(writers) == 1 and not writers[0].is_alive()
    assert backend.closed == 1
    state.stop_recording()
    assert backend.closed == 1


def _fail_at(state, stage, error):
    def boom(*args, **kwargs):
        raise error
    if stage == "tap":
        state._start_system_audio = boom
    elif stage == "speaker":
        state.transcriber_me.start.side_effect = boom
    else:
        state.transcriber_other.start.side_effect = boom


@pytest.mark.parametrize("error_type", [RuntimeError, KeyboardInterrupt])
@pytest.mark.parametrize("stage", ["tap", "speaker", "participant"])
def test_a_start_that_fails_after_the_backend_was_built_releases_it(state, stage, error_type):
    """`is_running` is still false there, so Stop returns early and cannot do this."""
    backend = FakeBackend()
    state.translation_backend_factory = lambda settings: backend
    before = len(_threads())
    error = error_type("startup broke")
    state._stop_system_audio = MagicMock()
    state.transcriber_me.is_running = stage == "participant"
    _fail_at(state, stage, error)
    with pytest.raises(error_type) as caught:
        state.start_recording(enable_rag=False, translation_settings={"enabled": True})
    assert caught.value is error
    state._stop_system_audio.assert_called_once()
    if stage == "participant":
        state.transcriber_me.stop.assert_called_once()
    assert state.is_running is False and state.stop_recording() is False
    assert backend.closed == 1
    assert state.translation is None and state.translation_service is None
    assert state.translation_notice == ""
    assert state.transcriber_me.turn_listener is None
    assert state.transcriber_other.turn_listener is None
    assert wait_for(lambda: len(_threads()) == before)    # worker and companion writer both gone


def test_a_failed_start_settles_the_companion_for_a_turn_already_heard(state):
    """The Speaker track can produce a turn before the Participant track fails to open."""
    backend = FakeBackend()
    state.translation_backend_factory = lambda settings: backend
    seen = {}

    def speak(**kwargs):
        seen["service"] = state.translation_service
        text = "A line heard before the failure."
        turn = state.buffer.add_entry("Speaker (You)", text)
        state.transcriber_me.turn_listener("Speaker (You)", turn, text, "en", 2.0)
    state.transcriber_me.start.side_effect = speak
    _fail_at(state, "participant", RuntimeError("startup broke"))
    with pytest.raises(RuntimeError, match="startup broke"):
        state.start_recording(enable_rag=False, translation_settings={"enabled": True})
    companion = seen["service"].companion
    assert companion._closing is True and not companion._thread.is_alive()
    with open(companion.path, encoding="utf-8") as fh:
        assert "A line heard before the failure." in fh.read()


def test_a_cleanup_failure_does_not_replace_the_original_exception(state, monkeypatch, caplog):
    state.translation_backend_factory = lambda settings: FakeBackend()
    real = tr.TranslationService.shutdown

    def shutdown(service):
        real(service)
        raise ValueError("cleanup broke: private detail")
    monkeypatch.setattr(tr.TranslationService, "shutdown", shutdown)
    error = OSError("the device would not open")
    _fail_at(state, "participant", error)
    with pytest.raises(OSError) as caught:
        state.start_recording(enable_rag=False, translation_settings={"enabled": True})
    assert caught.value is error
    assert state.translation is None and state.translation_service is None
    assert state.transcriber_me.turn_listener is None
    assert state.transcriber_other.turn_listener is None
    assert "release after a failed Start" in caplog.text
    assert "private detail" not in caplog.text


# ---------------------------------------------------------------- the pre-flight panel and the running view

streamlit = pytest.importorskip("streamlit")
AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = os.path.join(SRC, "app.py")
HEAVY = ("global_state", "transcriber", "local_advisor", "mlx_whisper")


@pytest.fixture
def app_env(tmp_path, monkeypatch):
    env_path = str(tmp_path / ".env")
    real_read, real_write = bootstrap.read_settings, bootstrap.write_settings
    monkeypatch.setattr(bootstrap, "read_settings", lambda path=None: real_read(env_path))
    monkeypatch.setattr(bootstrap, "write_settings",
                        lambda values, path=None: real_write(values, env_path))
    monkeypatch.setattr(bootstrap, "download_models",
                        lambda settings, on_complete=None, boot_id=None: None)
    monkeypatch.setattr(bootstrap, "_applied_fingerprint", None)
    monkeypatch.setattr(bootstrap, "_readiness", {"state": bootstrap.NO_CONFIG, "detail": ""})
    monkeypatch.setattr(bootstrap, "_boot_id", 0)
    monkeypatch.setattr(os, "environ", dict(os.environ))
    for name in HEAVY:
        if name in sys.modules:
            monkeypatch.setitem(sys.modules, name, sys.modules[name])
            del sys.modules[name]
    values = {key: "" for key in bootstrap.PERSISTED_KEYS}
    values["STORAGE_ROOT"] = str(tmp_path / "vault")
    bootstrap.write_settings(values)
    monkeypatch.setattr(bootstrap, "is_local_host", lambda host: True)
    monkeypatch.setattr(streamlit, "rerun", lambda *a, **k: None)
    return {"env": env_path, "tmp": tmp_path}


def _preflight():
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["role"] = "staff"
    at.run()
    return at


def _choose_installed_translator(monkeypatch):
    from dataclasses import replace
    name = next(name for name, entry in tr.LOCAL_TRANSLATORS.items() if entry.artifact.key == "T2")
    row = replace(tr.LOCAL_TRANSLATORS[name], installed=lambda: True, load=FakeBackend)
    monkeypatch.setitem(tr.LOCAL_TRANSLATORS, name, row)
    at = _preflight()
    assert at.selectbox(key="pf_translator").value is None
    at.selectbox(key="pf_translator").select(name).run()
    return at


def test_with_no_local_model_the_panel_says_so_and_offers_no_switch(app_env, monkeypatch):
    monkeypatch.setattr(tr, "LOCAL_TRANSLATORS", {})
    at = _preflight()
    assert not at.exception
    assert [t for t in at.checkbox if "Translate this meeting" in t.label] == []
    assert any(h.value == "Translation" for h in at.subheader)
    assert any("No local CPU translation model" in c.value for c in at.caption)
    start = [b for b in at.button if "Start capture" in b.label][0]
    assert start.disabled is False                         # translation can never block Start


def test_with_a_backend_the_switch_is_off_by_default_and_the_rest_waits_for_it(app_env,
                                                                                 monkeypatch):
    at = _choose_installed_translator(monkeypatch)
    switch = [c for c in at.checkbox if c.label == "Translate this meeting"][0]
    assert switch.value is False
    assert [c for c in at.checkbox if "Also translate Speaker" in c.label] == []
    assert [s for s in at.selectbox if s.label == "Target language"] == []

    switch.set_value(True).run()
    target = [s for s in at.selectbox if s.label == "Target language"][0]
    assert target.options == ["Traditional Chinese", "English", "Simplified Chinese"] and target.value == "Traditional Chinese"
    speaker = [c for c in at.checkbox if "Also translate Speaker" in c.label][0]
    assert speaker.value is False
    assert [t for t in at.text_area if "Glossary" in t.label]
    warning = " ".join(w.value for w in at.warning)
    assert "unverified" in warning and "unencrypted" in warning
    # The disclosure says where the translation IS saved and what never contains it.
    assert "Meeting_<session id>.bilingual.md" in warning and "never contain it" in warning
    assert "never saved" not in warning
    assert not at.exception


def test_a_bad_glossary_line_is_reported_and_start_is_still_available(app_env, monkeypatch):
    at = _choose_installed_translator(monkeypatch)
    [c for c in at.checkbox if c.label == "Translate this meeting"][0].set_value(True).run()
    [t for t in at.text_area if "Glossary" in t.label][0].set_value("good = 好\nbroken").run()
    assert any("line 2" in w.value and "left out" in w.value for w in at.warning)
    assert [b for b in at.button if "Start capture" in b.label][0].disabled is False


def test_pressing_start_clears_the_choices_and_writes_nothing_about_translation_to_dotenv(
        app_env, monkeypatch):
    at = _choose_installed_translator(monkeypatch)
    [c for c in at.checkbox if c.label == "Translate this meeting"][0].set_value(True).run()
    [c for c in at.checkbox if "Also translate Speaker" in c.label][0].set_value(True).run()
    assert at.session_state["pf_translate"] is True and at.session_state["pf_translate_speaker"]
    [b for b in at.button if "Start capture" in b.label][0].click().run()
    assert not at.exception
    # Start really ran: the boot sequence began (`download_models` is stubbed, so it stops there).
    assert wait_for(lambda: bootstrap.get_readiness()["state"] == bootstrap.DOWNLOADING)
    # Fresh every meeting: the keys are gone, so the next pre-flight reads off.
    for key in ("pf_translate", "pf_translate_target", "pf_translate_speaker",
                "pf_translate_glossary"):
        assert key not in at.session_state
    with open(app_env["env"], encoding="utf-8") as fh:
        stored = fh.read().upper()
    assert "TRANSLAT" not in stored and "TARGET_LANGUAGE" not in stored


def test_arming_from_inputs_is_off_unless_the_switch_is_on():
    assert tr.arming_from_inputs(False, "en", True, "a = b") == (None, [])
    arming, problems = tr.arming_from_inputs(True, "en", True, "a = b\nbad")
    assert arming == {"enabled": True, "target_language": "en", "translate_speaker": True,
                      "glossary": [{"source": "a", "target": "b"}]}
    assert len(problems) == 1
    # And what it returns is exactly what start_recording accepts.
    s = tr.TranslationSettings.from_arming(arming)
    assert s.armed_for("Speaker (You)") and s.target_language == "en"


def _render(entry):
    """`_transcript_html` over one entry, through the real app module's code path."""
    import ast
    src = open(APP, encoding="utf-8").read()
    tree = ast.parse(src)
    wanted = {"_transcript_html", "_translation_html", "_TRANSLATION_CHIPS"}
    chunks = []
    for node in tree.body:
        name = getattr(node, "name", None)
        if name is None and isinstance(node, ast.Assign):
            name = getattr(node.targets[0], "id", None)
        if name in wanted:
            chunks.append(ast.get_source_segment(src, node))
    import html as html_mod
    ns = {"html": html_mod, "translation": tr}
    exec("\n\n".join(chunks), ns)

    class State:
        class buffer:
            @staticmethod
            def live_captions():
                return [entry]
    return ns["_transcript_html"](State)


BASE = {"role": "Participant", "text": "Please open <b>the</b> budget.", "time": "00:00:01",
        "turn_id": 1, "translation": "", "translation_error": ""}


def test_a_translated_turn_shows_the_source_then_a_labelled_escaped_second_line():
    out = _render({**BASE, "translation_status": "done", "translation": "請打開 <i>預算</i>。"})
    assert out.index("Please open &lt;b&gt;the&lt;/b&gt; budget.") < out.index("turn-translation")
    assert "Machine translation — unverified" in out
    assert "請打開 &lt;i&gt;預算&lt;/i&gt;。" in out and "<i>預算" not in out
    assert "advice-generated" not in out                    # not one of the three advisor kinds (R42)


@pytest.mark.parametrize("status,chip", [
    (tr.STATUS_PENDING, "Translating…"),
    (tr.STATUS_SKIPPED_UNCERTAIN, "Not translated — language uncertain"),
    (tr.STATUS_DROPPED, "Not translated — translator behind"),
    (tr.STATUS_ERROR, "Not translated — translator error"),
])
def test_each_status_has_its_own_english_chip_and_no_translation_block(status, chip):
    out = _render({**BASE, "translation_status": status})
    assert chip in out and "turn-translation" not in out and "Machine translation" not in out


@pytest.mark.parametrize("status", [tr.STATUS_OFF, tr.STATUS_SKIPPED_TARGET])
def test_off_and_already_target_render_exactly_the_single_verbatim_track(status):
    out = _render({**BASE, "translation_status": status})
    plain = _render({k: v for k, v in BASE.items()
                     if k not in ("translation", "translation_status", "translation_error")})
    assert out == plain and "turn-chip" not in out and "turn-translation" not in out


def test_an_error_chip_may_carry_the_short_reason_escaped():
    out = _render({**BASE, "translation_status": tr.STATUS_ERROR, "translation_error": "timeout"})
    assert "Not translated — translator error (timeout)" in out


# ---------------------------------------------------------------- the derived bilingual copy, end to end

import re  # noqa: E402

TRANSLATION = "請打開預算。這是機密譯文"
SOURCE = "Please open the budget."


def _history(state):
    return sorted(os.listdir(state.history_dir)) if os.path.isdir(state.history_dir) else []


def _drive_one_session(state, translation_settings, factory, mine="Sure, one moment please."):
    """Start, push one Participant and one Speaker turn through the real listeners, Stop."""
    state.translation_backend_factory = factory
    state.start_recording(enable_rag=False, translation_settings=translation_settings)
    t_p = state.buffer.add_entry("Participant", SOURCE)
    t_s = state.buffer.add_entry("Speaker (You)", mine)
    if state.transcriber_other.turn_listener is not None:
        state.transcriber_other.turn_listener("Participant", t_p, SOURCE, "en", 2.4)
        state.transcriber_me.turn_listener("Speaker (You)", t_s, mine, "en", 2.0)
    if state.translation_service is not None:
        assert wait_for(lambda: state.buffer.get_full_dialogue()[-2]["translation_status"] == "done")
    session = state.session_id
    state.stop_recording()
    return session


def _canonical(state, session):
    with open(os.path.join(state.history_dir, f"Meeting_{session}.md"), encoding="utf-8") as fh:
        text = fh.read()
    text = re.sub(r"\d{4}-\d\d-\d\d[ T][\d:.]+", "<ts>", text)
    text = re.sub(r"\d\d:\d\d:\d\d", "<t>", text)
    return text.replace(session, "<session>")


def test_translation_off_creates_no_bilingual_file(state):
    session = _drive_one_session(state, None, lambda s: FakeBackend(TRANSLATION))
    assert _history(state) == [f"Meeting_{session}.md"]


def test_a_request_without_a_backend_creates_no_bilingual_file(state):
    """'Actual enabled session only': asking is not enabling."""
    session = _drive_one_session(state, {"enabled": True}, lambda s: None)
    assert _history(state) == [f"Meeting_{session}.md"]
    assert state.translation_notice == ""            # cleared at Stop; the file never existed


def test_an_enabled_session_writes_the_copy_and_leaves_the_canonical_file_byte_identical(
        state, audio_stack):
    off = _drive_one_session(state, None, lambda s: FakeBackend(TRANSLATION))
    canonical_off = _canonical(state, off)
    time.sleep(1.1)                                   # the next session id is stamped to the second
    on = _drive_one_session(state, {"enabled": True, "target_language": "zh-TW",
                                    "translate_speaker": False}, lambda s: FakeBackend(TRANSLATION))
    assert off != on

    # Canonical record: identical to a session without translation, to the byte (timestamps and
    # the session id normalised), and it carries no translation, label or companion name.
    assert _canonical(state, on) == canonical_off
    canonical_text = open(os.path.join(state.history_dir, f"Meeting_{on}.md"),
                          encoding="utf-8").read()
    for leak in (TRANSLATION, "Machine translation", "bilingual"):
        assert leak not in canonical_text

    # The derived copy: header, then both tracks, verbatim source, labelled translation or status.
    companion = os.path.join(state.history_dir, f"Meeting_{on}.bilingual.md")
    assert sorted(_history(state)) == sorted([f"Meeting_{off}.md", f"Meeting_{on}.md",
                                              f"Meeting_{on}.bilingual.md"])
    body = open(companion, encoding="utf-8").read()
    assert "Machine translation — unverified" in body
    assert f"`Meeting_{on}.md`" in body and "zh-TW (Traditional Chinese)" in body
    assert "Participant only" in body
    assert f"Source: {SOURCE}\n> Machine translation — unverified: {TRANSLATION}" in body
    assert "Source: Sure, one moment please.\n> Not translated — track not selected" in body
    assert body.count("(turn ") == 2


def test_logs_never_contain_a_translation_or_the_source_of_a_translated_turn(state, caplog):
    import global_state as gs
    caplog.set_level(logging.DEBUG)
    _drive_one_session(state, {"enabled": True}, lambda s: FakeBackend(TRANSLATION))
    for handler in logging.getLogger().handlers:
        handler.flush()
    blob = " ".join(r.getMessage() for r in caplog.records)
    for name in os.listdir(gs.log_dir):                       # the temp log dir conftest set up
        with open(os.path.join(gs.log_dir, name), encoding="utf-8", errors="replace") as fh:
            blob += fh.read()
    assert TRANSLATION not in blob and "機密譯文" not in blob
    assert "Machine translation" not in blob
    assert SOURCE not in blob                                 # this path logs ids, statuses, ms only


def test_the_post_meeting_prompt_is_still_source_only(state):
    on = _drive_one_session(state, {"enabled": True}, lambda s: FakeBackend(TRANSLATION))
    import postmeeting
    canonical = os.path.join(state.history_dir, f"Meeting_{on}.md")
    prompt = postmeeting.read_prompt(canonical)
    assert prompt and TRANSLATION not in prompt and "bilingual" not in prompt.lower()
    body = open(os.path.join(state.history_dir, f"Meeting_{on}.bilingual.md"),
                encoding="utf-8").read()
    assert postmeeting.MARKER not in body                      # the derived copy carries no prompt


def test_reset_leaves_the_bilingual_copy_alone(state, tmp_path):
    """R22, R47: Reset deletes `.env` and nothing else."""
    on = _drive_one_session(state, {"enabled": True}, lambda s: FakeBackend(TRANSLATION))
    companion = os.path.join(state.history_dir, f"Meeting_{on}.bilingual.md")
    before = open(companion, "rb").read()
    env_file = tmp_path / ".env"
    env_file.write_text("STORAGE_ROOT=/x\n", encoding="utf-8")
    assert bootstrap.delete_settings(str(env_file)) is True
    assert not env_file.exists()
    assert os.path.exists(companion) and open(companion, "rb").read() == before
    assert os.path.exists(os.path.join(state.history_dir, f"Meeting_{on}.md"))
    # And the archive listing still shows one session, not two.
    import postmeeting
    assert [s["session_id"] for s in postmeeting.list_sessions(state.history_dir)] == [on]


def test_a_copy_that_cannot_be_created_costs_the_copy_not_the_session(state, monkeypatch):
    real_create = tr.BilingualCompanion.create.__func__

    def refuse(cls, *a, **k):
        raise OSError("read-only file system: SECRET-PATH")
    monkeypatch.setattr(tr.BilingualCompanion, "create", classmethod(refuse))
    state.translation_backend_factory = lambda s: FakeBackend(TRANSLATION)
    assert state.start_recording(enable_rag=False, translation_settings={"enabled": True}) is True
    assert state.is_running and state.translation_service is not None   # still translating, on screen
    assert state.translation_service.companion is None
    assert "bilingual copy could not be created" in state.translation_notice
    assert "SECRET-PATH" not in state.translation_notice and "OSError" not in state.translation_notice
    state.stop_recording()
    assert not [n for n in _history(state) if n.endswith(".bilingual.md")]
    assert real_create                                          # silence "unused"


def test_a_copy_that_fails_mid_meeting_never_touches_transcription(state, monkeypatch, caplog):
    import builtins
    caplog.set_level(logging.DEBUG)
    real_open = builtins.open

    def broken(file, mode="r", *a, **k):
        if str(file).endswith(".bilingual.md") and "a" in mode:
            raise OSError("no space left: the secret source sentence")
        return real_open(file, mode, *a, **k)
    state.translation_backend_factory = lambda s: FakeBackend(TRANSLATION)
    state.start_recording(enable_rag=False, translation_settings={"enabled": True})
    monkeypatch.setattr(builtins, "open", broken)
    turn = state.buffer.add_entry("Participant", SOURCE)
    state.transcriber_other.turn_listener("Participant", turn, SOURCE, "en", 2.4)
    assert wait_for(lambda: state.translation_service.companion_error != "")
    monkeypatch.setattr(builtins, "open", real_open)
    # The translation still reaches the screen, and the transcript line is intact.
    assert wait_for(lambda: state.buffer.get_full_dialogue()[-1]["translation_status"] == "done")
    assert state.buffer.get_full_dialogue()[-1]["text"] == SOURCE
    assert "unaffected" in state.translation_service.companion_error
    blob = state.translation_service.companion_error + " ".join(
        r.getMessage() for r in caplog.records)
    assert "secret source sentence" not in blob and "OSError" not in blob
    state.stop_recording()
    canonical = open(state.buffer.session_file, encoding="utf-8").read()
    assert SOURCE in canonical and TRANSLATION not in canonical


def test_a_turn_open_at_stop_is_settled_in_the_file(state):
    class Slow(tr.TranslatorBackend):
        release = threading.Event()

        def translate(self, text, target, glossary):
            yield "部分"
            Slow.release.wait(10)
            yield "完成"
    state.translation_backend_factory = lambda s: Slow()
    state.start_recording(enable_rag=False, translation_settings={"enabled": True})
    turn = state.buffer.add_entry("Participant", SOURCE)
    state.transcriber_other.turn_listener("Participant", turn, SOURCE, "en", 2.4)
    assert wait_for(lambda: state.buffer.get_full_dialogue()[-1]["translation"] == "部分")
    session = state.session_id
    state.stop_recording()
    Slow.release.set()
    time.sleep(0.3)
    body = open(os.path.join(state.history_dir, f"Meeting_{session}.bilingual.md"),
                encoding="utf-8").read()
    assert f"Source: {SOURCE}\n> Not translated — capture ended before it finished" in body
    assert "部分" not in body and "完成" not in body          # partial and late text never written


def test_the_stopped_and_evicted_chips_say_so():
    out = _render({**BASE, "translation_status": tr.STATUS_STOPPED})
    assert "Not translated — capture ended" in out and "turn-translation" not in out
    out = _render({**BASE, "translation_status": tr.STATUS_EVICTED})
    assert "Not translated — left the live window" in out
    out = _render({**BASE, "translation_status": tr.STATUS_EXCLUDED})
    assert "turn-chip" not in out and "turn-translation" not in out      # an unselected track: no chip


def test_menu_requires_explicit_local_choice_and_never_substitutes(app_env, monkeypatch):
    installed = MagicMock(return_value=False)
    factory = MagicMock(return_value=FakeBackend())
    row = tr.LocalTranslator("Example", "China", "MIT", "2 GB", "install example",
                             installed, factory, glossary=False)
    monkeypatch.setattr(tr, "LOCAL_TRANSLATORS", {"example": row})
    at = _preflight()
    picker = at.selectbox(key="pf_translator")
    assert picker.value is None
    assert all(s in picker.options[1] for s in ("China", "MIT", "2 GB", "no glossary",
                                               "not yet confirmed on 16 GB"))
    picker.select_index(1).run()
    assert any("install example" in code.value for code in at.code)
    request = tr.TranslationSettings(enabled=True, translator="example")
    assert tr.build_local_backend(request) is None
    installed.return_value = True
    at.run()
    at.checkbox(key="pf_translate").check().run()
    assert not at.exception
    assert not any("Glossary" in box.label for box in at.text_area)
    assert tr.build_local_backend(tr.TranslationSettings(enabled=True)) is None
    factory.assert_not_called()
    assert tr.build_local_backend(request) is factory.return_value


def test_selected_apple_install_appears_without_a_glossary(app_env, monkeypatch):
    import json
    from pathlib import Path
    at = _preflight()
    picker = at.selectbox(key="pf_translator")
    assert picker.value is None and picker.options[0] == "Off"
    name = next(name for name, row in tr.LOCAL_TRANSLATORS.items() if row.artifact.key == "T1")
    entry = tr.LOCAL_TRANSLATORS[name]
    picker.select(name).run()
    assert any("install_pair.py T1" in item.value for item in at.code)
    assert not any(c.label == "Translate this meeting" for c in at.checkbox)
    assert tr.build_local_backend(tr.TranslationSettings(enabled=True, translator=name)) is None
    path = entry.artifact.path()
    assert path.is_relative_to(Path(app_env["tmp"]).resolve())
    path.mkdir(parents=True)
    (path / entry.artifact.filename).write_bytes(b"synthetic")
    (path / "installation.json").write_text(json.dumps(entry.artifact.receipt(path)))
    at.run()
    at.checkbox(key="pf_translate").check().run()
    at.selectbox(key="pf_translate_target").select("Simplified Chinese").run()
    assert not at.exception
    assert not any("Glossary" in box.label for box in at.text_area)
    assert at.selectbox(key="pf_translate_target").value == "Simplified Chinese"
    assert tr.build_local_backend(tr.TranslationSettings(
        enabled=True, translator=name, glossary=[{"source": "a", "target": "b"}])) is None


def test_pair_over_budget_refused_for_the_actual_warmed_speech_model(state, monkeypatch):
    monkeypatch.delenv("ASR_MODEL", raising=False)
    state.transcriber_me.model_path = "CohereLabs/cohere-transcribe-2.0"
    state.translation_backend_factory = MagicMock()
    assert state.start_recording(enable_rag=False, translation_settings={
        "enabled": True, "translator": "T2 Gemma 4 E2B Q4_0", "target_language": "en"})
    assert state.is_running and state.translation_service is None
    assert "7.16 GB" in state.translation_notice
    state.translation_backend_factory.assert_not_called()
    state.stop_recording()


def test_over_budget_preflight_explains_refusal_and_leaves_start_enabled(app_env):
    config = bootstrap.read_settings()
    config.update(ASR_MODEL="CohereLabs/cohere-transcribe-2.0", ASR_OPT_IN="true")
    bootstrap.write_settings(config)
    at = _preflight()
    at.selectbox(key="pf_translator").select("T2 Gemma 4 E2B Q4_0").run()
    assert not at.exception
    assert any("7.16 GB" in warning.value for warning in at.warning)
    assert not any(c.label == "Translate this meeting" for c in at.checkbox)
    assert not at.button(key="pf_start_capture").disabled


def test_programmatic_factory_refuses_pair_without_replacing_either_model(monkeypatch):
    from dataclasses import replace
    factory = MagicMock(return_value=FakeBackend())
    name = "T2 Gemma 4 E2B Q4_0"
    row = replace(tr.LOCAL_TRANSLATORS[name], installed=lambda: True, load=factory)
    monkeypatch.setitem(tr.LOCAL_TRANSLATORS, name, row)
    monkeypatch.setenv("ASR_MODEL", "CohereLabs/cohere-transcribe-2.0")
    settings = tr.TranslationSettings(enabled=True, translator=name)
    assert tr.build_local_backend(settings) is None
    factory.assert_not_called()
    monkeypatch.setenv("ASR_MODEL", "CohereLabs/cohere-transcribe-2.0-nano")
    assert tr.build_local_backend(settings) is factory.return_value


@pytest.mark.parametrize("suppress", [False, True])
def test_isolation_uses_one_window_and_only_suppresses_speaker(
        state, monkeypatch, tmp_path, suppress, capsys):
    import capture_isolation as ci
    import json
    clip = tmp_path / "public.wav"
    clip.touch()
    args = ci.options(["--isolate-clip", str(clip)] + (["--no-speaker-input"] if suppress else []))
    monkeypatch.setattr(ci.IsolationRun, "start", lambda self: None)
    state.translation_backend_factory = lambda settings: FakeBackend("translated")
    state.start_recording(enable_rag=False, archive_audio=True, archive_dir=str(tmp_path),
                          translation_settings={"enabled": True}, isolation=args)
    me, other = state.transcriber_me, state.transcriber_other
    speaker = me.start.call_args.kwargs
    participant = other.start.call_args.kwargs
    assert speaker["open_input_stream"] is (not suppress)
    assert bool(speaker["archive_path"]) is (not suppress)
    assert participant["archive_path"] and "open_input_stream" not in participant
    assert speaker["playback_window"] is participant["playback_window"] is state.isolation.window
    state.translation_service._on_event(tr.EVENT_TRANSLATION_DONE, "id", 1, tr.STATUS_EVICTED)
    state.translation_service._on_event(tr.EVENT_TRANSLATION_DONE, "id", 2, tr.STATUS_DONE)
    for track in me, other:
        track.capture_report.side_effect = lambda t=track: {"stopped": t.stop.called}
    state.stop_recording()
    output = capsys.readouterr().out.split("CAPTURE_ISOLATION ")[-1]
    assert str(clip) not in output
    report = json.loads(output)
    assert report["translations_completed"] == 1
    assert not report["playback_finished_before_stop"]
    assert report["Speaker"]["stopped"] and report["Participant"]["stopped"]


def test_isolation_refuses_injection_before_start(state, monkeypatch):
    import capture_isolation as ci
    monkeypatch.setenv("AEGIS_V52_FEED", "fixture.wav")
    with pytest.raises(ValueError, match="lab WAV"):
        state.start_recording(enable_rag=False, isolation=ci.options(["--isolate-clip", APP]))
    state.transcriber_me.start.assert_not_called()
    state.transcriber_other.start.assert_not_called()


def test_isolation_poll_is_opt_in_and_independent_of_capture():
    import capture_isolation as ci
    assert ci.live_poll(ci.options([])).total_seconds() == 0.5
    args = ["--isolate-clip", APP]
    assert ci.live_poll(ci.options(args + ["--no-speaker-input"])).total_seconds() == 0.5
    assert ci.live_poll(ci.options(args + ["--no-live-refresh"])) is None
    assert not ci.options(args + ["--no-live-refresh"]).no_speaker_input


@pytest.mark.parametrize("failure", [True, False])
def test_headless_playback_bounds_one_player_even_on_failure(monkeypatch, failure):
    import capture_isolation as ci
    args = ci.options(["--isolate-clip", APP, "--translator", "T2"], headless=True)
    assert args.translator == "T2"
    marks = []
    window = MagicMock()
    window.begin.side_effect = lambda: marks.append("begin")
    window.end.side_effect = lambda: marks.append("end")
    run = ci.IsolationRun(args, window, True)
    monkeypatch.setattr(run.cancel, "wait", lambda seconds: False)

    def player(command, **kwargs):
        assert command == ["/usr/bin/afplay", str(args.isolate_clip)]
        marks.append("play")
        if failure:
            raise OSError
        return MagicMock(returncode=0)

    monkeypatch.setattr(ci.subprocess, "run", player)
    run.play()
    assert run.done.is_set() and marks == ["begin", "play", "end"]
    assert run.exit_code == (-1 if failure else 0)


def test_only_final_source_reaches_the_record_advisor_prompt_and_copy(
        audio_stack, state, monkeypatch):
    import postmeeting
    import voice_gate
    from pathlib import Path

    asr, _ = audio_stack
    draft = "Revisable source fragment"
    sizes = []

    def decode(audio):
        assert asr.NPU_LOCK.locked()
        sizes.append(len(audio))
        decode.last_language = "en"
        return draft if len(audio) == asr.PREVIEW_FRAMES * 480 else SOURCE

    monkeypatch.setattr(asr, "resolve_backend", lambda path: ("stub", decode))
    monkeypatch.setattr(voice_gate, "has_speech", lambda *args: True)
    track = asr.Transcriber(None, "Participant", state.buffer,
                            gate=(True, "stub", .25), provisional=True)
    state.transcriber_other = track
    state.translation_backend_factory = lambda s: FakeBackend(TRANSLATION)
    state.start_recording(enable_rag=False, translation_settings={
        "enabled": True, "target_language": "zh-TW"})
    advisor = state.advisor = MagicMock()
    session = state.session_id
    block = np.ones(track.block_size, dtype=np.int16)
    try:
        for _ in range(asr.PREVIEW_FRAMES):
            track.audio_queue.put((block, True))
        assert wait_for(lambda: state.buffer.live_captions())
        assert state.buffer.live_captions() == [
            dict(role="Participant", text=draft, provisional=True)]
        assert state.buffer.get_full_dialogue() == []
        assert state.buffer.get_formatted_dialogue() == ""
        assert not advisor.submit.called
        for _ in range(16):
            track.audio_queue.put((block, True))
        for _ in range(13):
            track.audio_queue.put((block, False))
        assert wait_for(lambda: advisor.submit.called)
        advisor.submit.assert_called_once_with(SOURCE, transcript="Participant: " + SOURCE)
        assert wait_for(lambda: state.buffer.live_captions()[0].get("translation") == TRANSLATION)
        assert state.buffer.live_captions() == state.buffer.get_full_dialogue()
        assert sizes == [16000, asr.PREVIEW_FRAMES * 480, (asr.PREVIEW_FRAMES + 16) * 480]
    finally:
        state.stop_recording()
    canonical = Path(state.history_dir) / f"Meeting_{session}.md"
    companion = Path(state.history_dir) / f"Meeting_{session}.bilingual.md"
    for output in (canonical, companion):
        body = output.read_text()
        assert SOURCE in body and draft not in body
    assert postmeeting.read_prompt(canonical)
    assert draft not in postmeeting.read_prompt(canonical)


@pytest.mark.parametrize("gate_on,enabled", [(True, True), (True, False), (False, True)])
@pytest.mark.parametrize("agreement", [False, True])
def test_preview_obeys_gate_and_opt_in(audio_stack, monkeypatch, gate_on, enabled, agreement):
    import voice_gate
    from dialogue_buffer import DialogueBuffer

    asr, _ = audio_stack
    decode = MagicMock(return_value="False line from noise")
    monkeypatch.setattr(asr, "resolve_backend", lambda path: ("stub", decode))
    gate = MagicMock(return_value=False)
    monkeypatch.setattr(voice_gate, "has_speech", gate)
    buf = DialogueBuffer()
    track = asr.Transcriber(None, "Participant", buf, gate=(gate_on, "stub", .25),
                            provisional=enabled, preview_agreement=agreement)
    track.start(open_input_stream=False)
    try:
        block = np.zeros(track.block_size, dtype=np.int16)
        for _ in range(asr.PREVIEW_FRAMES + 1):
            track.audio_queue.put((block, True))
        assert wait_for(track.audio_queue.empty)
        assert gate.call_count == int(enabled and gate_on)
        if gate.called:
            assert gate.call_args.args[1:] == ("stub", .25, 16000)
        assert decode.call_count == 1  # warm-up only
        assert not buf.live_captions()
        if gate_on:
            for _ in range(13):
                track.audio_queue.put((block, False))
            assert wait_for(lambda: gate.call_count == 1 + int(enabled))
            assert gate.call_args.args[1:] == ("stub", .25, 16000)
            assert decode.call_count == 1 and not buf.live_captions()
    finally:
        track.stop()


@pytest.mark.parametrize("early,expected", [(False, [20, 40]), (True, [10, 20, 40])])
def test_first_preview_keeps_regular_gate_checks(audio_stack, monkeypatch, early, expected):
    import voice_gate
    from dialogue_buffer import DialogueBuffer

    asr, _ = audio_stack
    decode = MagicMock(return_value="Rejected by gate")
    monkeypatch.setattr(asr, "resolve_backend", lambda path: ("stub", decode))
    gate = MagicMock(return_value=False)
    monkeypatch.setattr(voice_gate, "has_speech", gate)
    track = asr.Transcriber(None, "Participant", DialogueBuffer(), gate=(True, "stub", .25),
                            provisional=True, early_preview=early)
    track.start(open_input_stream=False)
    try:
        block = np.zeros(track.block_size, dtype=np.int16)
        for _ in range(41):
            track.audio_queue.put((block, True))
        assert wait_for(track.audio_queue.empty)
        assert [len(c.args[0]) for c in gate.call_args_list] == [
            n * track.block_size for n in expected]
        assert decode.call_count == 1  # Warm-up only.
    finally:
        track.stop()


@pytest.mark.parametrize("agreement", [False, True])
def test_busy_decoder_and_other_tracks_pending_final_skip_preview(audio_stack, monkeypatch, agreement):
    from dialogue_buffer import DialogueBuffer

    asr, _ = audio_stack
    calls = []

    def decode(audio):
        # A plain function has no .preview attribute, so every decode is counted.
        calls.append(len(audio))
        return "Only when free"

    monkeypatch.setattr(asr, "resolve_backend", lambda path: ("stub", decode))
    buf = DialogueBuffer()
    speaker, other = [asr.Transcriber(None, role, buf, gate=(True, "stub", .25),
                                      provisional=True, preview_agreement=agreement)
                      for role in ("Speaker", "Participant")]
    assert calls == [16000, 16000]  # Both tracks warmed up.
    calls.clear()
    speaker.is_running = True
    request = asr.Preview(0, np.ones(9600, dtype=np.float32))
    with asr.NPU_LOCK:
        speaker._decode_preview(request)
    asr._FINALS[other] = 1
    speaker._decode_preview(request)
    del asr._FINALS[other]
    assert not buf.live_captions() and not calls
    speaker._segment += 1
    speaker._decode_preview(request)
    assert not buf.live_captions() and not calls
    if agreement:
        other.is_running = True
        current = asr.Preview(speaker._segment, request.audio)
        speaker._decode_preview(current)
        other._decode_preview(request)
        assert not buf.live_captions()  # Each track has seen only one usable pass.
        speaker._decode_preview(current)
        assert buf.live_captions() == [
            dict(role="Speaker", text="Only when free", provisional=True)]
