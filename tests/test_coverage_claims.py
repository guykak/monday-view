"""W52: the headline said Sablefell was "the most widely carried item" (2 newsletters) while another story had 5.
A coverage claim stays only when the counts support it; it never holds the send. Also W52: "1 rounds". Synthetic inputs."""
import json

import pytest

from conftest import build_blocks, issue, story
from mondayview import build, render_email

PARIS = [{"city": "Paris", "country": "FR"}]


def _week(extra_families=("TLDR", "Techmeme", "Sifted")):
    issues = [issue("Sifted", "2026-11-24", [story("Sablefell", tech_area="ai_applications", hq=PARIS)]),
              issue("Term Sheet", "2026-11-24", [story("Sablefell", tech_area="ai_applications", hq=PARIS)])]
    issues += [issue(f, "2026-11-25", [story("OpenAI", event_type="other")]) for f in extra_families]
    evs, _ = build_blocks(issues)
    return evs


@pytest.mark.parametrize("claim", [
    "The most widely carried item was Sablefell's pre-seed.",
    "Sablefell was the most-covered story of the week.",
    "Sablefell's round had the widest coverage.",
    "The most widely reported round was Sablefell's.",
])
def test_an_unsupported_coverage_claim_in_the_headline_is_removed(claim):
    ed, dropped = build.guard_coverage({"headline": claim}, _week())
    assert ed["headline"] == "" and dropped == ["headline"]


def test_a_supported_claim_is_kept():
    ed, dropped = build.guard_coverage({"headline": "The most widely carried item was Sablefell's pre-seed."}, _week(()))
    assert ed["headline"] and not dropped


def test_a_tie_does_not_support_the_claim():
    ed, dropped = build.guard_coverage({"headline": "Sablefell was the most widely carried item."}, _week(("TLDR", "Techmeme")))
    assert ed["headline"] == "" and dropped == ["headline"]


def test_the_editor_lines_are_checked_too_and_other_text_is_left_alone():
    ed = {"headline": "Sablefell raises a pre-seed.",
          "block1": {"company": "Sablefell", "for_us": "the most widely covered story.",
                     "facts": [{"text": "It was the most widely reported news."}, {"text": "Balderton led."}]},
          "block4_notes": {"X": {"text": "the most discussed deal"}},
          "descriptions": {"Y": "the most covered company"}}
    out, dropped = build.guard_coverage(ed, _week())
    assert out["headline"] == "Sablefell raises a pre-seed."
    assert out["block1"]["for_us"] is None and [f["text"] for f in out["block1"]["facts"]] == ["Balderton led."]
    assert not out["block4_notes"] and not out["descriptions"] and len(dropped) == 4


def test_the_build_replaces_the_headline_and_reports_it_without_holding(tmp_path):
    issues = [issue("Sifted", "2026-11-24", [story("Sablefell", hq=PARIS)]),
              issue("TLDR", "2026-11-25", [story("OpenAI", event_type="other")]),
              issue("Techmeme", "2026-11-25", [story("OpenAI", event_type="other")])]
    listed = []
    for i in issues:
        name = i.pop("_file")
        (tmp_path / name).write_text(json.dumps(i), encoding="utf-8")
        listed.append({"family": i["family"], "letter": i["letter"], "message_id": i["message_id"], "file": name})
    res = build.run("2026-W48", tmp_path, listed, editorial={"headline": "Sablefell was the most widely carried item."})
    assert res["editorial"]["headline"] == res["blocks"]["headline"] != ""
    assert "most widely" not in res["blocks"]["headline"]
    assert res["policy"]["coverage_claims_removed"] == ["headline"]


def test_the_fallback_headline_makes_no_coverage_claim():
    evs, b = build_blocks([issue("Sifted", "2026-11-24", [story("Mimic", hq=PARIS)])])
    h = build.fallback_headline(dict(b, block1={"company": "Mimic", "title": None}))
    assert "most widely" not in h and h.startswith("Mimic")


def test_one_round_is_written_in_the_singular():
    evs, b = build_blocks([issue("Sifted", "2026-11-17", [
        story("Apkudo", stage="growth", equity_amount=105_000_000, currency="USD", hq=[{"city": "Baltimore", "country": "US"}]),
        story("Seedy", stage="seed", equity_amount=60_000_000, currency="USD", hq=[{"city": "Austin", "country": "US"}])])])
    b["headline"] = ""
    for text in (render_email.render_md(b), render_email.render_html(b)):
        assert "1 rounds" not in text and "1 early rounds" not in text and "1 early-stage rounds" not in text
    assert "1 round of $100M or more" in render_email.render_md(b)
