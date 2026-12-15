#!/usr/bin/env python3
"""Re-check events still marked "details unverified (aggregator only)": follow each to the organizer's page again with
aggregator.resolve_event. Verified -> store the organizer link and details. 404/410 -> dead-link rule (skipped, unless protected).
Anything else stays marked. Usage: python3 recheck_aggregator.py [--dry] [--upcoming]"""
import os, re, sys
from pathlib import Path
os.environ.setdefault("EVENT_FINDER_ACTOR", "Event Finder")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent)); sys.path.insert(0, str(HERE / "sources"))
import db
import aggregator as AG

PROTECTED = tuple(db.bot_rule("src.protected_statuses", ["pending", "waitlisted", "confirmed", "attended"]))
DRY = "--dry" in sys.argv
UPCOMING = "--upcoming" in sys.argv


def main():
    con = db.connect()
    q = ("SELECT * FROM events WHERE merged_into IS NULL AND (COALESCE(decision_reason,'') || COALESCE(internal_notes,'')) LIKE ?"
         + (" AND starts_at >= strftime('%Y-%m-%dT%H:%M:%SZ','now')" if UPCOMING else "") + " ORDER BY starts_at")
    rows = [dict(r) for r in con.execute(q, ("%" + AG.UNVERIFIED_NOTE + "%",))]
    con.close()
    today = db.now()[:10]
    res = {"verified": [], "dead": [], "still": [], "protected_dead": []}
    for r in rows:
        url = next((u for u in (r["registration_url"], r["source_url"]) if u and AG.is_aggregator(u)), None)
        if not url:
            res["still"].append((r, "no aggregator link stored")); continue
        x = AG.resolve_event(url)
        if x.get("dead"):
            if r["status"] in PROTECTED:
                res["protected_dead"].append((r, x.get("dead_status")))
                if not DRY:
                    db.log("reviewed", f"'{r['title']}': {AG.DEAD_REASON} (HTTP {x.get('dead_status')}), but status is {r['status']}; left for the owner.", event_id=r["id"])
                continue
            res["dead"].append((r, x.get("dead_status")))
            if not DRY:
                why = (r["decision_reason"] or "")
                if AG.DEAD_REASON not in why:
                    why = (why + f" [{AG.DEAD_REASON} (HTTP {x.get('dead_status')}), recheck {today}]").strip()
                db.update_event(r["id"], decision=r["decision"] if r["decision"] in ("pass", "reject") else "pass", decision_reason=why, last_checked_at=db.now())
                db.set_status(r["id"], "skipped", evidence=f"{AG.DEAD_REASON} (HTTP {x.get('dead_status')})", evidence_url=url)
            continue
        if x.get("verified") and x.get("real_url"):
            res["verified"].append((r, x["real_url"]))
            if DRY:
                continue
            why = re.sub(r"\s*\[" + re.escape(AG.UNVERIFIED_NOTE) + r"[^\]]*\]", "", r["decision_reason"] or "").strip()
            why = (why + f" [Link/details from organizer page ({x.get('source_kind', 'organizer')}), recheck {today}]").strip()
            venue = x.get("address") or x.get("venue")
            fields = dict(registration_url=x["real_url"], source_url=x["real_url"], decision_reason=why, last_checked_at=db.now())
            if venue: fields["venue"] = venue[:200]
            if x.get("cost_text"): fields["cost_text"] = x["cost_text"]
            if x.get("is_paid") is not None: fields["is_paid"] = x["is_paid"]
            if x.get("organizer") and not r["organizer"]: fields["organizer"] = x["organizer"][:90]
            if x.get("end_iso"): fields["ends_at"] = x["end_iso"]
            if x.get("start_iso") and x.get("parsed_by") in ("luma_next_data", "json_ld"):
                fields["starts_at"] = x["start_iso"]
            notes = re.sub(re.escape(AG.UNVERIFIED_NOTE), "verified on organizer page " + today, r["internal_notes"] or "")
            if notes != (r["internal_notes"] or ""): fields["internal_notes"] = notes
            try:
                db.update_event(r["id"], **fields)
            except ValueError as e:   # new date/organizer collides with an existing row: that row is the same event
                fields.pop("starts_at", None); fields.pop("organizer", None); fields.pop("ends_at", None)
                db.update_event(r["id"], **fields)
                print("note: kept old date/organizer for", r["title"], "-", e)
            continue
        res["still"].append((r, x.get("reason") or "unresolved"))
        if not DRY:
            db.update_event(r["id"], quiet=True, last_checked_at=db.now())
    for k, v in res.items():
        print(f"== {k}: {len(v)}")
        for r, extra in v:
            print(f"  {(r['starts_at'] or 'undated')[:10]} {r['status']:10} {r['title'][:60]} | {str(extra)[:110]}")
    return res


if __name__ == "__main__":
    main()
