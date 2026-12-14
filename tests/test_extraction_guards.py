"""Tests for errors found in the W48 re-run (30 Nov - 1 Dec 2026). Synthetic inputs; no network, no bodies."""
import json

import pytest

from conftest import issue, story
from mondayview import validate


def _load(tmp_path, stories):
    iss = issue("Techmeme", "2026-11-26", stories)
    iss.pop("_file", None)
    p = tmp_path / "x.json"
    p.write_text(json.dumps(iss), encoding="utf-8")
    return validate.load_issue(p)


# ---------------------------------------------------------------- W48 error 1: valuation_basis nested in valuation

@pytest.mark.parametrize("key", ["valuation_basis", "basis"])
def test_w48_1_basis_written_inside_valuation_is_moved_to_the_sibling_field(tmp_path, key):
    """Five W48 extractions put `valuation_basis` (or `basis`) inside `valuation`, where the schema forbids it.
    The format slip is repaired and flagged; the figure itself is unchanged."""
    s = story("Cohere", quote="Cohere raised money at a $33B valuation",
              valuation={"amount": 33_000_000_000, "currency": "USD", "qualifier": "exact", key: "post_money"})
    issue_, errs, _ = _load(tmp_path, [s])
    assert errs == []
    st = issue_["stories"][0]
    assert st["valuation"] == {"amount": 33_000_000_000, "currency": "USD", "qualifier": "exact"}
    assert st["valuation_basis"] == "post_money"


def test_w48_1_an_existing_sibling_basis_is_not_overwritten(tmp_path):
    s = story("Cohere", quote="Cohere raised money at a $33B valuation", valuation_basis="pre_money",
              valuation={"amount": 33_000_000_000, "currency": "USD", "qualifier": "exact", "basis": "post_money"})
    issue_, errs, _ = _load(tmp_path, [s])
    assert errs == []
    assert issue_["stories"][0]["valuation_basis"] == "pre_money"


def test_w48_1_an_unknown_basis_value_is_still_refused(tmp_path):
    s = story("Cohere", quote="Cohere raised money at a $33B valuation",
              valuation={"amount": 33_000_000_000, "currency": "USD", "qualifier": "exact", "valuation_basis": "whatever"})
    _, errs, _ = _load(tmp_path, [s])
    assert errs


# ---------------------------------------------------------------- W48 error 2: dates and descriptions the issue does not support

def _fact_issue(tmp_path, quote, date):
    s = story("Hexa", "other", "reported", subtype="other", quote="Hexa lance un programme",
              facts=[{"date": date, "text": "Programme starts in January 2027", "quote": quote}])
    return _load(tmp_path, [s])


@pytest.mark.parametrize("quote", ["Le nouveau programme doit débuter en janvier 2027.", "The programme starts in January 2027.",
                                   "The programme starts in January, 2027."])
def test_w48_2_a_month_only_date_is_not_turned_into_the_first_of_the_month(tmp_path, quote):
    """Hexa: the issue says 'janvier 2027'; the extractor wrote 2027-01-01."""
    issue_, errs, flags = _fact_issue(tmp_path, quote, "2027-01-01")
    assert errs == []
    assert issue_["stories"][0]["facts"][0]["date"] is None
    assert any("month_only_date" in f for f in flags)


@pytest.mark.parametrize("quote,date", [("Le programme débute le 1 janvier 2027.", "2027-01-01"),
                                        ("The programme starts on January 1, 2027.", "2027-01-01"),
                                        ("Le programme débute le 15 janvier 2027.", "2027-01-15"),
                                        ("The programme starts in January 2027.", "2027-01-15")])
def test_w48_2_a_stated_day_is_kept(tmp_path, quote, date):
    """Only a first-of-month date with a month-only quote is nulled; a stated day, or any other day, is left alone."""
    issue_, errs, _ = _fact_issue(tmp_path, quote, date)
    assert errs == []
    assert issue_["stories"][0]["facts"][0]["date"] == date


def test_w48_2_a_month_only_story_date_becomes_undated(tmp_path):
    s = story("Hexa", "other", "reported", subtype="other", quote="Le programme doit débuter en janvier 2027.",
              story_date="2027-01-01", date_basis="stated")
    issue_, errs, _ = _load(tmp_path, [s])
    assert errs == []
    st = issue_["stories"][0]
    assert st["story_date"] is None and st["date_basis"] == "undated"


