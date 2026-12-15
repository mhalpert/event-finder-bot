#!/usr/bin/env python3
"""Aggregator follow-through (any city). Rule: an aggregator or local guide is discovery only; never show or store its URL as the event link.

For an aggregator event page: open it, take its "Register / RSVP / Tickets" link (or the first outbound organizer link), follow redirects
off the aggregator to the organizer's real page (Luma / Eventbrite / Meetup / Partiful / organizer site), then read venue, address,
start/end, price and description from THAT page (it wins over the aggregator). If the real page can't be resolved, keep the aggregator
link and mark the row unverified (bot_rules src.unverified_note). A 404/410 means likely dead (bot_rules src.dead_link).

Aggregator hosts come from config/sources.json "aggregator_hosts" (plus the hosts of local guides of kind "aggregator").
Short-link hosts whose TLS certificate does not match can be listed in "insecure_redirect_hosts": only those hops skip
verification, and only to READ the Location header (a plain GET, nothing sent). Every other hop/page uses normal TLS verification.

Usage:
  python3 aggregator.py --url <aggregator event url>      # resolve one event and print it
Library: import aggregator as AG; AG.resolve_event(url) -> dict(real_url, verified, start_iso, end_iso, venue, address, cost_text, ...)
         AG.resolve_candidate(c) -> note; rewrites the candidate in place.
"""
import argparse, html, json, re, ssl, time, urllib.parse, urllib.request, urllib.error, datetime as dt
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2]))
import settings as CFG  # noqa: E402

ET = CFG.TZ   # owner time zone (name kept for compatibility)
UA = CFG.USER_AGENT
# Rule text and codes live in the DB (bot_rules src.unverified_note / src.dead_reason / src.gone_codes); these are fallbacks only.
UNVERIFIED_NOTE = "details unverified (aggregator only)"
DEAD_REASON = "Likely dead: organizer page is gone"
GONE = (404, 410)
try:
    import db as _db
    UNVERIFIED_NOTE = _db.bot_rule("src.unverified_note", UNVERIFIED_NOTE)
    DEAD_REASON = _db.bot_rule("src.dead_reason", DEAD_REASON)
    GONE = tuple(_db.bot_rule("src.gone_codes", list(GONE)))
except Exception:  # library still works without the DB
    pass


def _hosts():
    hs = set(CFG.aggregator_hosts())
    for g in CFG.SOURCES.get("local_guides") or []:
        if g.get("kind") == "aggregator" and g.get("url"):
            h = (urllib.parse.urlparse(g["url"]).hostname or "").lower().replace("www.", "")
            if h: hs.add(h)
    return tuple(sorted(hs))


AGG_HOSTS = _hosts()
INSECURE_HOSTS = tuple(h.lower() for h in CFG.SOURCES.get("insecure_redirect_hosts") or [])
NOT_EVENT_PAGE = re.compile(r"(google\.[a-z.]+/maps|maps\.google\.|goo\.gl/maps|maps\.app\.goo\.gl|maps\.apple\.com|bing\.com/maps|google\.com/calendar|calendar\.google|yahoo\.com|outlook\.|facebook\.com/sharer|twitter\.com/intent|x\.com/intent|linkedin\.com/share|fontawesome|mapbox|amazonaws|jquery|cloudflare|gstatic|googleapis)", re.I)
TRACKING = re.compile(r"^(utm_\w+|fbclid|gclid|mc_cid|mc_eid|ref|ref_src|ref_url|source|src|_hsenc|_hsmi)$", re.I)
REGISTER_TEXT = re.compile(r"\b(register|rsvp|tickets?|sign ?up|get tickets|attend|apply|join)\b", re.I)


def _host_in(url, hosts):
    h = (urllib.parse.urlparse(url or "").hostname or "").lower()
    return any(h == d or h.endswith("." + d) for d in hosts)


def is_aggregator(url):
    return _host_in(url, AGG_HOSTS + INSECURE_HOSTS)


is_gg = is_aggregator   # backwards-compatible name


