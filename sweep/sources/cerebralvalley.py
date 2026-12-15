#!/usr/bin/env python3
"""Cerebral Valley: a cross-source aggregator (links to Luma, Eventbrite, Meetup, Partiful) with a city tag.

Best feed: https://cerebralvalley.ai/llms-full.txt  - plain-text snapshot, one line per event, refreshed daily, publisher-sanctioned for agents
           (robots.txt allows public pages + llms.txt; /api/ on cerebralvalley.ai is disallowed). Window observed: ~3 weeks ahead only.
Line format: '- Mon, Jan 4, 2027 – [Title](url) – <City>, <ST> · Hackathon – summary'
Also: https://api.cerebralvalley.ai/v1/public/event/pull?featured=true|approved=true|pending|denied  (JSON; one flag REQUIRED; no city filter;
      small curated sets - 5 featured / ~30 approved on 2026-12-14; undocumented/not in llms.txt - treat as optional)
City pages: https://cerebralvalley.ai/events/<city> , /events/remote (HTML, Next.js). City from settings cerebral_valley_city.  Event page: https://cerebralvalley.ai/e/<slug>(.md)
Usage: python3 cerebralvalley.py [--out cerebralvalley.json]
"""
import argparse, json, re, urllib.request, datetime as dt
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2]))
import settings as CFG  # noqa: E402  (config/settings.json, config/sources.json)



def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="cerebralvalley.json"); a = ap.parse_args()
    t = urllib.request.urlopen(urllib.request.Request("https://cerebralvalley.ai/llms-full.txt", headers={"User-Agent": CFG.USER_AGENT}), timeout=60).read().decode()
    today = dt.date.today(); rows = []
    for l in t.splitlines():
        m = re.match(r"- \w{3}, (\w{3} \d+, \d{4}) – \[(.*?)\]\((.*?)\) – (.*?) – (.*)", l)
        if not m: continue
        d = dt.datetime.strptime(m.group(1), "%b %d, %Y").date()
        loc, _, kind = m.group(4).partition(" · ")
        local = bool(CFG.CEREBRAL_VALLEY_CITY) and loc.lower().startswith(CFG.CEREBRAL_VALLEY_CITY.lower())
        if d < today or not (local or (loc == "Remote" and CFG.INCLUDE_REMOTE)): continue
        row = {"date": d.isoformat(), "title": m.group(2), "url": m.group(3), "location": loc, "kind": kind or None, "summary": m.group(5)}
        if CFG.excluded(row["title"] + " " + row["summary"]): continue
        rows.append(row)
    json.dump(rows, open(a.out, "w"), indent=1)
    loc = [r for r in rows if r["location"] != "Remote"]
    print(f"local {len(loc)}, remote {len(rows)-len(loc)}; last date {max((r['date'] for r in rows), default='none')}")


if __name__ == "__main__":
    main()
