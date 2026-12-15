"""Tiny helper for events.db (next to this file, or $EVENT_FINDER_DB). Bots call these instead of writing SQL.

    import db
    db.ACTOR = "Event Finder"                      # or set env EVENT_FINDER_ACTOR
    run = db.start_run("dry_run")                     # later log rows attach to this run automatically
    ev_id, created = db.upsert_event(title="Demo Night", organizer="Example Builders", starts_at="2026-12-20T18:30:00-05:00",
                                     source="luma", source_url="https://luma.com/x", fit="high", decision="recommend")
    db.set_status(ev_id, "pending", evidence="Luma: 'Your registration is pending approval'")
    db.log("asked_owner", "Asked the owner whether to give up the Dec 20 slot.", event_id=ev_id)
    db.finish_run(run, {"luma": "ok", "x": "incomplete"}, candidates_found=12, requested=0)

Every helper writes a plain-English row to activity_log. Pass quiet=True to upsert_event for bulk loads.
Timestamps in: ISO-8601 with offset, "...Z", or a bare "YYYY-MM-DD" (date only: stored as local midnight (settings timezone), starts_at_is_date_only=1).
Timestamps out: always UTC "YYYY-MM-DDTHH:MM:SSZ". Run "python3 db.py setup" to create the DB from schema.sql and seed rules/defaults.json.
"""
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import settings  # noqa: E402
DB_PATH = Path(os.environ.get("EVENT_FINDER_DB") or (HERE / "events.db"))
ET = settings.TZ  # owner time zone (name kept for compatibility)
FMT = "%Y-%m-%dT%H:%M:%SZ"

ACTOR = os.environ.get("EVENT_FINDER_ACTOR", "unknown")
CURRENT_RUN: int | None = None  # set by start_run, cleared by finish_run

COLUMNS = {
    "title", "organizer", "source", "source_url", "registration_url", "starts_at", "ends_at", "starts_at_is_date_only",
    "venue", "neighborhood", "is_remote", "cost_text", "is_paid", "format", "fit", "highlighted", "decision",
    "decision_reason", "summary", "conflicts", "home_by_check", "next_action", "next_check_at", "last_checked_at",
    "dossier_url", "internal_notes", "created_at", "city_day", "plan_slot",
}
TIME_COLUMNS = ("starts_at", "ends_at", "next_check_at", "last_checked_at", "created_at")
QUIET_FIELDS = {"last_checked_at", "starts_at_is_date_only"}  # changes to these alone are not worth a log line


def now() -> str:
    return datetime.now(timezone.utc).strftime(FMT)


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA busy_timeout = 30000")
    return con


def init() -> None:
    con = connect()
    con.executescript((HERE / "schema.sql").read_text())
    con.close()


def to_utc(value: str) -> tuple[str, bool]:
    """Return (UTC ISO string, was_date_only)."""
    value = value.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        local = datetime.fromisoformat(value).replace(tzinfo=ET)
        return local.astimezone(timezone.utc).strftime(FMT), True
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ET)
    return dt.astimezone(timezone.utc).strftime(FMT), False


