"""Validate authored benchmark references and both directions of the meeting set."""
import json
from pathlib import Path

from src import translation as tr


def test_meeting_turns():
    path = Path(__file__).resolve().parents[2] / "fixtures/translation/meeting_turns.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert len({row["id"] for row in rows}) == len(rows)
    for row in rows:
        reference = row["reference"].casefold()
        assert row["expected"] and all(term.casefold() in reference for term in row["expected"])
        assert row["forbidden"] and all(term.casefold() not in reference for term in row["forbidden"])
        script = tr.script_class(row["text"])
        code = "en" if script == tr.SCRIPT_LATIN else "zh"
        status, _ = tr.decide(code, row["duration_s"], row["text"], row["target"],
                              supports_mixed=True)
        assert not row["skip"] and status == tr.STATUS_PENDING
    for target, source in (("en", tr.SCRIPT_HAN), ("zh-CN", tr.SCRIPT_LATIN)):
        cases = [row for row in rows if row["target"] == target]
        assert any(tr.script_class(row["text"]) == tr.SCRIPT_MIXED for row in cases)
        single = [row for row in cases if tr.script_class(row["text"]) == source]
        assert len({row["text"] for row in single}) >= 15
        assert {row["id"].split("-")[1] for row in single} == {
            "dates", "postponing", "negation", "approval", "numbers", "ownership",
        }
    regression = next(row for row in rows if row["text"].startswith("\u628a\u4f1a\u8bae\u4ece\u5468\u4e00"))
    assert "extend" in regression["forbidden"]
