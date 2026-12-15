-- Event Finder database. SQLite 3.35+. All timestamps are TEXT ISO-8601 UTC: YYYY-MM-DDTHH:MM:SSZ.
-- Apply with: python3 db.py init   (idempotent), then python3 db.py seed (rules/defaults.json)
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS events (
  id                   TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(4)) || '-' || hex(randomblob(2)) || '-4' || substr(hex(randomblob(2)),2) || '-' || substr('89ab', abs(random()) % 4 + 1, 1) || substr(hex(randomblob(2)),2) || '-' || hex(randomblob(6)))),
  title                TEXT NOT NULL,
  organizer            TEXT,
  source               TEXT NOT NULL DEFAULT 'other' CHECK (source IN ('luma','local_guide','aggregator','partiful','meetup','eventbrite','cerebral_valley','ics','x','direct','email','other')),
  source_url           TEXT,
  registration_url     TEXT,
  starts_at            TEXT CHECK (starts_at IS NULL OR starts_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]Z'),
  ends_at              TEXT CHECK (ends_at IS NULL OR ends_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]Z'),
  starts_at_is_date_only INTEGER NOT NULL DEFAULT 0 CHECK (starts_at_is_date_only IN (0,1)), -- 1: only the date is known; starts_at is local midnight (settings timezone) in UTC
  venue                TEXT,
  neighborhood         TEXT,
  is_remote            INTEGER NOT NULL DEFAULT 0 CHECK (is_remote IN (0,1)),
  cost_text            TEXT,
  is_paid              INTEGER CHECK (is_paid IS NULL OR is_paid IN (0,1)), -- NULL = unknown
  format               TEXT NOT NULL DEFAULT 'other' CHECK (format IN ('demo','hackathon','workshop','panel','mixer','social','conference','dinner','other')),
  fit                  TEXT CHECK (fit IS NULL OR fit IN ('high','medium','low','reject')),
  highlighted          INTEGER NOT NULL DEFAULT 0 CHECK (highlighted IN (0,1)),
  decision             TEXT NOT NULL DEFAULT 'candidate' CHECK (decision IN ('candidate','recommend','request','pass','reject','ask_owner')),
  decision_reason      TEXT,
  summary              TEXT,   -- public-safe one-paragraph description
  status               TEXT NOT NULL DEFAULT 'discovered' CHECK (status IN ('discovered','pending','waitlisted','confirmed','declined','full','withdrawn','attended','skipped','access_failed')),
  conflicts            TEXT,
  home_by_check        TEXT,
  next_action          TEXT,
  next_check_at        TEXT,
  last_checked_at      TEXT,
  dossier_url          TEXT,
  owner_feedback        TEXT,   -- the owner's own words about this event (verdicts, corrections)
  feedback_at          TEXT,
  city_day             TEXT CHECK (city_day IS NULL OR city_day GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'), -- local date the owner is out in the city for this event
  plan_slot            TEXT CHECK (plan_slot IS NULL OR plan_slot IN ('day','evening')),
  internal_notes       TEXT,   -- SENSITIVE: never show on share-safe views
  merged_into          TEXT REFERENCES events(id),  -- set by db.merge_events(): this row is a duplicate of that one
  dedupe_key           TEXT NOT NULL UNIQUE,  -- lower(organizer)|YYYY-MM-DD (local)|normalized title
  created_at           TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  updated_at           TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE INDEX IF NOT EXISTS events_starts_at ON events(starts_at);
CREATE INDEX IF NOT EXISTS events_status    ON events(status);
CREATE INDEX IF NOT EXISTS events_decision  ON events(decision);
CREATE INDEX IF NOT EXISTS events_city_day  ON events(city_day);

CREATE TRIGGER IF NOT EXISTS events_updated_at AFTER UPDATE ON events
WHEN NEW.updated_at = OLD.updated_at
BEGIN
  UPDATE events SET updated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id = NEW.id;
END;

CREATE TABLE IF NOT EXISTS status_history (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  event_id    TEXT NOT NULL REFERENCES events(id) ON DELETE RESTRICT,
  from_status TEXT CHECK (from_status IS NULL OR from_status IN ('discovered','pending','waitlisted','confirmed','declined','full','withdrawn','attended','skipped','access_failed')),
  to_status   TEXT NOT NULL CHECK (to_status IN ('discovered','pending','waitlisted','confirmed','declined','full','withdrawn','attended','skipped','access_failed')),
  evidence    TEXT,  -- e.g. organizer email subject / link
  changed_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE INDEX IF NOT EXISTS status_history_event ON status_history(event_id, changed_at);
CREATE TRIGGER IF NOT EXISTS status_history_no_update BEFORE UPDATE ON status_history BEGIN SELECT RAISE(ABORT, 'status_history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS status_history_no_delete BEFORE DELETE ON status_history BEGIN SELECT RAISE(ABORT, 'status_history is append-only'); END;

CREATE TABLE IF NOT EXISTS sweep_runs (
  id               INTEGER PRIMARY KEY AUTOINCREMENT,
  started_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  finished_at      TEXT,
  mode             TEXT NOT NULL CHECK (mode IN ('dry_run','live')),
  sources_checked  TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(sources_checked)), -- {"luma":"ok|incomplete|inaccessible|stale", ...}
  candidates_found INTEGER,
  requested        INTEGER,
  notes            TEXT
);

-- Human-readable audit trail. Append-only. One plain-English sentence per row.
CREATE TABLE IF NOT EXISTS activity_log (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  at           TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  run_id       INTEGER REFERENCES sweep_runs(id),
  event_id     TEXT REFERENCES events(id),
  actor        TEXT NOT NULL,  -- bot name
  action       TEXT NOT NULL CHECK (action IN ('source_checked','source_failed','pulled','reviewed','scored','highlighted','rejected','applied','waitlisted','email_received','status_changed','calendar_added','calendar_conflict','asked_owner','owner_feedback','note')),
  summary      TEXT NOT NULL,
  evidence_url TEXT,
  details_json TEXT CHECK (details_json IS NULL OR json_valid(details_json))
);
CREATE INDEX IF NOT EXISTS activity_log_at    ON activity_log(at);
CREATE INDEX IF NOT EXISTS activity_log_event ON activity_log(event_id);
CREATE INDEX IF NOT EXISTS activity_log_run   ON activity_log(run_id);
CREATE TRIGGER IF NOT EXISTS activity_log_no_update BEFORE UPDATE ON activity_log BEGIN SELECT RAISE(ABORT, 'activity_log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS activity_log_no_delete BEFORE DELETE ON activity_log BEGIN SELECT RAISE(ABORT, 'activity_log is append-only'); END;

-- Calibration memory: what the owner wants and avoids. weight 1 (lite) to 3 (strong).
CREATE TABLE IF NOT EXISTS preferences (
  id               INTEGER PRIMARY KEY AUTOINCREMENT,
  kind             TEXT NOT NULL CHECK (kind IN ('want','avoid','neutral')),
  dimension        TEXT NOT NULL CHECK (dimension IN ('format','topic','organizer','venue','size','time_of_day','day_of_week','other')),
  value            TEXT NOT NULL,
  weight           INTEGER NOT NULL DEFAULT 1,
  source           TEXT NOT NULL CHECK (source IN ('default','onboarding','owner_feedback')),
  example_event_id TEXT REFERENCES events(id),
  note             TEXT,
  created_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  UNIQUE (kind, dimension, value, source)
);

-- Scheduling limits the bot plans against.
CREATE TABLE IF NOT EXISTS planning_rules (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  note  TEXT
);
-- Seeded by python3 db.py seed from rules/defaults.json.

-- Preferences are seeded by python3 db.py seed from rules/defaults.json and grow from owner feedback.

-- Highlighted first, then upcoming by start time. No internal_notes. Safe to share.
DROP VIEW IF EXISTS board;
CREATE VIEW board AS
SELECT id, title, organizer, source, source_url, registration_url, starts_at, ends_at, starts_at_is_date_only,
       venue, neighborhood, is_remote, cost_text, is_paid, format, fit, highlighted, decision, decision_reason,
       summary, status, conflicts, home_by_check, next_action, next_check_at, last_checked_at, dossier_url,
       city_day, plan_slot
FROM events
WHERE merged_into IS NULL AND (starts_at IS NULL OR starts_at >= strftime('%Y-%m-%dT%H:%M:%SZ','now'))
ORDER BY highlighted DESC, starts_at IS NULL, starts_at;

-- What we turned down and why. No internal_notes.
CREATE VIEW IF NOT EXISTS rejected AS
SELECT id, title, organizer, source, source_url, starts_at, venue, fit, decision,
       COALESCE(decision_reason, summary) AS reason, status, last_checked_at
FROM events
WHERE fit = 'reject' OR decision IN ('pass','reject')
ORDER BY starts_at DESC;

-- Per day: how many things the bots did, by kind. Day is box-local time: set the box clock to the owner's time zone.
CREATE VIEW IF NOT EXISTS daily_activity AS
SELECT date(at, 'localtime') AS day,
       COUNT(*) AS entries,
       SUM(action = 'source_checked')  AS sources_checked,
       SUM(action = 'source_failed')   AS sources_failed,
       SUM(action = 'pulled')          AS pulled,
       SUM(action IN ('reviewed','scored')) AS reviewed,
       SUM(action = 'highlighted')     AS highlighted,
       SUM(action = 'rejected')        AS rejected,
       SUM(action = 'applied')         AS applied,
       SUM(action = 'waitlisted')      AS waitlisted,
       SUM(action = 'email_received')  AS emails,
       SUM(action = 'status_changed')  AS status_changes,
       SUM(action IN ('calendar_added','calendar_conflict')) AS calendar,
       SUM(action = 'asked_owner')      AS asked_owner,
       SUM(action = 'owner_feedback')   AS owner_feedback,
       SUM(action = 'note')            AS notes,
       group_concat(DISTINCT actor)    AS actors
FROM activity_log
GROUP BY day
ORDER BY day DESC;

-- Per ISO week (Monday start): confirmed + pending events, city days used (in-person events only), weekdays still free.
-- Day of an event = city_day if set, else its local date. Limits come from planning_rules.
-- max_events_per_week: a number caps events; 'no cap' (or anything non-numeric) means unlimited (NULL here).
-- The city-day cap and the free-weekday minimum are what flag a week. Merged duplicates are excluded.
DROP VIEW IF EXISTS week_plan;
CREATE VIEW week_plan AS
WITH lim AS (
  SELECT
    (SELECT CASE WHEN trim(value) GLOB '[0-9]*' AND trim(value) NOT GLOB '*[^0-9]*' THEN CAST(value AS INTEGER) END FROM planning_rules WHERE key = 'max_events_per_week')    AS max_events,
    (SELECT CASE WHEN trim(value) GLOB '[0-9]*' AND trim(value) NOT GLOB '*[^0-9]*' THEN CAST(value AS INTEGER) END FROM planning_rules WHERE key = 'max_city_days_per_week') AS max_city_days,
    (SELECT CASE WHEN trim(value) GLOB '[0-9]*' AND trim(value) NOT GLOB '*[^0-9]*' THEN CAST(value AS INTEGER) END FROM planning_rules WHERE key = 'min_free_weekdays')      AS min_free_weekdays
), ev AS (
  SELECT status, is_remote, COALESCE(city_day, date(starts_at, 'localtime')) AS d
  FROM events
  WHERE status IN ('confirmed','pending') AND starts_at IS NOT NULL AND merged_into IS NULL
), wk AS (
  SELECT date(d, '-6 days', 'weekday 1') AS week_start, status, is_remote, d FROM ev
), agg AS (
  SELECT week_start,
         SUM(status = 'confirmed') AS confirmed,
         SUM(status = 'pending')   AS pending,
         COUNT(DISTINCT CASE WHEN is_remote = 0 THEN d END) AS city_days_used,
         5 - COUNT(DISTINCT CASE WHEN is_remote = 0 AND CAST(strftime('%w', d) AS INTEGER) BETWEEN 1 AND 5 THEN d END) AS free_weekdays_left
  FROM wk GROUP BY week_start
)
SELECT week_start,
       strftime('%G-W%V', week_start) AS iso_week,
       confirmed, pending, city_days_used, free_weekdays_left,
       lim.max_events, lim.max_city_days, lim.min_free_weekdays,
       CASE WHEN (lim.max_events IS NOT NULL AND confirmed + pending > lim.max_events)
              OR (lim.max_city_days IS NOT NULL AND city_days_used > lim.max_city_days)
              OR (lim.min_free_weekdays IS NOT NULL AND free_weekdays_left < lim.min_free_weekdays)
            THEN 1 ELSE 0 END AS over_limit
FROM agg, lim
ORDER BY week_start;

-- Operating rules, anti-jobs, confirmation criteria, source rules, registration answers, scoring knobs.
-- Taste lives in preferences; scheduling limits in planning_rules. Change rows with db.set_bot_rule().
CREATE TABLE IF NOT EXISTS bot_rules (
  key        TEXT PRIMARY KEY,
  category   TEXT NOT NULL CHECK (category IN ('operating','anti_job','confirmation','source','registration','scoring','records','dossier')),
  rule       TEXT NOT NULL,
  source     TEXT NOT NULL DEFAULT 'owner',   -- e.g. 'default', 'onboarding', 'owner 2027-01-05'
  updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

-- One mode per capability. 'live' lets the bot act; 'dry_run' means log and queue only. Change with db.set_mode().
CREATE TABLE IF NOT EXISTS bot_mode (
  capability TEXT PRIMARY KEY,
  mode       TEXT NOT NULL CHECK (mode IN ('dry_run','live')),
  note       TEXT,
  updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
INSERT OR IGNORE INTO bot_mode (capability, mode, note) VALUES
  ('overall',          'dry_run', 'sweep runs are logged with this mode; while dry_run the bot messages nobody but the owner'),
  ('seat_requests',    'dry_run', 'registering / requesting seats on the bot''s own initiative; a per-event "register me" from the owner is always allowed'),
  ('calendar_adds',    'dry_run', 'putting confirmed events on the owner''s own calendar (no guests, no notifications)'),
  ('assistant_blocks', 'dry_run', 'asking the owner''s assistant (if configured) to block evenings on a shared calendar');
