"""Opt-in playback controller. No audio stack or Streamlit imports at boot."""
import argparse
import json
from pathlib import Path
import subprocess
import threading
from datetime import timedelta


def options(argv, *, headless=False):
    if not headless and "--isolate-clip" not in argv:
        return None
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--isolate-clip", required=True, type=Path)
    parser.add_argument("--no-speaker-input", action="store_true")
    if headless:
        parser.add_argument("--translator", choices=["T1", "T2", "T6"])
    else:
        parser.add_argument("--no-live-refresh", action="store_true")
    args = parser.parse_args(argv)
    args.isolate_clip = args.isolate_clip.expanduser().resolve()
    if not args.isolate_clip.is_file():
        parser.error("Select an existing local public clip")
    return args


def live_poll(args):
    return None if args and args.no_live_refresh else timedelta(seconds=0.5)


class IsolationRun:
    """One instance per Start. Keep the aggregate output free of paths and text."""

    def __init__(self, args, window, translation_requested):
        self.args = args
        self.window = window
        self.translation_requested = translation_requested
        self.completed = 0
        self.cancel = threading.Event()
        self.finished_before_stop = False
        self.done = threading.Event()
        self.exit_code = None

    def on_event(self, event, session_id, turn_id, status):
        import translation
        if event == translation.EVENT_TRANSLATION_DONE and status == translation.STATUS_DONE:
            self.completed += 1

    def start(self):
        threading.Thread(target=self.play, daemon=True, name="isolation-playback").start()

    def play(self):
        try:
            if self.cancel.wait(5):
                return
            self.window.begin()
            try:
                self.exit_code = subprocess.run(
                    ["/usr/bin/afplay", str(self.args.isolate_clip)], check=False,
                    stderr=subprocess.DEVNULL).returncode
            except OSError:
                self.exit_code = -1
            finally:
                self.window.end()
            print("Isolation playback ended. Wait for pending turns before Stop.", flush=True)
        finally:
            self.done.set()

    def report(self, state):
        result = {
            "mode": "streamlit" if hasattr(self.args, "no_live_refresh") else "headless",
            "refresh": getattr(self.args, "no_live_refresh", True) is False,
            "speaker_suppressed": self.args.no_speaker_input,
            "backend": state.audio_backend,
            "playback_finished_before_stop": self.finished_before_stop,
            "afplay_exit": self.exit_code,
            "translation_requested": self.translation_requested,
            "translations_completed": self.completed,
            "Speaker": state.transcriber_me.capture_report(),
            "Participant": (state.transcriber_other.capture_report()
                            if state.transcriber_other is not None else None),
        }
        print("CAPTURE_ISOLATION " + json.dumps(result, allow_nan=False), flush=True)
