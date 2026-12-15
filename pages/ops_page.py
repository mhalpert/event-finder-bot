#!/usr/bin/env python3
"""Build the "how this bot works" Page (pages/ops.page.tsx template -> sweep/data/push/ops/page.tsx) from events.db (read-only)
plus config/settings.json and config/sources.json. Nothing is hidden: modes, rules, sources, preferences and routines are all shown.

  python3 pages/ops_page.py            build sweep/data/push/ops/page.tsx and print its size
Publish it with one WriteCanvas to settings pages.ops.canvas_id (re-run after a rule, mode, source or routine change).
"""
import json, sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
import settings as CFG  # noqa: E402
import db  # noqa: E402

OUT = ROOT / "sweep" / "data" / "push" / "ops" / "page.tsx"
TPL = HERE / "ops.page.tsx"
TONE = {"ok": "success", "incomplete": "warning", "inaccessible": "danger", "stale": "warning", "needs_model": "warning"}


def loc(s, fmt="%b %-d, %-I:%M %p"):
    if not s:
        return "not finished"
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(CFG.TZ).strftime(fmt)


def main():
    c = db.connect()
    runs = [dict(r) for r in c.execute("select * from sweep_runs order by id desc limit 10")]
    latest = next((r for r in runs if r["finished_at"]), None)
    st = json.loads(latest["sources_checked"]) if latest else {}
    U = CFG.SOURCES.get("universal") or {}
    srcs = []
    universal = [
        ("luma", "Luma", "luma_discover", "Discover feed near " + (CFG.LUMA_CITY.get("name") or CFG.HOME_CITY) + " (categories: " + ", ".join(CFG.INTERESTS.get("luma_categories") or []) + ")"),
        ("luma", "Luma organizer calendars", "luma_calendars", ", ".join((x if isinstance(x, str) else x.get("slug", "")) for x in CFG.SOURCES.get("luma_calendars") or []) or "none picked yet"),
        ("meetup", "Meetup", "meetup", "Search within %d miles: %s" % (CFG.RADIUS_MILES, ", ".join(CFG.INTERESTS.get("meetup_queries") or []))),
        ("eventbrite", "Eventbrite", "eventbrite", "Place %s: %s" % (CFG.EVENTBRITE_PLACE, ", ".join(CFG.INTERESTS.get("eventbrite_slugs") or []))),
        ("cerebral_valley", "Cerebral Valley", "cerebral_valley", "City tag '%s'%s" % (CFG.CEREBRAL_VALLEY_CITY, " + Remote" if CFG.INCLUDE_REMOTE else "")),
        ("partiful", "Partiful", "partiful", "Model-checked: Partiful links found via other sources, X and Gmail"),
        ("email", "Gmail organizer mail", "gmail_newsletters", "Newsletters, invites, approvals, waitlists, tickets (read-only)"),
        ("x", "X feed (read-only)", "x_feed", "Home feed and lists in sources.json x. Never posts, likes or follows"),
    ]
    for key, name, switch, what in universal:
        on = bool(U.get(switch))
        s = st.get(key, "not run yet") if on else "off"
        srcs.append(dict(name=name, kind="universal", what=what, status=s, tone=TONE.get(s, "warning") if on else ""))
    for g in CFG.SOURCES.get("local_guides") or []:
        s = st.get("local_guide", "not run yet")
        srcs.append(dict(name=g.get("name", ""), kind="local guide (" + g.get("kind", "") + ")", what=(g.get("url") or "") + (" - " + g["note"] if g.get("note") else ""), status=s, tone=TONE.get(s, "warning")))
    for f in CFG.SOURCES.get("ics_feeds") or []:
        s = st.get("ics", "not run yet")
        srcs.append(dict(name=f.get("name", ""), kind="iCal feed", what=f.get("url", ""), status=s, tone=TONE.get(s, "warning")))

    def prefs(kind):
        return [dict(dim=r["dimension"], value=r["value"], weight=r["weight"], source=r["source"], note=r["note"] or "")
                for r in c.execute("select * from preferences where kind=? order by weight desc, id", (kind,))]

    S = CFG.S
    ans = db.bot_rule("reg.standard_answers", {})
    if isinstance(ans, str):
        ans = json.loads(ans or "{}")
    data = dict(
        asof=datetime.now(CFG.TZ).strftime("%b %-d, %Y, %-I:%M %p ") + CFG.TZ_LABEL,
        bot=CFG.BOT_NAME, city=CFG.HOME_CITY, tz=CFG.TZ_LABEL, interests=" · ".join(filter(None, [CFG.INTERESTS.get("summary") or "events",
                     ("keywords: " + ", ".join(CFG.INTERESTS.get("topic_keywords") or [])) if CFG.INTERESTS.get("topic_keywords") else "",
                     ("avoid: " + ", ".join(CFG.INTERESTS.get("avoid_keywords") or [])) if CFG.INTERESTS.get("avoid_keywords") else ""])),
        commute=S.get("commute_note") or "", priority=S.get("priority_commitments") or [],
        offLimits=(S.get("calendars") or {}).get("off_limits") or [], busyCals=len((S.get("calendars") or {}).get("busy") or []),
        assistant=bool((S.get("assistant") or {}).get("enabled")),
        calUrl=CFG.page_url("calendar"), runlogUrl=CFG.page_url("runlog"),
        modes=[dict(capability=r["capability"], mode=r["mode"], note=r["note"] or "", updated=loc(r["updated_at"])) for r in c.execute("select * from bot_mode order by capability")],
        sources=srcs,
        aggregators=CFG.aggregator_hosts(),
        prefs=dict(want=prefs("want"), neutral=prefs("neutral"), avoid=prefs("avoid")),
        plan=[dict(key=r["key"], value=r["value"], note=r["note"] or "") for r in c.execute("select * from planning_rules order by key")],
        weeks=[dict(week=r["week_start"], confirmed=r["confirmed"], pending=r["pending"], city=r["city_days_used"], free=r["free_weekdays_left"], over=int(r["over_limit"]))
               for r in c.execute("select * from week_plan where week_start >= date('now','-7 days') order by week_start limit 8")],
        runs=[dict(id=r["id"], started=loc(r["started_at"]), mode=r["mode"], found="" if r["candidates_found"] is None else str(r["candidates_found"]),
                   requested="" if r["requested"] is None else str(r["requested"]), note=(r["notes"] or "")[:120]) for r in runs],
        status=[[r[0], r[1]] for r in c.execute("select status,count(*) from events where merged_into is null group by 1 order by 2 desc")],
        total=c.execute("select count(*) from events where merged_into is null").fetchone()[0],
        rules=[dict(key=r["key"], category=r["category"], rule=(r["rule"] if len(r["rule"]) <= 420 else r["rule"][:419] + "…"))
               for r in c.execute("select * from bot_rules where key != 'reg.standard_answers' order by category, key")],
        answersSet=sorted(k for k, v in (ans if isinstance(ans, dict) else {}).items() if v and k != "phone"),
    )
    c.close()
    src = TPL.read_text().replace("__DATA__", json.dumps(data, ensure_ascii=False, indent=1))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(src)
    print("wrote", OUT, len(src.encode()), "bytes; sources", len(srcs), "rules", len(data["rules"]), "runs", len(data["runs"]))


if __name__ == "__main__":
    main()
