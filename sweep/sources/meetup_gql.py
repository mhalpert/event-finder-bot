#!/usr/bin/env python3
"""Meetup eventSearch via the GraphQL endpoint (unauthenticated read works as of 2026-12-14).

POST https://api.meetup.com/gql-ext   {"query": "..."}      (official API is OAuth/JWT; anonymous queries returned data for eventSearch/groupByUrlname)
EventSearchFilter fields: query, lat, lon, radius (miles), startDateRange, endDateRange (ISO local datetimes), topicCategoryId, categoryId, eventType (PHYSICAL|ONLINE|HYBRID), city, state, country, zip
Paging: first / after (pageInfo.endCursor). Group feeds without GraphQL: https://www.meetup.com/<urlname>/events/ical/  and  /events/rss/
NOTE: group urlname must be the real one (a wrong urlname returns 404).
Usage: python3 meetup_gql.py [--days 42] [--queries "AI" "agents" ...] [--out meetup.json]
"""
import argparse, json, re, time, urllib.request, datetime as dt
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2]))
import settings as CFG  # noqa: E402  (config/settings.json, config/sources.json)

URL = "https://api.meetup.com/gql-ext"
QUERIES = CFG.INTERESTS.get("meetup_queries") or ["tech"]
Q = """query($f: EventSearchFilter!, $after: String) { eventSearch(filter: $f, first: 50, after: $after) {
  pageInfo { hasNextPage endCursor }
  edges { node { id title dateTime endTime eventUrl eventType description venue { name address city } group { name urlname } } } } }"""


def gql(variables):
    req = urllib.request.Request(URL, data=json.dumps({"query": Q, "variables": variables}).encode(),
                                 headers={"content-type": "application/json", "User-Agent": CFG.USER_AGENT})
    d = json.load(urllib.request.urlopen(req, timeout=40))
    if d.get("errors"): raise RuntimeError(d["errors"][0]["message"])
    return d["data"]["eventSearch"]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--days", type=int, default=42); ap.add_argument("--queries", nargs="*", default=QUERIES)
    ap.add_argument("--pages", type=int, default=3); ap.add_argument("--category", default=str(CFG.INTERESTS.get("meetup_category", "292")), help="Meetup categoryId, 292 = Tech ( to disable)"); ap.add_argument("--type", default="PHYSICAL", help="PHYSICAL|HYBRID|ONLINE ( = all)"); ap.add_argument("--out", default="meetup.json"); ap.add_argument("--keep-excluded", action="store_true")
    a = ap.parse_args()
    s = dt.datetime.now(CFG.TZ).replace(microsecond=0); e = s + dt.timedelta(days=a.days)
    seen, per_q = {}, {}
    for q in a.queries:
        after, n = None, 0
        for _ in range(a.pages):
            f = {"query": q, "lat": CFG.LAT, "lon": CFG.LON, "radius": CFG.RADIUS_MILES, "startDateRange": s.isoformat(), "endDateRange": e.isoformat()}
            if a.category: f["categoryId"] = a.category
            if a.type: f["eventType"] = a.type
            try: r = gql({"f": f, "after": after})
            except Exception as ex: print("ERR", q, ex); break
            for ed in r["edges"]:
                n += 1; seen.setdefault(ed["node"]["id"], ed["node"])
            if not r["pageInfo"]["hasNextPage"]: break
            after = r["pageInfo"]["endCursor"]; time.sleep(0.7)
        per_q[q] = n
    rows, dropped = [], []
    for n in seen.values():
        blob = n["title"] + " " + (n.get("description") or "")[:500] + " " + n["group"]["name"]
        (dropped if (not a.keep_excluded and CFG.excluded(blob)) else rows).append(n)
    rows.sort(key=lambda n: n["dateTime"])
    json.dump({"events": rows, "dropped_crypto": dropped, "per_query": per_q}, open(a.out, "w"), indent=1)
    print("per query:", per_q); print(f"unique {len(seen)}; kept {len(rows)}, dropped excluded {len(dropped)}; online {sum(n['eventType']=='ONLINE' for n in rows)}")


if __name__ == "__main__":
    main()
