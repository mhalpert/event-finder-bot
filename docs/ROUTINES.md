# Routines

Four routines run the bot. Each reads its permissions from the `bot_mode` table at run time, so going live never needs a prompt edit. Full prompts (with `{BOT_NAME}` and `{CITY}` placeholders) are in `grok-bot-export/routines/`.

| Routine | Trigger | Does | May | May not |
|---|---|---|---|---|
| event-sweep | Schedule: every other day, 7:00 AM local | Script-first sweep, judge only new or changed events, log every event, plan the week, push the Pages, ranked batch to the owner | Read every source, write the DB, message the owner | Request seats unless `seat_requests` is live (or "register me"). Write calendars. Message anyone else. |
| event-invite-email-watch | Gmail: new event-related message | Log the email with its Gmail link, update the status, flag clashes | Add confirmed events to the owner's own calendar when `calendar_adds` is live (no guests, no notifications) | Register, cancel, reply, accept invites, touch other calendars |
| calendar-override-buttons | Event source: new row in the owner's Overrides sheet | Run `sweep/apply_overrides.py` on the new rows, push the Pages, one line per press | Register (after Luma preflight) only when `seat_requests` is live | Cancel without the owner's say-so (prints NEEDS_CANCEL and asks) |
| next-day-debrief | Schedule: daily, 9:30 AM local | If there was a confirmed or attended event yesterday, ask up to 4 numbered questions; record feedback and preferences | Message the owner | Anything outside the DB |

## Sweep steps

1. `run = db.start_run(db.get_mode("overall"))`; read `db.get_bot_rules()`, `db.get_planning_rules()`, `db.get_preferences()`.
2. `python3 sweep/fetch_all.py && python3 sweep/normalize.py && python3 sweep/delta.py`.
3. The model checks the needs_model sources (Partiful, X, Gmail, local guides), appends finds to `sweep/data/cand_extra.json` and re-runs `delta.py`.
4. The model reads `delta.json` only, writes `picks.json`, runs `python3 sweep/run_sweep.py` (every row written, dead-link rule, dedupe; ambiguous pairs reported, never merged).
5. Plan against `planning_rules` and the `week_plan` view; read calendars read-only; an empty calendar is not clearance; ask about each clash with a suggested pick.
6. `db.finish_run(...)`, push the Pages with `pages/push_cell.ts.txt`, message only if something is new.

## Going live

Only the owner, in their own words: `db.set_mode("seat_requests", "live", "owner said go live, <date>")` (and the same for any other capability they name). Re-run `pages/ops_page.py` and republish the ops Page.
