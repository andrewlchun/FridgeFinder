"""Opening hours: reading them from the form, and working out "open now".

Hours are stored in the hours_json column as text (JSON), one of:
    {"always": true}                                 open 24/7
    {"mon": ["08:00", "20:00"], "tue": null, ...}    one opening per day;
                                                     null = closed that day
or NULL when the hours aren't known. Times are "HH:MM" on a 24-hour clock, and
each day must close by midnight.
"""
import json
from datetime import datetime
from zoneinfo import ZoneInfo

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]   # same order as datetime.weekday()
DAY_NAMES = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday",
             "fri": "Friday", "sat": "Saturday", "sun": "Sunday"}
BOSTON = ZoneInfo("America/New_York")


def from_form(form):
    """Turn the hours part of the fridge form into (hours_json, errors).

    The form has hours_mode ("always", "weekly" or "unknown") and, for each
    day, <day>_open and <day>_close (e.g. mon_open). A day left blank is closed.
    """
    mode = form.get("hours_mode", "unknown")
    if mode == "always":
        return json.dumps({"always": True}), []
    if mode != "weekly":
        return None, []

    schedule, errors = {}, []
    for day in DAYS:
        opens, closes = form.get(f"{day}_open", ""), form.get(f"{day}_close", "")
        if not opens and not closes:
            schedule[day] = None                      # closed
        elif not opens or not closes:
            errors.append(f"{DAY_NAMES[day]}: enter both an opening and a closing time.")
        elif closes <= opens:                         # "HH:MM" strings compare correctly as text
            errors.append(f"{DAY_NAMES[day]}: the closing time must be after the opening time.")
        else:
            schedule[day] = [opens, closes]
    return (None if errors else json.dumps(schedule)), errors


def load(hours_json):
    """The stored hours as a dictionary, or None if not known."""
    return json.loads(hours_json) if hours_json else None


def is_open(hours_json):
    """True if open right now (Boston time), False if closed, None if unknown."""
    schedule = load(hours_json)
    if schedule is None:
        return None
    if schedule.get("always"):
        return True
    now = datetime.now(BOSTON)
    today = schedule.get(DAYS[now.weekday()])
    if today is None:
        return False
    opens, closes = today
    return opens <= now.strftime("%H:%M") < closes


def weekly(hours_json):
    """[("Monday", "08:00 – 20:00"), ("Tuesday", "Closed"), ...] for the fridge
    page. Empty if the hours are unknown or 24/7."""
    schedule = load(hours_json)
    if not schedule or schedule.get("always"):
        return []
    return [(DAY_NAMES[day], f"{schedule[day][0]} – {schedule[day][1]}" if schedule.get(day) else "Closed")
            for day in DAYS]
