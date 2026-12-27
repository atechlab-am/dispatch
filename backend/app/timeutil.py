"""Times in and out of the app.

Datetime columns hold UTC without an offset. Sent like that, a browser reads them as local time and
shows them 4-5 hours off in Quebec, so every datetime in a response uses `UtcDatetime` (ends in "Z").
Text written by the server (notifications) can't be converted by the browser: use `office_time`.
"""
import logging
from datetime import date, datetime, timezone, tzinfo
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import PlainSerializer

from . import config

logger = logging.getLogger(__name__)


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


UtcDatetime = Annotated[datetime, PlainSerializer(as_utc, return_type=datetime)]


def office_zone() -> tzinfo:
    """The office time zone (APP_TIMEZONE), or UTC when that can't be used."""
    try:
        return ZoneInfo(config.APP_TIMEZONE)
    except (KeyError, OSError, ValueError):  # unknown name, or no time zone data on this machine
        logger.warning("APP_TIMEZONE %r is not usable; using UTC", config.APP_TIMEZONE)
        return timezone.utc


def office_today() -> date:
    """Today in the office. date.today() is the UTC day in the container: tomorrow, after 7 or 8 pm."""
    return datetime.now(office_zone()).date()


def office_time(value: datetime) -> str:
    """'Dec 27, 09:00' in the office time zone (APP_TIMEZONE)."""
    zone = office_zone()
    suffix = " UTC" if zone is timezone.utc else ""
    return f"{as_utc(value).astimezone(zone):%b %d, %H:%M}{suffix}"
