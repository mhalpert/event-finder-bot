# Sources

No maintained city list ships with this template. At onboarding the bot researches the owner's city and the owner picks local guides; they land in `config/sources.json`.

## Universal (every city)

| Source | How | Notes |
|---|---|---|
| Luma discover | `sweep/sources/luma_discover.py`: public JSON, category + lat/lon from settings | No auth. Keep to a few requests per sweep. |
| Luma organizer calendars | `sweep/sources/luma_ics.py`: public iCal per calendar slug in `sources.json luma_calendars` | Mark a venue's own calendar `{"slug": "...", "local": true}` so every event counts as local. |
| Meetup | `sweep/sources/meetup_gql.py`: GraphQL eventSearch near lat/lon | Noisy; the topic gate in `bot_rules score.topic_gate` filters it. |
| Eventbrite | `sweep/sources/eventbrite_ssr.py`: JSON embedded in the public search page for `settings eventbrite_place` | No public search API; stay at a few requests per sweep and check Eventbrite's terms. |
| Cerebral Valley | `sweep/sources/cerebralvalley.py`: `cerebralvalley.ai/llms-full.txt` city tag + Remote | Publisher-provided text feed. |
| Partiful | Model-checked | No public search; links arrive via other feeds, X and Gmail. |
| Gmail newsletters | Model-checked, read-only | Organizer mail and newsletters. |
| X (optional) | Model-checked, read-only | Never posts, likes or follows. |

## Local (picked at onboarding)

`sources.json local_guides` entries: `{"name", "url", "kind": "aggregator" | "organizer" | "venue", "how": "model" | "ics"}`.

- `kind: aggregator` means the guide lists other people's events. The bot follows every event to the organizer's page (`sweep/sources/aggregator.py`); the guide's URL is never stored as the event link. Its host is added to `aggregator_hosts` automatically.
- If a guide publishes an iCal feed, add it to `ics_feeds` instead and `sweep/sources/ics_feed.py` reads it without the model.
- `insecure_redirect_hosts`: short-link hosts whose TLS certificate does not match; only their redirect hop skips verification, to read the Location header.

A source with 0 rows is a gap, logged as incomplete or inaccessible, never "no events".
