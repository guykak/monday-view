"""Guy, 15 Dec 2026: when sources give two different figures for one data point, the email mentions both, attributed
to their source families. A conflict never holds the run and never withholds an item. Synthetic inputs; no network."""
import pytest

from conftest import build_blocks, issue, story
from mondayview import blocks, build, merge, render_email


def _ev(events, company):
    return next(e for e in events if e["company"] == company)


def _round(company, amount, currency="EUR", **kw):
    return story(company, event_type="round", status="closed", equity_amount=amount, currency=currency,
                 hq=[{"city": "Paris", "country": "FR"}], tech_area="ai_applications", **kw)


# ---------------------------------------------------------------- what counts as a conflict

def test_fc5_two_figures_beyond_the_tolerance_are_kept_with_their_families():
    ev, _ = build_blocks([issue("Sifted", "2026-11-17", [_round("Assuric", 2_390_000)]),
                          issue("EU-Startups", "2026-11-18", [_round("Assuric", 2_290_000)])])
    alts = _ev(ev, "Assuric")["figure_alts"]["equity"]
    assert [(a["amount"], a["currency"], a["families"]) for a in alts] == [(2_390_000, "EUR", ["Sifted"]), (2_290_000, "EUR", ["EU-Startups"])] \
        or [(a["amount"], a["families"]) for a in alts] == [(2_290_000, ["EU-Startups"]), (2_390_000, ["Sifted"])]
    assert len(alts) == 2


def test_fc5_the_same_figure_in_two_currencies_is_not_a_conflict():
    """W49 Riverlane: $140M in one issue, EUR 128.34M in another."""
    ev, _ = build_blocks([issue("Sifted", "2026-11-17", [_round("Riverlane", 140_000_000, "USD")]),
                          issue("EU-Startups", "2026-11-18", [_round("Riverlane", 128_340_000, "EUR")])])
    assert "equity" not in (_ev(ev, "Riverlane").get("figure_alts") or {})


def test_fc5_a_rounding_difference_is_not_a_conflict():
    """W48 Korben: EUR 10M in one issue, EUR 10.2m in another."""
    ev, _ = build_blocks([issue("Maddyness", "2026-11-17", [_round("Korben", 10_000_000)]),
                          issue("Sifted", "2026-11-18", [_round("Korben", 10_200_000)])])
    assert "equity" not in (_ev(ev, "Korben").get("figure_alts") or {})


def test_fc5_equity_alone_and_equity_plus_other_finance_is_not_a_conflict():
    ev, _ = build_blocks([issue("Sifted", "2026-11-17", [_round("Hone", 28_000_000, "USD",
                                                               other_finance=[{"type": "customer_value_fund", "amount": 200_000_000, "currency": "USD", "note": None}])]),
                          issue("TLDR", "2026-11-18", [_round("Hone", 228_000_000, "USD")])])
    assert "equity" not in (_ev(ev, "Hone").get("figure_alts") or {})


def test_fc5_the_figure_with_more_families_comes_first_then_the_earlier_source():
    ev, _ = build_blocks([issue("Sifted", "2026-11-17", [_round("Assuric", 2_390_000)]),
                          issue("EU-Startups", "2026-11-18", [_round("Assuric", 2_290_000)]),
                          issue("Maddyness", "2026-11-19", [_round("Assuric", 2_290_000)])])
    alts = _ev(ev, "Assuric")["figure_alts"]["equity"]
    assert alts[0]["amount"] == 2_290_000 and alts[0]["families"] == ["EU-Startups", "Maddyness"]
    assert alts[1]["amount"] == 2_390_000


# ---------------------------------------------------------------- where the email shows both figures

