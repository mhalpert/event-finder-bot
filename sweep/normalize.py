#!/usr/bin/env python3
"""Step 2: turn each source's raw JSON into one candidate list (sweep/data/cand_auto.json):
  {title, iso, src, url, venue, cost, remote, organizer, raw}      (iso = ISO with offset/Z, or a bare date when the time is unknown)

  python3 sweep/normalize.py [--days N]

Pure and deterministic: no network, no DB writes. Drops events before today and after the horizon.
The home city comes from config/settings.json (city_match regexes); exclusions are applied by the fetchers.
"""
import argparse, json, re, sys
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import settings as CFG  # noqa: E402

DATA = HERE / "data"
RAW = DATA / "raw"
TZ = CFG.TZ
ONLINE_RE = re.compile(r"\b(online|virtual|zoom|webinar)\b", re.I)


def load(name, key=None):
    p = RAW / (name + ".json")
    if not p.exists(): return []
    d = json.loads(p.read_text())
    return d if key is None else d.get(key, [])


def clip(s, n):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def local_iso(date, hhmm=None):
    if not hhmm: return date
    h, m = (int(x) for x in hhmm.split(":")[:2])
    return datetime.fromisoformat(date).replace(hour=h, minute=m, tzinfo=TZ).isoformat()


def ics_iso(s):
    if not s: return None
    if "T" not in s: return "%s-%s-%s" % (s[:4], s[4:6], s[6:8])
    base = "%s-%s-%sT%s:%s:%s" % (s[:4], s[4:6], s[6:8], s[9:11], s[11:13], s[13:15])
    return base + "Z" if s.endswith("Z") else datetime.fromisoformat(base).replace(tzinfo=TZ).isoformat()


def cand(src, title, iso, url, venue="", cost="", remote=False, organizer="", raw="", feed=""):
    return dict(src=src, feed=feed or src, title=clip(title, 140), iso=iso, url=url or "", venue=clip(venue, 160), cost=cost or "", remote=bool(remote), organizer=clip(organizer, 90), raw=clip(raw, 400))


def luma_discover():
    for e in load("luma_discover", "events"):
        host = re.sub(r"\s*\(.*?\)", "", ([h for h in (e.get("hosts") or []) if h] or [e.get("calendar") or ""])[0] or "").strip()
        yield cand("luma", e["title"], e["start_utc"].replace(".000Z", "Z"), e["url"], e.get("address") or e.get("venue") or e.get("city") or "",
                   "Free" if e.get("free") else "", e.get("online"), host or e.get("calendar") or "",
                   " ".join(filter(None, [e["title"], e.get("calendar"), ", ".join(h for h in (e.get("hosts") or []) if h)])), feed="luma_discover")


UNPLACED = []   # calendar events whose location is blank or elsewhere (global series): not local, not a gap


def luma_ics():
    for e in load("luma_ics", "events"):
        loc = e.get("location") or ""
        if not CFG.city_match(loc) and not e.get("local_calendar"):
            UNPLACED.append(e["title"]); continue
        yield cand("luma", e["title"], ics_iso(e["start"]), e.get("url"), loc, "", ONLINE_RE.search(loc) is not None,
                   e.get("calendar") or "", (e["title"] + " " + (e.get("desc") or "")), feed="luma_calendar")


def ics_feeds():
    for e in load("ics_feeds", "events"):
        loc = e.get("location") or ""
        yield cand("ics", e["title"], ics_iso(e["start"]), e.get("url") or e.get("feed_url"), loc, "", ONLINE_RE.search(loc) is not None,
                   e.get("calendar") or "", (e["title"] + " " + (e.get("desc") or "")))


def meetup():
    for e in load("meetup", "events"):
        v = e.get("venue") or {}
        yield cand("meetup", e["title"], e["dateTime"], e.get("eventUrl"), ", ".join(p for p in (v.get("name"), v.get("address"), v.get("city")) if p),
                   "", e.get("eventType") == "ONLINE", (e.get("group") or {}).get("name") or "", e["title"] + " " + (e.get("description") or ""))


def eventbrite():
    for e in load("eventbrite", "events"):
        yield cand("eventbrite", e["title"], local_iso(e["date"], e.get("start")), e.get("url"), e.get("address") or e.get("venue") or "",
                   "", e.get("online"), e.get("organizer") or "", e["title"] + " " + (e.get("summary") or ""))


def cerebral_valley():
    for e in load("cerebralvalley"):
        loc = e.get("location") or ""
        yield cand("cerebral_valley", e["title"], e["date"], e.get("url"), loc, "", loc.lower().startswith("remote"), "", e["title"] + " " + (e.get("kind") or "") + " " + (e.get("summary") or ""))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--days", type=int, default=CFG.HORIZON_DAYS); a = ap.parse_args()
    now = datetime.now(TZ)
    lo, hi = now.date(), (now + timedelta(days=a.days)).date()
    out, bad = [], 0
    for gen in (luma_ics, ics_feeds, luma_discover, meetup, eventbrite, cerebral_valley):   # owner-picked calendars first, so they win duplicate rows
        for c in gen():
            try:
                d = datetime.fromisoformat(c["iso"].replace("Z", "+00:00"))
                d = (d.replace(tzinfo=TZ) if d.tzinfo is None else d).astimezone(TZ).date()
            except Exception:
                bad += 1; continue
            if lo <= d <= hi: out.append(c)
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "cand_auto.json").write_text(json.dumps(out, ensure_ascii=False))
    by = {}
    for c in out: by[c["src"]] = by.get(c["src"], 0) + 1
    print("candidates", len(out), by, "unparsable", bad, "| calendar events outside the city skipped:", len(UNPLACED))


if __name__ == "__main__":
    main()
