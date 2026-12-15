#!/usr/bin/env python3
"""Build the calendar and run log Pages (full source, data inlined) from events.db (read-only) and the owner's Google Calendar snapshot.

Each Page is a template (calendar.page.tsx, runlog.page.tsx). This script replaces everything from the "// DATA-BEGIN" line to
the end of the template with the current data and writes the result to sweep/data/push/<page>/page.tsx. The push cell then
publishes a changed page with ONE WriteCanvas. (Data slots with SetPageData were tried and never reached the live page; don't go back without a viewer-side test.)
Double-underscore placeholders in a template (bot name, city, time zone, Overrides sheet, Page links) are filled from config/settings.json.

  python3 pages/push_data.py                  build both pages into sweep/data/push/ and print which changed
  python3 pages/push_data.py --page calendar  (or runlog) only one Page
  python3 pages/push_data.py --force          report every page as changed
  python3 pages/push_data.py --confirm        after WriteCanvas succeeded for the changed pages: remember their hashes
  python3 pages/push_data.py --today 2030-03-04  pretend today is that date (tests)
  python3 pages/push_data.py --build-only     build and print, never touch push_state (tests / fresh installs without canvas ids)

"changed" ignores the "as of" stamp, so a page is rewritten only when events, busy blocks, modes or the week plan changed.

Busy blocks come from sweep/data/cal_raw.json, which the push step writes first from the Google Calendar connector (read-only):
  {"fetched_at": "<iso>", "calendars": [{"id": "...", "events": [<listEvents events>]}], "freebusy": {"<email>": [{"start": "...", "end": "..."}]}}
If it is missing, the last good sweep/data/busy_cache.json is used and a WARNING is printed.
"""
import argparse, hashlib, json, os, re, sys
from datetime import datetime, timedelta, timezone, date
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(HERE))
os.environ.setdefault("EVENT_FINDER_ACTOR", "Event Finder")
import db            # noqa: E402  (read helpers only)
import page_data     # noqa: E402
import runlog_data   # noqa: E402

import settings as CFG  # noqa: E402
ET = CFG.TZ
SLOT_MAX = 58000
OUT = ROOT / "sweep" / "data" / "push"
STATE = ROOT / "sweep" / "data" / "push_state.json"
CAL_RAW = ROOT / "sweep" / "data" / "cal_raw.json"
BUSY_CACHE = ROOT / "sweep" / "data" / "busy_cache.json"
IDS = {k: CFG.page_id(k) for k in ("calendar", "runlog", "ops")}
TOKENS = {
    "__BOT_NAME__": CFG.BOT_NAME, "__CITY__": CFG.HOME_CITY.split(",")[0], "__INTERESTS__": CFG.INTERESTS.get("summary") or "events",
    "__TZ__": CFG.TZ_LABEL, "__OVERRIDES_SHEET__": CFG.S.get("overrides_sheet_id") or "",
    "__SHEETS_TOOL__": CFG.S.get("sheets_append_tool") or "user-Google-drive/sheets_append_values",
    "__OPS_URL__": CFG.page_url("ops"), "__CAL_URL__": CFG.page_url("calendar"), "__RUNLOG_URL__": CFG.page_url("runlog"),
}


def fill_tokens(src: str) -> str:
    for k, v in TOKENS.items():
        src = src.replace(k, json.dumps(v)[1:-1])
    return src
EV_SLOTS = ["ev1", "ev2", "ev3", "ev4"]
TEMPLATES = {"calendar": "calendar.page.tsx", "runlog": "runlog.page.tsx"}

# Positional layout of an event row. The calendar Page decodes the same order (pages/calendar.page.tsx, dec()).
FIELDS = ["x", "d", "k", "s", "e", "t", "o", "v", "n", "r", "f", "dc", "st", "why", "u", "c", "sm", "pg", "ev", "cf", "hb", "na", "fb", "src", "h", "hl"]
DC = ["", "recommend", "request", "candidate", "ask_owner", "pass", "reject"]
ST = ["discovered", "pending", "waitlisted", "confirmed", "declined", "full", "withdrawn", "attended", "skipped", "access_failed"]
GMAIL = "https://mail.google.com/mail/u/0/#all/"


