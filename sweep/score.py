"""Taste scoring for events, calibrated by the owner's feedback (all knobs in bot_rules, category 'scoring').

Pure function: takes an event row (dict) and returns score, fit, decision and reasons.
It never writes to the database. Schedule and calendar conflicts are NOT scored here;
planning handles those.

Base = the curated fit/decision already on the row (high 4, medium 2, low 0, reject -2, none 1).
Calibration signals then add or subtract points. Thresholds:
  recommend: score >= 4 and not capped
  candidate: score >= 1 (or capped)
  pass:      score below candidate_at, or any signal capped at 'pass' (a hard avoid)
"""
import re

import os, sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import db  # noqa: E402

# All knobs live in the DB (bot_rules, category 'scoring'): score.thresholds, score.signals, score.stated_positive.
# Change them with db.set_bot_rule(...); nothing taste-related is hard-coded here.
_TH = db.bot_rule("score.thresholds", {"recommend_at": 4, "candidate_at": 1})
RECOMMEND_AT = int(_TH["recommend_at"])
CANDIDATE_AT = int(_TH["candidate_at"])
BASE_FIT = {"high": 4, "medium": 2, "low": 0, "reject": -2}
BASE_DECISION = {"recommend": 4, "request": 4, "candidate": 2, "ask_owner": 2, "pass": 0, "reject": -2}

# name, regex, points, cap (max decision), explanation
# A regex may be "@interests.<key>": it is filled from config/settings.json interests (see settings.resolve_rx); empty -> signal skipped.
# settings interests.extra_signals (same shape) are appended, so an interest profile can carry its own signals.
import settings as CFG  # noqa: E402
_SIG = db.bot_rule("score.signals", []) + list(CFG.EXTRA_SIGNALS)
SIGNALS = [(x["name"], CFG.resolve_rx(x["regex"]), int(x["points"]), x.get("cap"), x["why"]) for x in _SIG if CFG.resolve_rx(x["regex"])]
FIELDS = {x["name"]: tuple(x["fields"]) for x in _SIG if x.get("fields")}   # optional: match only these event fields (e.g. title, organizer)
exc = {x["name"]: CFG.resolve_rx(x.get("unless")) for x in _SIG if CFG.resolve_rx(x.get("unless"))}
if not SIGNALS:
    print("score.py: WARNING no score.signals in bot_rules; scoring uses base fit only", file=sys.stderr)
STATED_POSITIVE = set(db.bot_rule("score.stated_positive", []))

PAID_RE = re.compile(r"\$\s*[1-9]\d*|paid ticket|get tickets|door ticket|standard ticket", re.I)
RANK = {"pass": 0, "reject": 0, "candidate": 1, "recommend": 2, "request": 2}


def _text(ev: dict) -> str:
    keys = ("title", "organizer", "summary", "venue", "cost_text", "source_url", "registration_url")  # decision_reason excluded: it often names other events
    return " | ".join(str(ev.get(k) or "") for k in keys).lower()


def score_event(ev: dict) -> dict:
    text = _text(ev)
    base_fit = (ev.get("fit") or "").lower()
    base_dec = (ev.get("decision") or "").lower()
    if base_dec in ("pass", "reject"):
        pts = BASE_DECISION[base_dec]
    elif base_fit == "low" and base_dec not in ("recommend", "request"):
        pts = 0
    else:
        pts = max(BASE_FIT.get(base_fit, 1), BASE_DECISION.get(base_dec, 1))
    reasons = [f"base {pts} from curated fit '{base_fit or 'none'}' / decision '{base_dec or 'none'}'"]
    hits, cap = [], None
    for name, rx, p, c, why in SIGNALS:
        if re.search(rx, " | ".join(str(ev.get(k) or "") for k in FIELDS[name]).lower() if name in FIELDS else text):
            if exc.get(name) and re.search(exc[name], text):   # optional "unless" regex on a signal
                continue
            pts += p
            hits.append(name)
            reasons.append(f"{p:+d} {why}")
            if c and (cap is None or RANK[c] < RANK[cap]):
                cap = c
    paid = bool(ev.get("is_paid")) or bool(PAID_RE.search(str(ev.get("cost_text") or "")))
    if paid:
        reasons.append("flag: paid; ask the owner before any ticket")
    if cap == "pass" or pts < CANDIDATE_AT:
        decision = "pass"
    elif pts >= RECOMMEND_AT:
        decision = "recommend"
    else:
        decision = "candidate"
    if cap and RANK[decision] > RANK[cap]:
        decision = cap
        reasons.append(f"capped at {cap}")
    # A curated reject stays reject unless a stated positive rule lifts it to candidate or recommend.
    if base_dec == "reject" and decision != "reject":
        lifted = any(h in STATED_POSITIVE for h in hits) and decision in ("candidate", "recommend")
        if not lifted:
            decision = "reject"
            reasons.append("kept reject: no stated positive rule lifts it")
    fit = "high" if pts >= 5 else "medium" if pts >= 3 else "low" if pts >= 0 else "reject"
    return {"score": pts, "fit": fit, "decision": decision, "reasons": reasons, "signals": hits, "paid_flag": paid}
