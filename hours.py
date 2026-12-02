"""Weekly opening hours: reading them from forms, storing them as JSON, and
working out whether a fridge is open right now.

Stored format (fridges.hours_json), or NULL when hours are unknown:
    {"always": true}                                   open 24/7
    {"days": {"mon": ["08:00", "20:00"], "tue": null, ...}}
        one opening per day; null = closed that day. A closing time at or
        before the opening time runs past midnight ("20:00"-"02:00").
"""
import json
import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from i18n import gettext as _

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_NAMES = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday",
             "fri": "Friday", "sat": "Saturday", "sun": "Sunday"}
TIMEZONE = ZoneInfo(os.environ.get("FRIDGEFINDER_TZ", "America/New_York"))
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def now():
    return datetime.now(TIMEZONE)


def load(hours_json):
    """The schedule dict, or None if unknown/invalid."""
    if not hours_json:
        return None
    try:
        schedule = json.loads(hours_json)
    except (TypeError, ValueError):
        return None
    return schedule if isinstance(schedule, dict) else None


def _minutes(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def is_open(schedule, at=None):
    """True/False, or None when the hours aren't known."""
    if not schedule:
        return None
    if schedule.get("always"):
        return True
    days = schedule.get("days")
    if not isinstance(days, dict):
        return None
    at = at or now()
    minute = at.hour * 60 + at.minute
    today = DAYS[at.weekday()]
    yesterday = DAYS[(at.weekday() - 1) % 7]
    span = days.get(today)
    if span:
        start, end = _minutes(span[0]), _minutes(span[1])
        if end > start and start <= minute < end:
            return True
        if end <= start and minute >= start:  # runs past midnight: open until midnight today
            return True
    span = days.get(yesterday)
    if span:
        start, end = _minutes(span[0]), _minutes(span[1])
        if end <= start and minute < end:  # still open from last night
            return True
    return False


def _format_time(hhmm):
    """"08:00" -> "8:00 am", "00:00" -> "midnight", "12:00" -> "noon"."""
    h, m = (int(x) for x in hhmm.split(":"))
    if (h, m) == (0, 0):
        return "midnight"
    if (h, m) == (12, 0):
        return "noon"
    suffix = "am" if h < 12 else "pm"
    return f"{(h % 12) or 12}:{m:02d} {suffix}"


def weekly(schedule, lang="en"):
    """[(day_key, text)] for each day, e.g. ("mon", "8:00 am – 8:00 pm"), with
    text None for closed days. Empty list if hours are unknown or 24/7.
    English uses am/pm; other languages use the 24-hour clock ("08:00 – 20:00")."""
    if not schedule or schedule.get("always") or not isinstance(schedule.get("days"), dict):
        return []
    rows = []
    for day in DAYS:
        span = schedule["days"].get(day)
        fmt = _format_time if lang == "en" else (lambda t: t)
        rows.append((day, f"{fmt(span[0])} – {fmt(span[1])}" if span else None))
    return rows


def parse_form(form):
    """(hours_json or None, errors) from the hours part of a fridge form.

    Fields: hours_mode = "unknown" | "always" | "weekly"; for weekly, per day
    <day>_open / <day>_close as HH:MM, or <day>_closed checked."""
    mode = form.get("hours_mode", "unknown")
    if mode == "unknown":
        return None, []
    if mode == "always":
        return json.dumps({"always": True}), []
    if mode != "weekly":
        return None, [_("Choose how to enter the hours.")]
    days, errors = {}, []
    for day in DAYS:
        if form.get(f"{day}_closed"):
            days[day] = None
            continue
        start, end = form.get(f"{day}_open", "").strip(), form.get(f"{day}_close", "").strip()
        if not start and not end:
            days[day] = None  # left blank: closed
        elif not (_TIME_RE.match(start) and _TIME_RE.match(end)):
            errors.append(_("Enter both an opening and closing time for {day}, or mark it closed.", day=_(DAY_NAMES[day])))
        elif start == end:
            errors.append(_("{day}: the opening and closing times are the same. Use “Open 24/7” for a fridge that's always open.", day=_(DAY_NAMES[day])))
        else:
            days[day] = [start, end]
    if not errors and all(v is None for v in days.values()):
        errors.append(_("Enter hours for at least one day, or choose “Hours not known”."))
    return (None if errors else json.dumps({"days": days})), errors


def form_values(hours_json):
    """Values to pre-fill the hours part of a form from a stored schedule."""
    schedule = load(hours_json)
    values = {"hours_mode": "unknown"}
    if schedule and schedule.get("always"):
        values["hours_mode"] = "always"
    elif schedule and isinstance(schedule.get("days"), dict):
        values["hours_mode"] = "weekly"
        for day in DAYS:
            span = schedule["days"].get(day)
            if span:
                values[f"{day}_open"], values[f"{day}_close"] = span
            else:
                values[f"{day}_closed"] = True
    return values


def days_since(iso_date, today=None):
    """Whole days since a YYYY-MM-DD date, or None if missing/invalid."""
    if not iso_date:
        return None
    try:
        then = datetime.strptime(iso_date[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    return ((today or now().date()) - then).days

