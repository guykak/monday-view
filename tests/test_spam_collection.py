"""W52: three Techmeme issues sat in the spam folder and were left out. Listed senders are collected from spam too;
unlisted, unauthenticated, blocked and trashed mail stays out. EU-Startups counts as deal-carrying. Synthetic inputs."""
from pathlib import Path

from mondayview import collect

ROOT = Path(__file__).resolve().parents[1]


def thread(mid, email, labels=()):
    return {"threadId": mid, "sender": "x", "sender_email": email, "subject": "s", "date": "2026-12-23T08:00:00.000Z",
            "lastMessageId": mid, "labels": list(labels)}


def test_a_listed_sender_in_spam_is_collected_and_marked():
    issues, _ = collect.build_issue_list([thread("a", "newsletter@techmeme.com", ["spam"]), thread("b", "newsletter@techmeme.com")])
    assert [(i["message_id"], i["from_spam"]) for i in issues] == [("a", True), ("b", False)]


def test_an_unlisted_sender_in_spam_stays_out():
    issues, skipped = collect.build_issue_list([thread("a", "promo@example.com", ["spam"])])
    assert not issues and skipped[0]["reason"] == "unknown sender"


def test_unauthenticated_blocked_and_trashed_mail_stays_out_even_from_a_listed_sender():
    for label in ("unauthenticated", "blocked", "trash"):
        issues, skipped = collect.build_issue_list([thread("a", "newsletter@techmeme.com", ["spam", label])])
        assert not issues and skipped[0]["reason"] == label, label


def test_the_runbook_asks_the_listing_for_spam_and_nothing_wider():
    step = (ROOT / "docs/runbook.md").read_text(encoding="utf-8").split("## 2. Collect")[1].split("## 3.")[0]
    assert "`includeSpam: true`" in step
    for flag in ("includeUnauthenticated", "includeBlocked", "includeTrash"):
        assert f"{flag}: true" not in step


def test_a_missing_eu_startups_issue_is_named():
    assert "EU-Startups" in collect.footer_counts([])["silent_deal_carrying"]