def test_w48_2_a_stated_date_the_quote_cannot_support_is_flagged(tmp_path):
    """Anthropic 'now trading below its IPO price' was dated 23 Nov although the quote carries no date. A date may
    come from the sentence before the quote, so it is flagged, not dropped."""
    s = story("Anthropic", "ipo", "listed", quote="Anthropic is now trading below its IPO price.",
              story_date="2026-11-23", date_basis="stated")
    issue_, errs, flags = _load(tmp_path, [s])
    assert errs == []
    assert issue_["stories"][0]["story_date"] == "2026-11-23"
    assert "0:story_date_not_in_quote" in flags


def test_w48_2_a_date_with_a_date_word_in_the_quote_is_not_flagged(tmp_path):
    s = story("Acme", "round", "closed", quote="Acme raised $5M on Tuesday", story_date="2026-11-24", date_basis="stated")
    _, _, flags = _load(tmp_path, [s])
    assert not [f for f in flags if "story_date_not_in_quote" in f]


def test_w48_2_a_founder_claim_in_a_description_needs_support_in_a_quote(tmp_path):
    """Sierra: 'co-founded by Bret Taylor'; the issue only has the possessive 'Bret Taylor's ... startup'."""
    s = story("Sierra", "round", "in_talks", quote="BRET TAYLOR'S CUSTOMER SERVICE AI STARTUP SIERRA SAYS IT'S FINALIZING A $1.75B+ ROUND",
              description="Customer service AI startup co-founded by Bret Taylor")
    issue_, errs, flags = _load(tmp_path, [s])
    assert errs == []
    assert "0:description_founder_claim_not_in_quote" in flags


def test_w48_2_a_founder_claim_backed_by_a_fact_quote_is_not_flagged(tmp_path):
    s = story("Korben", "round", "closed", quote="Korben raises 10 million euros", description="Robotics software, founded two years ago",
              facts=[{"date": None, "text": "founded two years ago", "quote": "Korben, fondée il y a deux ans, lève 10 millions"}])
    issue_, errs, flags = _load(tmp_path, [s])
    assert errs == []
    assert not [f for f in flags if "founder_claim" in f]


# ---------------------------------------------------------------- W48 reproducibility: a build without --prior counts differently

def test_w48_3_the_build_records_whether_a_prior_summary_was_used(tmp_path):
    """W48 built from the same extraction gave 35 early-stage rounds with the previous week's summary and 40 without it
    (events already reported earlier are only excluded with it). The build must say which it was, and say it loudly."""
    from mondayview import build
    il = [{"file": "a.json", "family": "Sifted", "letter": "Sifted", "issue_date": "2026-11-24", "message_id": "<m@x>", "set": "counting"}]
    (tmp_path / "a.json").write_text(json.dumps(issue("Sifted", "2026-11-24", [story("Acme")])), encoding="utf-8")
    without = build.run("2026-W48", tmp_path, il)
    with_prior = build.run("2026-W48", tmp_path, il, prior={})
    assert without["blocks"]["extraction"]["prior_used"] is False
    assert with_prior["blocks"]["extraction"]["prior_used"] is True


def test_w48_3_the_prior_warning_is_printed(tmp_path, capsys):
    from mondayview import build
    msg = build.prior_warning(None)
    assert msg and "prior" in msg.lower()
    assert build.prior_warning({}) is None


# ---------------------------------------------------------------- W48 Stripe: an employee tender offer is not a round

STRIPE_QUOTE = ("SOURCES: STRIPE IS IN DISCUSSIONS FOR AN EMPLOYEE SHARE TENDER OFFER THAT WOULD VALUE IT ABOVE $200B, "
                "UP FROM $159B EARLIER IN 2026, SET TO CLOSE IN EARLY 2027")


def _stripe(**kw):
    s = story("Stripe", "round", "in_talks", quote=STRIPE_QUOTE, stage="unstated", equity_amount=None, currency=None,
              valuation={"amount": 200_000_000_000, "currency": "USD", "qualifier": "more_than"},
              other_finance=[{"type": "secondary", "amount": None, "currency": None, "note": "employee share tender offer"}])
    s.update(kw)
    return s


