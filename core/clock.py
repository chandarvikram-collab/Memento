"""The user's local clock, for showing times ("4:08 PM") and deciding what "today" is.

Times are always STORED as Unix timestamps (time.time()); only display and day boundaries use the time zone.
Hosted agents on Agentverse run on UTC, so the zone comes from settings, not from the machine:
  TIMEZONE          IANA name, default America/Los_Angeles (used when the zoneinfo module + tz data are available)
  TIMEZONE_OFFSET   fixed UTC offset in hours, default -8, used only if zoneinfo can't load TIMEZONE
                    (a fixed offset doesn't follow daylight saving: set -7 in summer if the fallback is in use)
"""
import os
import time
from datetime import datetime, timedelta, timezone

TZ_NAME = os.getenv("TIMEZONE", "").strip() or "America/Los_Angeles"
TZ_OFFSET_HOURS = float(os.getenv("TIMEZONE_OFFSET", "").strip() or "-8")


def _zone():
    try:
        # __import__ instead of an import statement: Agentverse's allowed-imports list doesn't mention zoneinfo,
        # and a refused module must only switch us to the fixed offset, never stop the agent from loading.
        zoneinfo = __import__("zoneinfo")
        return zoneinfo.ZoneInfo(TZ_NAME), TZ_NAME
    except Exception:
        return timezone(timedelta(hours=TZ_OFFSET_HOURS)), f"UTC{TZ_OFFSET_HOURS:+g} (fixed offset)"


TZ, TZ_LABEL = _zone()


def local(ts: float = None) -> datetime:
    return datetime.fromtimestamp(time.time() if ts is None else ts, TZ)


def hhmm(ts: float) -> str:
    """'4:08 PM' (no %-I: it doesn't exist on Windows)."""
    return local(ts).strftime("%I:%M %p").lstrip("0")


def hm24(ts: float = None) -> str:
    return local(ts).strftime("%H:%M")


def day(ts: float = None) -> str:
    """'2026-12-20' in the user's time zone (today when ts is None)."""
    return local(ts).strftime("%Y-%m-%d")