def jd(o) -> str:
    return json.dumps(o, ensure_ascii=False, separators=(",", ":"))


def nb(o) -> int:
    return len(jd(o).encode("utf-8"))


def num(v):
    return int(v) if isinstance(v, float) and v == int(v) else v


def idx(lst, v):
    return lst.index(v) if v in lst else v


def short_url(u: str) -> str:
    if u.startswith(GMAIL):
        return "g:" + u[len(GMAIL):]
    return u[8:] if u.startswith("https://") else u


def enc_event(o: dict) -> list:
    gray = o["k"] == "X"
    h, hl = list(o["h"]), list(o["hl"])
    # A skipped row whose history is only the score line and "Found" repeats the Why field: send no history.
    if gray and not any(l for l in hl) and all(l.startswith("Score:") or ": Found" in l or l.startswith("Found") for l in h):
        h, hl = [], []
    ev, why, sm, pg = o["ev"], o["why"], o["sm"], re.sub(r"^Event page check \d{4}-\d{2}-\d{2}: ", "", o["pg"])
    if ev.startswith("imported from earlier tracker board"):
        ev = ""
    if gray:  # a skipped row keeps its reason, link and the owner's feedback; the long blurb, page check and evidence are dropped
        why = re.sub(r"\s*\(same organizer page [^)]*\)?", "", re.sub(r"https?://\S+", "", why)).strip()
        sm = pg = ev = ""
    row = [o["x"][:8], o["d"], o["k"], num(o["s"]), num(o["e"]), o["t"], o["o"], o["v"], o["n"], o["r"], o["f"], idx(DC, o["dc"]), idx(ST, o["st"]),
           why, short_url(o["u"]), o["c"], sm, pg, ev, o["cf"], o["hb"], o["na"], o["fb"], o["src"], h,
           [short_url(u) if u else "" for u in hl] if any(hl) else []]
    while row and row[-1] in ("", []):
        row.pop()
    return row


def pack(rows: list, slots: list, name: str) -> dict:
    out = {s: {"rows": []} for s in slots}
    cur, size = 0, 12
    for r in rows:
        n = nb(r) + 1
        if size + n > SLOT_MAX:
            cur += 1
            size = 12
            if cur >= len(slots):
                sys.exit("ERROR: %s rows need more than %d slots; raise EV_SLOTS and declare one more routine entry in the Page" % (name, len(slots)))
        out[slots[cur]]["rows"].append(r)
        size += n
    return out


# ---------- busy blocks from Google Calendar ----------
def words(s: str) -> set:
    return set(re.findall(r"[a-z0-9]+", s.lower()))


