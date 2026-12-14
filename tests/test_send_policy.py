"""Send policy, 14 Dec 2026: a fact-check finding never holds the Monday email. A failed item or line is fixed (a date) or
withheld and counted in the footer; the headline and editor lines never name a withheld item. Synthetic inputs; no network."""
from datetime import date

import pytest

from conftest import build_blocks, issue, story
from mondayview import build, render_email


def chk(id_, block, kind, item, verdict, ref=None, claim=None, fix=None):
    return {"id": id_, "block": block, "kind": kind, "item": item, "verdict": verdict, "event_ref": ref, "claim": claim, "fix": fix}


# ---------------------------------------------------------------- which events are withheld

def test_p1_a_failed_block_1_dots_check_withholds_the_event_instead_of_holding():
    report = {"checks": [chk("c001", 1, "dots", "Decart", "fail", "acquisition:decart")]}
    assert build.drops_from(report) == {"acquisition:decart"}


def test_p2_a_failed_block_1_line_is_not_an_event_drop_it_is_handled_per_line():
    report = {"checks": [chk("c004", 1, "number", "Tesla", "fail", "acquisition:tesla", claim="2026-12-03: Denholm said X.")]}
    assert build.drops_from(report) == set()


def test_p3_a_recheck_failure_withholds_in_any_block_even_if_the_first_pass_passed_it():
    """W50: the re-check failed Higgsfield in block 3; the build had no way to withhold it."""
    report = {"checks": [chk("c021", 3, "number", "Higgsfield", "pass", "round:higgsfield")]}
    recheck = {"checks": [chk("c021", 3, "number", "Higgsfield", "fail", "round:higgsfield")]}
    assert build.drops_from(report, recheck) == {"round:higgsfield"}


def test_p4_a_first_failure_the_recheck_passes_is_kept():
    report = {"checks": [chk("c034", 3, "number", "Stark Future", "fail", "round:stark future")]}
    recheck = {"checks": [chk("c034", 3, "number", "Stark Future", "pass", "round:stark future")]}
    assert build.drops_from(report, recheck) == set()


# ---------------------------------------------------------------- block 1 lines: fix a date, else withhold the line

ED = {"block1": {"company": "Tesla", "event_type": "acquisition", "title": "t", "for_us": "x", "facts": [
    {"date": "2026-12-03", "text": "Denholm said no deal is certain.", "sources": []},
    {"date": "2026-12-02", "text": "Markets moved.", "sources": []}]}}


def test_p5_a_date_only_fix_is_applied_and_logged():
    report = {"checks": [chk("c004", 1, "number", "Tesla", "fail", "acquisition:tesla", claim="2026-12-03: Denholm said no deal is certain.",
                             fix="2026-12-04 (the issue date; the issue gives no date)")]}
    acts = build.block1_actions(report, None, ED, date(2026, 11, 30), date(2026, 12, 7))
    ed2, log = build.apply_block1_actions(ED, acts)
    assert [f["date"] for f in ed2["block1"]["facts"]] == ["2026-12-04", "2026-12-02"]
    assert log["fixed"] and not log["dropped"]
    assert ED["block1"]["facts"][0]["date"] == "2026-12-03"                    # the input is not changed


def test_p6_a_fix_that_changes_the_words_or_gives_a_date_outside_the_week_withholds_the_line():
    for fix in ("2026-12-04: Denholm said something else.", "2027-01-05", "reword it", None):
        report = {"checks": [chk("c004", 1, "number", "Tesla", "fail", "acquisition:tesla", claim="2026-12-03: Denholm said no deal is certain.", fix=fix)]}
        acts = build.block1_actions(report, None, ED, date(2026, 11, 30), date(2026, 12, 7))
        ed2, log = build.apply_block1_actions(ED, acts)
        assert [f["text"] for f in ed2["block1"]["facts"]] == ["Markets moved."], fix
        assert len(log["dropped"]) == 1


