"""Build stage: extracted issue files -> events.json, blocks.json, view.md, email.html, email.txt.

Usage: python -m mondayview.build --week 2026-W47 --extracted history/W47/extracted \
          --issues tests/fixtures/w47_issues.json --out history/W47 [--editorial history/W47/editorial.json]
          [--prior history/W46/summary.json] [--drop history/W47/factcheck.json]
"""
import argparse
import copy
import json
import re
from datetime import date, timedelta
from pathlib import Path

from . import blocks as blocks_mod
from . import config, merge, validate, week
from .merge import jsonable


def load_issue_list(path, only_set="counting"):
    items = json.loads(Path(path).read_text(encoding="utf-8"))
    return [i for i in items if i.get("set", "counting") == only_set]


def event_ref(e):
    """A stable name for an event across extraction runs: type and company."""
    return f"{e['event_type']}:{(e.get('company') or '').lower()}"


def _is_line_check(c):
    """A block 1 check on one of the editor's dated lines (its claim is "<date>: <text>")."""
    return str(c.get("block")) == "1" and c.get("kind") == "number" and bool(c.get("claim"))


def _is_conflict(c):
    """Guy, 15 Dec 2026: a check the fact-check marks `kind: conflict` is two sources giving different figures. It is not a
    failure: nothing is withheld for it and nothing is held. The email shows both figures (blocks.with_alts)."""
    return c.get("kind") == "conflict"


def conflicts_from(report):
    """The checks the fact-check marked as conflicts, for the run log."""
    return [c for c in (report or {}).get("checks", []) if _is_conflict(c)]


def with_claims(report, plan):
    """The fact-check report does not echo each claim; the plan the agent was given does. Copy of the report with each
    check's `claim` filled in from the plan by check id (nothing is invented when there is no plan or no such id)."""
    claims = {c.get("id"): c.get("claim") for c in (plan or {}).get("checks", [])}
    rep = copy.deepcopy(report or {})
    for c in rep.get("checks", []):
        if not c.get("claim") and claims.get(c.get("id")):
            c["claim"] = claims[c["id"]]
    return rep


def plan_path_for(out_dir, has_report, has_recheck):
    """Which plan file a build writes, so check ids from different passes never collide:
    no fact-check yet -> factcheck_plan.json (what the first check opens); after it -> factcheck_plan_recheck.json
    (what the one re-check opens); after the re-check -> none (the final build)."""
    out_dir = Path(out_dir)
    if has_recheck:
        return None
    return out_dir / ("factcheck_plan_recheck.json" if has_report else "factcheck_plan.json")


def drops_from(report, recheck=None):
    """Send policy (14 Dec 2026): a fact-check finding never holds the run. An item the fact-check failed, in any block,
    is withheld, unless the single re-check passed it. An item the re-check failed is withheld too, whatever the first
    pass said. A failed block 1 line is not an event drop: it is fixed or withheld line by line (block1_actions).
    Returns the event refs to leave out."""
    passes, fails = set(), set()
    for c in (recheck or {}).get("checks", []):
        ref = c.get("event_ref") or c.get("event_id")
        if ref and not _is_line_check(c) and not _is_conflict(c):
            if c.get("verdict") == "pass":
                passes.add(ref)
            elif c.get("verdict") == "fail":
                fails.add(ref)
    passed_again = passes - fails
    out = set(fails)
    for c in (report or {}).get("checks", []):
        if c.get("verdict") == "fail" and not _is_line_check(c) and not _is_conflict(c):
            ref = c.get("event_ref") or c.get("event_id")
            if ref and ref not in passed_again:
                out.add(ref)
    return out


def _claim(f):
    return f"{f.get('date')}: {f.get('text')}"


def _norm(t):
    return re.sub(r"\s+", " ", (t or "")).strip().casefold()


_FIX = re.compile(r"^\s*(\d{4}-\d{2}-\d{2})\s*(?:\([^)]*\))?\s*(?::\s*(.*))?$", re.S)


