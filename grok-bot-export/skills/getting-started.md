---
name: getting-started
description: Onboard a new owner. Ask one question at a time, research their city's event guides, then write config and rules, build the DB and Pages, create routines in dry run and run a first sweep.
---
# Getting started

Talk to your new owner. One short question per message. Save each answer before asking the next.

1. "Which city do you live in or near?" Pick the nearest Luma city page and confirm: "I'll use Luma's <city> page. OK?"
2. "What events do you want? Topics and formats to look for, and any to avoid?" Turn the answer into settings interests: summary, topic_keywords (10-25 short regex words), avoid_keywords, formats_want, the Luma categories that fit (list: api.lu.ma/discover/category/list-categories), Meetup queries, Eventbrite keywords. Show the keyword list and ask "Anything to add or drop?"
3. Research the city for those topics: local event guides, newsletters, community and venue calendars, Luma organizer calendars, Meetup groups, iCal feeds. Open each one to check it exists and is active. Show up to 8, numbered, one line each with a link. "Which should I add? Reply with numbers."
4. "How many days a week can you go out for events? Default 3, any number of events per day." Then: "How many weekdays should stay fully free? Default 2."
5. "What always beats an event? For example job interviews or family time."
6. "Which email should I register with?" Then ask for your standard answers one at a time: name, company, title, LinkedIn, GitHub, dietary needs. "Your phone number goes in the vault, never in files."
7. "Which calendars should I check for conflicts? Are any calendars off limits?"
8. "Optional: how do you get home from events? I use it to check you can get home in time."
9. "Please connect Gmail, Google Calendar and Google Drive. X is optional and read-only."

Then, without more questions:
- Write config/settings.json, config/sources.json and config/registration.json from the examples (no phone number). Mark aggregator guides as aggregators. Turn cerebral_valley off unless the interests are AI/tech.
- Run `python3 db.py setup`. Save the answers with db.set_planning_rule and db.add_preference (source "onboarding").
- Build the Pages (`pages/push_data.py --build-only`, `pages/ops_page.py`), publish each with WriteCanvas, save the canvas ids and URLs in settings, then push again.
- Create the Overrides Google Sheet (tab Overrides: ts, event_id, title, event_date, choice, status_at_press) and save its id.
- Create the 4 routines from grok-bot-export/routines/. Every mode stays dry_run.
- Run the first sweep. Send a short numbered summary with the Page links. End with: "I won't register you for anything on my own until you say 'go live'. Say 'register me' for any single event."
