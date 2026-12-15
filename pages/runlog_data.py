"""Page data for the run log, read-only from events.db (no template, no file writes).
build(conn) returns {asof, runs, days, totals}: one block per sweep run (newest first) with its source table, then the
activity timeline grouped by local day. push_data.py compacts and trims it."""
import json, re, collections
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import settings as CFG  # noqa: E402
ET = CFG.TZ

def dt(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(ET)
def et(s, fmt="%b %-d, %-I:%M %p"):
    return dt(s).strftime(fmt) if s else "not logged"
def clean(s, n):
    s = re.sub(r"https?://\S+", "", str(s or ""))
    s = re.sub(r"\s+", " ", s).strip(" :;,")
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"

SRC_NAMES = {"luma": "Luma", "local_guide": "Local guides", "partiful": "Partiful", "meetup": "Meetup", "ics": "iCal feeds",
             "eventbrite": "Eventbrite", "cerebral_valley": "Cerebral Valley", "aggregator": "Aggregators",
             "x": "X home feed and lists", "email": "Gmail organizer mail"}
KEYS = {"luma": ["luma"], "local_guide": ["guide"], "partiful": ["partiful"], "meetup": ["meetup"], "eventbrite": ["eventbrite"], "ics": ["ical", "ics"],
        "cerebral_valley": ["cerebral", "cv "], "aggregator": ["aggregator"], "x": ["x ("], "email": ["gmail", "email"]}

def gap_notes(notes):
    m = re.search(r"Gaps: (.*?)(?:\. Possible|\.?$)", notes or "", re.S)
    if not m:
        return []
    return [f.strip() for f in re.split(r"(?<=\)), ", m.group(1)) if f.strip()]


def build(c):
    runs = [dict(r) for r in c.execute("select * from sweep_runs order by id desc")]
    failed = collections.defaultdict(dict)
    for a in c.execute("select run_id,summary from activity_log where action in ('source_checked','source_failed') and run_id is not null"):
        mm = re.match(r"(?:Checked )?(\w+)", a["summary"])
        if mm:
            failed[a["run_id"]][mm.group(1)] = clean(a["summary"], 120)

    run_blocks = []
    for r in runs:
        src = json.loads(r["sources_checked"] or "{}")
        gaps = gap_notes(r["notes"])
        rows = []
        for k, st in src.items():
            note = ""
            for g in gaps:
                if any(g.lower().startswith(w) or (" " + w) in g.lower()[:30] for w in KEYS.get(k, [k])):
                    note = clean(g, 140)
                    break
            if not note:
                note = "Covered, no gap noted." if st == "ok" else failed.get(r["id"], {}).get(k, "No note logged.")
            rows.append(dict(name=SRC_NAMES.get(k, k), status=st, note=note))
        seen = r["candidates_found"]
        nm = re.search(r"New rows: (\d+); re-checked existing: (\d+)", r["notes"] or "")
        new = int(nm.group(1)) if nm else None
        skipped = None
        if r["finished_at"]:
            lo, hi = r["started_at"], r["finished_at"]
            q = "select count(*) from events where created_at between ? and ?"
            made = c.execute(q, (lo, hi)).fetchone()[0]
            if new is None:
                new = made
            skipped = c.execute(q + " and (decision in ('reject','pass') or status='skipped')", (lo, hi)).fetchone()[0]
        title = (r["notes"] or "").split("\n")[0]
        title = re.sub(r"^imported from [^:]{0,40}: ", "", title)
        imported = (r["notes"] or "").startswith("imported from")
        run_blocks.append(dict(id=r["id"], mode=r["mode"], started=et(r["started_at"]), finished=et(r["finished_at"]),
            seen="not logged" if seen is None else str(seen), new="not logged" if new is None else str(new),
            skipped="not logged" if skipped is None else str(skipped), requested="not logged" if r["requested"] is None else str(r["requested"]),
            summary=clean(title.split(". ")[0] + ("." if title.startswith("Dry run") else ""), 160), imported=imported, sources=rows))

    # --- timeline: one section per local day, newest first ---
    NOISE_NOTE = re.compile(r"^(Aggregator link rule|Merged duplicate)")
    LABEL = {"status_changed": "Status", "email_received": "Email", "calendar_conflict": "Conflict", "owner_feedback": "You", "asked_owner": "Asked you",
             "applied": "Applied", "waitlisted": "Waitlisted", "highlighted": "Highlight", "rejected": "Rejected", "pulled": "Pulled", "scored": "Scored",
             "source_checked": "Source", "source_failed": "Source gap", "note": "Note"}
    days = collections.OrderedDict()
    allrows = c.execute("select * from activity_log order by at desc, id desc").fetchall()
    for a in allrows:
        d = dt(a["at"]).strftime("%Y-%m-%d")
        days.setdefault(d, []).append(a)

    day_blocks = []
    for d, rows in days.items():
        cnt = collections.Counter(a["action"] for a in rows)
        bulk = sum(1 for a in rows if a["action"] == "reviewed" or (a["action"] == "note" and NOISE_NOTE.match(a["summary"])))
        parts = ["%d log entries" % len(rows)]
        for k, lab in (("pulled", "pulled"), ("status_changed", "status changes"), ("email_received", "emails"), ("owner_feedback", "feedback"),
                       ("calendar_conflict", "calendar flags"), ("source_failed", "source gaps")):
            if cnt[k]:
                parts.append("%d %s" % (cnt[k], lab))
        if bulk:
            parts.append("%d bulk updates and link fixes (not listed)" % bulk)
        items = []
        grp = collections.OrderedDict()
        for a in rows:
            if a["action"] == "reviewed" or (a["action"] == "note" and NOISE_NOTE.match(a["summary"])):
                continue
            s = a["summary"]
            if a["action"] == "status_changed":
                m = re.match(r"'(.*?)' moved from (\w+) to (\w+)(?: \((.*)\))?", s, re.S)
                if m:
                    reason = re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27}", "", m.group(4) or "")
                    key = (m.group(3), clean(reason, 70))
                    g = grp.setdefault(key, dict(at=a["at"], titles=[]))
                    g["titles"].append(m.group(1))
                    continue
            items.append((a["at"], LABEL.get(a["action"], a["action"]), clean(s, 170)))
        for (to, reason), g in grp.items():
            n = len(g["titles"])
            if n == 1:
                items.append((g["at"], "Status", clean("%s moved to %s. %s" % (g["titles"][0], to, reason), 170)))
            else:
                items.append((g["at"], "Status", clean("%d events moved to %s. %s" % (n, to, reason), 170)))
        items.sort(key=lambda x: x[0], reverse=True)
        CAP = 60
        extra = len(items) - CAP
        out = [dict(lead=et(t, "%-I:%M %p"), title=lab, detail=det) for t, lab, det in items[:CAP]]
        if extra > 0:
            out.append(dict(lead="", title="+%d older entries on this day" % extra, detail="Kept in the database activity_log."))
        day_blocks.append(dict(label=dt(rows[0]["at"]).strftime("%a %b %-d, %Y"), counts=", ".join(parts), rows=out))

    total = c.execute("select count(*) from events").fetchone()[0]
    skipped_total = c.execute("select count(*) from events where decision in ('reject','pass') or status='skipped'").fetchone()[0]
    latest = next((r for r in run_blocks if r["finished"] != "not logged"), run_blocks[0])
    data = dict(asof=datetime.now(ET).strftime("%b %-d, %Y, %-I:%M %p ") + CFG.TZ_LABEL, runs=run_blocks, days=day_blocks,
                totals=dict(seen=total, skipped=skipped_total, latest_id=latest["id"], latest_new=latest["new"], latest_seen=latest["seen"], latest_skipped=latest["skipped"]))
    return data