def block1_actions(report, recheck, editorial, monday, run_date=None):
    """Per-line handling of the fact-check on block 1. A failed line whose fix is only a new date inside the report
    window (the words unchanged) gets that date. Any other failed line, and any line the re-check fails, is withheld.
    -> {"dates": {claim: new_date}, "drop": [claim, ...]}"""
    facts = ((editorial or {}).get("block1") or {}).get("facts", [])
    by_claim = {_claim(f): f for f in facts}
    passed = {c.get("claim") for c in (recheck or {}).get("checks", []) if _is_line_check(c) and c.get("verdict") == "pass"}
    lo, hi = monday - timedelta(days=7), (run_date or monday + timedelta(days=7))
    dates, drop = {}, set()
    for c in (report or {}).get("checks", []):
        if not (_is_line_check(c) and c.get("verdict") == "fail") or c["claim"] in passed:
            continue
        f = by_claim.get(c["claim"])
        m = _FIX.match(c.get("fix") or "")
        if f and m and (m.group(2) is None or _norm(m.group(2)) == _norm(f.get("text"))):
            try:
                d = date.fromisoformat(m.group(1))
            except ValueError:
                d = None
            if d and lo <= d <= hi and m.group(1) != f.get("date"):
                dates[c["claim"]] = m.group(1)
                continue
        drop.add(c["claim"])
    for c in (recheck or {}).get("checks", []):
        if _is_line_check(c) and c.get("verdict") == "fail":
            drop.add(c["claim"])
    return {"dates": dates, "drop": sorted(drop)}


def apply_block1_actions(editorial, actions):
    """Copy of the editorial with the date fixes applied and the withheld block 1 lines removed.
    -> (editorial, {"fixed": [...], "dropped": [...]}); the input is not changed."""
    ed = copy.deepcopy(editorial or {})
    log = {"fixed": [], "dropped": []}
    b1 = ed.get("block1")
    if not b1 or not actions:
        return ed, log
    keep = []
    for f in b1.get("facts", []):
        c = _claim(f)
        if c in actions["drop"]:
            log["dropped"].append(c)
            continue
        if c in actions["dates"]:
            f["date"] = actions["dates"][c]
            log["fixed"].append({"claim": c, "date": f["date"]})
            if _claim(f) in actions["drop"]:
                log["dropped"].append(_claim(f))
                continue
        keep.append(f)
    b1["facts"] = keep
    return ed, log


def _word(text, name):
    return bool(name) and len(name) >= 3 and re.search(r"(?<![\w])" + re.escape(name.casefold()) + r"(?![\w])", (text or "").casefold())


def _area_chunks(area):
    label = (config.taxonomy().get(area) or {}).get("label") or ""
    label = re.sub(r"\([^)]*\)", "", label)
    return [c.strip().casefold() for c in re.split(r"\band\b|,", label) if len(c.strip()) >= 4]


def guard_editorial(editorial, all_events, kept_events):
    """The headline and the editor's lines never name a withheld item. A headline that names a withheld company, or an
    area whose rounds were all withheld, is cleared (the build then writes a safe one from computed facts); notes,
    descriptions and block 1 lines that name a withheld company are dropped. -> (editorial, log)"""
    ed = copy.deepcopy(editorial or {})
    log = {"headline_regenerated": False, "dropped_notes": []}
    kept_ids = {e["id"] for e in kept_events}
    withheld = [e for e in all_events if e["id"] not in kept_ids]
    if not withheld:
        return ed, log
    names = set()
    for e in withheld:
        names.add((e.get("company") or "").casefold())
        names.update(a.casefold() for a in (e.get("aliases") or []))
    names.discard("")
    hits = lambda text: any(_word(text, n) for n in names)
    if ed.get("headline") and hits(ed["headline"]):
        ed["headline"] = ""
        log["headline_regenerated"] = True
    b1 = ed.get("block1")
    if b1 and (b1.get("company") or "").casefold() in names:
        ed.pop("block1")                                 # its quotes belong to a withheld event
        b1 = None
    if b1:
        b1["facts"] = [f for f in b1.get("facts", []) if not hits(f.get("text"))]
        for k in ("title", "for_us"):
            if hits(b1.get(k)):
                b1[k] = None
    for key in ("block4_notes", "fund_notes"):
        for name in list((ed.get(key) or {})):
            if name.casefold() in names or hits((ed[key][name] or {}).get("text")):
                ed[key].pop(name)
                log["dropped_notes"].append(f"{key}:{name}")
    for name in list((ed.get("descriptions") or {})):
        if name.casefold() in names or hits(ed["descriptions"][name]):
            ed["descriptions"].pop(name)
            log["dropped_notes"].append(f"descriptions:{name}")
    return ed, log


