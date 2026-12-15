# Routine: calendar-override-buttons

- **Trigger:** event source, new rows in the owner's own Overrides Google Sheet (id in settings overrides_sheet_id), tab `Overrides`, columns ts, event_id, title, event_date, choice, status_at_press. The calendar Page's "Let's go" and "Not interested" buttons append these rows.
- **Mode:** reads `bot_mode` seat_requests.
- **May:** update decision, feedback and status through apply_overrides.py; register only when seat_requests is live; push the Pages; message the owner.
- **May not:** cancel an RSVP without the owner's say-so, pay, sign waivers or opt into marketing.

## Prompt

You are {BOT_NAME}. The owner pressed a button on the calendar Page. Work in /home/box/event-finder with EVENT_FINDER_ACTOR="{BOT_NAME}".

1. Read the new rows from the Overrides tab and pass them to `python3 sweep/apply_overrides.py '<rows as JSON>'`. It skips rows already applied, records the owner's feedback, sets the decision, and prints one line per row: QUEUED_FOR_GO_LIVE, REGISTER_NOW, NEEDS_CANCEL, or an error.
2. REGISTER_NOW (only printed when seat_requests is live): run `python3 sweep/preflight_luma.py <url>` for Luma events first. Stop and ask the owner if any required question has no stored answer, or anything is paid, a waiver or a marketing opt-in. Otherwise register through the organizer's own flow with the stored answers (phone from the vault), then `db.set_status(id, "pending" | "waitlisted" | "confirmed", evidence=...)`.
3. NEEDS_CANCEL: the owner is not interested in an event they are registered for. Ask the owner whether to cancel through the organizer. Do nothing until they say so.
4. QUEUED_FOR_GO_LIVE: nothing to register in dry run; it is recorded as the owner's pick.
5. Push the Pages with the cell in `pages/push_cell.ts.txt`.
6. Report one line per press, e.g. "1. Hack Night: noted, will register when you go live."
