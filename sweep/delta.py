#!/usr/bin/env python3
"""Step 3: the diff. Compare this sweep's candidates with events.db and write ONLY what is new or changed for the model to judge.

  python3 sweep/delta.py [--no-resolve] [--limit-resolve 60]

Reads  sweep/data/cand_auto.json (normalize.py), cand_extra.json (the model's own finds, optional), source_status.json.
Writes sweep/data/delta.json          new = new events the rules rate recommend/request/ask_owner, changed = live rows whose date or time moved, dead = dead-link finds
       sweep/data/delta_skipped.json  new events the rules already settled: pass/reject, or low 'candidate' (one line each; run_sweep.py logs them, the model need not read them)
READ-ONLY: the database is opened through match.py's read connection; nothing is written to the DB. Aggregator rows that are new are followed to the
organizer's page (aggregator.resolve_candidate) so the model sees the real venue, time, link, and the dead-link rule is applied.
Deterministic steps here: cross-feed dedupe (same event in Luma + an aggregator + Cerebral Valley collapses to one), match to existing rows
(match.find), scoring (judge.first_pass = reject patterns + score.py + bot_rules). The model only reads delta.json.
"""
import argparse, json, os, re, sqlite3, sys
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("EVENT_FINDER_ACTOR", "Event Finder")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent)); sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE / "sources"))
import db as D     # noqa: E402
import match as M  # noqa: E402
import judge as J  # noqa: E402

DATA = HERE / "data"
PRIORITY = ["luma", "eventbrite", "meetup", "ics", "partiful", "direct", "x", "email", "cerebral_valley", "local_guide", "aggregator"]
PROTECTED = set(D.bot_rule("src.protected_statuses", ["pending", "waitlisted", "confirmed", "attended"]))
LIVE_DECISIONS = {"recommend", "request", "candidate", "ask_owner"}
NOW_ET = datetime.now(timezone.utc).astimezone(D.ET)


def sim(a, b):
    ta, tb = M.toks(a), M.toks(b)
    if not ta or not tb: return 0
    inter = len(ta & tb)
    return max(inter / len(ta | tb), (inter / min(len(ta), len(tb))) * 0.9 if inter >= 2 else 0)


def norm_url(u):
    return re.sub(r"[?#].*$", "", (u or "").lower().replace("https://", "").replace("http://", "").replace("www.", "")).rstrip("/")


def pool_dedupe(cands):
    """Same event from several feeds -> one candidate (best source wins; the others are listed in also_in)."""
    order = sorted(cands, key=lambda c: PRIORITY.index(c["src"]) if c["src"] in PRIORITY else 99)
    kept = []
    for c in order:
        d = M.etdate(c["iso"])
        for k in kept:
            if abs((M.etdate(k["iso"]) - d).days) > 0: continue
            if (norm_url(c["url"]) and norm_url(c["url"]) == norm_url(k["url"])) or sim(c["title"], k["title"]) >= 0.6:
                k.setdefault("also_in", []).append(c["src"])
                if c.get("feed") in J.PICKED_FEEDS: k["feed"] = c["feed"]   # keep "from a calendar the owner picked"
                for f in ("venue", "organizer", "cost"):   # fill gaps from the duplicate
                    if not k.get(f) and c.get(f): k[f] = c[f]
                break
        else:
            kept.append(dict(c))
    return kept, len(cands) - len(kept)


def row_state(eid):
    con = sqlite3.connect("file:%s?mode=ro" % D.DB_PATH, uri=True); con.row_factory = sqlite3.Row
    r = con.execute("select id,title,starts_at,starts_at_is_date_only,venue,status,decision,source_url,registration_url from events where id=?", (eid,)).fetchone()
    con.close()
    return r


