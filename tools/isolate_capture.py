"""Run one archived full-engine playback without a browser or a second reader."""
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from capture_isolation import options


def main():
    args = options(sys.argv[1:], headless=True)
    import bootstrap
    settings = bootstrap.read_settings()
    if not bootstrap.is_configured(settings):
        raise SystemExit("Configure the app and warm the selected models first.")
    bootstrap.apply_environment(settings)
    bootstrap.enforce_offline()

    import translation
    import voice_gate
    from global_state import GlobalState
    arming = None
    if args.translator:
        name, entry = next((name, entry) for name, entry in translation.LOCAL_TRANSLATORS.items()
                           if entry.artifact.key == args.translator)
        refusal = translation.pair_refusal(bootstrap.resolved_model(settings, "ASR_MODEL"), name)
        if refusal or not entry.installed():
            raise SystemExit(refusal or "Install the selected translator first.")
        arming = dict(enabled=True, translator=name)

    state = GlobalState()
    state.warm_up(asr_model=(settings.get("ASR_MODEL") or "").strip() or None,
                  mic_device=(settings.get("MIC_DEVICE") or "").strip(),
                  gate=voice_gate.settings_from(settings))
    state.start_recording(enable_rag=False, enable_llm=False, archive_audio=True,
                          archive_dir=bootstrap.resolve_archive_dir(settings),
                          translation_settings=arming, isolation=args)
    try:
        state.isolation.done.wait()
        time.sleep(10)
    finally:
        state.stop_recording()
        state.release_engine()


if __name__ == "__main__":
    main()
