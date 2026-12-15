#!/usr/bin/env python3
"""Load FICTIONAL sample events so a fresh install renders a full calendar and run log. Dates are relative to today.
Every row is labeled [SAMPLE]; hosts, venues and links are made up (example.com). Remove them later with:
    python3 sample/seed_sample.py --clear      (marks every [SAMPLE] row skipped; history tables are append-only)

    python3 sample/seed_sample.py
"""
import os, sys
from datetime import datetime, timedelta
from pathlib import Path

os.environ.setdefault("EVENT_FINDER_ACTOR", "Event Finder (sample)")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import db  # noqa: E402

TZ = db.ET
# (days from today, start hour, end hour, title, organizer, source, format, fit, decision, status, cost, remote, why)
ROWS = [
    (1, 18.5, 20.5, "Builders Demo Night", "Example Builders Community", "luma", "demo", "high", "recommend", "discovered", "Free", 0, "Small demo room that matches stated goals."),
    (2, 12, 13.5, "Lunch-and-Learn: Shipping AI Features", "Example Product Guild", "meetup", "workshop", "high", "request", "pending", "Free", 0, "Requested through the organizer's page; host approval pending."),
    (2, 18, 21, "Hack Night", "Example Makers Club", "local_guide", "hackathon", "high", "request", "confirmed", "Free", 0, "Approved by the organizer (sample confirmation email)."),
    (3, 17.5, 19.5, "Vendor Pitch Dinner", "Example Software Vendor", "eventbrite", "dinner", "reject", "reject", "skipped", "Free", 0, "Sales-led pitch dinner, outside the stated goals."),
    (4, 9, 17, "Weekend-Style Build Day", "Example Hacker House", "luma", "hackathon", "medium", "ask_owner", "discovered", "Free", 0, "Good fit but takes a whole day; the bot asks."),
    (6, 19, 21, "Founders and Operators Roundtable", "Example Operators Network", "luma", "panel", "medium", "request", "waitlisted", "Free", 0, "Organizer put the request on the waitlist."),
    (8, 18, 20, "Online: Agents in Production", "Example Online Host", "cerebral_valley", "panel", "medium", "candidate", "discovered", "Free", 1, "Remote talk; fits topics, no travel."),
    (9, 18, 20, "Community Showcase", "Example Community Group", "meetup", "demo", "high", "recommend", "full", "Free", 0, "Listing shows it is full."),
    (10, 18.5, 20.5, "Product Builders Mixer", "Example Product Guild", "partiful", "mixer", "medium", "candidate", "access_failed", "", 0, "The page would not load; never counted as confirmed."),
    (13, 10, 16, "Large Tech Expo", "Example Expo Company", "eventbrite", "conference", "low", "pass", "discovered", "$40", 0, "Very large and beginner-focused; passed with a reason."),
    (15, 18, 20.5, "Design Systems Workshop", "Example Studio", "luma", "workshop", "high", "recommend", "discovered", "Free", 0, "Hands-on, small room."),
    (-2, 18, 20, "Neighborhood Tech Meetup (past)", "Example Neighborhood Group", "meetup", "social", "high", "request", "attended", "Free", 0, "Attended; debrief answered."),
]


def at(day, hour):
    d = datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=day, hours=hour)
    return d.isoformat()


def main():
    if "--clear" in sys.argv:
        con = db.connect()
        ids = [r[0] for r in con.execute("select id from events where title like '[SAMPLE]%' and status != 'skipped'")]
        con.close()
        for i in ids:
            db.set_status(i, "skipped", evidence="sample data cleared")
        print("cleared", len(ids)); return
    run = db.start_run("dry_run", notes="[SAMPLE] example run so the run log renders")
    n = 0
    for day, sh, eh, title, org, src, fmt, fit, dec, status, cost, remote, why in ROWS:
        slug = title.lower().replace(" ", "-").replace(":", "")[:40]
        eid, created = db.upsert_event(quiet=True, title="[SAMPLE] " + title, organizer=org, source=src,
                                       source_url="https://example.com/sample/" + slug, registration_url="https://example.com/sample/" + slug,
                                       starts_at=at(day, sh), ends_at=at(day, eh), venue=("Online" if remote else "Sample Hall, Example City"),
                                       is_remote=bool(remote), cost_text=cost or None, is_paid=(cost.startswith("$") if cost else None), format=fmt, fit=fit,
                                       decision=dec, decision_reason="Example: " + why, summary="Fictional sample event for the template.",
                                       highlighted=(dec == "recommend"))
        if created and status != "discovered":
            if status == "attended":
                db.set_status(eid, "confirmed", evidence="Example: ticket email (sample)")
            db.set_status(eid, status, evidence="Example: " + why, evidence_url=("https://example.com/sample-email" if status in ("confirmed", "pending", "waitlisted") else None))
        if created and status == "confirmed":
            db.log("email_received", "Gmail (sample) from Example Makers Club, 'You're approved': registration confirmed.", event_id=eid, evidence_url="https://example.com/sample-email")
        if status == "attended" and created:
            db.record_feedback(eid, "Great room, want more like this (sample)")
        n += created
    db.finish_run(run, {"luma": "ok", "meetup": "ok", "eventbrite": "ok", "cerebral_valley": "incomplete", "partiful": "incomplete", "email": "ok"},
                  candidates_found=len(ROWS), requested=0)
    print("sample events created:", n)


if __name__ == "__main__":
    main()
