#!/usr/bin/env python3
"""Generic iCal feeds picked at onboarding (config/sources.json "ics_feeds": [{"name": "...", "url": "https://.../events.ics", "local": true}]).
Many local guides, venues, meetup groups (https://www.meetup.com/<urlname>/events/ical/) and community calendars publish one.
Events whose location does not match the home city are dropped unless the feed is marked "local": true (a venue's own calendar).
Usage: python3 ics_feed.py [--days N] [--out ics_feeds.json]
"""
import argparse, json, re, time, urllib.request, datetime as dt
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2]))
import settings as CFG  # noqa: E402


def fetch(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": CFG.USER_AGENT}), timeout=30).read().decode("utf-8", "replace")


def parse_ics(text):
    text = re.sub(r"\r?\n[ \t]", "", text)
    for blk in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", text, re.S):
        f = {}
        for line in blk.strip().splitlines():
            if ":" in line:
                k, v = line.split(":", 1); f[k.split(";")[0]] = v.replace("\\n", "\n").replace("\\,", ",")
        url = f.get("URL") or (re.search(r"https?://\S+", f.get("DESCRIPTION", "")) or [None])[0]
        yield {"uid": f.get("UID"), "start": f.get("DTSTART"), "end": f.get("DTEND"), "title": f.get("SUMMARY"),
               "location": f.get("LOCATION"), "url": url, "desc": f.get("DESCRIPTION", "")[:300]}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--days", type=int, default=CFG.HORIZON_DAYS); ap.add_argument("--out", default="ics_feeds.json"); a = ap.parse_args()
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d")
    cut = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=a.days)).strftime("%Y%m%d")
    res, summary = [], {}
    for feed in CFG.SOURCES.get("ics_feeds") or []:
        try:
            evs = [e for e in parse_ics(fetch(feed["url"])) if e["start"] and now <= e["start"][:8] <= cut and e["title"]]
            keep = [e for e in evs if (feed.get("local") or CFG.city_match(e["location"] or "")) and not CFG.excluded(e["title"])]
            for e in keep:
                e["calendar"] = feed.get("name"); e["feed_url"] = feed["url"]; res.append(e)
            summary[feed.get("name") or feed["url"]] = "%d in window, %d local" % (len(evs), len(keep))
        except Exception as ex:
            summary[feed.get("name") or feed["url"]] = "ERR %s" % ex
        time.sleep(0.5)
    json.dump({"events": res, "summary": summary}, open(a.out, "w"), indent=1)
    for k, v in summary.items(): print(k, "->", v)
    print("total local events:", len(res))


if __name__ == "__main__":
    main()
