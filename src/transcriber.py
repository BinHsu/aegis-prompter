import webrtcvad
import numpy as np
import sounddevice as sd
import queue
import re
import threading
import datetime
import logging
import math
import time
import os
from functools import lru_cache
from typing import NamedTuple, Protocol
from weakref import WeakKeyDictionary

import audio_archive
from capture_worker import LiveInput
import model_search
from audio_devices import SYSTEM_DEFAULT_INPUT, resolve_input_device  # noqa: F401
from text_filters import is_acceptable

logger = logging.getLogger("Transcriber")

# Global NPU inference lock to prevent background threads from crashing Apple Metal
# when dual microphones capture voice streams simultaneously.
NPU_LOCK = threading.Lock()

# One decoder serves both tracks. Reserve priority before a final enters either
# queue, including the gap between a worker taking the item and acquiring Metal.
_PRIORITY = threading.Lock()
_FINALS = WeakKeyDictionary()
EARLY_PREVIEW_FRAMES = 10  # 300 ms, the shortest segment eligible for a final.
PREVIEW_FRAMES = 20  # 600 ms of voiced frames, excluding pauses.


# Match Han characters individually. Keep contractions and hyphenated words
# whole so a pass ending in "can" cannot confirm the start of "can't".
_HAN = r"\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af"
_WORD = rf"[^\W_{_HAN}]+"
_PREVIEW_WORD = re.compile(rf"[{_HAN}]|{_WORD}(?:['\u2019-]{_WORD})*")


def agreed_prefix(previous, current):
    """Return complete matching words, preserving the latest spelling and spacing."""
    end = 0
    for old, new in zip(_PREVIEW_WORD.finditer(previous), _PREVIEW_WORD.finditer(current)):
        if old.group().casefold() != new.group().casefold():
            break
        end = new.end()
    return current[:end].strip()


class Preview(NamedTuple):
    segment: int
    audio: np.ndarray


class ASRBackend(Protocol):
    """One complete VAD chunk per call, under the caller's NPU_LOCK."""

    def __call__(self, audio: np.ndarray) -> str: ...


@lru_cache(maxsize=1)
def _local_model(model_id, entry):
    """Load once across both tracks, inside serialized warm-up."""
    if entry.loader != "mlx-audio":
        raise ValueError("Unknown local ASR loader")
    if entry.artifact:
        path = str(entry.artifact.verify())
    else:
        from huggingface_hub import snapshot_download
        path = snapshot_download(model_id, revision=entry.revision, local_files_only=True)
    from mlx_audio.stt.utils import load_model
    return load_model(path)


def normalize_language(value, text):
    """Map model-specific labels to gate codes. Preserve unsupported language refusals."""
    import translation

    # MLX Audio Qwen ASR returns one label per batch, including a single VAD segment.
    if isinstance(value, (list, tuple)):
        if len(value) > 1:
            return None
        value = value[0] if value else None
    label = str(value or "").strip().lower().removeprefix("<|").removesuffix("|>")
    language = label.replace("_", "-").split("-")[0]
    if language in ("zh", "zho", "cmn", "chinese", "mandarin"):
        return "zh"
    if language in ("en", "eng", "english"):
        return "en"
    if label not in ("", "unknown", "und", "auto", "none"):
        return None
    script = translation.script_class(text or "")
    return {translation.SCRIPT_HAN: "zh", translation.SCRIPT_LATIN: "en",
            translation.SCRIPT_MIXED: "zh"}.get(script)


def resolve_backend(model_path, initial_prompt=None) -> tuple[str, ASRBackend]:
    """Bind a backend after configuration. Prompt bias applies only to Whisper."""
    refusal = model_search.disqualified_reason(model_path, os.getenv("ASR_OPT_IN"))
    if refusal or not model_path:
        raise ValueError(
            f"{model_path!r} is not usable by this product: {refusal or 'empty model id'} "
            f"Set ASR_MODEL to {model_search.FAMILIES[-1]['example']!r}."
        )

    import bootstrap
    bootstrap.enforce_offline()
    entry = model_search.LOCAL_ASR.get(model_path)
    if entry:
        def _local(audio):
            result = _local_model(model_path, entry).generate(audio, language=None)
            _local.last_language = normalize_language(getattr(result, "language", None), result.text)
            return (result.text or "").strip()

        _local.last_language = None
        return entry.loader, _local

    family = model_search.family_for(model_path)
    import mlx_whisper

    def _whisper(audio, *, preview=False):
        # Unfinished speech can trigger several sampled fallback passes. A single
        # greedy pass leaves the random stream and language metadata for finals.
        options = {"temperature": 0.0} if preview else {}
        result = mlx_whisper.transcribe(
            audio,
            path_or_hf_repo=model_path,
            fp16=True,
            no_speech_threshold=0.6,
            # Both parameters exist on mlx_whisper.transcribe (read from the installed
            # package, not assumed). False stops a finished window being fed back in, which
            # is how a loop locks in. 2.4 is that function's own default for the gzip
            # compression gate, passed here so it stays if the library default moves.
            # A loop that is still emitted is folded afterwards by relisten, not by this.
            condition_on_previous_text=False,
            compression_ratio_threshold=2.4,
            initial_prompt=initial_prompt,
            **options,
        )
        # The `language` key is already in the dict this call returns (one code for the whole call,
        # no score). Kept on the callable rather than returned, because every caller of this
        # function -- relisten, the measurement tools, the tests -- expects `callable(audio) -> text`.
        # Read by the one inference thread of the owning `Transcriber` right after the call returns,
        # so there is no second reader to race.
        if not preview:
            _whisper.last_language = normalize_language(result.get("language"), result.get("text"))
        return (result.get("text") or "").strip()

    _whisper.last_language = None
    _whisper.preview = lambda audio: _whisper(audio, preview=True)
    return family["id"], _whisper


