"""First-pass judgment for ONE candidate, shared by delta.py (preview) and run_sweep.py (the write). Pure: no DB writes, no network.

first_pass(c) -> (fit, decision, format, why)
  1. already started and not remote            -> pass
  2. the bot's own picks (sweep/data/picks.json: [[title_regex, fit, decision, format, why], ...])
  3. DB reject patterns (bot_rules score.reject_patterns), Eventbrite intro/youth filter  -> reject; topic gate (bot_rules score.topic_gate) on noisy sources -> pass
  4. otherwise a neutral 'candidate', then score.py re-scores it against the calibrated signals (bot_rules score.*), never overriding a reject
Dead-link and aggregator notes are added by the caller (they need a network resolve).
"""
import json, os, re, sys
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("EVENT_FINDER_ACTOR", "Event Finder")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent)); sys.path.insert(0, str(HERE))
import db as D  # noqa: E402

REJECT_PATTERNS = D.bot_rule("score.reject_patterns", [])
TOPIC_GATE = D.bot_rule("score.topic_gate", None)   # {"sources": [...], "regex": "...", "why": "..."}; applies to noisy sources only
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
    if TOPIC_GATE and c.get("src") in TOPIC_GATE["sources"] and not re.search(TOPIC_GATE["regex"], (c["title"] + " " + (c.get("raw") or "")).lower()):
        return ("low", "pass", "other", TOPIC_GATE["why"])
    if c.get("src") == "eventbrite" and re.search(r"intro|beginner|101|youth|kids|webinar", tl):
        return ("reject", "reject", "other", "Eventbrite intro/youth/vendor listing (filtered unless the owner asks).")
    return (None, "candidate", "other", "New listing; scored by calibration signals.")


def first_pass(c, now_et=None):
    fit, dec, fmt, why = rule(c, now_et)
    if dec != "reject":   # calibration pass: re-score taste with score.py; never overrides a reject
        import score as SC
        s = SC.score_event(dict(title=c["title"], organizer=c.get("organizer"), summary=c.get("raw"), venue=c.get("venue"),
                                cost_text=c.get("cost"), source_url=c.get("url"), fit=fit, decision=dec, format=fmt))
        if (s["decision"], s["fit"]) != (dec, fit):
            why = f"{why} [calibration score {s['score']}: {'; '.join(s['reasons'][1:]) or 'no signal'}]"
        fit, dec = s["fit"], s["decision"]
    return fit, dec, fmt, why
