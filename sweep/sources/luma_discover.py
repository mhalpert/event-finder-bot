#!/usr/bin/env python3
"""Luma public discover feed (unofficial, no auth): events near the home city (config/settings.json geo) in the interest categories, exclusions applied.

Endpoint: GET https://api.lu.ma/discover/get-paginated-events
  discover_category_api_id=<id>   (category filter; full list: https://api.lu.ma/discover/category/list-categories, e.g. cat-ai, cat-tech,
  Arts & Culture = cat-AzVAf6VmE9JEre4, cat-climate, cat-books, cat-fooddrink ... There is no design category: use arts + tech with topic keywords)
  latitude=<lat>&longitude=<lon>                                (geo from settings; WITHOUT these Luma geolocates by caller IP)
  pagination_limit=50&pagination_cursor=<next_cursor>           (cursor paging, has_more flag)
NOTE: discover_place_api_id=<place> overrides the category filter (returns the ~48 'popular in city' list) - don't combine.
Usage: python3 luma_discover.py [--days 42] [--out luma_discover.json] [--keep-excluded]
Read-only. Be polite: ~1 request/sec, a handful of requests per sweep.
"""
import argparse, json, re, time, urllib.parse, urllib.request, datetime as dt
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2]))
import settings as CFG  # noqa: E402  (config/settings.json, config/sources.json)

B = "https://api.lu.ma/discover/get-paginated-events?"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": CFG.USER_AGENT})
    return json.load(urllib.request.urlopen(req, timeout=30))


def page_all(cat, lat=None, lon=None, max_pages=20):
    lat = CFG.LAT if lat is None else lat; lon = CFG.LON if lon is None else lon
    out, cur = [], None
    for _ in range(max_pages):
        p = {"discover_category_api_id": cat, "latitude": lat, "longitude": lon, "pagination_limit": 50}
        if cur:
            p["pagination_cursor"] = cur
        d = get(B + urllib.parse.urlencode(p))
        out += d["entries"]
        if not d.get("has_more"):
            break
        cur = d["next_cursor"]
        time.sleep(0.7)
    return out


def norm(x, cats):
    e = x["event"]; g = e.get("geo_address_info") or {}
    return {
        "id": e["api_id"], "title": e["name"], "start_utc": e["start_at"], "end_utc": e.get("end_at"), "tz": e.get("timezone"),
        "url": "https://luma.com/" + e["url"], "city": g.get("city"), "venue": g.get("address"), "address": g.get("full_address"),
        "online": e.get("location_type") == "online", "calendar": (x.get("calendar") or {}).get("name"),
        "calendar_slug": (x.get("calendar") or {}).get("slug"), "hosts": [h.get("name") for h in x.get("hosts") or []],
        "guests": x.get("guest_count"), "ticket": (x.get("ticket_info") or {}).get("price") and str(x["ticket_info"]["price"]),
        "free": (x.get("ticket_info") or {}).get("is_free"), "sold_out": (x.get("ticket_info") or {}).get("is_sold_out"),
        "waitlist": x.get("waitlist_active"), "approval_required": (x.get("ticket_info") or {}).get("require_approval"),
        "categories": sorted(cats),
    }


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--days", type=int, default=42)
    ap.add_argument("--out", default="luma_discover.json"); ap.add_argument("--keep-excluded", action="store_true")
    a = ap.parse_args()
    cutoff = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=a.days)).strftime("%Y-%m-%d")
    byid, cats = {}, {}
    cats_wanted = CFG.INTERESTS.get("luma_categories") or ["cat-tech"]
    for c in cats_wanted + (["cat-crypto"] if CFG.EXCLUDE_RE else []):
        for x in page_all(c):
            cats.setdefault(x["api_id"], set()).add(c); byid[x["api_id"]] = x
    rows, dropped = [], []
    for i, x in byid.items():
        r = norm(x, cats[i])
        if r["start_utc"][:10] > cutoff: continue
        local = r["city"] in CFG.CITY_NAMES or CFG.city_match(r["address"] or r["city"] or "")
        if not (local or (r["online"] and CFG.INCLUDE_REMOTE)): continue  # keep the home city (+ online if include_remote)
        blob = " ".join([r["title"] or "", r["calendar"] or "", " ".join(h for h in r["hosts"] if h)])
        if not a.keep_excluded and (("cat-crypto" in r["categories"] and "cat-crypto" not in cats_wanted) or CFG.excluded(blob)):
            dropped.append(r); continue
        rows.append(r)
    rows.sort(key=lambda r: r["start_utc"])
    json.dump({"events": rows, "dropped_crypto": dropped}, open(a.out, "w"), indent=1)
    print(f"kept {len(rows)} local/online events <= {cutoff}; dropped {len(dropped)} excluded")


if __name__ == "__main__":
    main()