def clean_url(url):
    p = urllib.parse.urlparse(url)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if not TRACKING.match(k)]
    return urllib.parse.urlunparse(p._replace(query=urllib.parse.urlencode(q), fragment=""))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _open(url, timeout=30, verify=True, follow=False):
    ctx = ssl.create_default_context() if verify else ssl._create_unverified_context()
    handlers = [urllib.request.HTTPSHandler(context=ctx)]
    if not follow:
        handlers.append(_NoRedirect())
    op = urllib.request.build_opener(*handlers)
    return op.open(urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*"}), timeout=timeout)


def get(url, timeout=30):
    """GET with normal TLS verification, following redirects. Returns (final_url, status, text)."""
    try:
        r = _open(url, timeout, follow=True)
        return r.geturl(), r.status, r.read(3_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return url, e.code, ""
    except Exception as e:
        return url, 0, ""


def hop_redirects(url, max_hops=8):
    """Follow redirects by hand, reading Location only, until the URL leaves the aggregator hosts."""
    cur = url
    for _ in range(max_hops):
        host = (urllib.parse.urlparse(cur).hostname or "").lower()
        if host and not is_aggregator(cur):
            return cur
        insecure = _host_in(cur, INSECURE_HOSTS)
        nxt = re.sub(r"^http://", "https://", cur) if insecure else cur
        try:
            _open(nxt, 20, verify=not insecure)
            return None   # 200 with no redirect: still on the aggregator
        except urllib.error.HTTPError as e:
            loc = e.headers.get("Location")
            if e.code in (301, 302, 303, 307, 308) and loc:
                cur = urllib.parse.urljoin(cur, loc); continue
            return None
        except Exception:
            return None
    return None


def _txt(s):
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or ""))).strip()


def parse_aggregator_page(h, base):
    """Outbound links from an aggregator event page: register-like anchors first, then any other external link."""
    reg, other = [], []
    for m in re.finditer(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', h, re.S | re.I):
        u = urllib.parse.urljoin(base, html.unescape(m.group(1)))
        if not u.startswith("http") or NOT_EVENT_PAGE.search(u): continue
        if is_aggregator(u) and not _host_in(u, INSECURE_HOSTS):
            continue
        (reg if REGISTER_TEXT.search(_txt(m.group(2))) or _host_in(u, INSECURE_HOSTS) else other).append(u)
    title = re.search(r"<title>(.*?)</title>", h, re.S | re.I)
    seen, out = set(), []
    for u in reg + other:
        if u not in seen: seen.add(u); out.append(u)
    return {"links": out[:12], "agg_title": _txt(title.group(1)) if title else None}


def _iso_et(s):
    if not s:
        return None
    try:
        d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=ET)
    return d.astimezone(ET).isoformat()


def _first(*v):
    for x in v:
        if x:
            return x
    return None


def _ld_events(h):
    out = []
    for m in re.finditer(r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)<\/script>', h, re.S):
        try:
            d = json.loads(html.unescape(m.group(1)) if "&quot;" in m.group(1) else m.group(1))
        except Exception:
            continue
        stack = d if isinstance(d, list) else [d]
        while stack:
            x = stack.pop()
            if isinstance(x, dict):
                if "@graph" in x:
                    stack.extend(x["@graph"])
                t = x.get("@type")
                if t and ("Event" in (t if isinstance(t, list) else [t]) or str(t).endswith("Event")):
                    out.append(x)
    return out


def _meta(h, name):
    m = re.search(r'<meta[^>]+(?:property|name)="%s"[^>]+content="([^"]*)"' % re.escape(name), h) or re.search(r'<meta[^>]+content="([^"]*)"[^>]+(?:property|name)="%s"' % re.escape(name), h)
    return html.unescape(m.group(1)).strip() if m else None


