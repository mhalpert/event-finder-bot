# Connectors (plugins)

| Connector | Needed for | Access used |
|---|---|---|
| Gmail | Email watch routine, organizer newsletters in the sweep, Gmail links as evidence | Read and search. The bot never sends, replies or deletes. |
| Google Calendar | Conflict checks, busy blocks on the calendar Page; adding confirmed events when `calendar_adds` is live | Read the calendars in settings `calendars.busy`. Write only to the owner's own calendar (`calendars.add_confirmed_to`), only when live, no guests, no notifications. Never the off-limits calendars. |
| Google Drive (Sheets) | The Overrides sheet behind the calendar Page buttons | Create the sheet once; the Page appends rows; the routine reads them. |
| X (optional) | Event signals from the owner's feed and lists | Read only. Never posts, likes or follows. |

Also used, built into Grok Bot: Pages (WriteCanvas), routines, web fetch/search, the vault (phone number), and a browser only for an approved registration.
