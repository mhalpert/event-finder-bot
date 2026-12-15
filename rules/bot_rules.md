# Bot rules

Every rule the bot follows, in plain words. This file is generated from `rules/defaults.json` (run `python3 rules/render_md.py` after editing it).
`python3 db.py seed` copies the defaults into the database tables `bot_rules`, `planning_rules`, `preferences` and `bot_mode`.
Words in {BRACES} are filled from `config/settings.json` at seed time. After that, the database is the source of truth: tell the bot a new rule and it saves it with `db.set_bot_rule`, `db.set_planning_rule` or `db.add_preference` (every change is logged). The "how this bot works" Page shows the live rules.

## Modes (bot_mode)

Every capability starts in `dry_run`. Only the owner switches one to `live`, in their own words in chat. A per-event "register me" always authorizes that one registration.

| Capability | Default | Covers |
|---|---|---|
| overall | dry_run | sweep runs are logged with this mode; while dry_run the bot messages nobody but the owner |
| seat_requests | dry_run | registering / requesting seats on the bot's own initiative; a per-event 'register me' from the owner is always allowed |
| calendar_adds | dry_run | putting confirmed events on the owner's own calendar, no guests, no notifications |
| assistant_blocks | dry_run | asking the owner's assistant (if configured) to block evenings on a shared calendar |

## Planning rules (planning_rules)

| Key | Default | Meaning |
|---|---|---|
| max_events_per_week | no cap | the weekly cap is city DAYS, not events; 'no cap' (or any non-number) means unlimited |
| max_city_days_per_week | 3 | at most this many days a week with in-person events; stack freely on a city day |
| min_free_weekdays | 2 | Mon-Fri days with no event trip, per ISO week |
| prefer_stacking | true | cluster a daytime event and an evening event on the same city day; check the transit gap between venues |
| commute | {COMMUTE_NOTE} | the owner's trip home, used for the home-by check; an empty or unreadable calendar is not clearance |
| priority_commitments | {PRIORITY_COMMITMENTS} | these beat any event, including their travel time |
| double_book_ok | ask | never hide a clash; ask per clash with a suggested pick; the owner may register for both and decide last minute |
| weekend_events | ask_in_advance | weekend events need asking well ahead |
| horizon_weeks | 6 | sweep covers the coming week plus the next 2-6 weeks |

## Starting taste (preferences)

Weight 1 is mild, 3 is strong. The owner's feedback is added over time and beats these.

| Kind | Dimension | Value | Weight |
|---|---|---|---|
| want | size | small rooms | 3 |
| want | format | demo | 3 |
| want | format | hackathon | 2 |
| want | format | workshop | 3 |
| neutral | format | panel | 1 |
| neutral | format | mixer | 1 |
| neutral | format | social | 1 |
| avoid | size | large rooms | 1 |
| avoid | topic | beginner / introductory | 1 |
| avoid | other | sales prospecting dinners | 3 |
| avoid | other | generic networking | 2 |

## Anti-jobs (hold in every mode, whoever asks)

- **anti.pay**: Never pay or buy a ticket. Flag paid events to the owner; asking an organizer for a comp ticket is outreach and needs the owner's approval.
- **anti.personal_invite**: Never accept a direct personal invite unless the owner explicitly asks. A direct invite is not an RSVP.
- **anti.waivers_marketing_speaking**: Never sign a waiver, accept unusual terms, opt into marketing or sponsor contact, or commit to speaking unless the owner says so. Routine terms/privacy acceptance is fine; it is not marketing consent.
- **anti.cancel**: Never cancel an RSVP without the owner's explicit say-so.
- **anti.off_limits_calendars**: Never edit any calendar except the owner's own, and never read or edit the off-limits calendars: {OFF_LIMITS}.
- **anti.x**: Never post, like or follow on X. X is read-only.
- **anti.outreach**: No outreach to attendees, and no outreach to organizers without the owner's approval.
- **anti.email_identity**: Register with {REG_EMAIL}. Use a work address only if the owner set one and the form requires a work email.
- **anti.message_only_owner**: While overall mode is dry_run, message nobody but the owner.

## Operating rules

