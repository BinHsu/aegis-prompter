"""Translation row reporting without model imports, native assets or network access."""
from unittest.mock import Mock
import io
import json

import pytest

from tools import screen_translation as bench


def test_authored_sentences_include_reference_and_keyword_diagnostics():
    rows = list(bench.fixtures(lambda text: text))
    assert {row["target"] for row in rows} == {"zh-CN", "en"}
    rows = [r for r in rows if not r["glossary"]]
    report, times = bench.evaluate(rows, lambda row: row["reference"], False)
    assert report["checks"] == {"en": [18, 18], "zh-CN": [18, 18], "mixed": [4, 4]}
    assert len(times) == 40
    assert report["glossary"] is None and report["false_insertions"] is None
    report, _ = bench.evaluate(rows[:2], lambda row: "Extend the meeting", False)
    output = report["outputs"][1]
    assert output["forbidden"] == ["extend"] and output["missing"]
    assert output["text"] != output["reference"]


def test_glossary_hits_count_repeats_and_exclude_shadowed_pair():
    rows = [r for r in bench.fixtures(lambda text: text) if r["glossary"]]
    report, _ = bench.evaluate(rows, lambda row: " ".join(row["expected"]), True)
    assert report["glossary"] == [5, 5]
    assert report["false_insertions"] == [0, 1]
    assert report["checks"]["glossary"] == [5, 5]


def test_apple_keeps_one_installed_session_and_does_not_send_glossary(monkeypatch):
    proc = Mock(stdin=io.StringIO(), stdout=io.StringIO(
        '{"status":"ready"}\n{"text":"first"}\n{"text":"second"}\n'))
    launch = Mock(return_value=proc)
    monkeypatch.setattr(bench.subprocess, "Popen", launch)
    monkeypatch.setattr(bench.select, "select", lambda *args: ([proc.stdout], [], []))
    with bench.ExitStack() as stack:
        helper = bench.Apple(stack)
        rows = list(bench.fixtures(lambda text: text))[-2:]
        assert [helper(row) for row in rows] == ["first", "second"]
        sent = [json.loads(line) for line in proc.stdin.getvalue().splitlines()]
        assert sent == [dict(text=row["text"], target=row["target"]) for row in rows]
    launch.assert_called_once()
    proc.wait.assert_called_once()
    assert proc.stdin.closed


def test_apple_missing_assets_block_without_substitution(monkeypatch):
    proc = Mock(stdin=io.StringIO(), stdout=io.StringIO('{"error":"Missing assets"}\n'))
    monkeypatch.setattr(bench.subprocess, "Popen", Mock(return_value=proc))
    monkeypatch.setattr(bench.select, "select", lambda *args: ([proc.stdout], [], []))
    with pytest.raises(RuntimeError, match="Missing assets"), bench.ExitStack() as stack:
        bench.load("T1", stack)
    assert proc.stdin.closed
