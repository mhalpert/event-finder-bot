#!/usr/bin/env python3
"""Find and merge duplicate event rows. Run at the end of every sweep:  python3 dedupe.py [--apply] [--upcoming] [--json]
Clear duplicates (same local date, very similar title, compatible organizer and time) are merged with db.merge_events
when --apply is given; anything less certain is printed as AMBIGUOUS for the owner/the bot to judge."""
import json, os, re, sys
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
os.environ.setdefault("EVENT_FINDER_ACTOR", "Event Finder")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import db

import settings as CFG  # noqa: E402
STOP = set("the a an of and x at to for in on with w by meetup event edition".split()) | CFG.TOPIC_STOPWORDS
STATUS_RANK = db.STATUS_RANK
sys.path.insert(0, str(ROOT / 'sweep' / 'sources'))
from aggregator import is_aggregator as _is_agg  # noqa: E402


def toks(s):
    return set(t for t in re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).split() if t not in STOP)


def norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (s or "").lower())).strip()


def org_ok(a, b):
    a, b = norm(a), norm(b)
    if not a or not b:
        return True
    return a == b or a in b or b in a or SequenceMatcher(None, a, b).ratio() >= 0.7


def sim(a, b):
    ta, tb = toks(a["title"]), toks(b["title"])
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    return max(inter / len(ta | tb), (inter / min(len(ta), len(tb))) * 0.9 if inter >= 2 else 0,
               SequenceMatcher(None, norm(a["title"]), norm(b["title"])).ratio())


def strict_sim(a, b):
    """Stricter score used to decide a merge is clear: Jaccard, character ratio, or one title containing the other."""
    na, nb = norm(a["title"]), norm(b["title"])
    ta, tb = toks(a["title"]), toks(b["title"])
    jac = len(ta & tb) / len(ta | tb) if ta and tb else 0
    contain = 0.9 if (len(na) >= 12 and len(nb) >= 12 and (na in nb or nb in na)) else 0
    return max(jac, SequenceMatcher(None, na, nb).ratio(), contain)


def minutes_apart(a, b):
    if a["starts_at_is_date_only"] or b["starts_at_is_date_only"]:
        return 0
    f = "%Y-%m-%dT%H:%M:%SZ"
    return abs((datetime.strptime(a["starts_at"], f) - datetime.strptime(b["starts_at"], f)).total_seconds()) / 60


def score_keep(r):
    # keep the row with the strongest status, then most curation (feedback, emails), then a real organizer link, then oldest
    return (STATUS_RANK.get(r["status"], 0), bool(r["owner_feedback"]), r["n_email"], r["n_hist"],
            bool(r["registration_url"] and not _is_agg(r["registration_url"])), bool(r["organizer"]), -len(r["created_at"] or ""), r["created_at"] and -ord(r["created_at"][-3]))


def candidates():
    con = db.connect()
    rows = [dict(r) for r in con.execute(
        "SELECT e.*, (SELECT count(*) FROM activity_log a WHERE a.event_id=e.id AND a.action='email_received') n_email, "
        "(SELECT count(*) FROM status_history h WHERE h.event_id=e.id) n_hist FROM events e "
        "WHERE e.merged_into IS NULL AND e.starts_at IS NOT NULL")]
    con.close()
    by_day = {}
    for r in rows:
        by_day.setdefault(db.et_date(r["starts_at"]), []).append(r)
    out = []
    for day, rs in by_day.items():
        for i in range(len(rs)):
            for j in range(i + 1, len(rs)):
                a, b = rs[i], rs[j]
                s = sim(a, b)
                same_url = bool(a["registration_url"]) and a["registration_url"] == b["registration_url"] and not _is_agg(a["registration_url"])
                if s < 0.55 and not same_url:
                    continue
                gap = minutes_apart(a, b)
                ss = strict_sim(a, b)
                clear = org_ok(a["organizer"], b["organizer"]) and gap <= 90 and (ss >= 0.8 or (same_url and ss >= 0.6))
                both_held = STATUS_RANK.get(a["status"], 0) >= 6 and STATUS_RANK.get(b["status"], 0) >= 6 and a["status"] != b["status"]
                keep, drop = (a, b) if score_keep(a) >= score_keep(b) else (b, a)
                out.append(dict(day=day, sim=round(s, 2), strict=round(ss, 2), gap_min=int(gap), same_url=same_url, clear=clear and not both_held,
                                keep=keep["id"], drop=drop["id"], keep_title=keep["title"], drop_title=drop["title"],
                                keep_org=keep["organizer"], drop_org=drop["organizer"], keep_status=keep["status"], drop_status=drop["status"]))
    return sorted(out, key=lambda x: (x["day"], -x["sim"]))


def run(apply=False):
    done, amb, merged = [], [], set()
    for c in candidates():
        if c["clear"] and c["keep"] not in merged and c["drop"] not in merged:
            if apply:
                db.merge_events(c["keep"], c["drop"], f"duplicate: same day {c['day']}, title similarity {c['sim']}" + (", same registration link" if c["same_url"] else ""))
            merged.add(c["drop"]); done.append(c)
        elif c["drop"] not in merged:
            amb.append(c)
    return done, amb


if __name__ == "__main__":
    apply = "--apply" in sys.argv
    done, amb = run(apply)
    if "--upcoming" in sys.argv:   # only list unclear pairs for events from today on (what the sweep reports)
        today = datetime.now(db.ET).strftime("%Y-%m-%d")
        amb = [a for a in amb if a["day"] >= today]
    if "--json" in sys.argv:
        print(json.dumps(dict(merged=done, ambiguous=amb), indent=1)); sys.exit()
    for c in done:
        print(("MERGED " if apply else "WOULD MERGE ") + f"{c['day']} sim {c['strict']} | keep '{c['keep_title']}' [{c['keep_org']}, {c['keep_status']}] <- '{c['drop_title']}' [{c['drop_org']}, {c['drop_status']}]")
    for c in amb:
        print(f"AMBIGUOUS {c['day']} sim {c['sim']}/{c['strict']} gap {c['gap_min']}m | '{c['keep_title']}' [{c['keep_org']}, {c['keep_status']}] ? '{c['drop_title']}' [{c['drop_org']}, {c['drop_status']}]")
    print(f"{'merged' if apply else 'would merge'} {len(done)}, ambiguous {len(amb)}")