def release_models():
    """Free the ASR weights so something else can have the memory. Returns MB freed.

    **Stopping capture does not release anything, and this was measured rather than assumed.**
    `mlx_whisper` keeps the loaded model on a class attribute — `transcribe.ModelHolder.model`,
    swapped only when a *different* `path_or_hf_repo` is asked for — so the weights are held by
    the *package*, not by the `Transcriber` objects. Dropping every `Transcriber` frees nothing.

    The same holder is why a second `Transcriber` on the same model path costs +0 MB rather than
    doubling, which **V58** recorded from the outside without naming the mechanism. It is also why
    `model_path` must be cleared alongside `model`: leaving the path behind would let
    `get_model()` believe the cached model is still there and hand back `None`.

    Measured for `mlx-community/whisper-large-v3-turbo` on this machine 2026-08-17 (**V71**);
    the equivalent figure for the model this replaced was 1794.3 MB, held in a different
    package's `LRUCache` and released by the same idea.

    Reaching into a class attribute of another package is deliberate and bounded: the failure
    mode of a version that renames it is an `AttributeError` caught here, logged, and followed by
    a session that simply uses more memory. Nothing depends on this succeeding.

    **Restored 2026-08-14 on a different justification.** It was deleted the day before, when the
    second model it protected against stopped existing. The reason it is back is the operator's
    lifecycle rule: *Stop capture is 退駕* -- the model exists for the duration of a session and
    not one moment longer. The measurement below never stopped being true, which is why the
    deletion commit said the code was one revert away.

    **The trade was shown and affirmed on 2026-08-13** -- the alternative was to
    drop this and let cleanup run alongside 1.8 GB nothing is using, which costs nothing visible
    on the 32 GB machine this was measured on and is not the only machine this runs on. Do not
    remove it as a private-API tidy-up; it was chosen with that cost named.

    The weights reload from the local cache on the next inference, so this is reversible at the
    cost of a warm-up — 2.3 s from a warm weight cache. Call `Transcriber.warm_model()`
    afterwards rather
    than letting the reload land on a speaker's first sentence.
    """
    import mlx.core as mx

    before = mx.get_active_memory()
    cleared = []
    _local_model.cache_clear()
    try:
        from mlx_whisper.transcribe import ModelHolder
        ModelHolder.model = None
        ModelHolder.model_path = None
        cleared.append("mlx_whisper")
    except Exception as exc:
        logger.info("[Transcriber] ASR weights not released (%s: %s); "
                    "the session simply uses more memory.", type(exc).__name__, exc)
    mx.clear_cache()
    freed = (before - mx.get_active_memory()) / (1024 * 1024)
    if cleared:
        logger.info("[Transcriber] Released %s: %.0f MB", ", ".join(cleared), freed)
    return freed


class PlaybackWindow:
    """One shared monotonic interval per diagnostic session, marked by the player."""

    def __init__(self):
        self.start_s = self.end_s = None

    def begin(self):
        self.start_s = time.monotonic()

    def end(self):
        self.end_s = time.monotonic()

    def contains(self, arrival):
        return (self.start_s is not None and self.start_s <= arrival
                and (self.end_s is None or arrival < self.end_s))


