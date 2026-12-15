#!/usr/bin/env python3
"""Eventbrite search for the home city (settings eventbrite_place, e.g. tx--austin) via the structured JSON embedded in the public search page (window.__SERVER_DATA__.search_data.events).

There is NO public search API: GET /v3/events/search was removed (2019-20); /v3/* needs an OAuth token and only returns your own org's events.
This reads the same JSON the website renders, so it is scraping-adjacent: check Eventbrite ToS, stay at a few requests per sweep.
URL:  https://www.eventbrite.com/d/<place>/<slug>/?page=N&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD   (page_size 20, page_count in pagination)
Slugs come from settings interests.eventbrite_slugs. Category slugs (science-and-tech--events, arts--events, business--events ...) or any keyword (/d/<place>/<keyword>/, e.g. ai, ux-design, figma).
Per result: name, start_date/time, url, tags (EventbriteCategory/102 = Science & Tech, EventbriteFormat/9 = Class/Workshop, etc.),
            primary_venue_id/primary_organizer_id (names are in 'primary_venue' / 'primary_organizer' when present), is_online_event.
Usage: python3 eventbrite_ssr.py [--slugs ai science-and-tech--events] [--pages 4] [--days 42] [--out eventbrite.json]
"""
import argparse, json, re, time, urllib.request, datetime as dt
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2]))
import settings as CFG  # noqa: E402  (config/settings.json, config/sources.json)

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
# tag prefixes worth keeping: EventbriteCategory/102 Science & Tech, /101 Business & Professional (only with tech tags)
KEEP_CAT = {"EventbriteCategory/102"}
DROP_RE = CFG.JUNK_RE   # settings interests.junk_regex (listing spam to drop at the source)


def fetch(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30).read().decode()


def server_data(html):
    m = re.search(r"window\.__SERVER_DATA__\s*=\s*(\{.*?\});\s*\n", html, re.S)
    return json.loads(m.group(1)) if m else {}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--slugs", nargs="*", default=CFG.INTERESTS.get("eventbrite_slugs") or ["science-and-tech--events"])
    ap.add_argument("--pages", type=int, default=4); ap.add_argument("--days", type=int, default=42)
    ap.add_argument("--out", default="eventbrite.json"); ap.add_argument("--keep-excluded", action="store_true"); a = ap.parse_args()
    today = dt.date.today(); end = today + dt.timedelta(days=a.days)
    seen, rows, dropped = {}, [], []
    for slug in a.slugs:
        for p in range(1, a.pages + 1):
            url = f"https://www.eventbrite.com/d/{CFG.EVENTBRITE_PLACE}/{slug}/?page={p}&start_date={today}&end_date={end}"
            try: d = server_data(fetch(url))
            except Exception as ex: print("ERR", url, ex); break
            ev = (d.get("search_data") or {}).get("events") or {}
            for r in (ev.get("results") or []) + (ev.get("promoted_results") or []):
                seen.setdefault(r["id"], r)
            if p >= (ev.get("pagination") or {}).get("page_count", 1): break
            time.sleep(1.5)
    for r in seen.values():
        tags = [t.get("tag") for t in r.get("tags") or []]; names = [t.get("display_name") for t in r.get("tags") or []]
        row = {"id": r["id"], "title": r["name"], "date": r["start_date"], "start": r.get("start_time"), "end": r.get("end_time"), "url": r["url"],
               "online": r.get("is_online_event"), "venue": (r.get("primary_venue") or {}).get("name"), "address": ((r.get("primary_venue") or {}).get("address") or {}).get("localized_address_display"),
               "organizer": (r.get("primary_organizer") or {}).get("name"), "tags": names, "sci_tech": bool(KEEP_CAT & set(tags)), "summary": (r.get("summary") or "")[:200]}
        blob = row["title"] + " " + row["summary"] + " " + " ".join(names)
        if not a.keep_excluded and CFG.excluded(blob): dropped.append(row); continue
        if DROP_RE.search(blob): dropped.append(row); continue
        rows.append(row)
    rows.sort(key=lambda r: (r["date"], r["start"] or ""))
    json.dump({"events": rows, "dropped": dropped}, open(a.out, "w"), indent=1)
    print(f"kept {len(rows)} (sci&tech-tagged {sum(r['sci_tech'] for r in rows)}), dropped {len(dropped)} excluded/junk, unique fetched {len(seen)}")


if __name__ == "__main__":
    main()
