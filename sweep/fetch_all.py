#!/usr/bin/env python3
"""Step 1 of a sweep: fetch every scriptable source in parallel and write one raw JSON per source.

  python3 sweep/fetch_all.py [--days N] [--only luma_discover,meetup]

Which fetchers run comes from config/sources.json "universal" (plus luma_calendars / ics_feeds lists).
Writes sweep/data/raw/<fetcher>.json and sweep/data/source_status.json:
  {"luma": {"state": "ok|incomplete|inaccessible|needs_model", "n": 158, "note": "..."}, ...}
A fetcher with 0 rows or a non-zero exit is a GAP (incomplete / inaccessible), never "no events".
Sources a script cannot read (Partiful, the owner's X feed, Gmail newsletters, local guides of how="model") are marked needs_model:
the model checks them with its own tools and appends candidates to sweep/data/cand_extra.json (same shape as normalize.py makes).
Old candidate files are moved to sweep/data/prev/ so a new sweep never re-reads last sweep's list.
"""
import argparse, json, shutil, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import settings as CFG  # noqa: E402

DATA = HERE / "data"
RAW = DATA / "raw"
SRC = HERE / "sources"
# name -> (config switch, script, extra args, event-list key or None for a bare list, source key(s) it covers)
ALL_FETCHERS = {
    "luma_discover": ("luma_discover", "luma_discover.py", ["--days", "{days}"], "events", ["luma"]),
    "luma_ics": ("luma_calendars", "luma_ics.py", ["--days", "{days}"], "events", ["luma"]),
    "meetup": ("meetup", "meetup_gql.py", ["--days", "{days}"], "events", ["meetup"]),
    "eventbrite": ("eventbrite", "eventbrite_ssr.py", ["--days", "{days}"], "events", ["eventbrite"]),
    "cerebralvalley": ("cerebral_valley", "cerebralvalley.py", [], None, ["cerebral_valley"]),
    "ics_feeds": (None, "ics_feed.py", ["--days", "{days}"], "events", ["ics"]),
}


def enabled():
    out = {}
    for name, spec in ALL_FETCHERS.items():
        switch = spec[0]
        if name == "luma_ics" and not CFG.SOURCES.get("luma_calendars"): continue
        if name == "ics_feeds" and not CFG.SOURCES.get("ics_feeds"): continue
        if switch and not CFG.source_on(switch): continue
        out[name] = spec[1:]
    return out


def needs_model():
    n = {}
    if CFG.source_on("partiful"): n["partiful"] = "no public search API; the model checks Partiful links from other sources, X and Gmail"
    if CFG.source_on("x_feed"): n["x"] = "the owner's X feed is read-only through the X connector"
    if CFG.source_on("gmail_newsletters"): n["email"] = "organizer newsletters and invites are read through Gmail"
    model_guides = [g["name"] for g in CFG.SOURCES.get("local_guides") or [] if g.get("how", "model") == "model"]
    if model_guides: n["local_guide"] = "model checks: " + ", ".join(model_guides)
    return n


def run(name, spec, days):
    script, args, key, covers = spec
    out = RAW / (name + ".json")
    cmd = [sys.executable, str(SRC / script)] + [a.format(days=days) for a in args] + ["--out", str(out)]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=420, cwd=str(SRC))
    except subprocess.TimeoutExpired:
        return name, dict(state="inaccessible", n=0, note="timed out after 420 s")
    n = 0
    if p.returncode == 0 and out.exists():
        d = json.loads(out.read_text())
        rows = d if key is None else d.get(key, [])
        n = len(rows)
    tail = (p.stdout.strip().splitlines() or [""])[-1][:160]
    if p.returncode != 0:
        return name, dict(state="inaccessible", n=0, note=(p.stderr.strip().splitlines() or ["exit %d" % p.returncode])[-1][:200])
    return name, dict(state="ok" if n > 0 else "incomplete", n=n, note=tail, secs=round(time.time() - t0, 1))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--days", type=int, default=CFG.HORIZON_DAYS); ap.add_argument("--only")
    a = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    prev = DATA / "prev"; prev.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for f in ("cand_extra.json", "cand_auto.json", "picks.json"):
        if (DATA / f).exists():
            shutil.move(str(DATA / f), str(prev / (stamp + "-" + f)))
    fetchers = enabled()
    names = [n for n in (a.only.split(",") if a.only else fetchers) if n in fetchers]
    with ThreadPoolExecutor(max_workers=6) as ex:
        results = dict(ex.map(lambda n: run(n, fetchers[n], a.days), names))
    status = {}
    order = {"ok": 0, "incomplete": 1, "inaccessible": 2}
    for name, r in results.items():
        for k in fetchers[name][3]:
            cur = status.get(k)
            r2 = dict(r, via=[name])
            if cur is None: status[k] = r2
            else:   # a source covered by two fetchers is only ok if both are
                worst = cur if order[cur["state"]] >= order[r["state"]] else r2
                status[k] = dict(worst, n=cur["n"] + r["n"], via=cur["via"] + [name])
    for k, why in needs_model().items():
        status[k] = dict(state="needs_model", n=0, note=why)
    (DATA / "source_status.json").write_text(json.dumps(status, indent=1))
    for k, v in status.items():
        print("%-16s %-12s %4s  %s" % (k, v["state"], v["n"], v.get("note", "")[:90]))


if __name__ == "__main__":
    main()