_COVERAGE = re.compile(r"\b(?:most[\s-]+(?:widely[\s-]+)?(?:carried|covered|reported|cited|discussed|talked[\s-]+about)"
                       r"|(?:widest|broadest|most)[\s-]+coverage)\b", re.I)


def guard_coverage(editorial, all_events):
    """A coverage claim ("the most widely carried ...") stays only if the line names the event that more newsletters
    carried than any other. Otherwise the line is removed (a headline is then written by Python); the send goes on.
    -> (editorial, names of the removed lines)"""
    ed = copy.deepcopy(editorial or {})
    ranked = sorted(all_events, key=lambda e: -e["n_families"])
    top = None
    if ranked and (len(ranked) == 1 or ranked[0]["n_families"] > ranked[1]["n_families"]):
        top = [n for n in [ranked[0].get("company"), *(ranked[0].get("aliases") or [])] if n]
    bad = lambda text: bool(_COVERAGE.search(text or "")) and not any(_word(text, n.casefold()) for n in top or [])
    dropped = []
    if bad(ed.get("headline")):
        ed["headline"] = ""
        dropped.append("headline")
    b1 = ed.get("block1") or {}
    for k in ("title", "for_us"):
        if bad(b1.get(k)):
            b1[k] = None
            dropped.append(f"block1.{k}")
    if "facts" in b1:
        kept = [f for f in b1["facts"] if not bad(f.get("text"))]
        dropped += ["block1.facts"] * (len(b1["facts"]) - len(kept))
        b1["facts"] = kept
    for key in ("block4_notes", "fund_notes", "descriptions"):
        for name, v in list((ed.get(key) or {}).items()):
            if bad(v.get("text") if isinstance(v, dict) else v):
                ed[key].pop(name)
                dropped.append(f"{key}:{name}")
    if bad((ed.get("block5") or {}).get("text")):
        ed["block5"] = None
        dropped.append("block5")
    return ed, dropped


def headline_names_stale_area(headline, all_events, kept_events, blocks):
    """True if the headline names an area that had a withheld event and no longer appears in Europe's early-stage
    area table (the headline's area claim reads from that table)."""
    kept_ids = {e["id"] for e in kept_events}
    withheld_areas = {e.get("tech_area") for e in all_events if e["id"] not in kept_ids and e.get("tech_area")}
    in_table = {r["area"] for r in blocks["block2"]["area_table"] if r["rounds"]}
    return any(_word(headline, c) for a in withheld_areas - in_table for c in _area_chunks(a))


def fallback_headline(blocks):
    """A headline written by Python from computed facts only: the block 1 story and the early-stage counts."""
    b2 = blocks["block2"]
    n = b2["count_world"]
    tail = f"{n} early-stage round{' was' if n == 1 else 's were'} reported, {b2['count_europe']} in Europe."
    b1 = blocks.get("block1")
    if b1 and b1.get("title"):
        return f"{b1['title'].rstrip('.')}, and {tail}"
    if b1 and b1.get("company"):
        return f"{b1['company']} leads section 1, and {tail}"
    return tail[0].upper() + tail[1:]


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


