"""First-pass judgment for ONE candidate, shared by delta.py (preview) and run_sweep.py (the write). Pure: no DB writes, no network.

first_pass(c) -> (fit, decision, format, why)
  1. already started and not remote            -> pass
  2. the bot's own picks (sweep/data/picks.json: [[title_regex, fit, decision, format, why], ...])
  3. DB reject patterns (bot_rules score.reject_patterns) and per-source filters (score.source_filters) -> reject;
     topic gate (bot_rules score.topic_gate, regex usually "@interests.topic_keywords" = the owner's interests) on search feeds -> pass
  4. a calendar/guide the owner picked (bot_rules score.picked_feeds) starts as 'recommend'; otherwise a neutral 'candidate'. score.py then re-scores it against the calibrated signals (bot_rules score.*), never overriding a reject
Dead-link and aggregator notes are added by the caller (they need a network resolve).
"""
import json, os, re, sys
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("EVENT_FINDER_ACTOR", "Event Finder")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent)); sys.path.insert(0, str(HERE))
import db as D  # noqa: E402
import settings as CFG  # noqa: E402

REJECT_PATTERNS = D.bot_rule("score.reject_patterns", [])
TOPIC_GATE = D.bot_rule("score.topic_gate", None)   # {"sources": [...], "regex": "...", "why": "..."}; applies to noisy search feeds only
GATE_RX = CFG.resolve_rx(TOPIC_GATE["regex"]) if TOPIC_GATE else ""   # "" = no interest keywords set -> gate off
SOURCE_FILTERS = D.bot_rule("score.source_filters", [])   # [[source, regex, why], ...]
PICKED_FEEDS = set(D.bot_rule("score.picked_feeds", ["luma_calendar", "ics", "local_guide"]))   # feeds built from the owner's own picks
_picks_file = HERE / "data" / "picks.json"
PICKS = json.load(open(_picks_file)) if _picks_file.exists() else []


def rule(c, now_et=None):
    now_et = now_et or datetime.now(timezone.utc).astimezone(D.ET)
    tl = c["title"].lower()
    start = datetime.fromisoformat(c["iso"].replace("Z", "+00:00"))
    if start.tzinfo is None: start = start.replace(tzinfo=D.ET)
    if start <= now_et and not c["remote"]:
        return ("low", "pass", "other", "Already started when the sweep ran; not attendable.")
    for pat, fit, dec, fmt, why in PICKS:
        if re.search(pat, tl): return (fit, dec, fmt, why)
    for pat, why in REJECT_PATTERNS:
        if re.search(pat, tl): return ("reject", "reject", "other", why)
    for src, pat, why in SOURCE_FILTERS:
        if c.get("src") == src and re.search(pat, tl): return ("reject", "reject", "other", why)
    feeds = {c.get("src"), c.get("feed")}
    if GATE_RX and feeds & set(TOPIC_GATE["sources"]) and not re.search(GATE_RX, (c["title"] + " " + (c.get("raw") or "") + " " + (c.get("organizer") or "")).lower()):
        return ("low", "pass", "other", TOPIC_GATE["why"])
    if c.get("feed") in PICKED_FEEDS:   # a calendar the owner picked at onboarding: start as a recommendation, signals can still lower it
        return ("medium", "recommend", "other", "From a calendar you picked at onboarding.")
    return (None, "candidate", "other", "New listing; scored by calibration signals.")


def first_pass(c, now_et=None):
    fit, dec, fmt, why = rule(c, now_et)
    gated = bool(TOPIC_GATE) and why == TOPIC_GATE["why"]
    picked = any(re.search(p[0], c["title"].lower()) for p in PICKS)   # the bot's own judgment this run is final
    if dec != "reject" and not gated and not picked:   # calibration pass: re-score taste with score.py; never overrides a reject, the topic gate or a pick
        import score as SC
        s = SC.score_event(dict(title=c["title"], organizer=c.get("organizer"), summary=c.get("raw"), venue=c.get("venue"),
                                cost_text=c.get("cost"), source_url=c.get("url"), fit=fit, decision=dec, format=fmt,
                                is_remote="remote" if c.get("remote") else ""))
        if (s["decision"], s["fit"]) != (dec, fit):
            why = f"{why} [calibration score {s['score']}: {'; '.join(s['reasons'][1:]) or 'no signal'}]"
        fit, dec = s["fit"], s["decision"]
    return fit, dec, fmt, why