def changes_for(c, row):
    """Material changes only: the event moved. (Venue/cost fills are applied by run_sweep.py without the model.)"""
    if c["src"] in ("aggregator", "local_guide") and not c.get("agg_url"): return {}   # aggregator listing times are not authoritative; the organizer page wins
    st = row_state(row["id"])
    if st is None or st["status"] == "skipped" and st["decision"] in ("reject", "pass"): return {}
    out = {}
    cd = M.etdate(c["iso"])
    rd = M.etdate(st["starts_at"])
    if cd != rd:
        out["date"] = [rd.isoformat(), cd.isoformat()]
    elif len(c["iso"]) > 10 and not st["starts_at_is_date_only"]:
        a = datetime.fromisoformat(c["iso"].replace("Z", "+00:00"))
        if a.tzinfo is None: a = a.replace(tzinfo=D.ET)
        b = datetime.fromisoformat(st["starts_at"].replace("Z", "+00:00"))
        if abs((a - b).total_seconds()) >= 1800:
            out["time"] = [b.astimezone(D.ET).strftime("%H:%M"), a.astimezone(D.ET).strftime("%H:%M")]
    if out and not (st["status"] in PROTECTED or st["decision"] in LIVE_DECISIONS): return {}   # a moved rejected event is not worth a look
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--no-resolve", action="store_true"); ap.add_argument("--limit-resolve", type=int, default=60)
    a = ap.parse_args()
    status = json.loads((DATA / "source_status.json").read_text()) if (DATA / "source_status.json").exists() else {}
    pool, dups = pool_dedupe(M.cand)
    new, changed, skipped, dead, unchanged, resolved = [], [], [], [], 0, 0
    import aggregator as GG
    for c in pool:
        row = M.find(c)
        if row is None and GG.is_aggregator(c.get("url")) and not a.no_resolve and resolved < a.limit_resolve:
            resolved += 1
            note = GG.resolve_candidate(c)
            c["agg_note"] = note
            # the real organizer page may be a row we already track under its real URL
            con = sqlite3.connect("file:%s?mode=ro" % D.DB_PATH, uri=True); con.row_factory = sqlite3.Row
            dup = con.execute("select id from events where source_url=? or registration_url=?", (c["url"], c["url"])).fetchone(); con.close()
            if dup: row = {"id": dup["id"]}
            else: row = M.find(c)
        if row is not None:
            ch = changes_for(c, row)
            if ch:
                st = row_state(row["id"])
                changed.append(dict(event_id=row["id"], title=st["title"], status=st["status"], protected=st["status"] in PROTECTED, changes=ch, url=c["url"], src=c["src"]))
            else:
                unchanged += 1
            continue
        fit, dec, fmt, why = J.first_pass(c, NOW_ET)
        if c.get("likely_dead"):
            dead.append(dict(title=c["title"], iso=c["iso"], url=c.get("agg_url") or c["url"], why=c.get("agg_note", "")))
            skipped.append([c["title"], c["iso"][:10], "dead link"]); continue
        why_short = re.sub(r"^New listing; scored by calibration signals\.?\s*", "", why)[:150]
        item = dict(title=c["title"], org=(c.get("organizer") or "")[:40], when=c["iso"][:16], src=c["src"] + ("+" + "+".join(c["also_in"]) if c.get("also_in") else ""),
                    venue=(c.get("venue") or "")[:70], cost=c.get("cost") or "", url=c["url"], auto="%s/%s %s" % (dec, fit or "none", why_short))
        if c.get("remote"): item["remote"] = True
        if c.get("agg_note"): item["agg_note"] = c["agg_note"][:120]
        if dec in ("reject", "pass"): skipped.append([c["title"], c["iso"][:10], dec])
        elif dec == "candidate": skipped.append([c["title"], c["iso"][:10], "candidate (low, logged only)"])   # logged by run_sweep.py; the model need not read these
        else: new.append(item)
    new.sort(key=lambda x: x["when"])
    gaps = {k: v["state"] for k, v in status.items() if v["state"] != "ok"}
    out = dict(generated_at=NOW_ET.strftime("%Y-%m-%dT%H:%M:%S%z"),
               counts=dict(candidates=len(M.cand), feed_duplicates_collapsed=dups, matched_unchanged=unchanged, new_for_review=len(new), changed=len(changed),
                           dead=len(dead), new_logged_only=len(skipped) - len(dead), agg_resolved=resolved),
               gaps=gaps, new=new, changed=changed, dead=dead)
    (DATA / "delta.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    (DATA / "delta_skipped.json").write_text(json.dumps(skipped, ensure_ascii=False))
    print(json.dumps(out["counts"]), "gaps:", gaps or "none")
    print("delta.json: %d bytes (the model reads only this)" % (DATA / "delta.json").stat().st_size)


if __name__ == "__main__":
    main()