def test_w48_4_a_tender_offer_typed_as_a_round_is_retyped(tmp_path):
    issue_, errs, flags = _load(tmp_path, [_stripe()])
    assert errs == []
    st = issue_["stories"][0]
    assert st["event_type"] == "other" and st["subtype"] == "other" and st["status"] == "reported"
    assert "0:tender_offer_is_not_a_round" in flags


def test_w48_4_stripe_is_not_in_the_round_blocks():
    from conftest import build_blocks
    _, b = build_blocks([issue("TLDR", "2026-11-26", [_stripe()]), issue("Techmeme", "2026-11-25", [_stripe()])], week="2026-W48")
    names = [r["company"] for r in b["block3"]["in_talks"]] + [r["company"] for r in b["block3"]["rows"]]
    assert "Stripe" not in names


def test_w48_4_a_real_round_that_mentions_a_secondary_stays_a_round(tmp_path):
    s = story("Acme", "round", "closed", quote="Acme raised $100M Series B, including a $20M secondary sale to employees",
              stage="series_b", equity_amount=80_000_000, currency="USD",
              other_finance=[{"type": "secondary", "amount": 20_000_000, "currency": "USD", "note": "employee secondary"}])
    issue_, errs, _ = _load(tmp_path, [s])
    assert errs == []
    assert issue_["stories"][0]["event_type"] == "round"


def test_w48_4_a_round_without_an_equity_figure_is_kept_when_the_issue_does_not_say_tender(tmp_path):
    s = story("Acme", "round", "in_talks", quote="Acme is in talks to raise at a $5B valuation", stage="unstated", equity_amount=None,
              currency=None, valuation={"amount": 5_000_000_000, "currency": "USD", "qualifier": "exact"})
    issue_, errs, _ = _load(tmp_path, [s])
    assert errs == []
    assert issue_["stories"][0]["event_type"] == "round"


# ---------------------------------------------------------------- W48 error 5: fund_size written as text

def test_w48_5_the_extractor_prompt_gives_fund_size_its_shape():
    """Test rehearsal, 1 Dec: 4 of 53 extractions wrote fund_size as text ("€1bn"), which the schema rejects, because the
    prompt never said it is an object like `price`. The prompt must name the shape, and the schema must agree."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    prompt = (root / ".claude/agents/extractor.md").read_text(encoding="utf-8")
    line = next(l for l in prompt.splitlines() if l.startswith("- Fund:"))
    assert "`fund_size` (`{amount, currency, qualifier}`" in line and "never text" in line
    schema = json.loads((root / "schemas/story.schema.json").read_text(encoding="utf-8"))
    fs = schema["properties"]["stories"]["items"]["properties"]["fund_size"]
    assert fs["type"] == ["object", "null"]
    for q in ("exact", "about", "at_least"):                       # the qualifiers the prompt names exist in the schema
        assert q in fs["properties"]["qualifier"]["enum"]


def test_w48_5_a_text_fund_size_is_still_rejected_not_guessed(tmp_path):
    """The validator does not parse text into a figure; a text fund_size fails the issue, and the retry fixes it."""
    s = story("Plural", event_type="fund", status="closed", fund_name="Plural III", fund_size="€1bn", quote="Plural closed a €1bn fund")
    _, errs, _ = _load(tmp_path, [s])
    assert any("fund_size" in e for e in errs)


# ---------------------------------------------------------------- W49: an HQ city with no country

def test_w49_a_city_with_no_country_is_dropped_not_a_failed_issue(tmp_path):
    """W49: EU-Startups 3 Dec and Techmeme 4 Dec failed validation on an hq entry with a null country. The schema and the
    Europe logic need a country, so the unplaceable entry is dropped (the company then has no stated HQ) and flagged."""
    s = story("Sky Spy", hq=[{"city": "Tallinn", "country": None}, {"city": "Austin", "country": "US"}])
    issue_, errs, flags = _load(tmp_path, [s])
    assert errs == []
    assert issue_["stories"][0]["hq"] == [{"city": "Austin", "country": "US"}]
    assert "0:hq_without_country" in flags


def test_w49_a_story_whose_only_hq_has_no_country_ends_with_no_hq(tmp_path):
    issue_, errs, flags = _load(tmp_path, [story("Sky Spy", hq=[{"city": "Tallinn", "country": None}])])
    assert errs == [] and issue_["stories"][0]["hq"] == []