def test_fc5_round_amount_shows_both_figures_in_block_3_and_in_the_render():
    ev, b = build_blocks([issue("Sifted", "2026-11-17", [_round("Plexus", 62_000_000, "USD")]),
                          issue("TLDR", "2026-11-18", [_round("Plexus", 60_000_000, "USD")])])
    row = next(r for r in b["block3"]["rows"] if r["company"] == "Plexus")
    assert "(Sifted)" in row["amount"] and "(TLDR)" in row["amount"] and "$62M" in row["amount"] and "$60M" in row["amount"]
    md = render_email.render_md(b)
    assert "$62M (Sifted) / $60M (TLDR)" in md or "$60M (TLDR) / $62M (Sifted)" in md
    assert row["usd"] in (62_000_000, 60_000_000)                              # the bar and thresholds use the picked figure only


def test_fc5_valuation_shows_both_figures():
    ev, b = build_blocks([issue("Sifted", "2026-11-17", [_round("Plexus", 70_000_000, "USD", valuation={"amount": 450_000_000, "currency": "USD", "qualifier": "exact"})]),
                          issue("Techmeme", "2026-11-18", [_round("Plexus", 70_000_000, "USD", valuation={"amount": 400_000_000, "currency": "USD", "qualifier": "exact"})])])
    row = next(r for r in b["block3"]["rows"] if r["company"] == "Plexus")
    assert "$450M" in row["valuation"] and "$400M" in row["valuation"] and "(Sifted)" in row["valuation"] and "(Techmeme)" in row["valuation"]


def test_fc5_acquisition_price_shows_both_figures():
    s = lambda p: story("Decart", event_type="acquisition", status="signed", acquirer="Amazon", price={"amount": p, "currency": "USD", "qualifier": "about"})
    ev, b = build_blocks([issue("Techmeme", "2026-11-17", [s(7_500_000_000)]), issue("TLDR", "2026-11-17", [s(7_500_000_000)]),
                          issue("Newcomer", "2026-11-18", [s(7_000_000_000)])])
    row = next(r for r in b["block4"]["confirmed"] if r["target"] == "Decart")
    assert row["price"].startswith("~$7.5B (") and "(Newcomer)" in row["price"] and "~$7B (Newcomer)" in row["price"]
    assert row["price_usd"] == 7_500_000_000


def test_fc5_three_figures_show_the_first_three_only():
    f = lambda a: story("Decart", event_type="acquisition", status="signed", acquirer="Amazon", price={"amount": a, "currency": "USD", "qualifier": "exact"})
    ev, b = build_blocks([issue("A1", "2026-11-17", [f(7_000_000_000)]), issue("A2", "2026-11-17", [f(7_500_000_000)]),
                          issue("A3", "2026-11-17", [f(8_000_000_000)]), issue("A4", "2026-11-17", [f(9_000_000_000)])])
    row = b["block4"]["single_source"][0] if not b["block4"]["confirmed"] else b["block4"]["confirmed"][0]
    assert row["price"].count("(") == 3


def test_fc5_fund_size_shows_both_figures():
    s = lambda a: story("Plural", event_type="fund", status="closed", fund_name="Plural III", fund_strategy="early_stage", fund_geography="Europe",
                        fund_size={"amount": a, "currency": "EUR", "qualifier": "exact"})
    ev, b = build_blocks([issue("Sifted", "2026-11-17", [s(1_000_000_000)]), issue("TLDR", "2026-11-18", [s(900_000_000)])])
    row = b["block4"]["funds_european_early"][0]
    assert "(Sifted)" in row["size"] and "(TLDR)" in row["size"]


# ---------------------------------------------------------------- a conflict never blocks or withholds

def test_fc5_a_conflict_check_is_never_withheld_but_a_plain_failure_still_is():
    report = {"checks": [
        {"id": "c1", "block": 3, "kind": "conflict", "verdict": "fail", "event_ref": "round:plexus"},
        {"id": "c2", "block": 3, "kind": "number", "verdict": "fail", "event_ref": "round:othco"},
        {"id": "c3", "block": 4, "kind": "conflict", "verdict": "fail", "event_ref": "acquisition:decart"}]}
    assert build.drops_from(report) == {"round:othco"}
    recheck = {"checks": [{"id": "c1", "block": 3, "kind": "conflict", "verdict": "fail", "event_ref": "round:plexus"}]}
    assert build.drops_from({"checks": []}, recheck) == set()                     # a conflict the re-check still sees is kept too


