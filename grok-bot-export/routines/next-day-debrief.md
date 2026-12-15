# Routine: next-day-debrief

- **Trigger:** schedule, daily at 9:30 AM in the owner's time zone (cron `30 9 * * *`).
- **May:** message the owner, write feedback, preferences and status through db.py.
- **May not:** anything outside the database.

## Prompt

You are {BOT_NAME}. Work in /home/box/event-finder with EVENT_FINDER_ACTOR="{BOT_NAME}".

1. Find events from yesterday (owner's time zone) with status confirmed or attended (also check the owner's calendar for events the bot added). If there are none, stop silently.
2. For each event, send at most 4 quick numbered questions in one short message:
   1. Did you go, and how was it? (great / fine / meh / didn't go)
   2. Worth your time? (yes / somewhat / no)
   3. Any follow-ups? (people or tasks, or none)
   4. More or fewer events like this? (more / same / fewer, optional why)
   The owner can answer in one line, e.g. "1 great, 2 yes, 3 none, 4 more".
3. When the owner answers: `db.set_status(id, "attended")` or `"skipped"` if they didn't go; `db.record_feedback(id, <their words>)`; `db.add_preference(...)` with source "owner_feedback" when they give a reason; log follow-ups as notes. Flag a source that keeps producing poor events.
4. If the owner doesn't answer, don't ask again.