def build_busy(today: str, win_end: str, events: list, rules: dict):
    if CAL_RAW.exists():
        raw = json.loads(CAL_RAW.read_text())
        src = "calendar fetched " + str(raw.get("fetched_at", "?"))
    elif BUSY_CACHE.exists():
        c = json.loads(BUSY_CACHE.read_text())
        print("WARNING: %s missing, using the cached busy blocks from %s" % (CAL_RAW.name, c.get("built_at")))
        return c["busy"], "cached " + str(c.get("built_at"))
    else:
        print("WARNING: no calendar snapshot and no cache; the Page will show no busy blocks")
        return [], "none"
    ignore = [re.compile(p, re.I) for p in rules.get("cal.busy_ignore", [])]
    copies = [(e["d"], e["t"]) for e in events if e["st"] in ("confirmed", "pending", "waitlisted", "attended")]
    busy, skipped = [], {"ignored": 0, "transparent": 0, "declined": 0, "all_day": 0, "event_copy": 0, "out_of_window": 0}
    for cal in raw.get("calendars", []):
        for e in cal.get("events", []):
            title = re.sub(r"\s+", " ", e.get("summary") or "Busy").strip()
            st, tr, rs = e.get("status"), e.get("transparency"), e.get("rs") or e.get("responseStatus")
            start, end = (e.get("start") or {}), (e.get("end") or {})
            if st == "cancelled": continue
            if tr == "transparent": skipped["transparent"] += 1; continue
            if rs == "declined": skipped["declined"] += 1; continue
            if "dateTime" not in start or "dateTime" not in end: skipped["all_day"] += 1; continue
            if any(p.search(title) for p in ignore): skipped["ignored"] += 1; continue
            s = datetime.fromisoformat(start["dateTime"]).astimezone(ET)
            en = datetime.fromisoformat(end["dateTime"]).astimezone(ET)
            d = s.strftime("%Y-%m-%d")
            if d < today or d > win_end: skipped["out_of_window"] += 1; continue
            tw = words(title)
            if any(cd == d and tw and (len(tw & words(ct)) / max(1, len(tw | words(ct))) >= 0.5 or tw <= words(ct) or words(ct) <= tw) for cd, ct in copies):
                skipped["event_copy"] += 1; continue
            sh = round(s.hour + s.minute / 60, 2)
            eh = 24 if en.strftime("%Y-%m-%d") != d else round(en.hour + en.minute / 60, 2)
            if rs == "needsAction": title += " (invite, not accepted)"
            busy.append([d, num(sh), num(eh), title if len(title) <= 56 else title[:55].rstrip() + "…"])
    for email, blocks in (raw.get("freebusy") or {}).items():
        for b in blocks:
            s = datetime.fromisoformat(b["start"]).astimezone(ET); en = datetime.fromisoformat(b["end"]).astimezone(ET)
            d = s.strftime("%Y-%m-%d")
            if d < today or d > win_end or en.strftime("%Y-%m-%d") != d: continue
            sh, eh = round(s.hour + s.minute / 60, 2), round(en.hour + en.minute / 60, 2)
            if any(x[0] == d and x[1] < eh and sh < x[2] for x in busy): continue
            busy.append([d, num(sh), num(eh), "Busy (shared calendar)"])
    busy.sort(key=lambda x: (x[0], x[1]))
    BUSY_CACHE.write_text(jd({"built_at": datetime.now(ET).isoformat(timespec="minutes"), "busy": busy}))
    print("busy blocks: %d (%s); skipped %s" % (len(busy), src, skipped))
    return busy, src


# ---------- calendar slots ----------
def calendar_slots(today: date) -> dict:
    con = db.connect()
    try:
        hz = con.execute("select value from planning_rules where key='horizon_weeks'").fetchone()
        weeks_n = int(hz[0]) if hz and str(hz[0]).isdigit() else 6
        win_start = today.isoformat()
        win_end = (today + timedelta(weeks=weeks_n)).isoformat()
        events = page_data.build_events(con, today, win_start, win_end)
        rules = {}
        try:
            rules = {"cal.busy_ignore": db.bot_rule("cal.busy_ignore", [])}
        except Exception:
            pass
        busy, busy_src = build_busy(win_start, win_end, events, rules)
        mon = today - timedelta(days=today.weekday())
        weeks = [(mon + timedelta(weeks=i)).isoformat() for i in range(weeks_n)]
        months, d = [], today.replace(day=1)
        while d.isoformat()[:7] <= win_end[:7]:
            months.append(d.isoformat()[:7]); d = (d + timedelta(days=32)).replace(day=1)
        wp = {r["week_start"]: r for r in con.execute("select * from week_plan")}
        plan = []
        for w in weeks:
            r = wp.get(w)
            plan.append([w, r["confirmed"] if r else 0, r["pending"] if r else 0, r["city_days_used"] if r else 0, r["free_weekdays_left"] if r else 5, r["over_limit"] if r else 0])
        modes = db.get_modes()
        meta = {"asof": datetime.now(ET).strftime("%b %-d, %-I:%M %p ") + CFG.TZ_LABEL, "today": today.isoformat(), "window": [win_start, win_end], "weeks": weeks, "months": months,
                "modes": {"seat": modes.get("seat_requests", "dry_run"), "cal": modes.get("calendar_adds", "dry_run")},
                "caps": {"city": db.planning_limit("max_city_days_per_week") or 0, "free": db.planning_limit("min_free_weekdays") or 0},
                "busy": busy, "plan": plan}
    finally:
        con.close()
    rows = [enc_event(o) for o in events]
    rows.sort(key=lambda r: (r[1], r[3] if isinstance(r[3], (int, float)) else -1))
    slots = {"meta": meta}
    slots.update(pack(rows, EV_SLOTS, "calendar"))
    print("calendar: %d events, %d busy, %d weeks" % (len(rows), len(busy), len(weeks)))
    return slots