def test_p7_a_recheck_failure_of_a_block_1_line_also_withholds_the_line():
    recheck = {"checks": [chk("c005", 1, "number", "Tesla", "fail", "acquisition:tesla", claim="2026-12-02: Markets moved.")]}
    acts = build.block1_actions({"checks": []}, recheck, ED, date(2026, 11, 30), date(2026, 12, 7))
    ed2, _ = build.apply_block1_actions(ED, acts)
    assert [f["text"] for f in ed2["block1"]["facts"]] == ["Denholm said no deal is certain."]


# ---------------------------------------------------------------- editor lines never name a withheld item

def _events():
    evs, b = build_blocks([
        issue("Sifted", "2026-11-24", [story("Arondite", tech_area="defence_aerospace", hq=[{"city": "London", "country": "GB"}]),
                                       story("Mimic", tech_area="ai_applications", hq=[{"city": "Paris", "country": "FR"}])]),
        issue("TLDR", "2026-11-25", [story("Mimic", tech_area="ai_applications", hq=[{"city": "Paris", "country": "FR"}])])])
    return evs, b


def test_p8_a_headline_naming_a_withheld_company_is_regenerated_from_computed_facts():
    evs, b = _events()
    kept = [e for e in evs if e["company"] != "Arondite"]
    ed = {"headline": "Arondite raised money, and Mimic did too."}
    ed2, log = build.guard_editorial(ed, evs, kept)
    assert "Arondite" not in ed2["headline"] and log["headline_regenerated"]


def test_p9_a_headline_naming_an_area_that_lost_all_its_europe_early_rounds_is_regenerated():
    """W50: the headline named defence, but the withheld rounds were the only defence rounds in Europe's early-stage table
    (other defence events stayed in the view, outside that table)."""
    from mondayview import blocks as blocks_mod, week as wk
    evs, _ = _events()
    kept = [e for e in evs if e["company"] != "Arondite"]
    mon, sun = wk.week_bounds(2026, 48)
    b = blocks_mod.build(kept, [{"family": "Sifted", "letter": "Sifted"}], mon, sun)
    assert build.headline_names_stale_area("Europe's early money went to AI applications and defence.", evs, kept, b)
    assert not build.headline_names_stale_area("Europe's early money went to AI applications.", evs, kept, b)


def test_p9b_an_area_still_in_the_table_keeps_the_headline():
    from mondayview import blocks as blocks_mod, week as wk
    evs, _ = _events()
    kept = list(evs)                                                  # nothing withheld
    mon, sun = wk.week_bounds(2026, 48)
    b = blocks_mod.build(kept, [{"family": "Sifted", "letter": "Sifted"}], mon, sun)
    assert not build.headline_names_stale_area("Europe's early money went to AI applications and defence.", evs, kept, b)


def test_p10_an_unaffected_headline_is_kept():
    evs, b = _events()
    kept = [e for e in evs if e["company"] != "Arondite"]
    ed2, log = build.guard_editorial({"headline": "Mimic led the week in Europe."}, evs, kept)
    assert ed2["headline"] == "Mimic led the week in Europe." and not log["headline_regenerated"]


def test_p11_notes_and_descriptions_naming_a_withheld_company_are_dropped():
    evs, b = _events()
    kept = [e for e in evs if e["company"] != "Arondite"]
    ed = {"headline": "Mimic led.", "block4_notes": {"Mimic": {"text": "Arondite also did a deal"}, "Other": {"text": "fine"}},
          "descriptions": {"Mimic": "Rival of Arondite", "Zed": "plain"}}
    ed2, log = build.guard_editorial(ed, evs, kept)
    assert "Mimic" not in ed2["block4_notes"] and "Other" in ed2["block4_notes"]
    assert "Mimic" not in ed2["descriptions"] and "Zed" in ed2["descriptions"]


def test_p12_the_fallback_headline_uses_only_computed_numbers():
    evs, b = _events()
    h = build.fallback_headline(b)
    assert str(b["block2"]["count_world"]) in h and "!" not in h


# ---------------------------------------------------------------- the email is still built and renders without the withheld item

