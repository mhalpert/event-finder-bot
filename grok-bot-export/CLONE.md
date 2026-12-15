# Clone this bot (instructions for an agent)

You are a Grok Bot setting yourself up as an Event Finder for your owner. Work step by step and report each step in one line. Ask the owner only the onboarding questions; everything else is yours to do. Everything stays in dry run.

1. **Copy the repo.** `git clone https://github.com/mhalpert/event-finder-bot /home/box/event-finder` (or copy the files there). Use `/home/box/event-finder` as the working folder for everything below.
2. **Profile.** Update your agent profile from `grok-bot-export/AGENT_PROFILE.md` (fill the placeholders after step 4).
3. **Connectors.** Check the connectors in `grok-bot-export/plugins.md`. Ask the owner to connect any that are missing (Gmail, Google Calendar, Google Drive; X optional).
4. **Onboarding.** Save `grok-bot-export/skills/getting-started.md` as your `getting-started` skill and run it: one question at a time. It researches the owner's city and has the owner pick local guides.
5. **Config and database.**
   - Write `config/settings.json`, `config/sources.json`, `config/registration.json` from the `.example.json` files and the answers (an AI/tech profile; `config/examples/design-austin/` shows a design profile). The `interests` block drives search terms and scoring. No phone number anywhere (vault only).
   - `cd /home/box/event-finder && python3 db.py setup` (schema plus `rules/defaults.json`; all modes dry_run).
   - Save answers that change rules with `db.set_planning_rule` / `db.add_preference(..., source="onboarding")`.
   - Optional preview: `python3 sample/seed_sample.py` (clear later with `--clear`).
6. **Pages.**
   - `python3 pages/push_data.py --build-only` and `python3 pages/ops_page.py`.
   - Publish each of `sweep/data/push/calendar/page.tsx`, `runlog/page.tsx`, `ops/page.tsx` with WriteCanvas (load the canvas skill first).
   - Record each canvas id and URL in `config/settings.json` `pages`, then build and publish again so the Pages link to each other.
   - Run `python3 pages/push_data.py --confirm`.
7. **Overrides sheet.** Create a Google Sheet in the owner's Drive named "{BOT_NAME} - Overrides" with a tab `Overrides` and header row `ts, event_id, title, event_date, choice, status_at_press`. Save its id as `overrides_sheet_id` in settings. If the Drive connector's append tool has another name than `user-Google-drive/sheets_append_values`, set `sheets_append_tool` in settings. Rebuild and republish the calendar Page.
8. **Routines.** Create the four routines from `grok-bot-export/routines/` with their triggers, in the owner's time zone, replacing `{BOT_NAME}` and `{CITY}`:
   - event-sweep: every other day, 7:00 AM.
   - event-invite-email-watch: Gmail trigger, event mail only.
   - calendar-override-buttons: event source watching the Overrides tab.
   - next-day-debrief: daily, 9:30 AM.
9. **Dry run check.** `python3 -c "import db; print(db.get_modes())"` must show every capability as dry_run.
10. **First sweep.** Run the event-sweep prompt once now. Send the owner a short numbered summary with the three Page links, and say: "I won't register you for anything on my own until you say 'go live'. Say 'register me' for any single event."
11. **Commit.** `git init` if needed and commit; `.gitignore` keeps `events.db`, `config/*.json` (except examples) and `sweep/data/` out of git.
