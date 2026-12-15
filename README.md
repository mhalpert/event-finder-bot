# Event Finder: a Grok Bot template

An event-finding Grok Bot for any city. It finds events worth your time on the topics you choose at onboarding (AI and tech, design, climate, books, anything; examples for AI/tech and for design ship in `config/`), plans them into a sane week, registers you only when you say so, tracks every request to a final outcome, and logs all of it in one SQLite database you can read.

Template link: [Event-Finder on Grok Bot](https://x.ai/bot/z2rW5mYBZpWFrq-4cFBjk)

It started as one person's working bot and was generalized: no personal data, no hard-coded city, no hidden playbook. Every rule, parameter and routine is a file in this repo or a Page the bot shows you.

## What it does

1. **Finds events.** Every other day it checks Luma (the Luma city nearest to you plus organizer calendars you pick), Meetup, Eventbrite and Partiful (plus Cerebral Valley if your interests are AI/tech). It also reads organizer newsletters in your Gmail, the local guides it researched for your city at onboarding, and (optionally) your X feed, read-only.
2. **Scores them** against your interests (`config/settings.json` `interests`: topic keywords, wanted formats, things to avoid) and your yes/no feedback. Every event gets a row, rejected ones too, with a fit, a decision and a one-line reason.
3. **Plans your week.** At most N days a week out for events (default 3, any number of events on one day), at least M weekdays fully free (default 2). Stacks a day event and an evening event on one trip. Your priority commitments (for example job interviews) always win.
4. **Never hides a clash.** It asks about each one on one line, with a suggested pick.
5. **Registers only when allowed.** Everything starts in dry run. Say "register me" for one event, or "go live" for a capability.
6. **Tracks outcomes from email.** Approvals, waitlists, tickets and cancellations are logged with a Gmail link as evidence. Only an explicit approval, a confirmation email or a valid ticket counts as confirmed.
7. **Shows its work** on three Pages: a master calendar (color-coded, click an event for its details and history, with "Let's go" and "Not interested" buttons), a run log, and a "how this bot works" page listing every rule and source.

## How it works

```
fetch_all.py ──> normalize.py ──> delta.py ──> (model judges only new/changed) ──> run_sweep.py ──> push Pages
 scripts read      one candidate     diff vs DB,                                   writes every row
 every feed        list              aggregators                                   through db.py,
                                     followed to                                   dedupe pass
                                     organizer pages
```

- **Script first.** Scripts fetch, dedupe, match and score. The model reads one small file (`sweep/data/delta.json`) and judges only what is new or changed, plus the sources a script can't read (Partiful, X, Gmail, local guides).
- **One database.** `events.db` (SQLite) holds events, status history, an append-only activity log, sweep runs, and the rules: `bot_rules`, `planning_rules`, `preferences`, `bot_mode`. All writes go through `db.py` helpers.
- **Aggregators are discovery only.** Any event found on an aggregator or local guide is followed to the organizer's own page; that page becomes the link. A 404/410 there means the event is likely cancelled.
- **Your interests drive everything.** `interests` in `config/settings.json` sets the search terms per source (Luma categories, Meetup queries, Eventbrite keywords) and the scoring: rules in the DB that say `@interests.topic_keywords` or `@interests.avoid_keywords` read your lists at run time, so nothing is tuned to one topic. Calendars and guides you picked at onboarding start as recommendations. See `config/examples/design-austin/` for a non-tech profile.
- **Pages are templates.** `pages/*.page.tsx` are fixed code. `pages/push_data.py` fills in your settings and data and the bot publishes a Page only when its data changed.

## Routines

| Routine | Trigger | Does |
|---|---|---|
| event-sweep | Every other day, 7:00 AM local | The sweep above, then a short ranked batch, only when something is new |
| event-invite-email-watch | New Gmail message (event mail) | Logs organizer mail with Gmail links, updates statuses, adds confirmed events to your calendar when calendar_adds is live |
| calendar-override-buttons | New row in your Overrides sheet | Applies "Let's go" / "Not interested" presses from the calendar Page |
| next-day-debrief | Daily, 9:30 AM local | After an event, up to 4 quick questions; answers tune the scoring |

Full prompts: [grok-bot-export/routines/](grok-bot-export/routines/). Details: [docs/ROUTINES.md](docs/ROUTINES.md).

## Modes and guardrails

Each capability has its own switch, and **all start in dry run**: `overall`, `seat_requests`, `calendar_adds`, `assistant_blocks`. In dry run the bot sweeps, scores, plans and logs, and messages nobody but you. An explicit per-event "register me" always authorizes that one registration.

The bot never, in any mode, whoever asks:
- pays or buys a ticket;
- accepts a personal invite, signs a waiver, opts into marketing or commits you to speaking without your say-so;
- cancels an RSVP without your say-so;
- touches a calendar you marked off limits, or edits any calendar but your own;
- posts, likes or follows on X;
- reaches out to attendees.

All rules: [rules/bot_rules.md](rules/bot_rules.md) (generated from [rules/defaults.json](rules/defaults.json)).

## Import it

**Option A: Grok Bot template link.** Open the template link above and create the bot. On first run it loads the `getting-started` skill and onboards you, one question at a time.

**Option B: clone agent.** Point a Grok Bot at this repo and tell it to follow [grok-bot-export/CLONE.md](grok-bot-export/CLONE.md). It copies the repo to `/home/box/event-finder`, builds the database, runs onboarding, creates the Pages, the Overrides sheet and the routines, and starts in dry run.

## Set up by hand

```
git clone https://github.com/mhalpert/event-finder-bot /home/box/event-finder
cd /home/box/event-finder
cp config/settings.example.json config/settings.json        # then edit: city, time zone, calendars, email
cp config/sources.example.json config/sources.json          # then edit: local guides, Luma calendars
cp config/registration.example.json config/registration.json  # standard form answers; NO phone number
python3 db.py setup                                          # schema + rules/defaults.json
python3 sample/seed_sample.py                                # optional fictional events so the Pages render
python3 pages/push_data.py --build-only && python3 pages/ops_page.py
```

Requirements: Python 3.11+ (standard library only), SQLite 3.35+, a Grok Bot with Gmail, Google Calendar and Google Drive connected (X optional). See [grok-bot-export/plugins.md](grok-bot-export/plugins.md).

The box clock should be in your time zone (the SQL views use local time).

## Repo map

| Path | What |
|---|---|
| `db.py`, `schema.sql` | Database helpers (all writes) and schema |
| `settings.py`, `config/` | Your settings, sources and form answers (examples ship; real files are git-ignored) |
| `rules/` | `defaults.json` (seeds the rule tables), `bot_rules.md` (readable), `render_md.py` |
| `sweep/` | `fetch_all`, `normalize`, `delta`, `run_sweep`, `judge`, `score`, `match`, `dedupe`, `apply_overrides`, `preflight_luma`, `recheck_aggregator`, `sources/` (Luma, Meetup, Eventbrite, Cerebral Valley, iCal, aggregator follow-through) |
| `pages/` | Page templates (`calendar.page.tsx`, `runlog.page.tsx`, `ops.page.tsx`), `push_data.py`, `ops_page.py`, `push_cell.ts.txt` |
| `sample/` | Fictional sample events |
| `docs/` | `ROUTINES.md`, `SOURCES.md` |
| `grok-bot-export/` | Everything a clone agent needs: profile, routines, onboarding skill, clone steps, plugins |

## License

MIT