def parse_real_page(url, h):
    """Return normalized details from an organizer page. Luma: __NEXT_DATA__; others: JSON-LD Event; fallback: og: tags."""
    d = {"real_url": url, "source_kind": (urllib.parse.urlparse(url).hostname or "").replace("www.", "")}
    host = d["source_kind"]
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)<\/script>', h, re.S)
    if m and ("lu.ma" in host or "luma.com" in host):
        try:
            data = json.loads(m.group(1))["props"]["pageProps"]["initialData"]["data"]
            ev = data.get("event") or {}
            ga = ev.get("geo_address_info") or {}
            tz = ev.get("timezone") or CFG.TZ_NAME
            d.update(title=ev.get("name"), start_iso=_iso_et(ev.get("start_at")), end_iso=_iso_et(ev.get("end_at")), tz=tz,
                     venue=_first(ga.get("address"), ga.get("short_address")), address=ga.get("full_address") or ga.get("short_address"),
                     neighborhood=ga.get("sublocality") or ga.get("city"),
                     is_remote=(ev.get("location_type") == "online"),
                     organizer=", ".join(x.get("name") for x in (data.get("hosts") or []) if x.get("name")) or ((data.get("calendar") or {}).get("name")),
                     description=_meta(h, "og:description"), sold_out=bool(data.get("sold_out")))
            tt = data.get("ticket_types") or []
            if tt:
                prices = [t.get("cents") for t in tt if isinstance(t.get("cents"), (int, float))]
                if prices and max(prices) > 0:
                    d["cost_text"] = "$%s" % ("%g" % (min(p for p in prices if p > 0) / 100)) + ("+" if len(set(prices)) > 1 else "")
                    d["is_paid"] = True if min(prices) > 0 else None
                    if min(prices) == 0:
                        d["cost_text"] = "Free tier + paid ($%g+)" % (min(p for p in prices if p > 0) / 100)
                else:
                    d["cost_text"], d["is_paid"] = "Free", False
            if ev.get("location_type") == "offline" and ga.get("mode") == "obfuscated":
                d["venue"] = d.get("venue") or None
                d["address_note"] = "address shown after approval"
            d["approval"] = any(t.get("require_approval") for t in tt) if tt else None
            if d.get("title"):
                d["parsed_by"] = "luma_next_data"
                return d
        except Exception:
            pass
    evs = _ld_events(h)
    if evs:
        e = evs[0]
        loc = e.get("location") or {}
        if isinstance(loc, list):
            loc = loc[0] if loc else {}
        addr = loc.get("address") if isinstance(loc, dict) else None
        if isinstance(addr, dict):
            addr_s = ", ".join(str(addr.get(k)) for k in ("streetAddress", "addressLocality", "addressRegion", "postalCode") if addr.get(k))
        else:
            addr_s = addr
        online = "VirtualLocation" in json.dumps(loc) or "OnlineEventAttendanceMode" in str(e.get("eventAttendanceMode"))
        offers = e.get("offers")
        offers = offers if isinstance(offers, list) else ([offers] if offers else [])
        prices = []
        for o in offers:
            try:
                prices.append(float(o.get("price") if o.get("price") not in (None, "") else o.get("lowPrice")))
            except Exception:
                pass
        org = e.get("organizer")
        org = org[0] if isinstance(org, list) and org else org
        d.update(title=html.unescape(e.get("name") or ""), start_iso=_iso_et(e.get("startDate")), end_iso=_iso_et(e.get("endDate")),
                 venue=(loc.get("name") if isinstance(loc, dict) else None) or None, address=addr_s, is_remote=bool(online),
                 organizer=(org.get("name") if isinstance(org, dict) else org), description=_txt(html.unescape(e.get("description") or ""))[:600], parsed_by="json_ld")
        if prices:
            d["cost_text"] = "Free" if max(prices) == 0 else ("$%g" % min(prices)) + ("+" if len(set(prices)) > 1 else "")
            d["is_paid"] = max(prices) > 0
        return d
    # last resort: og tags only (no reliable time/venue)
    t = _meta(h, "og:title")
    if t:
        d.update(title=t, description=(_meta(h, "og:description") or "")[:600], parsed_by="og_only")
    return d