def test_p13_when_block_1_story_is_withheld_the_next_story_is_shown_and_nothing_names_the_withheld_one():
    evs, _ = build_blocks([
        issue("Techmeme", "2026-11-24", [story("Decart", event_type="acquisition", status="signed", acquirer="Amazon"),
                                         story("Mimic", tech_area="ai_applications", hq=[{"city": "Paris", "country": "FR"}])]),
        issue("TLDR", "2026-11-24", [story("Decart", event_type="acquisition", status="signed", acquirer="Amazon")]),
        issue("Sifted", "2026-11-24", [story("Decart", event_type="acquisition", status="signed", acquirer="Amazon")])])
    kept = [e for e in evs if e["company"] != "Decart"]
    ed = {"headline": "Amazon bought Decart.", "block1": {"company": "Decart", "event_type": "acquisition", "title": "Amazon buys Decart", "facts": [], "for_us": "x"}}
    ed2, log = build.guard_editorial(ed, evs, kept)
    from mondayview import blocks as blocks_mod, week as wk
    mon, sun = wk.week_bounds(2026, 48)
    b = blocks_mod.build(kept, [{"family": "Techmeme", "letter": "Techmeme"}], mon, sun, editorial=ed2)
    b["headline"] = ed2["headline"]
    text = render_email.render_text(b)
    assert "Decart" not in text and "Amazon bought" not in text


def test_p14_no_document_still_says_a_fact_check_failure_holds_the_run():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    for p in ("README.md", "docs/automation_spec.md", "docs/runbook.md"):
        t = (root / p).read_text(encoding="utf-8")
        assert "Hold if the fact-check failed block 1" not in t, p
        assert "fact-check fails block 1, or" not in t, p


# ---------------------------------------------------------------- the report does not echo claims: they come from the plan, by id

def test_p15_claims_missing_from_the_report_are_resolved_from_the_plan_by_check_id():
    """W49: factcheck.json has no `claim`; the plan does. The failed block 1 line must still be recognised as a line."""
    report = {"checks": [{"id": "c004", "block": 1, "kind": "number", "item": "Tesla", "verdict": "fail", "event_ref": "acquisition:tesla",
                          "fix": "2026-12-04 (the issue date; the issue gives no date)"}]}
    plan = {"checks": [{"id": "c004", "block": 1, "kind": "number", "claim": "2026-12-03: Denholm said no deal is certain."}]}
    rep = build.with_claims(report, plan)
    assert rep["checks"][0]["claim"] == "2026-12-03: Denholm said no deal is certain."
    assert build.drops_from(rep) == set()
    acts = build.block1_actions(rep, None, ED, date(2026, 11, 30), date(2026, 12, 7))
    assert acts["dates"] == {"2026-12-03: Denholm said no deal is certain.": "2026-12-04"}
    assert build.with_claims(report, None)["checks"][0].get("claim") is None            # no plan, no claim: nothing is invented


def test_p16_when_the_block_1_story_itself_is_withheld_its_editor_block_is_removed_whole():
    """Otherwise the editor's quotes belong to a withheld event and the editorial guard reports them as missing."""
    evs, _ = build_blocks([issue("TLDR", "2026-11-24", [story("Decart", event_type="acquisition", status="signed", acquirer="Amazon")])])
    ed = {"block1": {"company": "Decart", "event_type": "acquisition", "title": "x", "for_us": "y",
                     "facts": [{"date": "2026-11-24", "text": "Amazon agrees", "sources": [{"file": "f.json", "quote": "q"}]}]}}
    ed2, _ = build.guard_editorial(ed, evs, [])
    assert "block1" not in ed2


def test_p17_the_plan_files_are_kept_apart_so_check_ids_never_collide(tmp_path):
    assert build.plan_path_for(tmp_path, has_report=False, has_recheck=False).name == "factcheck_plan.json"
    assert build.plan_path_for(tmp_path, has_report=True, has_recheck=False).name == "factcheck_plan_recheck.json"
    assert build.plan_path_for(tmp_path, has_report=True, has_recheck=True) is None


def test_p18_the_fallback_headline_uses_the_block_1_title_when_there_is_one():
    evs, b = _events()
    b = dict(b, block1={"company": "SpaceX", "title": "Tesla and SpaceX end merger talks"})
    h = build.fallback_headline(b)
    assert h.startswith("Tesla and SpaceX end merger talks, and ") and "early-stage rounds were reported" in h
