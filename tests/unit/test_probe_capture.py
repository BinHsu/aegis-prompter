"""Clock comparison fixtures use independent epochs and one shared arrival window."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tools.probe_capture import ROOT, compare, pipeline


def test_same_window_distinguishes_delivery_loss_from_arrival_jitter():
    native = [(10 + i * .03, 48000 + i * 1440, 50 + i * .03, 1440)
              for i in range(5)]
    callbacks = [(10, 1, 480, False, False), (10.04, 1.03, 480, False, False),
                 (10.09, 1.09, 480, True, True), (10.12, 1.12, 480, False, False)]
    result = compare(native, 48000, callbacks, 10, 10.11)
    assert result["native"]["frames"] == 5760
    for name in ("sample", "host", "arrival"):
        assert result["native"][name]["deficit_s"] == 0
    pa = result["portaudio"]
    assert pa["delivered_s"] == .09
    assert pa["adc"]["deficit_s"] == .03
    assert pa["adc"]["forward_over_5ms"] == 1
    assert pa["arrival"]["forward_over_5ms"] == 2
    assert result["input_overflows"] == result["flagged_callbacks"] == 1


@pytest.mark.parametrize("native", [[], [(1, 0, 0, 0), (1.03, 0, 0, 480)]])
def test_missing_or_invalid_native_trace_is_inconclusive(native):
    with pytest.raises(ValueError):
        compare(native, 16000, [], 0, 2)


def test_probe_loads_only_in_inference_and_excludes_warmup(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "src"))
    import transcriber as tr

    backend = Mock(return_value="discard this")
    resolve = Mock(return_value=("fake", backend))
    monkeypatch.setattr(tr, "resolve_backend", resolve)
    stream = Mock()
    monkeypatch.setattr(tr.sd, "InputStream", stream)
    record, calls = Mock(), []
    pipeline("idle", 1, record, calls)
    assert stream.call_args.kwargs["callback"] is record
    worker = pipeline("app-only", 1, record, calls)
    assert worker._transcribe(None) == ""
    worker._audio_callback(None, 480, SimpleNamespace(), None)
    record.assert_called_once()
    resolve.assert_not_called()
    worker = pipeline("inference", 1, record, calls)
    assert backend.call_count == 1 and not calls
    with tr.NPU_LOCK:
        assert worker._transcribe(None) == ""
    assert backend.call_count == 2 and len(calls) == 1


def test_native_channel_normalization(tmp_path):
    import subprocess
    import sys

    if sys.platform != "darwin":
        pytest.skip("Core Audio requires macOS")
    executable = tmp_path / "clock"
    subprocess.run(["clang", "-Wall", "-Werror", "-framework", "CoreAudio",
                    "-framework", "CoreFoundation", "-I", str(ROOT / "tools"),
                    str(ROOT / "tests/unit/capture_clock_fixture.c"), "-o", str(executable)],
                   check=True)
    subprocess.run([str(executable)], check=True)


@pytest.mark.parametrize("unsafe_temp", [False, True])
def test_probe_keeps_archives_outside_checkout(tmp_path, monkeypatch, unsafe_temp):
    import sys
    import tempfile
    from tools import probe_capture as probe

    checkout = tmp_path / "checkout"
    checkout.mkdir()
    clip = tmp_path / "speech.wav"
    clip.touch()
    temp_root = tmp_path / "temp"
    if unsafe_temp:
        temp_root.symlink_to(checkout, target_is_directory=True)
    else:
        temp_root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp_root))
    monkeypatch.setattr(probe, "ROOT", checkout)
    monkeypatch.setattr(sys, "argv", ["probe_capture.py", str(clip)])
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    tap = Mock()
    monkeypatch.setitem(sys.modules, "system_audio", SimpleNamespace(SystemAudioTap=tap))
    monkeypatch.setattr(probe.subprocess, "run", Mock())
    monkeypatch.setattr(probe.c, "PyDLL", Mock())
    measure = Mock()
    monkeypatch.setattr(probe, "measure", measure)

    if unsafe_temp:
        with pytest.raises(RuntimeError, match="outside the checkout"):
            probe.main()
        tap.assert_not_called()
    else:
        probe.main()
        assert measure.call_count == len(probe.MODES)
        for call in measure.call_args_list:
            directory = call.args[-1]
            assert not directory.resolve().is_relative_to(checkout.resolve())
            assert not directory.exists()
