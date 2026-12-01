"""Build stage: extracted issue files -> events.json, blocks.json, view.md, email.html, email.txt.

Usage: python -m mondayview.build --week 2026-W47 --extracted history/W47/extracted \
          --issues tests/fixtures/w47_issues.json --out history/W47 [--editorial history/W47/editorial.json]
          [--prior history/W46/summary.json] [--drop history/W47/factcheck.json]
"""
import argparse
import json
from datetime import date
from pathlib import Path

from . import blocks as blocks_mod
from . import merge, validate, week
from .merge import jsonable


def load_issue_list(path, only_set="counting"):
    items = json.loads(Path(path).read_text(encoding="utf-8"))
    return [i for i in items if i.get("set", "counting") == only_set]


def event_ref(e):
    """A stable name for an event across extraction runs: type and company."""
    return f"{e['event_type']}:{(e.get('company') or '').lower()}"


def drops_from(report, recheck=None):
    """Spec §3 step 6: an item the fact-check failed is dropped, unless the single re-check passed it.
    Returns the event refs to leave out. Block 1 failures are not dropped here: they hold the run."""
    passed_again = {c.get("event_ref") or c.get("event_id") for c in (recheck or {}).get("checks", []) if c.get("verdict") == "pass"}
    out = set()
    for c in (report or {}).get("checks", []):
        if c.get("verdict") == "fail" and str(c.get("block")) != "1":
            ref = c.get("event_ref") or c.get("event_id")
            if ref and ref not in passed_again:
                out.add(ref)
    return out


def prior_warning(prior):
    """A build without the previous week's status history counts events already reported earlier as new
    (W48: 40 early-stage rounds instead of 35). Say so."""
    if prior is None:
        return ("WARNING: no prior summary (--prior missing or file not found): events already reported in earlier "
                "weeks are counted again, so the numbers differ from a build with it.")
    return None


def tag_overrides_from(report):
    """A tech-area tag the fact-check failed is not a failed check and never drops an event: the company's
    area becomes 'other'. Returns the lower-cased company names to retag (the first report only)."""
    return {str(t.get("company") or "").strip().lower() for t in (report or {}).get("tags", [])
            if t.get("verdict") == "fail" and t.get("company")}


def apply_retag(events, names):
    """Copies of the events with tech_area 'other' for the named companies; the extraction is left as it is."""
    names = {n.lower() for n in names}
    return [dict(e, tech_area="other") if (e.get("company") or "").strip().lower() in names else e for e in events]