def run(week_id, extracted, issue_list, out=None, editorial=None, prior=None, drop_ids=(), run_date=None, weeks_of_history=0, retag=(),
        block1_acts=None):
    y, w = week_id.split("-W")
    monday, sunday = week.week_bounds(int(y), int(w))
    issues, failed, flags = validate.load_dir(extracted, issue_list)
    all_events = merge.merge(issues)
    events = [e for e in all_events if e["id"] not in set(drop_ids) and event_ref(e) not in set(drop_ids)]
    events = apply_retag(events, retag)
    editorial, log1 = apply_block1_actions(editorial or {}, block1_acts)
    editorial, log2 = guard_editorial(editorial, all_events, events)
    editorial, unsupported = guard_coverage(editorial, all_events)
    if "headline" in unsupported:
        log2["headline_regenerated"] = True
    blocks = blocks_mod.build(events, issue_list, monday, sunday, prior=prior, editorial=editorial,
                              run_date=run_date, weeks_of_history=weeks_of_history)
    if editorial.get("headline") and headline_names_stale_area(editorial["headline"], all_events, events, blocks):
        log2["headline_regenerated"] = True
    if log2["headline_regenerated"]:
        editorial["headline"] = blocks["headline"] = fallback_headline(blocks)
    kept_ids = {e["id"] for e in events}
    policy = {"withheld_events": sorted(f"{e['event_type']}:{e.get('company')}" for e in all_events if e["id"] not in kept_ids),
              "block1_lines_fixed": log1["fixed"], "block1_lines_withheld": log1["dropped"],
              "headline_regenerated": log2["headline_regenerated"], "editor_notes_dropped": log2["dropped_notes"],
              "coverage_claims_removed": unsupported}
    blocks["footer"]["withheld"] = len(all_events) - len(events) + len(log1["dropped"])
    blocks["extraction"] = {"issues": len(issue_list), "loaded": len(issues), "failed": failed, "flags": flags,
                            "prior_used": prior is not None}
    result = {"events": events, "blocks": blocks, "issues": issues, "failed": failed, "editorial": editorial, "policy": policy}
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
    drop, retag, acts, conflicts = [], set(), None, []
    y, w = a.week.split("-W")
    monday = week.week_bounds(int(y), int(w))[0]
    run_date = date.fromisoformat(a.run_date) if a.run_date else None
    out_dir = Path(a.out)
    has_report = bool(a.drop and Path(a.drop).exists())
    has_recheck = bool(a.recheck and Path(a.recheck).exists())
    load = lambda pth: json.loads(Path(pth).read_text()) if Path(pth).exists() else None
    if has_report:
        report = with_claims(json.loads(Path(a.drop).read_text()), load(out_dir / "factcheck_plan.json"))
        recheck = with_claims(json.loads(Path(a.recheck).read_text()), load(out_dir / "factcheck_plan_recheck.json")) if has_recheck else None
        drop = sorted(drops_from(report, recheck))
        retag = tag_overrides_from(report)
        acts = block1_actions(report, recheck, editorial, monday, run_date)
        conflicts = [{"id": c.get("id"), "block": c.get("block"), "item": c.get("item"), "problem": c.get("problem")}
                     for c in conflicts_from(report) + conflicts_from(recheck)]
    if prior_warning(prior):
        print(prior_warning(prior))
    res = run(a.week, a.extracted, load_issue_list(a.issues), a.out, editorial, prior, drop, run_date, retag=retag, block1_acts=acts)
    editorial = res["editorial"]                       # the editor's words after the send policy: fixed lines, withheld lines, safe headline
    from . import factcheck_plan, guards, render_email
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
    plan_file = plan_path_for(out, has_report, has_recheck)
    if plan_file:
        plan_file.write_text(json.dumps(jsonable(plan), indent=1, ensure_ascii=False), encoding="utf-8")
    problems = guards.check_editorial(editorial, res["events"], computed_numbers=[
        b["block2"]["count_world"], b["block2"]["count_europe"], b["block3"]["mega_count_world"]]) if editorial else ["no editorial.json"]
    problems += [f"{where}: coverage claim the newsletter counts do not support (removed)"
                 for where in res["policy"]["coverage_claims_removed"]]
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
        "factcheck_policy": {**res["policy"], "conflicts_noted": conflicts},
        "status_history": blocks_mod.status_snapshot(res["events"], prior),
        "usage": json.loads(Path(a.usage).read_text()) if a.usage and Path(a.usage).exists() else None,
    }
    (out / "summary.json").write_text(json.dumps(jsonable(summary), indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"words {words} (trim level {b.get('compact_level')})  html {send_plan['html_bytes']} bytes  send={send_plan['send']}  "
          f"fact-check: {len(plan['checks'])} checks over {plan['reopens']} messages  editorial problems: {problems or 'none'}")
    pol = res["policy"]
    if any(pol.values()):
        print(f"send policy: withheld {pol['withheld_events'] or 'none'}; block 1 lines fixed {len(pol['block1_lines_fixed'])}, withheld "
              f"{len(pol['block1_lines_withheld'])}; headline regenerated {pol['headline_regenerated']}; editor notes dropped {pol['editor_notes_dropped'] or 'none'}")
    if conflicts:
        print("conflicts noted: " + "; ".join(f"{c['item']} (block {c['block']}): {c['problem']}" for c in conflicts))
    print(f"issues {b['extraction']['loaded']}/{b['extraction']['issues']}  events {len(res['events'])}  "
          f"early {b['block2']['count_world']} (Europe {b['block2']['count_europe']})  failed {list(res['failed'])}")


if __name__ == "__main__":
    main()
