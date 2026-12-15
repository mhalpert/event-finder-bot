#!/usr/bin/env python3
"""Luma public calendar iCal feeds (no auth). One request per calendar.

Feed URL pattern:  https://api.lu.ma/ics/get?entity=calendar&id=<cal-api-id>
Slug -> id:        https://api.lu.ma/url?url=<slug>   (JSON; kind=="calendar" -> data.calendar.api_id)
Same data as JSON: https://api.lu.ma/calendar/get-items?calendar_api_id=<id>&period=future&pagination_limit=50 (richer: hosts, guest_count, ticket_info)
Feeds list only PUBLIC events and refresh every ~12h. Location is free text -> filtered by settings city_match.
Calendars come from config/sources.json luma_calendars: ["slug", ...] or [{"slug": "...", "local": true}] or [{"id": "cal-...", "name": "..."}] (calendars with no vanity slug) (local = every event counts as local, e.g. a venue's own calendar).
Usage: python3 luma_ics.py [--days 42] [--out luma_ics.json] [slug ...]
"""
import argparse, json, re, time, urllib.request, datetime as dt
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2]))
import settings as CFG  # noqa: E402  (config/settings.json, config/sources.json)

DEFAULT_SLUGS = [x if isinstance(x, dict) else {"slug": x} for x in (CFG.SOURCES.get("luma_calendars") or [])]


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": CFG.USER_AGENT})
    return urllib.request.urlopen(req, timeout=30).read().decode()


def slug_to_id(slug):
    d = json.loads(fetch("https://api.lu.ma/url?url=" + slug))
    return (d["data"]["calendar"]["api_id"], d["data"]["calendar"]["name"]) if d.get("kind") == "calendar" else (None, None)


def parse_ics(text):
    text = re.sub(r"\r?\n[ \t]", "", text)  # unfold
    for blk in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", text, re.S):
        f = {}
        for line in blk.strip().splitlines():
            if ":" in line:
                k, v = line.split(":", 1); f[k.split(";")[0]] = v.replace("\\n", "\n").replace("\\,", ",")
        m = re.search(r"https://luma\.com/\S+", f.get("DESCRIPTION", ""))
        yield {"uid": f.get("UID"), "start": f.get("DTSTART"), "end": f.get("DTEND"), "title": f.get("SUMMARY"),
               "location": f.get("LOCATION"), "url": m.group(0) if m else None, "desc": f.get("DESCRIPTION", "")[:300]}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("slugs", nargs="*"); ap.add_argument("--days", type=int, default=42)
    ap.add_argument("--out", default="luma_ics.json"); a = ap.parse_args()
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    cut = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=a.days)).strftime("%Y%m%dT%H%M%SZ")
    res, summary = [], {}
    for spec in ([{"slug": s} for s in a.slugs] or DEFAULT_SLUGS):
        s = spec.get("slug") or spec.get("id")
        try:
            cid, name = (spec["id"], spec.get("name") or spec["id"]) if spec.get("id") else slug_to_id(s)
            if not cid: summary[s] = "not a calendar"; continue
            evs = [e for e in parse_ics(fetch("https://api.lu.ma/ics/get?entity=calendar&id=" + cid)) if e["start"] and now <= e["start"] <= cut]
            local = [e for e in evs if spec.get("local") or CFG.city_match(e["location"] or "") or (e["location"] or "").startswith("https://luma.com/event")]
            for e in local:
                if CFG.excluded((e["title"] or "") + " " + name): continue
                e["calendar"] = name; e["local_calendar"] = bool(spec.get("local")); res.append(e)
            summary[s] = f"{name}: {len(evs)} upcoming in window, {len(local)} local/unknown-location"
        except Exception as ex:
            summary[s] = "ERR %s" % ex
        time.sleep(0.5)
    json.dump({"events": res, "summary": summary}, open(a.out, "w"), indent=1)
    for k, v in summary.items(): print(k, "->", v)
    print("total local events:", len(res))


if __name__ == "__main__":
    main()