# ---------- run log slots ----------
def runlog_slots() -> dict:
    con = db.connect()
    try:
        data = runlog_data.build(con)
    finally:
        con.close()
    runs, days = list(data["runs"]), list(data["days"])
    head = {"asof": data["asof"], "totals": data["totals"]}
    while nb({**head, "runs": runs}) > SLOT_MAX and runs: runs.pop()      # oldest runs drop first (newest first order)
    while nb({"days": days}) > SLOT_MAX and days: days.pop()            # oldest days drop first
    return {"runs": {**head, "runs": runs}, "days": {"days": days}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--page", choices=["calendar", "runlog", "all"], default="all")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--confirm", action="store_true")
    ap.add_argument("--today")
    ap.add_argument("--build-only", action="store_true")
    a = ap.parse_args()
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    man_path = OUT / "manifest.json"
    if a.confirm:
        man = json.loads(man_path.read_text())
        for m in man["pages"]:
            state[m["page"]] = m["sha"]
        STATE.write_text(jd(state)); print("confirmed %d pages" % len(man["pages"])); return
    today = date.fromisoformat(a.today) if a.today else datetime.now(ET).date()
    built = {}
    if a.page in ("calendar", "all"): built["calendar"] = calendar_slots(today)
    if a.page in ("runlog", "all"): built["runlog"] = runlog_slots()
    manifest = []
    for page, slots in built.items():
        d = OUT / page; d.mkdir(parents=True, exist_ok=True)
        for old in d.glob("*.json"): old.unlink()          # slot files from the retired SetPageData flow
        if page == "calendar":
            rows = [r for k in EV_SLOTS for r in slots[k]["rows"]]
            fmt = "const DATA_META = %s as unknown as Meta;\nconst DATA_EV: Pack = { rows: %s };\n"
            data = fmt % (jd(slots["meta"]), jd(rows))
            vol = fmt % (jd({**slots["meta"], "asof": ""}), jd(rows))
        else:
            fmt = "const DATA_RUNS = %s as unknown as RunsSlot;\nconst DATA_DAYS = %s as DaysSlot;\n"
            data = fmt % (jd(slots["runs"]), jd(slots["days"]))
            vol = fmt % (jd({**slots["runs"], "asof": ""}), jd(slots["days"]))
        tpl = (HERE / TEMPLATES[page]).read_text().split("\n")
        i = max(n for n, ln in enumerate(tpl) if ln.strip() == "// DATA-BEGIN")
        head = fill_tokens("\n".join(tpl[:i + 1]) + "\n")
        src = head + data
        sha = hashlib.sha1((head + vol).encode()).hexdigest()[:12]
        (d / "page.tsx").write_text(src)
        manifest.append({"page": page, "canvas_id": IDS[page], "file": str(d / "page.tsx"), "bytes": len(src.encode("utf-8")), "sha": sha,
                         "changed": a.force or a.build_only or state.get(page) != sha})
        if not IDS[page] and not a.build_only:
            print("WARNING: no canvas id for %s in config/settings.json pages; create the Page first (CLONE.md step 6)" % page)
    man_path.parent.mkdir(parents=True, exist_ok=True)
    man_path.write_text(jd({"built_at": datetime.now(ET).isoformat(timespec="seconds"), "pages": manifest}))
    print("pages: %d, %d changed" % (len(manifest), sum(m["changed"] for m in manifest)))
    for m in manifest:
        print("  %-8s %7d B  %s" % (m["page"], m["bytes"], "CHANGED" if m["changed"] else "same"))


if __name__ == "__main__":
    main()