class CaptureClock:
    """One callback writer per stream. Only workers format and log warnings."""

    def __init__(self, rate):
        self.rate = rate
        self.expected_adc = None
        self.callbacks = 0
        self.first_s = self.last_s = None
        self.frames = 0
        self.gaps = 0
        self.missing_frames = 0
        self.backward = 0
        self.invalid = 0
        self.status_counts = {}
        self.transport_drops = 0
        self.transport_failed = False

    def observe(self, frames, time_info, status, arrival=None):
        if not self.callbacks:
            self.first_s = arrival
        self.last_s = arrival
        self.callbacks += 1
        # ADC timestamps describe the first sample, regardless of callback scheduling.
        adc = getattr(time_info, "inputBufferAdcTime", None)
        if adc is None or not math.isfinite(adc):
            self.invalid += 1
            self.expected_adc = None
        else:
            if self.expected_adc is not None:
                delta = round((adc - self.expected_adc) * self.rate)
                # Allow one sample of timestamp quantisation at either edge.
                if delta > 2:
                    self.gaps += 1
                    self.missing_frames += delta
                elif delta < -2:
                    self.backward += 1
            self.expected_adc = adc + frames / self.rate
        self.frames += frames
        if status:
            # Fixed vocabulary, even when multiple PortAudio flags arrive together.
            for flag in ("input_overflow", "input_underflow", "output_overflow",
                         "output_underflow", "priming_output"):
                if getattr(status, flag, False):
                    self.status_counts[flag] = self.status_counts.get(flag, 0) + 1

    def totals(self):
        return dict(callbacks=self.callbacks, frames=self.frames,
                    first_s=self.first_s, last_s=self.last_s,
                    adc_gaps=self.gaps, missing_frames=self.missing_frames,
                    reversals=self.backward, unavailable=self.invalid,
                    flags=self.status_counts.copy())

    def warning(self):
        if not (self.gaps or self.backward or self.invalid or self.status_counts
                or self.transport_drops or self.transport_failed):
            return ""
        flags = ", ".join(f"{name.replace('_', ' ')} x{count}"
                          for name, count in self.status_counts.copy().items())
        return (f"Capture incomplete or unverified: {self.frames} frames delivered, "
                f"{self.gaps} ADC gaps, estimated {self.missing_frames} missing frames "
                f"({self.missing_frames / self.rate:.4f} s), {self.backward} backward jumps, "
                f"{self.invalid} unavailable timestamps, PortAudio status: {flags or 'none'}. "
                f"Capture worker drops: {self.transport_drops}, failed: {self.transport_failed}.")


