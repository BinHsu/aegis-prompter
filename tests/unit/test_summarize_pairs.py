"""Deterministic pair reports from invented measurements, with no audio or weights."""
import json

import pytest

from tools import summarize_pairs as report


def row(pair="S3T1", target="en", peak=4_000_000_000):
    return dict(speech=pair[:2], translation=pair[2:], target=target, mode="paced",
                duration_s=600, peak=peak, cpu=220, gpu=14, load=1.23, swap=-4.6,
                cer={"A": [.25, .18], "B": [.32, .22]}, delay=[.7, 1.1],
                translated=1, eligible=2, turns=[
                    dict(track="B", audio_s=5.55, status="done", eligible=True, source="hidden"),
                    dict(track="A", audio_s=6.12, status="skipped: already target"),
                    dict(track="A", audio_s=7.02, status="ASR filtered"),
                    dict(track="B", audio_s=8.07, status="error", reason="timeout", eligible=True),
                    dict(track="A", audio_s=9.21, status="ASR failed", reason="hidden"),
                ])


def test_partial_read_safe_output_and_unfinished_final_write(tmp_path):
    data = "diagnostic text\n" + json.dumps(row()) + '\n{"partial"'
    (tmp_path / "S3T1.jsonl").write_text(data)
    rows = report.read_rows(tmp_path)
    md = report.render(rows)
    assert "Partial results (1/24)" in md and "S3T1/zh-CN" in md
    assert "25.00 / 18.00" in md and "32.00 / 22.00" in md
    assert "1/2" in md and "4.000 | 25.00% | -4.6" in md
    assert "hidden" not in md and "5.55" not in md
    for label in ("skipped: already target", "ASR filtered", "error (timeout)", "ASR failed",
                  "A 6.12", "A 7.02", "B 8.07", "A 9.21"):
        assert label in md
    with pytest.raises(ValueError, match="incomplete JSON"):
        report.read_rows(tmp_path, complete=True)


def test_full_matrix_is_ordered_and_uses_strict_decimal_limit(tmp_path):
    with pytest.raises(ValueError, match="Expected 24"):
        report.read_rows(tmp_path, complete=True)
    for pair in reversed(report.PAIRS):
        path = tmp_path / f"{pair}.jsonl"
        peak = 7_000_000_000 if pair == "S1T1" else 4_000_000_000
        path.write_text("\n".join(json.dumps(row(pair, t, peak)) for t in reversed(report.TARGETS)))
    rows = report.read_rows(tmp_path, complete=True)
    md = report.render(rows, "table")
    assert "Partial results" not in md and "7.000 | 43.75%" in md and "| no |" in md
    assert md.index("S1T1 | zh-CN") < md.index("S1T1 | en") < md.index("S8T6 | en")
    assert "Skipped and failed turns" not in md
    assert report.metrics("S1T1", rows) is None
    assert report.metrics("S3T2", rows)["cer"] == pytest.approx(.2)
    assert report.metrics("S3T2", rows)["meaning"] == 37
    assert report.metrics("S3T1", rows)["meaning"] == 35


def test_dominance_requires_accuracy_resources_latency_meaning_and_both_coverages():
    base = dict(cer=.2, peak=4e9, median=.5, tail=1., coverage=(1., .9), meaning=37)
    better = dict(base, median=.4, tail=2.)
    assert report.dominates(better, base)
    assert not report.dominates(base, base)
    for change in (dict(peak=5e9), dict(cer=.21), dict(meaning=35),
                   dict(coverage=(.99, 1.)), dict(coverage=(1., .89))):
        assert not report.dominates(dict(better, **change), base)


def test_rejects_repeated_or_incompatible_trials(tmp_path):
    path = tmp_path / "S3T1.jsonl"
    for other in (row(), dict(row(), mode="stress"), dict(row(), speech="S2"),
                  dict(row(), duration_s=599), dict(row(), eligible=1)):
        path.write_text(json.dumps(row()) + "\n" + json.dumps(other))
        with pytest.raises(ValueError):
            report.read_rows(tmp_path)
