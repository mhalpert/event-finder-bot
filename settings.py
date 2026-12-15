"""Owner settings for the Event Finder bot, loaded from config/ (written at onboarding).

config/settings.json   who, where, which calendars, registration email, Page ids   (falls back to settings.example.json)
config/sources.json    which sources to check and the local guides picked at onboarding (falls back to sources.example.json)

Nothing personal is hard-coded in the code: every city, time zone, calendar or source detail comes from these files.
Read-only helpers; edit the JSON files (or re-run onboarding) to change anything.
"""
import json, os, re
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
CONFIG = Path(os.environ.get("EVENT_FINDER_CONFIG") or (ROOT / "config"))


def _load(name: str) -> dict:
    for p in (CONFIG / f"{name}.json", CONFIG / f"{name}.example.json"):
        if p.exists():
            return json.loads(p.read_text())
    return {}


S = _load("settings")
SOURCES = _load("sources")

BOT_NAME = S.get("bot_name") or "Event Finder"
HOME_CITY = S.get("home_city") or "your city"
TZ_NAME = S.get("timezone") or "UTC"
TZ = ZoneInfo(TZ_NAME)
TZ_LABEL = S.get("tz_label") or TZ_NAME
GEO = S.get("geo") or {}
LAT, LON = float(GEO.get("lat", 0)), float(GEO.get("lon", 0))
RADIUS_MILES = int(GEO.get("radius_miles", 15))
CITY_NAMES = set(S.get("city_names") or [])
CITY_RE = re.compile("|".join(S.get("city_match") or [re.escape(HOME_CITY.split(",")[0])]), re.I)
LUMA_CITY = S.get("luma_city") or {}
EVENTBRITE_PLACE = S.get("eventbrite_place") or ""
CEREBRAL_VALLEY_CITY = S.get("cerebral_valley_city") or ""
INTERESTS = S.get("interests") or {}
INCLUDE_REMOTE = bool(S.get("include_remote", True))
HORIZON_DAYS = int(S.get("horizon_days", 42))
EXCLUDE_RE = re.compile(INTERESTS["exclude_regex"], re.I) if INTERESTS.get("exclude_regex") else None
TOPIC_STOPWORDS = set((S.get("title_stopwords") or "").lower().split())
PAGES = S.get("pages") or {}
CALENDARS = S.get("calendars") or {}
USER_AGENT = "Mozilla/5.0 (event-finder-bot; read-only)"


# Interest-driven regexes. Rules in the DB may say "@interests.<key>" instead of a literal regex; it is resolved here
# from config/settings.json interests.<key> (a list of regex fragments, OR-ed with word boundaries). Empty list -> "" (rule skipped).
EXTRA_SIGNALS = INTERESTS.get("extra_signals") or []
JUNK_RE = re.compile(INTERESTS.get("junk_regex") or r"\b(psychic|tarot|earn \$|passive income|speed dating|singles)\b", re.I)


def interest_regex(key: str) -> str:
    words = [w for w in (INTERESTS.get(key) or []) if w]
    return r"\b(" + "|".join(words) + r")\b" if words else ""


def resolve_rx(rx):
    """'@interests.topic_keywords' -> the owner's keyword regex; anything else is returned unchanged."""
    if isinstance(rx, str) and rx.startswith("@interests."):
        return interest_regex(rx.split(".", 1)[1])
    return rx


def page_id(name: str) -> str:
    return (PAGES.get(name) or {}).get("canvas_id", "")


def page_url(name: str) -> str:
    return (PAGES.get(name) or {}).get("url", "")


def city_match(text: str) -> bool:
    return bool(text) and bool(CITY_RE.search(text))


def excluded(text: str) -> bool:
    return bool(EXCLUDE_RE and text and EXCLUDE_RE.search(text))


def source_on(key: str) -> bool:
    return bool((SOURCES.get("universal") or {}).get(key, False))


def aggregator_hosts() -> list[str]:
    return [h.lower() for h in SOURCES.get("aggregator_hosts") or []]