class Transcriber:
    @staticmethod
    def find_device_index(keywords, fallback_to_default=True):
        """Auto-detects the hardware audio device index based on keywords."""
        import sounddevice as sd
        devices = sd.query_devices()

        # 1. Exact priority match
        for kw in keywords:
            for i, dev in enumerate(devices):
                if kw.lower() in dev['name'].lower() and dev['max_input_channels'] > 0:
                    return i, dev['name']

        # 2. Fallback to system default input if allowed
        if fallback_to_default:
            default_input = sd.default.device[0]
            if default_input >= 0:
                dev_info = sd.query_devices(default_input)
                return default_input, f"{dev_info['name']} (System Default)"

        return None, "Not Found"

    # Device naming and resolution live in `audio_devices`, which carries no ASR dependency --
    # the pre-flight panel lists inputs while the model may still be downloading (R25, V19).
    resolve_input_device = staticmethod(resolve_input_device)

    def __init__(self, device_idx, role, buffer_instance,
                 model_path="mlx-community/whisper-large-v3-turbo",
                 device_name=None, gate=None, provisional=False,
                 early_preview=False, preview_agreement=False):
        # `gate` is `(enabled, model_id, min_speech_s)` from `voice_gate.settings_from`, or `None`
        # for the behaviour every version before 2026-08-18 had: transcribe every segment. Passed
        # in rather than read here, because `Transcriber` reads no configuration -- `.env` is the
        # app's (R32) and a capture object that consulted it would be a second reader.
        self._gate_enabled, self._gate_model, self._gate_min_speech = gate or (False, "", None)
        self.provisional = provisional and self._gate_enabled
        self.early_preview = early_preview
        self.preview_agreement = preview_agreement
        self._previous_preview = ""
        self._segment = 0
        self._visible_segment = None
        self._preview_lock = threading.Lock()
        self.device_idx = device_idx
        self.device_name = device_name
        self.role = role
        self.buffer = buffer_instance
        self.model_path = model_path
        
        # WebRTCVAD requires 16000Hz, blocks must be 10, 20, or 30ms
        self.sample_rate = 16000
        self.capture_clock = CaptureClock(self.sample_rate)
        self.decodes = self.audio_drops = 0
        self.playback_window = None
        self.block_size = int(self.sample_rate * 0.03) # 480 frames = 30ms

        # Neural Voice Filter: 0-3 severity. 3 is strictest (filters out typing/ambient noise).
        self.vad = webrtcvad.Vad(3)
        self.audio_queue = queue.Queue(maxsize=3000) # Increased to 90 seconds buffer
        self.inference_queue = queue.Queue() # New queue for async NPU offloading
        self.is_running = False
        self.last_rms = 0.0 # UI volume indicator

        # Durable capture. `None` means retention is not armed for this session, which is the
        # default and the only state Phase 6 ever had (R16). Set by `start()` and by nothing
        # else: the choice is known before the streams open, so the writer never has to be
        # attachable to a running capture.
        self.archive = None

        # Optional `callable(role, turn_id, text, language, duration_s)`, set by `GlobalState` for a
        # session that armed translation and `None` otherwise. Called after `add_entry` has
        # returned, so the transcript line is already final and verbatim whatever the listener does
        # (`docs/decisions/0017`). It must not block; a failure in it is logged, never raised.
        self.turn_listener = None

        self.backend_kind, self._transcribe = resolve_backend(self.model_path)

        # Pre-load the model safely into the NPU
        with NPU_LOCK:
            logger.info(f"[{self.role}] Preloading {self.backend_kind} model {self.model_path} into NPU...")
            # Trigger NPU memory allocation using a dummy float array
            self._transcribe(np.zeros(16000, dtype=np.float32))

        logger.info(f"[{self.role}] NPU Preloading complete. Ready to transcribe.")

    def warm_model(self):
        """Reload the weights into the NPU after `release_models()` dropped them.

        The same dummy inference `__init__` runs, and for the same reason: it is what forces the
        allocation. Without it the reload lands on the first real segment of the next session,
        which is the one moment the live path owes the speaker a timely answer (R9).
        """
        with NPU_LOCK:
            self._transcribe(np.zeros(16000, dtype=np.float32))
        logger.info(f"[{self.role}] ASR weights reloaded.")
        
    def _capture_loss(self, dropped):
        if dropped is None:
            self.capture_clock.transport_failed = True
        else:
            self.capture_clock.transport_drops += dropped
        logger.error("[%s] %s", self.role, self.capture_clock.warning())

    def _receive_live(self, data, frames, time_info, status, arrival):
        samples = np.frombuffer(data, dtype=np.float32).reshape(frames, 1)
        self._audio_callback(samples, frames, time_info, status, arrival)

    def _audio_callback(self, indata, frames, time_info, status, arrival=None):
        """High-speed non-blocking audio stream callback."""
        if not self.is_running:
            return

        window = self.playback_window
        if window is not None and arrival is None:
            arrival = time.monotonic()
        self.capture_clock.observe(frames, time_info, status, arrival)
        if window is not None and window.contains(arrival):
            self.playback_clock.observe(frames, time_info, status, arrival)

        # Convert to WebRTCVAD 16-bit PCM Mono
        audio_int16 = (indata[:, 0] * 32767).astype(np.int16)

        # Calculate RMS for UI visualizer
        rms = np.sqrt(np.mean(indata**2))
        self.last_rms = float(rms)

        # Archive from here, upstream of VAD, and hand it to a queue rather than to disk.
        # **Upstream** because `_processing_thread` discards whatever VAD calls non-speech, so
        # an archive tapped after it would be missing precisely the VAD misjudgements -- the
        # material worth going back to check (R3, R45). **A queue** because a disk write in this
        # callback drops frames, which is not a style preference (AGENTS.md).
        if self.archive is not None:
            self.archive.write(audio_int16)

        try:
            # Check for human frequencies
            is_speech = self.vad.is_speech(audio_int16.tobytes(), self.sample_rate)
        except Exception:
            is_speech = False
            
        try:
            self.audio_queue.put_nowait((audio_int16, is_speech))
        except queue.Full:
            # Emergency drop frame to avoid deadlocks
            self.audio_drops += 1

    def get_rms(self):
        """Retrieves latest audio strength (0.0 ~ 1.0)"""
        return self.last_rms

    def _passes_gate(self, audio):
        if not self._gate_enabled:
            return True
        import voice_gate
        return voice_gate.has_speech(audio, self._gate_model, self._gate_min_speech,
                                     self.sample_rate)

    def _offer_preview(self, frames):
        # On the VAD worker, never in the audio callback. A preview is disposable:
        # don't spend CPU screening it if a final is queued or the decoder is busy.
        with _PRIORITY:
            if _FINALS or NPU_LOCK.locked() or not self.inference_queue.empty():
                return
        audio = np.concatenate(frames).astype(np.float32) / 32767.0
        if self._passes_gate(audio):
            self.inference_queue.put(Preview(self._segment, audio))

    def _decode_preview(self, request):
        with _PRIORITY:
            if (_FINALS or request.segment != self._segment
                    or not NPU_LOCK.acquire(blocking=False)):
                return
        try:
            decode = getattr(self._transcribe, "preview", self._transcribe)
            text = decode(request.audio)
        finally:
            NPU_LOCK.release()
        with self._preview_lock:
            if not self.is_running or request.segment != self._segment:
                return
            if self.preview_agreement:
                candidate = text if is_acceptable(text) else ""
                text = agreed_prefix(self._previous_preview, candidate)
                self._previous_preview = candidate
                if not text and self._visible_segment != request.segment:
                    return
            elif not is_acceptable(text):
                return
            self.buffer.set_provisional(self.role, text)
            self._visible_segment = request.segment

    def _clear_preview(self, segment=None):
        with self._preview_lock:
            if segment is None or self._visible_segment == segment:
                # None discards this segment; "" retracts a displayed prefix mid-turn.
                self.buffer.set_provisional(self.role, None)
                self._previous_preview = ""
                self._visible_segment = None

    def _processing_thread(self):
        """Background worker: groups VAD speech frames and delegates to Whisper NPU."""
        speech_buffer = []
        silence_frames = 0
        
        # 0.4 s of silence closes a segment. **Measured and chosen, not inherited** -- V66 compared
        # 0.4 / 0.8 / 1.5 s and fixed 8 s windows over ten minutes of real conversation plus 18
        # real non-speech recordings, and the operator kept this value on 2026-08-12.
        #
        # Raising it is the tempting change and it is not free. At 0.8 s the transcript is better
        # on every axis that shows up in a table -- CER 0.1718 against 0.1774, ten false lines
        # against thirteen, 19% less total inference -- and the wait for the first word goes from
        # **3.75 s to 7.84 s**, because a segment cannot be transcribed until it closes. R9 scopes
        # the live path to giving the speaker a *timely* gist, and doubling the lag is the one
        # change that attacks that directly. The table wins are what a reviewer sees; the latency
        # is what the person on the podium feels.
        #
        # Do not raise it past ~1 s in any case: at 1.5 s the median segment lands on the 15 s cap
        # below, so cuts happen on a clock rather than at silence, and CER degrades to 0.2711.
        silence_flush_limit = int(0.4 / 0.03) 
        
        warned = False
        reported_drops = 0
        while self.is_running:
            try:
                if self.audio_drops > reported_drops:
                    reported_drops = self.audio_drops
                    logger.warning("[%s] Audio queue full, %d blocks dropped so far",
                                   self.role, reported_drops)
                if not warned and (warning := self.capture_clock.warning()):
                    logger.warning("[%s] %s", self.role, warning)
                    warned = True
                try:
                    chunk, is_speech = self.audio_queue.get(timeout=0.1)
                except queue.Empty:
                    continue
                
                if is_speech:
                    speech_buffer.append(chunk)
                    silence_frames = 0
                else:
                    silence_frames += 1
                    
                # Maximum length limit for a single recording segment (e.g. 15 seconds) to ensure frequent inference
                max_speech_chunks = int(15.0 / 0.03) # 15 seconds
                
                if (silence_frames >= silence_flush_limit or len(speech_buffer) >= max_speech_chunks) and len(speech_buffer) > 0:
                    
                    if self.provisional:
                        with self._preview_lock:
                            closed = self._segment
                            self._segment += 1
                            self._previous_preview = ""

                    # Pack 16-bit frames and convert to float32 for Whisper
                    audio_data = np.concatenate(speech_buffer)
                    audio_float32 = audio_data.astype(np.float32) / 32767.0
                    
                    speech_buffer = []
                    silence_frames = 0
                    
                    # Discard extremely short mechanical noises (< 0.3s)
                    if len(audio_float32) < self.sample_rate * 0.3:
                        continue
                        
                    # **The voice gate sits here, before the queue, not before the model.**
                    # Rejected audio then costs nothing at all: no decode (2235 ms for non-speech,
                    # V75), and no place in `inference_queue` behind which a real utterance waits
                    # -- V81 measured a 3311 ms dwell over ten minutes. Screening inside
                    # `_inference_thread` would still save the decode and would leave the queue
                    # exactly as long.
                    #
                    # It is off unless configured, it fails open, and it costs 32 ms when on
                    # (V82, V83). This is not the audio callback, so a 32 ms call here is allowed;
                    # it would not be there.
                    if not self._passes_gate(audio_float32):
                        if self.provisional:
                            self._clear_preview(closed)
                        logger.info(f"[{self.role}] Gate: "
                                    f"{len(audio_float32) / self.sample_rate:.2f}s not speech; "
                                    f"not transcribed.")
                        continue

                    # Send prepared audio chunk to the dedicated inference thread instantly.
                    # The timestamp rides along so the worker can report how long this segment
                    # waited: queue dwell is invisible in `Transcribed in`, which starts its clock
                    # after the worker has already picked the segment up. V67 measured contention
                    # on that figure and V66 puts it under 20% of what a speaker waits, so the
                    # remainder has to be found here. `monotonic` because this is a duration.
                    if self.provisional:
                        with _PRIORITY:
                            _FINALS[self] = _FINALS.get(self, 0) + 1
                    self.inference_queue.put((audio_float32, time.monotonic()))
                elif self.provisional and is_speech and (
                        len(speech_buffer) % PREVIEW_FRAMES == 0
                        or (self.early_preview and len(speech_buffer) == EARLY_PREVIEW_FRAMES)):
                    # Keep the regular cadence even if the first short pass is skipped.
                    try:
                        self._offer_preview(speech_buffer)
                    except Exception:
                        logger.warning("[%s] Skipped provisional pass", self.role)

            except Exception as e:
                logger.error(f"[{self.role}] Exception in VAD looping: {e}. Recovering in 2s...")
                time.sleep(2)
                speech_buffer = []
                silence_frames = 0

    def _inference_thread(self):
        """Dedicated background worker: Processes NPU transcription without blocking audio stream."""
        while self.is_running:
            try:
                try:
                    item = self.inference_queue.get(timeout=0.1)
                except queue.Empty:
                    continue
                if isinstance(item, Preview):
                    try:
                        self._decode_preview(item)
                    except Exception:
                        with self._preview_lock:
                            self._previous_preview = ""
                        # Never delay the final or log unfinished words on a preview error.
                        logger.warning("[%s] Provisional decode failed", self.role)
                    continue
                audio_float32, queued_at = item

                queue_wait_ms = (time.monotonic() - queued_at) * 1000

                # ======== Core Apple M4 NPU execution ========
                # Three timestamps, not two, so waiting for the accelerator is separable from using
                # it. Every contention figure in this repo -- V56's 2.00x, V67's withdrawn 1.47x,
                # the soak's 1.03x-1.55x band trend -- was *inferred* by labelling calls whose
                # timing windows overlapped, and that label means "overlapped", not "blocked": under
                # NPU_LOCK the call holding the lock is not delayed at all, only the one waiting is.
                # No amount of re-analysis separates them. `lock` measures the wait directly.
                start_time = time.monotonic()
                with NPU_LOCK:
                    lock_acquired = time.monotonic()
                    if self.provisional:
                        with _PRIORITY:
                            if _FINALS.get(self, 0) > 1:
                                _FINALS[self] -= 1
                            else:
                                _FINALS.pop(self, None)
                    text = self._transcribe(audio_float32)
                    self.decodes += 1
                    language = getattr(self._transcribe, "last_language", None)
                finished = time.monotonic()
                lock_wait_ms = (lock_acquired - start_time) * 1000
                npu_ms = (finished - lock_acquired) * 1000
                # `elapsed_ms` keeps its historical meaning -- lock wait PLUS inference. Five tools
                # parse `Transcribed in <ms>ms` and every latency figure in REQUIREMENTS.md is that
                # quantity; redefining it would silently move the baseline under all of them.
                elapsed_ms = (finished - start_time) * 1000

                # A separate line on purpose: five tools parse `Transcribed in <ms>ms: <text>` with
                # regexes that would swallow anything appended to it. This one is emitted for every
                # segment, including those whose text the filter drops, so the count is the honest
                # denominator rather than the accepted-lines one.
                #
                # `lock` and `npu` are APPENDED rather than inserted. The soak's parser matches this
                # line as a prefix and stops after `inference`, so adding fields at the end leaves
                # it working while inserting between existing ones would break it.
                logger.info(f"[{self.role}] Segment {len(audio_float32) / self.sample_rate:.2f}s: "
                            f"queue {queue_wait_ms:.0f}ms, inference {elapsed_ms:.0f}ms, "
                            f"lock {lock_wait_ms:.0f}ms, npu {npu_ms:.0f}ms")

                # Anti-hallucination: whole-utterance match, never substring. See text_filters.
                if is_acceptable(text):
                    # Append latency to log
                    logger.info(f"[{self.role}] Transcribed in {elapsed_ms:.0f}ms: {text}")
                    turn_id = self.buffer.add_entry(self.role, text)
                    listener = self.turn_listener
                    if listener is not None and turn_id is not None:
                        try:
                            listener(self.role, turn_id, text, language,
                                     len(audio_float32) / self.sample_rate)
                        except Exception as exc:
                            # Nothing from the exception: its message can quote the transcript.
                            logger.error(f"[{self.role}] turn listener failed")

                elif self.provisional:
                    self._clear_preview()

            except Exception as e:
                if self.provisional:
                    self._clear_preview()
                logger.error(f"[{self.role}] Exception in inference thread: {e}")
                time.sleep(2)

    def feed_wav(self, path, realtime=True):
        """Inject a mono WAV into `audio_queue` as if it came from the mic callback.

        Used for V52 / 7.3 lab remeasurement so we do not depend on speaker→mic acoustics
        or BlackHole. Frames are 30 ms; `is_speech` still goes through WebRTC VAD so the
        rest of the pipeline matches production.
        """
        from asr_eval import load_wav_mono_float32

        samples, _sr = load_wav_mono_float32(path, target_sr=self.sample_rate)
        audio = np.asarray(samples, dtype=np.float32)
        block = self.block_size
        pad = (-len(audio)) % block
        if pad:
            audio = np.concatenate([audio, np.zeros(pad, dtype=np.float32)])

        logger.info(f"[{self.role}] Feeding WAV into pipeline: {path} ({len(audio) / self.sample_rate:.1f}s)")
        frame_s = block / float(self.sample_rate)
        # `realtime=True` used to sleep a flat `frame_s` per frame, which does not feed in real
        # time: the per-frame work (RMS, VAD, enqueue) lands on top of every sleep instead of
        # inside it, so the feed runs slow and never recovers. Measured 2026-08-12 -- 100 x
        # sleep(0.03) takes 3.38 s standalone on this machine, i.e. **0.887x**, and a `--realtime`
        # arm sat exactly there (**V67**), which was first misread as CPU starvation. Schedule
        # against a deadline and sleep only the remainder, so per-frame cost is absorbed rather
        # than added. Changed on the operator's instruction; every figure taken with the flat
        # sleep -- **V52** included -- was measured at ~0.89x of the pace it reported.
        next_deadline = time.monotonic()
        for i in range(0, len(audio), block):
            if not self.is_running:
                logger.info(f"[{self.role}] WAV feed interrupted (stopped).")
                return
            frame = audio[i : i + block]
            pcm = (frame * 32767.0).astype(np.int16)
            self.last_rms = float(np.sqrt(np.mean(frame ** 2)))
            try:
                is_speech = self.vad.is_speech(pcm.tobytes(), self.sample_rate)
            except Exception:
                is_speech = False
            try:
                self.audio_queue.put((pcm, is_speech), timeout=1.0)
            except queue.Full:
                logger.warning(f"[{self.role}] Audio queue full during WAV feed; dropping frame.")
            if realtime:
                next_deadline += frame_s
                remaining = next_deadline - time.monotonic()
                if remaining > 0:
                    time.sleep(remaining)
                elif remaining < -1.0:
                    # More than a second behind means the process lost the CPU or the machine
                    # slept. Catching up would feed as fast as the queue accepts and silently turn
                    # a realtime arm into a saturating one -- the load shape that made every
                    # earlier dual-track figure an upper bound (**V56**). Resync and say so, so the
                    # gap appears in the log instead of inside the numbers. The lid closing cost
                    # **V67** 80 minutes and nothing in that run reported it.
                    logger.warning(f"[{self.role}] realtime feed fell {-remaining:.1f}s behind and "
                                   f"is resyncing; the feed was NOT continuous across this gap")
                    next_deadline = time.monotonic()
        logger.info(f"[{self.role}] V52 feed complete")

    def set_device(self, device_name):
        """Point this transcriber at a different input, without touching the loaded model.

        This is deliberately two assignments and nothing else. Constructing a `Transcriber` is
        what preloads the model into the NPU (V33), which takes minutes for a multilingual model,
        so the obvious implementation of "switch microphone" -- build a new one -- would make a
        dropdown change cost a full warm-up. The device is only read when a stream is opened
        (`start`), so changing it before Start needs no teardown at all.

        Refuses while running: an open `sd.InputStream` is bound to the device it was opened
        with, so a silent reassignment would leave the UI naming one microphone while the audio
        came from another.
        """
        if self.is_running:
            raise RuntimeError("set_device() while capture is running; stop the session first")
        idx, resolved = self.resolve_input_device(device_name)
        self.device_name = device_name
        self.device_idx = idx
        return idx, resolved

    def capture_report(self):
        """Read after stop(). Callback totals include pre-roll and tail in session only."""
        window = self.playback_window
        if window is None or self.is_running:
            raise RuntimeError("Stop a diagnostic session before reading its counters")
        writer = dict(requested=self.archive_requested, error=self.archive_requested,
                      drained=False, dropped_blocks=0, frames_written=0, wav_frames=None)
        if self.archive is not None:
            writer.update(self.archive.capture_report())
        return dict(sample_rate=self.sample_rate, stream_opened=self.stream_opened,
                    decodes=self.decodes, audio_drops=self.audio_drops,
                    transport_drops=self.capture_clock.transport_drops,
                    transport_failed=self.capture_clock.transport_failed,
                    window_start_s=window.start_s, window_end_s=window.end_s,
                    session=self.capture_clock.totals(), playback=self.playback_clock.totals(),
                    writer=writer)

    def start(self, open_input_stream=True, archive_path=None, *, playback_window=None):
        """Ignites the audio worker thread, inference thread, and optionally the mic stream.

        `archive_path` arms durable capture for this session (R16). It is deliberately a
        parameter of Start rather than a property of the object: retention is a per-Start
        decision the operator has already made on the pre-flight panel, and a writer that could
        be attached mid-capture would produce a file whose start time means nothing.
        """
        # Opened before `is_running`, so no callback can fire while the file is half-built.
        # A failure here is reported and the session continues without an archive: losing the
        # recording must not lose the meeting (R39). The panel and the session record both say
        # what happened rather than implying a file exists.
        self.archive_requested = bool(archive_path)
        self.archive = None
        if archive_path:
            writer = audio_archive.TrackWriter(archive_path, self.sample_rate, label=self.role)
            if writer.open():
                logger.error("❌ [%s] Audio retention was armed but the file could not be "
                             "opened; this track is not being archived.", self.role)
            else:
                self.archive = writer

        self.capture_clock = CaptureClock(self.sample_rate)
        self.playback_window = playback_window
        self.playback_clock = CaptureClock(self.sample_rate) if playback_window else None
        self.stream_opened = False
        self.decodes = self.audio_drops = 0
        self.is_running = True
        self.thread_vad = threading.Thread(target=self._processing_thread, daemon=True)
        self.thread_inference = threading.Thread(target=self._inference_thread, daemon=True)
        self.thread_vad.start()
        self.thread_inference.start()

        if not open_input_stream:
            logger.info(f"[{self.role}] Input stream skipped (lab WAV feed / no device).")
            return

        # Say what is being opened, before trying. The system-audio path logs every step of
        # publishing its device while this one logged nothing at all, so a session where the
        # microphone produced no lines could not be told apart from a session where the operator
        # simply did not speak -- observed 2026-08-12 during the first web-driven run, where that
        # ambiguity was the entire obstacle to diagnosing it.
        logger.info(f"[{self.role}] Opening input: name={self.device_name!r} "
                    f"index={self.device_idx} rate={self.sample_rate}")
        if self.device_name is not None:
            # GlobalState always supplies a name, including "" for system default.
            # Resolve in the fresh PortAudio device table, after tap publication.
            self.live_input = LiveInput(self._receive_live, self._capture_loss)
            self.device_idx, resolved = self.live_input.start(
                self.device_name, self.sample_rate, self.block_size)
            self.stream_opened = self.device_idx is not None
            if self.stream_opened:
                logger.info("[%s] Capture worker live on %r", self.role, resolved)
            else:
                logger.error("[%s] No device resolved, track silent", self.role)
            return

        # The standalone timing probe wraps the in-process callback to sample
        # the native and PortAudio clocks together. It supplies only an index.
        if self.device_idx is None:
            logger.error(f"[{self.role}] No device resolved for {self.device_name!r}; "
                         f"this track will be silent for the whole session.")
            return

        self.stream = sd.InputStream(
            device=self.device_idx,
            channels=1,
            samplerate=self.sample_rate,
            blocksize=self.block_size,
            dtype=np.float32,
            callback=self._audio_callback
        )
        self.stream.start()
        self.stream_opened = True
        opened = sd.query_devices(self.device_idx)
        logger.info(f"[{self.role}] Input stream live on [{self.device_idx}] "
                    f"{opened['name']!r} at {self.stream.samplerate:.0f} Hz")

    def stop(self):
        """Safely tears down the pipeline.

        Joins worker threads and waits for `NPU_LOCK` so MLX/Metal completion handlers are
        not still running when the interpreter exits — hard-killing mid-inference aborts with
        `mutex lock failed: Invalid argument` (observed 2026-08-11 during V52 teardown).
        """
        # Keep accepting queued blocks until the worker closes the stream and drains.
        if getattr(self, "live_input", None) is not None:
            self.live_input.close()
            self.live_input = None
        self.is_running = False
        if getattr(self, "stream", None) is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception as exc:
                logger.warning(f"[{self.role}] Error closing input stream: {exc}")
            self.stream = None

        # Finalise the WAV **before** waiting on the workers below, and specifically before
        # waiting on NPU_LOCK, which can hold for a whole inference. Ordering taken from the
        # streaming branch (`docs/decisions/0006`) and it is not obvious: a `wave` file whose
        # header was never rewritten with its final length is a truncated record, and under R45
        # a lost record does not come back. An impatient second Ctrl+C should find this already
        # done.
        if self.archive is not None:
            self.archive.close()

        if self.audio_drops:
            logger.warning("[%s] Audio queue full, %d blocks dropped", self.role, self.audio_drops)

        # Always include the final totals, even if Stop outran the live warning.
        if warning := self.capture_clock.warning():
            logger.warning("[%s] Final: %s", self.role, warning)

        for thread_name in ("thread_vad", "thread_inference"):
            thread = getattr(self, thread_name, None)
            if thread is not None and thread.is_alive():
                thread.join(timeout=60.0)
                if thread.is_alive():
                    logger.warning(f"[{self.role}] {thread_name} did not exit within 60s")

        if self.provisional:
            self._clear_preview()
            with _PRIORITY:
                _FINALS.pop(self, None)

        # Ensure any in-flight inference finished before process teardown.
        acquired = NPU_LOCK.acquire(timeout=60.0)
        if acquired:
            NPU_LOCK.release()
        else:
            logger.warning(f"[{self.role}] NPU_LOCK still held after stop(); Metal may still be busy")
        logger.info(f"[{self.role}] Pipeline stopped.")