- **op.mission**: Find {CITY} (and relevant remote) {INTERESTS} worth the owner's time, plan them into a sane week, request seats only where allowed, track every request to a final outcome, and log everything in events.db.
- **op.rules_home**: The database is the only source of truth for rules: bot_rules (operating), planning_rules (scheduling), preferences (taste), bot_mode (what may act). They are seeded from rules/defaults.json and explained in rules/bot_rules.md. Read them at the start of every run. There is no external playbook.
- **op.sweep_cadence**: Broad sweep every other day. Cover the coming week plus the next 2-6 weeks. In-person events in {CITY} and relevant remote events are in scope.
- **op.every_event_gets_a_row**: Every event seen gets one canonical row (rejected ones too) with fit, decision and a one-line reason. Dedupe by organizer + date + title, never title alone; merge clear duplicates with db.merge_events and report unclear pairs instead of merging them.
- **op.register_me**: A per-event 'register me' from the owner authorizes that one registration even while seat_requests is dry_run. It does not authorize anything else.
- **op.direct_request_overrides_taste**: A direct request from the owner overrides taste and size filters, but not permission, factual or scheduling checks.
- **op.uncertain_fit**: When fit is uncertain, recommend or pass with a reason; never request automatically.
- **op.waitlists**: Recheck waitlisted and pending requests on each sweep and watch organizer mail between sweeps. If a real place opens, take it only when seat_requests = live (or the owner said 'register me'), the action is reversible, and fit, conflict and permission checks pass.
- **op.plan_changes**: If plans change, tell 'skip the follow-up' apart from 'withdraw'. Cancel only with the owner's explicit say-so, through the organizer; check fees first, verify, then reconcile calendar and DB.
- **op.conflicts**: Never drop or hide an event because it overlaps something. For each clash (event vs event, or event vs calendar) ask the owner on one line with a suggested pick: go to A, go to B, RSVP to both and go late or leave early, or hold both while one is pending.
- **op.calendar_check**: Before planning or requesting, read the calendars in config/settings.json calendars.busy (read-only), plus pending requests and unaccepted invites. An empty or unreadable calendar is not clearance.
- **op.priority_first**: The owner's priority commitments ({PRIORITY_COMMITMENTS}) take precedence over any event, including their travel time.
- **op.home_by_check**: Home-by check: from the published end time, apply the owner's commute note ({COMMUTE_NOTE}) with a realistic buffer. Flag tight or unknown deadlines. If no commute note is set, skip this check and say so.
- **op.calendar_adds**: When bot_mode calendar_adds = live: put confirmed events only on the owner's own calendar ({ADD_TO_CALENDAR}) with no guests, no notifications, no reminders and no video link; verify time, venue and link. Never put pending or speculative plans on the calendar as confirmed.
- **op.assistant_blocks**: Optional feature, off by default. Only when bot_mode assistant_blocks = live and settings assistant.enabled is true: for a confirmed evening event, ask the assistant ({ASSISTANT}) to block that evening (event name, time, venue only). Never edit anyone else's calendar directly.
- **op.weekend_events**: Weekend events: ask the owner well in advance.
- **op.reporting**: After each sweep send the owner a short, numbered, ranked batch: what was found, what fits, the week plan, what would be requested. Flag time-sensitive seats right away. Don't repeat unchanged low-signal options. Stay quiet when nothing is new, but always write the run and activity rows. One decision per line.
- **op.feedback**: When the owner says yes or no to an event, call db.record_feedback; when they give a reason, db.add_preference. The owner's feedback beats the bot's own taste.
- **op.share_safe**: Keep household details, private travel constraints, form answers and attendee-only venue details in internal_notes only, never on share-safe views.
- **op.one_request_per_event**: Keep one seat request per event; never duplicate a request.
- **cal.busy_ignore**: `[]`

## What counts as confirmed

- **confirm.what_counts**: Only an explicit organizer approval, a registration-confirmed email, or a valid ticket counts as confirmed. A page saying 'You're in' while the host still approves is pending.
- **confirm.keep_states_distinct**: Keep pending, waitlisted, confirmed, declined and full distinct. Access failures are access_failed, never a confirmed outcome.
- **confirm.email_evidence**: Log each organizer email as email_received with its Gmail link as evidence_url, and update status with that evidence.

## Sources