def run(week_id, extracted, issue_list, out=None, editorial=None, prior=None, drop_ids=(), run_date=None, weeks_of_history=0, retag=()):
    y, w = week_id.split("-W")
    monday, sunday = week.week_bounds(int(y), int(w))
    issues, failed, flags = validate.load_dir(extracted, issue_list)
    all_events = merge.merge(issues)
    events = [e for e in all_events if e["id"] not in set(drop_ids) and event_ref(e) not in set(drop_ids)]
    events = apply_retag(events, retag)
    blocks = blocks_mod.build(events, issue_list, monday, sunday, prior=prior, editorial=editorial or {},
                              run_date=run_date, weeks_of_history=weeks_of_history)
    blocks["footer"]["withheld"] = len(all_events) - len(events)
    blocks["extraction"] = {"issues": len(issue_list), "loaded": len(issues), "failed": failed, "flags": flags,
                            "prior_used": prior is not None}
    result = {"events": events, "blocks": blocks, "issues": issues, "failed": failed}
    if out:
        out = Path(out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "events.json").write_text(json.dumps(jsonable(events), indent=1, ensure_ascii=False), encoding="utf-8")
        (out / "blocks.json").write_text(json.dumps(jsonable(blocks), indent=1, ensure_ascii=False), encoding="utf-8")
    return result


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--week", required=True)
    ap.add_argument("--extracted", required=True)
    ap.add_argument("--issues", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--editorial")
    ap.add_argument("--prior")
    ap.add_argument("--drop", help="factcheck.json: failed items are left out")
    ap.add_argument("--recheck", help="factcheck_recheck.json: items the one re-check passed are kept")
    ap.add_argument("--run-date")
    ap.add_argument("--mode")
    ap.add_argument("--stamp", help="UTC timestamp for a test label, e.g. 20261126T101500Z")
    ap.add_argument("--cutoff", help="the collection cut-off this run used (UTC), stored for the next run")
    ap.add_argument("--usage", help="a JSON file with time, sub-agent and message counts per stage")
    a = ap.parse_args(argv)
    editorial = json.loads(Path(a.editorial).read_text(encoding="utf-8")) if a.editorial and Path(a.editorial).exists() else {}
    prior = json.loads(Path(a.prior).read_text()).get("status_history") if a.prior and Path(a.prior).exists() else None
    drop, retag = [], set()
    if a.drop and Path(a.drop).exists():
        recheck = json.loads(Path(a.recheck).read_text()) if a.recheck and Path(a.recheck).exists() else None
        drop = sorted(drops_from(json.loads(Path(a.drop).read_text()), recheck))
        retag = tag_overrides_from(json.loads(Path(a.drop).read_text()))
    if prior_warning(prior):
        print(prior_warning(prior))
    res = run(a.week, a.extracted, load_issue_list(a.issues), a.out, editorial, prior, drop,
              date.fromisoformat(a.run_date) if a.run_date else None, retag=retag)
    from . import config, factcheck_plan, guards, render_email
    render_email.write_all(res["blocks"], a.out)
    b = res["blocks"]
    out = Path(a.out)
    (out / "blocks.json").write_text(json.dumps(jsonable(b), indent=1, ensure_ascii=False), encoding="utf-8")
    html, text, md = (out / "email.html").read_text(), (out / "email.txt").read_text(), (out / "view.md").read_text()
    mode = a.mode or config.settings()["mode"]
    label = "W" + a.week.split("-W")[1]
    send_plan = guards.make_send_plan(mode, label, html, text, a.stamp)
    (out / "send_plan.json").write_text(json.dumps(send_plan, indent=1), encoding="utf-8")
    plan = factcheck_plan.make(b, res["events"], editorial)
    (out / "factcheck_plan.json").write_text(json.dumps(jsonable(plan), indent=1, ensure_ascii=False), encoding="utf-8")
    problems = guards.check_editorial(editorial, res["events"], computed_numbers=[
        b["block2"]["count_world"], b["block2"]["count_europe"], b["block3"]["mega_count_world"]]) if editorial else ["no editorial.json"]
    words = guards.word_count(md)
    th = config.settings()["thresholds"]
    summary = {
        "week": a.week, "mode": mode, "built_for_run_date": a.run_date,
        "cutoff_utc": a.cutoff, "issues": b["footer"]["total"], "issues_per_family": b["footer"]["per_family"],
        "extraction_failed": sorted(res["failed"]), "repairs": b["extraction"]["flags"],
        "events": len(res["events"]), "words": words, "compact_level": b.get("compact_level"),
        "html_bytes": send_plan["html_bytes"],
        "checks": {"words_in_range": th["words_min"] <= words <= th["words_max"], "html_under_limit": send_plan["html_bytes"] < th["html_max_bytes"],
                   "editorial_problems": problems, "dollar_totals": guards.find_totals(md), "trend_claims": guards.find_trend_claims(md, 0)},
        "status_history": blocks_mod.status_snapshot(res["events"], prior),
        "usage": json.loads(Path(a.usage).read_text()) if a.usage and Path(a.usage).exists() else None,
    }
    (out / "summary.json").write_text(json.dumps(jsonable(summary), indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"words {words} (trim level {b.get('compact_level')})  html {send_plan['html_bytes']} bytes  send={send_plan['send']}  "
          f"fact-check: {len(plan['checks'])} checks over {plan['reopens']} messages  editorial problems: {problems or 'none'}")
    print(f"issues {b['extraction']['loaded']}/{b['extraction']['issues']}  events {len(res['events'])}  "
          f"early {b['block2']['count_world']} (Europe {b['block2']['count_europe']})  failed {list(res['failed'])}")


if __name__ == "__main__":
    main()