def _norm_title(title: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", title.lower())).strip()


def et_date(utc_iso: str) -> str:
    return datetime.strptime(utc_iso, FMT).replace(tzinfo=timezone.utc).astimezone(ET).strftime("%Y-%m-%d")


def dedupe_key(organizer: str | None, starts_at_utc: str | None, title: str) -> str:
    """lower(organizer)|local date|normalized title. Undated events use 'undated'."""
    day = et_date(starts_at_utc) if starts_at_utc else "undated"
    return f"{(organizer or '').strip().lower()}|{day}|{_norm_title(title)}"


def _insert_log(con: sqlite3.Connection, action: str, summary: str, event_id=None, run_id=None, actor=None,
                evidence_url=None, details=None) -> None:
    con.execute(
        "INSERT INTO activity_log (run_id, event_id, actor, action, summary, evidence_url, details_json) VALUES (?,?,?,?,?,?,?)",
        (run_id if run_id is not None else CURRENT_RUN, event_id, actor or ACTOR, action, summary, evidence_url,
         json.dumps(details) if details is not None else None))


def log(action: str, summary: str, event_id: str | None = None, run_id: int | None = None, actor: str | None = None,
        evidence_url: str | None = None, details: dict | None = None) -> None:
    """Write one audit line. summary is one plain-English sentence. action is one of the activity_log CHECK values."""
    con = connect()
    with con:
        _insert_log(con, action, summary, event_id, run_id, actor, evidence_url, details)


def _clean(fields: dict) -> dict:
    unknown = set(fields) - COLUMNS
    if unknown:
        raise ValueError(f"unknown event fields: {sorted(unknown)} (status goes through set_status, feedback through record_feedback)")
    out = {k: v for k, v in fields.items() if v is not None}
    for k in TIME_COLUMNS:
        if k in out:
            out[k], date_only = to_utc(out[k])
            if k == "starts_at":
                out["starts_at_is_date_only"] = int(date_only)
    for k in ("is_remote", "is_paid", "highlighted"):
        if k in out:
            out[k] = int(bool(out[k]))
    return out


def upsert_event(quiet: bool = False, **fields) -> tuple[str, bool]:
    """Insert, or update the existing row with the same dedupe_key. Only non-None fields overwrite.
    Never changes status of an existing row (use set_status). Returns (event_id, created)."""
    if not fields.get("title"):
        raise ValueError("title is required")
    data = _clean(fields)
    key = dedupe_key(data.get("organizer"), data.get("starts_at"), data["title"])
    con = connect()
    with con:
        row = con.execute("SELECT * FROM events WHERE dedupe_key = ?", (key,)).fetchone()
        if row is None and data.get("organizer"):
            # rows imported without an organizer carry an empty-organizer key; adopt them
            legacy = dedupe_key(None, data.get("starts_at"), data["title"])
            row = con.execute("SELECT * FROM events WHERE dedupe_key = ?", (legacy,)).fetchone()
        if row is not None and row["merged_into"]:
            # this key belongs to a merged duplicate: update the row it was merged into instead
            row = con.execute("SELECT * FROM events WHERE id = ?", (row["merged_into"],)).fetchone()
            data.pop("title", None); data.pop("organizer", None); data.pop("starts_at", None); data.pop("starts_at_is_date_only", None)
            key = row["dedupe_key"]
        data["dedupe_key"] = key
        if row:
            changed = [k for k, v in data.items() if row[k] != v]
            if changed:
                sets = ", ".join(f"{k} = ?" for k in changed)
                con.execute(f"UPDATE events SET {sets} WHERE id = ?", (*[data[k] for k in changed], row["id"]))
            if not quiet and set(changed) - QUIET_FIELDS - {"dedupe_key"}:
                shown = sorted(set(changed) - QUIET_FIELDS - {"dedupe_key"})
                _insert_log(con, "reviewed", f"Updated '{row['title']}': changed {', '.join(shown)}.", row["id"],
                            evidence_url=data.get("source_url"), details={"changed": shown})
                _log_decision_moves(con, row, data)
            return row["id"], False
        cols = ", ".join(data)
        marks = ", ".join("?" for _ in data)
        ev_id = con.execute(f"INSERT INTO events ({cols}) VALUES ({marks}) RETURNING id", tuple(data.values())).fetchone()["id"]
        con.execute("INSERT INTO status_history (event_id, from_status, to_status, evidence) VALUES (?, NULL, 'discovered', ?)",
                    (ev_id, "created by upsert_event"))
        if not quiet:
            _insert_log(con, "pulled", f"Found new event '{data['title']}' via {data.get('source', 'other')}.", ev_id,
                        evidence_url=data.get("source_url"))
            _log_decision_moves(con, None, data, ev_id)
        return ev_id, True


def update_event(event_id: str, quiet: bool = False, **fields) -> bool:
    """Update ONE existing row by id (upsert_event can't move a row whose date/title/organizer changed: that changes the dedupe_key and would
    create a duplicate). Only non-None fields overwrite; status stays with set_status. Recomputes dedupe_key; raises ValueError if the new key
    already belongs to another row (merge those instead). Logs one 'reviewed' line. Returns True if anything changed."""
    data = _clean(fields)
    con = connect()
    with con:
        row = con.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        if row is None:
            raise KeyError(f"no event {event_id}")
        title = data.get("title", row["title"])
        org = data.get("organizer", row["organizer"])
        start = data.get("starts_at", row["starts_at"])
        key = dedupe_key(org, start, title)
        if key != row["dedupe_key"] and (set(data) & {"title", "organizer", "starts_at"}):
            clash = con.execute("SELECT id FROM events WHERE dedupe_key = ? AND id != ?", (key, event_id)).fetchone()
            if clash:
                raise ValueError(f"dedupe_key clash with event {clash['id']} for {key!r}")
            data["dedupe_key"] = key
        changed = [k for k, v in data.items() if row[k] != v]
        if not changed:
            return False
        con.execute(f"UPDATE events SET {', '.join(f'{k} = ?' for k in changed)} WHERE id = ?", (*[data[k] for k in changed], event_id))
        shown = sorted(set(changed) - QUIET_FIELDS - {"dedupe_key"})
        if not quiet and shown:
            _insert_log(con, "reviewed", f"Updated '{row['title']}': changed {', '.join(shown)}.", event_id,
                        evidence_url=data.get("source_url"), details={"changed": shown})
        return True


def _log_decision_moves(con, old, data, ev_id=None) -> None:
    eid = ev_id or old["id"]
    title = data.get("title") or old["title"]
    why = data.get("decision_reason") or (old["decision_reason"] if old else None) or "no reason given"
    if data.get("highlighted") == 1 and not (old and old["highlighted"]):
        _insert_log(con, "highlighted", f"Highlighted '{title}' as worth the owner's time ({why}).", eid)
    if data.get("decision") in ("reject", "pass") and not (old and old["decision"] == data["decision"]):
        verb = "Rejected" if data["decision"] == "reject" else "Passed on"
        _insert_log(con, "rejected", f"{verb} '{title}': {why}.", eid)


def set_status(event_id: str, to_status: str, evidence: str = "", evidence_url: str | None = None) -> bool:
    """Change status, append to status_history, and log it. Returns False if the status is already to_status."""
    con = connect()
    with con:
        row = con.execute("SELECT title, status FROM events WHERE id = ?", (event_id,)).fetchone()
        if row is None:
            raise KeyError(f"no event {event_id}")
        if row["status"] == to_status:
            return False
        con.execute("UPDATE events SET status = ?, last_checked_at = ? WHERE id = ?", (to_status, now(), event_id))
        con.execute("INSERT INTO status_history (event_id, from_status, to_status, evidence) VALUES (?, ?, ?, ?)",
                    (event_id, row["status"], to_status, evidence))
        _insert_log(con, "status_changed", f"'{row['title']}' moved from {row['status']} to {to_status}"
                    + (f" ({evidence})." if evidence else "."), event_id, evidence_url=evidence_url,
                    details={"from": row["status"], "to": to_status})
        return True


def record_feedback(event_id: str, text: str) -> None:
    """Store the owner's own words about an event (appends if there is already feedback) and log it."""
    con = connect()
    with con:
        row = con.execute("SELECT title, owner_feedback FROM events WHERE id = ?", (event_id,)).fetchone()
        if row is None:
            raise KeyError(f"no event {event_id}")
        full = f"{row['owner_feedback']}\n{text}" if row["owner_feedback"] else text
        con.execute("UPDATE events SET owner_feedback = ?, feedback_at = ? WHERE id = ?", (full, now(), event_id))
        _insert_log(con, "owner_feedback", f"Owner said about '{row['title']}': {text[:160]}", event_id)


def add_preference(kind: str, dimension: str, value: str, weight: int = 1, source: str = "owner_feedback",
                   example_event_id: str | None = None, note: str | None = None) -> None:
    """Teach the bot a want/avoid/neutral. Re-adding the same (kind, dimension, value, source) updates weight and note."""
    con = connect()
    with con:
        con.execute(
            "INSERT INTO preferences (kind, dimension, value, weight, source, example_event_id, note) VALUES (?,?,?,?,?,?,?) "
            "ON CONFLICT(kind, dimension, value, source) DO UPDATE SET weight = excluded.weight, note = excluded.note, "
            "example_event_id = COALESCE(excluded.example_event_id, example_event_id)",
            (kind, dimension, value, weight, source, example_event_id, note))
        _insert_log(con, "note", f"Learned a preference: {kind} {dimension} '{value}' (weight {weight}, from {source}).",
                    example_event_id)


def start_run(mode: str, notes: str | None = None) -> int:
    global CURRENT_RUN
    con = connect()
    with con:
        run_id = con.execute("INSERT INTO sweep_runs (mode, notes) VALUES (?, ?) RETURNING id", (mode, notes)).fetchone()["id"]
        _insert_log(con, "note", f"Started a {mode.replace('_', ' ')} sweep (run {run_id}).", run_id=run_id)
    CURRENT_RUN = run_id
    return run_id


def finish_run(run_id: int, sources_checked: dict[str, str], candidates_found: int = 0, requested: int = 0,
               notes: str | None = None) -> None:
    """sources_checked: {source: 'ok'|'incomplete'|'inaccessible'|'stale'}. Logs one line per source plus a wrap-up."""
    global CURRENT_RUN
    bad = set(sources_checked.values()) - {"ok", "incomplete", "inaccessible", "stale"}
    if bad:
        raise ValueError(f"bad source states: {bad}")
    con = connect()
    with con:
        con.execute(
            "UPDATE sweep_runs SET finished_at = ?, sources_checked = ?, candidates_found = ?, requested = ?, "
            "notes = COALESCE(?, notes) WHERE id = ?",
            (now(), json.dumps(sources_checked), candidates_found, requested, notes, run_id))
        for src, state in sources_checked.items():
            if state == "ok":
                _insert_log(con, "source_checked", f"Checked {src}: fully covered.", run_id=run_id)
            else:
                _insert_log(con, "source_failed", f"{src} was {state}, so coverage is not complete.", run_id=run_id)
        _insert_log(con, "note", f"Finished run {run_id}: {candidates_found} candidates found, {requested} seats requested.",
                    run_id=run_id)
    if CURRENT_RUN == run_id:
        CURRENT_RUN = None


def set_planning_rule(key: str, value: str, note: str | None = None) -> None:
    """Set or change one planning rule (the owner's instruction) and log it."""
    con = connect()
    with con:
        old = con.execute("SELECT value FROM planning_rules WHERE key = ?", (key,)).fetchone()
        con.execute("INSERT INTO planning_rules (key, value, note) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET "
                    "value = excluded.value, note = COALESCE(excluded.note, note)", (key, value, note))
        _insert_log(con, "note", f"Planning rule {key}: {old['value'] if old else '(none)'} -> {value}.")



# ---------------------------------------------------------------- rules, modes, merges (cleanup, Dec 14 2026)

def migrate() -> None:
    """Bring an existing DB up to schema.sql (adds new columns first, then re-runs the idempotent schema)."""
    con = connect()
    cols = {r["name"] for r in con.execute("PRAGMA table_info(events)")}
    with con:
        if "merged_into" not in cols:
            con.execute("ALTER TABLE events ADD COLUMN merged_into TEXT REFERENCES events(id)")
    con.executescript((HERE / "schema.sql").read_text())
    con.close()


def get_planning_rules() -> dict[str, str]:
    con = connect()
    out = {r["key"]: r["value"] for r in con.execute("SELECT key, value FROM planning_rules")}
    con.close()
    return out


def planning_limit(key: str) -> int | None:
    """Numeric planning rule, or None when unset or non-numeric (e.g. 'no cap' = unlimited)."""
    v = (get_planning_rules().get(key) or "").strip()
    return int(v) if v.isdigit() else None


def get_preferences(kind: str | None = None) -> list[dict]:
    con = connect()
    q = "SELECT * FROM preferences" + (" WHERE kind = ?" if kind else "") + " ORDER BY weight DESC, id"
    out = [dict(r) for r in con.execute(q, (kind,) if kind else ())]
    con.close()
    return out


BOT_RULE_CATEGORIES = ("operating", "anti_job", "confirmation", "source", "registration", "scoring", "records", "dossier")


def set_bot_rule(key: str, category: str, rule: str, source: str = "owner", quiet: bool = False) -> bool:
    """Create or change one operating rule. Logs the change. Returns True if anything changed."""
    if category not in BOT_RULE_CATEGORIES:
        raise ValueError(f"category must be one of {BOT_RULE_CATEGORIES}")
    con = connect()
    with con:
        old = con.execute("SELECT category, rule, source FROM bot_rules WHERE key = ?", (key,)).fetchone()
        if old and (old["category"], old["rule"], old["source"]) == (category, rule, source):
            return False
        con.execute("INSERT INTO bot_rules (key, category, rule, source, updated_at) VALUES (?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET "
                    "category = excluded.category, rule = excluded.rule, source = excluded.source, updated_at = excluded.updated_at",
                    (key, category, rule, source, now()))
        if not quiet:
            _insert_log(con, "note", f"Bot rule {key} ({category}) {'changed' if old else 'added'}: {rule[:140]}",
                        details={"key": key, "old": old["rule"] if old else None})
        return True


def get_bot_rules(category: str | None = None) -> dict[str, str]:
    """{key: rule} for one category (or all)."""
    con = connect()
    q = "SELECT key, rule FROM bot_rules" + (" WHERE category = ?" if category else "") + " ORDER BY category, key"
    out = {r["key"]: r["rule"] for r in con.execute(q, (category,) if category else ())}
    con.close()
    return out


def bot_rule(key: str, default=None):
    """One rule's text; JSON values (lists/dicts/numbers) are decoded. Returns default when missing or the table is absent."""
    try:
        con = connect()
        r = con.execute("SELECT rule FROM bot_rules WHERE key = ?", (key,)).fetchone()
        con.close()
    except sqlite3.OperationalError:
        return default
    if r is None:
        return default
    try:
        return json.loads(r["rule"])
    except ValueError:
        return r["rule"]


MODE_CAPABILITIES = ("overall", "seat_requests", "calendar_adds", "assistant_blocks")


def get_mode(capability: str = "overall") -> str:
    """'live' or 'dry_run'. Unknown capability or missing table = 'dry_run' (fail safe)."""
    try:
        con = connect()
        r = con.execute("SELECT mode FROM bot_mode WHERE capability = ?", (capability,)).fetchone()
        con.close()
    except sqlite3.OperationalError:
        return "dry_run"
    return r["mode"] if r else "dry_run"


def set_mode(capability: str, value: str, note: str | None = None) -> bool:
    """Flip one capability between 'dry_run' and 'live'. Only on the owner's own say-so. Logs every change."""
    if capability not in MODE_CAPABILITIES:
        raise ValueError(f"capability must be one of {MODE_CAPABILITIES}")
    if value not in ("dry_run", "live"):
        raise ValueError("value must be 'dry_run' or 'live'")
    con = connect()
    with con:
        old = con.execute("SELECT mode FROM bot_mode WHERE capability = ?", (capability,)).fetchone()
        if old and old["mode"] == value and note is None:
            return False
        con.execute("INSERT INTO bot_mode (capability, mode, note, updated_at) VALUES (?,?,?,?) ON CONFLICT(capability) DO UPDATE SET "
                    "mode = excluded.mode, note = COALESCE(excluded.note, note), updated_at = excluded.updated_at",
                    (capability, value, note, now()))
        _insert_log(con, "note", f"Mode {capability}: {old['mode'] if old else '(none)'} -> {value}" + (f" ({note})." if note else "."),
                    details={"capability": capability, "from": old["mode"] if old else None, "to": value})
        return old is None or old["mode"] != value


def get_modes() -> dict[str, str]:
    con = connect()
    out = {r["capability"]: r["mode"] for r in con.execute("SELECT capability, mode FROM bot_mode")}
    con.close()
    return out


STATUS_RANK = {"attended": 9, "confirmed": 8, "pending": 7, "waitlisted": 6, "declined": 5, "full": 4, "withdrawn": 3,
               "access_failed": 2, "discovered": 1, "skipped": 0}
MERGE_FILL = ("organizer", "registration_url", "source_url", "ends_at", "venue", "neighborhood", "cost_text", "is_paid", "summary",
              "conflicts", "home_by_check", "next_action", "dossier_url", "city_day", "plan_slot", "decision_reason")


def merged_ids(event_id: str) -> list[str]:
    """event_id plus every row merged into it (recursively). Readers use this to show one combined history."""
    con = connect()
    ids, todo = [event_id], [event_id]
    while todo:
        cur = todo.pop()
        for r in con.execute("SELECT id FROM events WHERE merged_into = ?", (cur,)):
            ids.append(r["id"]); todo.append(r["id"])
    con.close()
    return ids


def merge_events(keep_id: str, drop_id: str, reason: str) -> None:
    """Fold a duplicate row into the one we keep.
    status_history and activity_log are append-only, so history is moved logically: drop.merged_into = keep, and readers
    (merged_ids) show both rows' history on the kept event. Feedback text is appended to the kept row, every email link is
    re-logged on the kept row, blank fields on the kept row are filled from the dropped one, and the kept row takes the
    stronger status (e.g. pending beats discovered). The dropped row becomes status 'skipped', decision 'pass',
    reason 'merged into <keep_id>'. Logs one line on each row."""
    if keep_id == drop_id:
        raise ValueError("keep_id and drop_id are the same")
    con = connect()
    keep = con.execute("SELECT * FROM events WHERE id = ?", (keep_id,)).fetchone()
    drop = con.execute("SELECT * FROM events WHERE id = ?", (drop_id,)).fetchone()
    if keep is None or drop is None:
        raise KeyError(f"missing event: {keep_id if keep is None else drop_id}")
    if keep["merged_into"]:
        raise ValueError(f"keep row {keep_id} is itself merged into {keep['merged_into']}")
    if drop["merged_into"]:
        con.close()
        return
    emails = [dict(r) for r in con.execute("SELECT * FROM activity_log WHERE event_id = ? AND action = 'email_received' ORDER BY id", (drop_id,))]
    con.close()
    fill = {k: drop[k] for k in MERGE_FILL if drop[k] not in (None, "") and keep[k] in (None, "")}
    if fill:
        update_event(keep_id, quiet=True, **{k: v for k, v in fill.items()})
    if drop["owner_feedback"]:
        record_feedback(keep_id, f"[from merged duplicate {drop_id[:8]}] {drop['owner_feedback']}")
    if STATUS_RANK.get(drop["status"], 0) > STATUS_RANK.get(keep["status"], 0):
        set_status(keep_id, drop["status"], evidence=f"carried over from merged duplicate {drop_id[:8]} ('{drop['title']}')")
    con = connect()
    with con:
        for e in emails:
            _insert_log(con, "email_received", e["summary"], keep_id, run_id=e["run_id"], actor=e["actor"], evidence_url=e["evidence_url"],
                        details={"copied_from_event": drop_id, "original_log_id": e["id"]})
        con.execute("UPDATE events SET merged_into = ?, decision = 'pass', decision_reason = ? WHERE id = ?",
                    (keep_id, f"merged into {keep_id}: {reason}", drop_id))
        _insert_log(con, "note", f"Merged duplicate '{drop['title']}' ({drop_id[:8]}) into '{keep['title']}' ({keep_id[:8]}): {reason}.",
                    keep_id, details={"keep": keep_id, "drop": drop_id, "filled": sorted(fill), "emails_copied": len(emails)})
    if drop["status"] != "skipped":
        set_status(drop_id, "skipped", evidence=f"merged into {keep_id}")


# ---------- seeding from rules/defaults.json + config/ ----------
def _render(v, ctx):
    if isinstance(v, str):
        for k, x in ctx.items():
            v = v.replace("{" + k + "}", x)
        return v
    return v


def seed_context() -> dict:
    S = settings.S
    cal = S.get("calendars") or {}
    asst = S.get("assistant") or {}
    reg_path = next((p for p in (settings.CONFIG / "registration.json", settings.CONFIG / "registration.example.json") if p.exists()), None)
    reg = {k: v for k, v in (json.loads(reg_path.read_text()) if reg_path else {}).items() if not k.startswith("_")}
    if reg.get("phone") and "VAULT" not in str(reg["phone"]).upper():
        raise SystemExit("config/registration.json has a phone number. Move it to the vault and set phone to 'VAULT'.")
    return {
        "CITY": settings.HOME_CITY,
        "INTERESTS": (settings.INTERESTS.get("summary") or "events"),
        "REG_EMAIL": S.get("registration_email") or "the owner's registration email (set at onboarding)",
        "COMMUTE_NOTE": S.get("commute_note") or "not set",
        "PRIORITY_COMMITMENTS": ", ".join(S.get("priority_commitments") or []) or "none set",
        "OFF_LIMITS": ", ".join(cal.get("off_limits") or []) or "none listed",
        "ADD_TO_CALENDAR": cal.get("add_confirmed_to") or "primary",
        "ASSISTANT": (asst.get("name") or "not configured") if asst.get("enabled") else "not configured",
        "REGISTRATION_ANSWERS": json.dumps(reg, ensure_ascii=False),
    }


def seed_defaults(force: bool = False) -> dict:
    """Seed bot_rules, planning_rules, preferences and bot_mode from rules/defaults.json, filled from config/.
    Existing rows are kept unless force=True (modes are never flipped to live by seeding)."""
    d = json.loads((HERE / "rules" / "defaults.json").read_text())
    ctx = seed_context()
    counts = {"bot_rules": 0, "planning_rules": 0, "preferences": 0, "bot_mode": 0}
    con = connect()
    have_rules = {r[0] for r in con.execute("SELECT key FROM bot_rules")}
    have_plan = {r[0] for r in con.execute("SELECT key FROM planning_rules")}
    con.close()
    for key, cat, rule in d["bot_rules"]:
        if force or key not in have_rules:
            val = rule if isinstance(rule, str) else json.dumps(rule, ensure_ascii=False)
            set_bot_rule(key, cat, _render(val, ctx), source="default", quiet=True)
            counts["bot_rules"] += 1
    con = connect()
    with con:
        for key, (val, note) in d["planning_rules"].items():
            if force or key not in have_plan:
                con.execute("INSERT INTO planning_rules (key, value, note) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, note=excluded.note",
                            (key, _render(val, ctx), note))
                counts["planning_rules"] += 1
        for kind, dim, value, weight, note in d["preferences"]:
            cur = con.execute("INSERT OR IGNORE INTO preferences (kind, dimension, value, weight, source, note) VALUES (?,?,?,?,?,?)",
                              (kind, dim, value, weight, "default", note))
            counts["preferences"] += cur.rowcount
        # Interest taste from config/settings.json interests (onboarding): wanted / avoided formats and avoided topics.
        I = settings.INTERESTS
        interest_prefs = ([("want", "format", f, 3, "from your interests (settings interests.formats_want)") for f in I.get("formats_want") or []]
                          + [("avoid", "format", f, 2, "from your interests (settings interests.formats_avoid)") for f in I.get("formats_avoid") or []]
                          + [("avoid", "topic", k, 2, "from your interests (settings interests.avoid_keywords)") for k in I.get("avoid_keywords") or []])
        for kind, dim, value, weight, note in interest_prefs:
            cur = con.execute("INSERT OR IGNORE INTO preferences (kind, dimension, value, weight, source, note) VALUES (?,?,?,?,?,?)",
                              (kind, dim, value, weight, "onboarding", note))
            counts["preferences"] += cur.rowcount
        for cap, (mode, note) in d["bot_mode"].items():
            cur = con.execute("INSERT OR IGNORE INTO bot_mode (capability, mode, note) VALUES (?,?,?)", (cap, "dry_run", note))
            counts["bot_mode"] += cur.rowcount
        _insert_log(con, "note", f"Seeded defaults from rules/defaults.json: {counts}.")
    return counts


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "init":
        init()
        print(f"ok: {DB_PATH}")
    elif cmd == "seed":
        print(seed_defaults(force="--force" in sys.argv))
    elif cmd == "setup":
        init(); print(seed_defaults()); print(f"ok: {DB_PATH}")
    else:
        sys.exit("usage: python3 db.py init | seed [--force] | setup   (setup = init + seed)")