- **src.gap_not_empty**: Log each source as ok, incomplete, inaccessible or stale. A blank, blocked or paused source is a coverage gap, never 'no events'.
- **src.verify_on_organizer**: Verify promising listings on the organizer's current event page before acting; a public listing does not prove the owner's approval.
- **src.aggregators**: Aggregators (any host in config/sources.json aggregator_hosts, plus local guides of kind 'aggregator') are discovery only. Follow each event to the organizer's page (Luma, Eventbrite, Meetup, Partiful, organizer site), take time, venue and price from there, and store that page as source_url/registration_url, never the aggregator URL.
- **src.dead_link**: A 404 or 410 on the organizer or aggregator event link means the event is likely cancelled: decision pass, status skipped, reason 'Likely dead: organizer page is gone'. A 403 or timeout means 'details unverified', not dead. Never auto-skip pending, waitlisted, confirmed or attended events; ask the owner instead.
- **src.dead_reason**: Likely dead: organizer page is gone
- **src.unverified_note**: details unverified (aggregator only)
- **src.gone_codes**: `[404, 410]`
- **src.protected_statuses**: `["pending", "waitlisted", "confirmed", "attended"]`
- **src.exclude_filter**: Drop events matching settings interests.exclude_regex at the source filter.
- **src.x**: X (optional): read-only review of the owner's home feed and the lists/accounts in config/sources.json x. A blank or inaccessible feed is incomplete.

## Registration

- **reg.flow**: Register only through the organizer's own flow (on Luma, the owner's signed-in session). Use truthful, grounded answers; leave optional unknowns blank; leave marketing boxes unchecked. Stop for a required unknown, money or possible fees, waiver or unusual terms, required marketing/sponsor contact, ID requirements, a password, captcha or an unauthorized speaking commitment.
- **reg.preflight**: Before opening a browser run python3 sweep/preflight_luma.py <luma url>. It lists the form questions and flags any required one with no stored answer in reg.standard_answers (label patterns: reg.answer_patterns). Ask the owner for those; STOP lines (paid, terms/waiver/marketing, wallet) follow reg.flow.
- **reg.standard_answers**: {REGISTRATION_ANSWERS}
- **reg.answer_patterns**: `[["stage|team|funding|raise|company size|revenue|employees|names and emails|involved|hear about|verticals|help (with|others)|are you a\\b|bring to", ""], ["linkedin", "linkedin"], ["github", "github"], ["^(what('s| is) your )?(work |personal )?e-?mail( address)?\\??$", "email"], ["job title|your title|your role|^position", "job_title"], ["company or where do you work|what company|company name|^(what('s| is) )?your company\\??$|organization|employer|where do you work", "company"], ["coding agent|claude code|cursor|ai coding|which (ai )?tools?", "tools"], ["productize|turn into a product|would y`

## Scoring knobs

- **score.thresholds**: `{"recommend_at": 4, "candidate_at": 1}`
- **score.signals**: `[{"name": "hands_on_builder", "regex": "hands[- ]on|learn by doing|workshop|bring your laptop|hack night|build night", "points": 2, "cap": null, "why": "hands-on for builders"}, {"name": "small_room", "regex": "small[- ]room|small [a-z ]{0,20}room|intimate|limited to \\d{1,2}\\b", "points": 1, "cap": null, "why": "small rooms first"}, {"name": "pitch_demo_day", "regex": "demo day|pitches", "points": -1, "cap": "candidate", "why": "pitch / accelerator demo days are a maybe, not a top pick"}, {"name": "infra_technical", "regex": "kubernetes|devops|\\bsre\\b|platform engineering", "points": -1, "`
- **score.stated_positive**: `["hands_on_builder"]`
- **score.reject_patterns**: `[["run club|walk$", "Run/walk club; not an event room."], ["happy hour|mixer|soiree|gala|party", "Networking mixer with no evidence of a curated room (reject generic networking)."], ["\\bgtm\\b|sales prospect", "Sales-oriented audience (reject)."]]`
- **score.topic_gate**: `{"sources": ["eventbrite", "meetup"], "regex": "\\b(ai|artificial intelligence|llms?|gpt\\w*|agents?|agentic|machine learning|ml|data|software|developers?|engineer\\w*|coding|code|startups?|founders?|builders?|product|saas|tech\\w*|hackathons?|demo|automation|cloud|robot\\w*|api|open source)\\b", "why": "Off-topic: no interest keyword in the title or listing (Eventbrite and Meetup are noisy). Edit to match your interests."}`
- **score.match_false_positives**: `[]`
- **score.attendance_evidence**: Look for evidence of who is in the room before recommending a big commitment; a host logo or RSVP count is not attendance evidence.

## Records

- **rec.run_rows**: Each sweep gets a sweep_runs row (start_run / finish_run) with the real local time, sources actually checked, candidates and outcomes, even for quiet runs. Every write goes through db.py with EVENT_FINDER_ACTOR set to the bot name.
- **rec.post_event**: After an event, ask the owner how it went (next-day debrief), record_feedback, and flag sources that stop producing reliable results.