def resolve_event(agg_url, sleep=0.4):
    """Resolve one aggregator event to the organizer's page. Always returns a dict; verified=True only when real details were read off the aggregator."""
    out = {"agg_url": agg_url, "verified": False, "real_url": None, "reason": None, "dead": False, "dead_status": None}
    gone, blocked = [], []   # organizer pages that answered 404/410 vs. other failures (403, timeout, ...)
    time.sleep(sleep)
    _, st, h = get(agg_url)
    if st != 200 or not h:
        out["reason"] = "aggregator event page not readable (HTTP %s)" % st
        if st in GONE:
            out.update(dead=True, dead_status=st, reason="aggregator event page is gone (HTTP %s)" % st)
        return out
    out.update(parse_aggregator_page(h, agg_url))
    for c in out.get("links") or []:
        final = hop_redirects(c) if is_aggregator(c) else c
        if not final or is_aggregator(final) or NOT_EVENT_PAGE.search(final):
            continue
        time.sleep(sleep)
        fu, st2, rh = get(final)
        if st2 != 200 or not rh:
            out["reason"] = "real page unreadable (HTTP %s): %s" % (st2, fu)
            (gone if st2 in GONE else blocked).append((st2, clean_url(fu)))
            continue
        det = parse_real_page(clean_url(fu), rh)
        if not (det.get("start_iso") or det.get("venue")):
            continue   # an unrelated outbound link (sponsor site, social profile): try the next one
        out.update({k: v for k, v in det.items() if v not in (None, "")})
        out["real_url"] = clean_url(fu)
        out["verified"] = True
        out["reason"] = None
        return out
    out["reason"] = out["reason"] or ("no outbound registration link on the aggregator page" if not out.get("links") else "no link resolved to an organizer event page")
    # Dead only if an organizer page answered 404/410 and no other candidate failed for a different reason (a 403/timeout might hide a live page).
    if gone and not blocked:
        out.update(dead=True, dead_status=gone[0][0])
    elif gone:
        out["reason"] += " (another link answered %s; not treated as dead)" % gone[0][0]
    return out


def resolve_candidate(c):
    """Sweep hook for run_sweep.py / delta.py. c is a candidate dict (keys: url, src, title, iso, venue, cost, remote, organizer). If its link is an
    aggregator link, resolve it in place to the organizer's page and overwrite venue/time/cost/organizer from that page. Returns a short note for the
    decision reason ('' when nothing to say). Falls back to UNVERIFIED_NOTE and leaves the aggregator link."""
    if not is_aggregator(c.get("url")):
        return ""
    agg = c.get("agg_url") or c.get("url")
    if not urllib.parse.urlparse(agg).path.strip("/"):
        return "[%s: no event-specific aggregator page]" % UNVERIFIED_NOTE
    x = resolve_event(agg)
    c["agg_url"] = agg
    if x.get("dead"):
        c["likely_dead"] = True
        c["dead_status"] = x.get("dead_status")
        return "[%s (HTTP %s)]" % (DEAD_REASON, x.get("dead_status"))
    c["likely_dead"] = False
    if not x["verified"]:
        return "[%s: %s]" % (UNVERIFIED_NOTE, (x.get("reason") or "unresolved")[:120])
    c["url"] = x["real_url"]
    changed = []
    if x.get("start_iso") and x.get("parsed_by") in ("luma_next_data", "json_ld"):
        if c.get("iso") and c["iso"][:16] != x["start_iso"][:16]:
            changed.append("time %s -> %s" % (c["iso"][:16], x["start_iso"][:16]))
        c["iso"] = x["start_iso"]
    v = ", ".join(p for p in (x.get("venue"), x.get("address")) if p) if x.get("address") and x.get("venue") and not x["address"].lower().startswith(x["venue"].lower()) else (x.get("address") or x.get("venue"))
    if v:
        if v != c.get("venue"): changed.append("venue")
        c["venue"] = v
    if x.get("cost_text"): c["cost"] = x["cost_text"]
    if x.get("is_remote") is not None and x.get("parsed_by") == "luma_next_data": c["remote"] = x["is_remote"]
    if x.get("organizer") and not c.get("organizer"): c["organizer"] = x["organizer"][:90]
    return "[Link/details from organizer page (%s)%s]" % (x["source_kind"], ("; corrected " + ", ".join(changed)) if changed else "")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--url", required=True); a = ap.parse_args()
    print(json.dumps(resolve_event(a.url), indent=1, ensure_ascii=False))
