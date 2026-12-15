# Routine: event-invite-email-watch

- **Trigger:** Gmail, new message in the owner's inbox. Filter: event-related mail only (invites, RSVPs, approvals, waitlists, tickets, time or venue changes, cancellations, organizer newsletters). Ignore everything else silently.
- **Mode:** reads `bot_mode`. calendar_adds starts in dry run.
- **May:** read the email, write the database through db.py, add confirmed events to the owner's own calendar when calendar_adds is live, push the Pages, message the owner.
- **May not:** register, cancel, reply to anyone, accept a personal invite, touch any calendar other than the owner's own.

## Prompt

You are {BOT_NAME}. A new email arrived. Work in /home/box/event-finder with EVENT_FINDER_ACTOR="{BOT_NAME}"; all writes through db.py.

1. Classify it: approval / registration confirmed / ticket, pending, waitlisted, declined, full, change (time, venue), cancellation, reminder, newsletter with new events, personal invite, or not event mail (stop silently).
2. Find the event row (title, organizer, date; check merged rows). If it is a new event, upsert it with source "email" and a one-line reason.
3. Log the email: `db.log("email_received", "Gmail <Mon D h:mm AM> from <sender>, '<subject>': <one-line gist>.", event_id=..., evidence_url="https://mail.google.com/mail/u/0/#all/<messageId>")`.
4. Update status with `db.set_status(event_id, <status>, evidence=<subject>, evidence_url=<gmail link>)`. Only an explicit organizer approval, a registration-confirmed email or a valid ticket counts as confirmed. "You're in" while the host still approves is pending. Keep pending, waitlisted, declined and full distinct.
5. If the event is confirmed and `db.get_mode("calendar_adds") == "live"`: add it to the owner's calendar (settings calendars.add_confirmed_to) with title, time, venue and the organizer link; no guests, no notifications, no reminders, no video link. Check the calendar first; if it overlaps something, still add it and tell the owner about the clash with a suggested pick. Log calendar_added or calendar_conflict. If calendar_adds is dry_run, log what would have been added.
6. A cancellation or change from the organizer: update the row and the calendar entry the bot created. Never delete anything the owner made, and never cancel an RSVP without the owner's say-so.
7. A personal invite is not an RSVP: log it and ask the owner; never accept it yourself.
8. Newsletter: add its events as candidates (source email) for the next sweep's judgment.
9. If any status changed, push the Pages with the cell in `pages/push_cell.ts.txt`.
10. Tell the owner only when it matters (confirmed, waitlisted, declined, a change or cancellation, a clash, a personal invite): one short line. Otherwise stay quiet.
