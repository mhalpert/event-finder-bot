#!/usr/bin/env python3
"""Apply the owner's calendar-Page button presses (rows from the owner's own Overrides Google Sheet) to the events DB, through db.py only.

Sheet: the id in config/settings.json overrides_sheet_id, tab Overrides, A:F (created at setup; see grok-bot-export/CLONE.md)
Columns: ts | event_id | title | event_date | choice | status_at_press   (event_id: full id or its first 8 characters)

Usage:
  python3 apply_overrides.py '[["ts","event_id","title","date","go","discovered"], ...]'   # rows as lists or dicts
  echo '<json>' | python3 apply_overrides.py
  Options: --db PATH (use a copy of the DB, for tests)   --state PATH   --dry (print only, change nothing)
A header row, or any row with choice="test", is ignored. Rows already applied (key = ts + event_id) are skipped.

Mode comes from the DB: db.get_mode("seat_requests") (bot_mode table). dry_run (default):
  go             -> log note, record_feedback "override: Let's go", decision='request', next_action 'queued for go live'.
                    Status is NOT changed (nothing is registered in dry run). Prints QUEUED_FOR_GO_LIVE.
  not_interested -> log note, record_feedback "override: Not interested", decision='pass', status 'skipped' unless the
                    event is pending/waitlisted/confirmed. In that case status stays (the registration is real) and the
                    script prints NEEDS_CANCEL. It never cancels anything.
seat_requests = live: go also prints REGISTER_NOW (the sweep/bot does the registration through the organizer's flow; this script
never registers anything).
"""
import json, os, sys, sqlite3
from pathlib import Path
os.environ.setdefault("EVENT_FINDER_ACTOR", "Event Finder")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import db  # noqa: E402

STATE_DEFAULT = HERE / "overrides_applied.json"
REGISTERED = set(db.bot_rule("src.protected_statuses", ["pending", "waitlisted", "confirmed", "attended"])) - {"attended"}
COLS = ["ts", "event_id", "title", "event_date", "choice", "status_at_press"]


def current_mode() -> str:
    """'live' or 'dry_run' for seat requests, from the bot_mode table (no more go_live.json)."""
    return db.get_mode("seat_requests")


def norm(row):
    if isinstance(row, dict):
        return {k: str(row.get(k, "") or "") for k in COLS}
    row = list(row) + [""] * (len(COLS) - len(row))
    return {k: str(v if v is not None else "") for k, v in zip(COLS, row)}


def main(argv):
    args = list(argv)
    def opt(name):
        if name in args:
            i = args.index(name); v = args[i + 1]; del args[i:i + 2]; return v
    dbp, sp = opt("--db"), opt("--state")
    dry = "--dry" in args
    if dry: args.remove("--dry")
    if dbp: db.DB_PATH = Path(dbp)
    state_path = Path(sp) if sp else STATE_DEFAULT
    raw = args[0] if args else sys.stdin.read()
    rows = json.loads(raw)
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    mode = current_mode()
    print(f"MODE {mode}")
    done = skipped = 0
    for row in rows:
        r = norm(row)
        if r["ts"] == "ts" or r["choice"] == "test" or not r["event_id"]:
            skipped += 1; continue
        key = r["ts"] + "|" + r["event_id"]
        if key in state:
            print(f"SKIP already applied {key}"); skipped += 1; continue
        if r["choice"] not in ("go", "not_interested"):
            print(f"SKIP unknown choice {r['choice']!r} for {r['event_id']}"); skipped += 1; continue
        con = db.connect()
        # The Pages send the first 8 characters of the id (smaller data slots); a full id still works.
        found = con.execute("SELECT * FROM events WHERE id = ? OR (length(?) < 36 AND id LIKE ? || '%')", (r["event_id"], r["event_id"], r["event_id"])).fetchall()
        con.close()
        if len(found) > 1:
            print(f"ERROR id prefix {r['event_id']} matches {len(found)} events ({r['title']}); not applied"); continue
        ev = found[0] if found else None
        if ev is None:
            print(f"ERROR no event {r['event_id']} ({r['title']})"); continue
        if dry:
            print(f"DRY would apply {r['choice']} to {ev['title']} (status {ev['status']})"); continue
        eid, title, status = ev["id"], ev["title"], ev["status"]
        # decision change goes through upsert_event on the same dedupe key; refuse if it would not hit the same row
        same = db.dedupe_key(ev["organizer"], ev["starts_at"], ev["title"]) == ev["dedupe_key"]
        if r["choice"] == "go":
            db.log("note", f"Owner pressed Let's go on '{title}' ({r['event_date']}, status {status}). Mode: {mode}.", event_id=eid)
            db.record_feedback(eid, "override: Let's go")
            if same:
                db.upsert_event(title=ev["title"], organizer=ev["organizer"], starts_at=ev["starts_at"], decision="request",
                                decision_reason="Owner override: Let's go", next_action="Owner override: Let's go. Queued for go live; register through the organizer then.")
            if mode == "live":
                print(f"REGISTER_NOW {title} | {r['event_date']} | status {status} | {ev['registration_url'] or ev['source_url'] or ''}")
            else:
                print(f"QUEUED_FOR_GO_LIVE {title} | {r['event_date']} | status {status}")
        else:
            db.log("note", f"Owner pressed Not interested on '{title}' ({r['event_date']}, status {status}). Mode: {mode}.", event_id=eid)
            db.record_feedback(eid, "override: Not interested")
            if same:
                db.upsert_event(title=ev["title"], organizer=ev["organizer"], starts_at=ev["starts_at"], decision="pass",
                                decision_reason="Owner override: Not interested", next_action="Owner override: Not interested. Do not suggest again.")
            if status in REGISTERED:
                db.log("asked_owner", f"'{title}' is {status} but the owner is not interested. Needs cancel through the organizer (not done).", event_id=eid)
                print(f"NEEDS_CANCEL {title} | {r['event_date']} | status {status} | {ev['registration_url'] or ev['source_url'] or ''}")
            else:
                db.set_status(eid, "skipped", evidence="Owner override: Not interested")
        state[key] = {"applied_at": db.now(), "choice": r["choice"], "mode": mode}
        state_path.write_text(json.dumps(state, indent=1))
        done += 1
    print(f"APPLIED {done} SKIPPED {skipped}")


if __name__ == "__main__":
    main(sys.argv[1:])
