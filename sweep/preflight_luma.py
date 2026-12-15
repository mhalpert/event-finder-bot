#!/usr/bin/env python3
"""Preflight a Luma event's registration form BEFORE any browser is opened. Read-only, no login, no registration.

  python3 sweep/preflight_luma.py <luma url or slug> [more ...] [--json]
  e.g.  python3 sweep/preflight_luma.py https://luma.com/aic-ny-12-22

Fetches https://api.lu.ma/url?url=<slug> (the same public JSON the event page renders) and lists: availability, approval, price, the
phone / name / wallet requirements, and every registration question with its type, required flag and options. Each question is matched to
the owner's stored answers (bot_rules reg.standard_answers, label patterns in reg.answer_patterns) and flagged:
  ANSWER     a stored answer fits (for a select, it names the option to pick)
  NO ANSWER  required question with no stored answer  -> ask the owner before registering
  optional   unanswerable but not required            -> leave blank
  STOP       paid ticket, terms/waiver/consent/marketing box, wallet address, or anything the anti-jobs say to stop for
Exit code 0 = every required question has a stored answer and nothing says STOP; 2 = something needs the owner; 1 = fetch error.
The owner's phone number is never stored here: a required phone prints "phone: from the vault".
"""
import json, os, re, sys, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

os.environ.setdefault("EVENT_FINDER_ACTOR", "Event Finder")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import db  # noqa: E402

import settings as CFG  # noqa: E402
ET = CFG.TZ
DEFAULT_PATTERNS = []   # [label regex, answer key]; the live list is bot_rules reg.answer_patterns (rules/defaults.json); empty key = never auto-answer
STOP_LABEL = re.compile(r"waiver|consent|i agree|terms|release|marketing|newsletter|subscribe|opt[- ]?in|sponsor|photo|recording|speak|present|panel|id card|passport|wallet", re.I)
STOP_TYPES = {"terms", "agree", "consent", "waiver", "eth_address", "solana_address", "wallet"}


def slug_of(s):
    s = s.strip()
    m = re.search(r"(?:luma\.com|lu\.ma)/([^/?#\s]+)", s)
    return m.group(1) if m else s.strip("/")


def fetch(slug):
    req = urllib.request.Request("https://api.lu.ma/url?url=" + slug, headers={"User-Agent": "Mozilla/5.0 (event-finder-bot; read-only)"})
    d = json.load(urllib.request.urlopen(req, timeout=30))
    if d.get("kind") != "event": raise SystemExit("not an event page: kind=%s" % d.get("kind"))
    return d["data"]


def pick_option(answer, options):
    a = answer.lower()
    for o in options:
        if o.lower() == a: return o
    for o in options:
        if o.lower() in a or a in o.lower(): return o
    return None


def analyze(slug):
    d = fetch(slug)
    ev = d["event"]
    answers = db.bot_rule("reg.standard_answers", {}) or {}
    pats = db.bot_rule("reg.answer_patterns", DEFAULT_PATTERNS)
    start = datetime.fromisoformat(d.get("start_at", ev["start_at"]).replace("Z", "+00:00")).astimezone(ET)
    tickets = d.get("ticket_types") or []
    paid = [t for t in tickets if (t.get("type") not in (None, "free")) or t.get("cents")]
    out = dict(slug=slug, name=ev["name"], starts_et=start.strftime("%a %b %-d, %-I:%M %p ") + CFG.TZ_LABEL, availability=d.get("registration_availability"), sold_out=d.get("sold_out"),
               waitlist=d.get("waitlist_active"), approval=any(t.get("require_approval") for t in tickets), paid=bool(paid),
               price=", ".join("%s %s" % (t.get("name"), ("$%.2f" % (t["cents"] / 100)) if t.get("cents") else t.get("type")) for t in tickets),
               phone_required=d.get("phone_number_requirement") == "required", wallet=bool(d.get("eth_address_requirement") or d.get("solana_address_requirement")),
               name_requirement=d.get("name_requirement"), questions=[], stops=[])
    if out["paid"]: out["stops"].append("PAID ticket (%s): never buy" % out["price"])
    if out["wallet"]: out["stops"].append("wallet address required")
    for q in d.get("registration_questions") or []:
        label, qt, req, opts = q.get("label", ""), q.get("question_type", ""), bool(q.get("required")), q.get("options") or []
        r = dict(id=q.get("id"), label=label, type=qt, required=req, options=opts, multiple=bool(q.get("multiple")), status="", key=None, answer=None)
        if qt in STOP_TYPES or STOP_LABEL.search(label):
            r["status"] = "STOP"; out["stops"].append("%s: %s" % (qt or "question", label[:70]))
        else:
            key = {"linkedin": "linkedin", "github": "github", "company": "company", "phone": "phone"}.get(qt)
            if not key:
                for pat, k in pats:
                    if re.search(pat, label.strip(), re.I): key = k; break
            if key == "phone":
                r.update(status="ANSWER", key="phone", answer="from the vault (not stored here)")
            elif key == "":
                r.update(status="NO ANSWER" if req else "optional", key=None)
            elif key and key in answers:
                a = answers[key]
                if opts:
                    o = pick_option(str(a), opts)
                    if o: r.update(status="ANSWER", key=key, answer=o)
                    else: r.update(status="NO ANSWER" if req else "optional", key=key, answer=None)
                else:
                    r.update(status="ANSWER", key=key, answer=a)
            else:
                r.update(status="NO ANSWER" if req else "optional", key=key)
            if qt == "company" and q.get("collect_job_title"):
                r["extra"] = "job title: %s" % answers.get("job_title", "NO ANSWER")
                if "job_title" not in answers: r["status"] = "NO ANSWER"
        out["questions"].append(r)
    out["missing"] = [q for q in out["questions"] if q["status"] == "NO ANSWER"]
    out["ok"] = not out["missing"] and not out["stops"] and out["availability"] not in ("sold-out",) 
    return out


def show(o):
    print("== %s | %s" % (o["name"], o["starts_et"]))
    print("   availability %s%s%s | approval %s | price %s | phone %s | name %s" % (o["availability"], " (waitlist)" if o["waitlist"] else "", " (SOLD OUT)" if o["sold_out"] else "",
          "required" if o["approval"] else "no", o["price"] or "free", "from the vault" if o["phone_required"] else "not asked", o["name_requirement"] or "-"))
    for q in o["questions"]:
        a = ("-> " + (", ".join(q["answer"]) if isinstance(q["answer"], list) else str(q["answer"]))) if q["answer"] else ""
        print("   [%-9s] %s%s (%s%s)%s %s" % (q["status"], q["label"][:80], "*" if q["required"] else "", q["type"], ", pick " + "/".join(q["options"][:4]) if q["options"] else "", " " + q.get("extra", ""), a[:90]))
    for s in o["stops"]: print("   STOP:", s)
    print("   RESULT:", "ready to register (still needs the owner's go)" if o["ok"] else ("SOLD OUT / closed" if o["availability"] == "sold-out" else "needs the owner: %d required without a stored answer, %d stop(s)" % (len(o["missing"]), len(o["stops"]))))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args: sys.exit(__doc__)
    results, code = [], 0
    for a in args:
        try:
            o = analyze(slug_of(a))
        except Exception as e:
            print("ERROR", a, e); code = max(code, 1); continue
        results.append(o)
        if "--json" not in sys.argv: show(o)
        if not o["ok"]: code = max(code, 2)
    if "--json" in sys.argv: print(json.dumps(results, ensure_ascii=False, indent=1))
    sys.exit(code)


if __name__ == "__main__":
    main()