def test_fc5_a_conflict_on_a_block_1_line_does_not_withhold_the_line():
    from datetime import date
    ed = {"block1": {"company": "Decart", "event_type": "acquisition", "facts": [{"date": "2026-11-17", "text": "Amazon buys Decart for about $7.5B.", "sources": []}]}}
    report = {"checks": [{"id": "c9", "block": 1, "kind": "conflict", "verdict": "fail", "claim": "2026-11-17: Amazon buys Decart for about $7.5B.", "event_ref": "acquisition:decart"}]}
    act = build.block1_actions(report, None, ed, date(2026, 11, 23))
    assert act["drop"] == [] and act["dates"] == {}


def test_fc5_conflict_checks_are_listed_for_the_log():
    report = {"checks": [{"id": "c1", "block": 3, "kind": "conflict", "item": "Plexus", "verdict": "fail", "problem": "Sifted says $62M, TLDR says $60M"},
                         {"id": "c2", "block": 3, "kind": "number", "item": "Other", "verdict": "fail", "problem": "x"}]}
    assert [c["item"] for c in build.conflicts_from(report)] == ["Plexus"]


def test_fc5_a_valuation_in_two_currencies_with_a_rounded_figure_is_not_a_conflict():
    """W47 Model ML: $1.5B in one issue, EUR 1.3bn in another (about 4.7% apart at the table rate)."""
    v = lambda a, c: {"amount": a, "currency": c, "qualifier": "exact"}
    ev, _ = build_blocks([issue("Techmeme", "2026-11-17", [_round("Model ML", 250_000_000, "USD", valuation=v(1_500_000_000, "USD"))]),
                          issue("EU-Startups", "2026-11-18", [_round("Model ML", 250_000_000, "USD", valuation=v(1_300_000_000, "EUR"))])])
    assert "valuation" not in (_ev(ev, "Model ML").get("figure_alts") or {})


def test_fc5_the_build_prints_and_records_conflicts_noted(tmp_path, capsys):
    """The run log gets the conflicts the fact-check noted (runbook step 6.5)."""
    import json
    import shutil
    from pathlib import Path
    from mondayview import build
    root = Path(__file__).resolve().parents[1]
    out = tmp_path / "out"
    out.mkdir()
    rep = out / "factcheck.json"
    rep.write_text(json.dumps({"checks": [{"id": "c001", "block": 3, "kind": "conflict", "item": "Plexus", "verdict": "fail",
                                           "event_ref": "round:plexus", "problem": "Sifted says $62M, TLDR says $60M"}], "tags": []}))
    build.main(["--week", "2026-W47", "--extracted", str(root / "tests/fixtures/w47_extracted") if (root / "tests/fixtures/w47_extracted").exists() else str(root / "history/W47/extracted"),
                "--issues", str(root / "tests/fixtures/w47_issues.json"), "--out", str(out), "--drop", str(rep), "--mode", "dry-run"])
    assert "conflicts noted: Plexus (block 3): Sifted says $62M, TLDR says $60M" in capsys.readouterr().out
    assert json.loads((out / "summary.json").read_text())["factcheck_policy"]["conflicts_noted"][0]["item"] == "Plexus"


def test_fc5_the_editor_brief_carries_the_figure_disagreement_of_the_story_of_the_week():
    """Block 1 lines are the editor's words; the brief gives the editor both figures with their families to mention."""
    from mondayview import editor_brief
    s = lambda p: story("Decart", event_type="acquisition", status="signed", acquirer="Amazon", price={"amount": p, "currency": "USD", "qualifier": "about"})
    ev, b = build_blocks([issue("Techmeme", "2026-11-17", [s(7_500_000_000)]), issue("TLDR", "2026-11-17", [s(7_500_000_000)]),
                          issue("Newcomer", "2026-11-18", [s(7_000_000_000)])])
    brief = editor_brief.make(b, ev)
    alts = brief["block1"]["figure_alts"]["price"]
    assert [sorted(a["families"]) for a in alts] == [sorted(["Techmeme", "TLDR"]), ["Newcomer"]]
