"""Opening hours: reading them from the form, and working out "open now".

HOW HOURS ARE STORED
A database column holds one value, but a week of hours is a lot of values.
So we turn the hours into a single piece of text in JSON format (JSON looks
almost exactly like a Python dictionary) and store that text in the
hours_json column. It's one of:
    {"always": true}                                 open 24/7
    {"mon": ["08:00", "20:00"], "tue": null, ...}    one opening per day;
                                                     null = closed that day
or NULL (Python's None) when the hours aren't known.

json.dumps(dictionary) turns a dictionary into that text, and
json.loads(text) turns the text back into a dictionary.

Times are "HH:MM" on a 24-hour clock ("08:00", "20:00"), and each day must
close by midnight.
"""
import json
from datetime import datetime
from zoneinfo import ZoneInfo

# The days in the order Python numbers them: datetime.weekday() returns 0 for
# Monday, 1 for Tuesday, ... 6 for Sunday. So DAYS[now.weekday()] gives
# today's short name, e.g. DAYS[0] == "mon".
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_NAMES = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday",
             "fri": "Friday", "sat": "Saturday", "sun": "Sunday"}

# The time zone for "open now". The server running this could be anywhere in
# the world, so we always ask for the current time in Boston rather than the
# server's own local time.
BOSTON = ZoneInfo("America/New_York")


def from_form(form):
    """Turn the hours part of the fridge form into (hours_json, errors).

    The form has hours_mode ("always", "weekly" or "unknown") and, for each
    day, <day>_open and <day>_close (e.g. mon_open). A day left blank is closed.

    Returns the JSON text to store (or None) and a list of error messages.
    """
    mode = form.get("hours_mode", "unknown")
    if mode == "always":
        return json.dumps({"always": True}), []
    if mode != "weekly":
        return None, []           # "Hours not known"

    # Build the schedule one day at a time. For each of the 7 days there are
    # four possibilities:
    #   both times blank       -> closed that day (stored as None)
    #   only one time filled   -> a mistake, so add an error
    #   closes before it opens -> a mistake, so add an error
    #   otherwise              -> store [opens, closes]
    schedule, errors = {}, []     # two variables at once: an empty dict and an empty list
    for day in DAYS:
        opens, closes = form.get(f"{day}_open", ""), form.get(f"{day}_close", "")
        if not opens and not closes:
            schedule[day] = None
        elif not opens or not closes:
            errors.append(f"{DAY_NAMES[day]}: enter both an opening and a closing time.")
        elif closes <= opens:
            # Why we can compare times as text: strings are compared letter
            # by letter, left to right, like alphabetical order. Because both
            # times always have exactly the form "HH:MM" (two digits, colon,
            # two digits), comparing letter by letter gives the same answer as
            # comparing the times: "08:30" < "17:00" because "0" comes before
            # "1". (This would break for "8:30", which is why the zero matters.)
            errors.append(f"{DAY_NAMES[day]}: the closing time must be after the opening time.")
        else:
            schedule[day] = [opens, closes]

    # Only save the schedule if every day was fine. Python's "x if condition
    # else y" picks one of two values: here None when there were errors,
    # otherwise the schedule as JSON text.
    return (None if errors else json.dumps(schedule)), errors


def load(hours_json):
    """The stored hours as a dictionary, or None if not known (the column is
    NULL). json.loads turns the stored text back into a dictionary."""
    return json.loads(hours_json) if hours_json else None


def is_open(hours_json):
    """Is the fridge open right now? Returns True or False, or None when the
    hours aren't known (so the page can say nothing rather than guess).

    The algorithm:
      1. No hours stored             -> None (unknown)
      2. Open 24/7                   -> True
      3. Find today's day of the week in Boston, and look up today's hours.
      4. Closed today (None)         -> False
      5. Otherwise it's open if  opening time <= the time now < closing time
    """
    schedule = load(hours_json)
    if schedule is None:
        return None
    if schedule.get("always"):
        return True
    now = datetime.now(BOSTON)                     # the current date and time in Boston
    today = schedule.get(DAYS[now.weekday()])      # e.g. schedule.get("tue") -> ["08:00", "20:00"]
    if today is None:
        return False
    opens, closes = today                          # unpack the two-item list
    # now.strftime("%H:%M") formats the current time the same way the stored
    # times are written ("14:05"), so the same text comparison works (see
    # from_form). Python allows a chain like a <= b < c, meaning
    # "a <= b and b < c". The closing time itself counts as closed (< not <=).
    return opens <= now.strftime("%H:%M") < closes


def weekly(hours_json):
    """The week's hours as a list of (day name, text) pairs, for the fridge's
    page:  [("Monday", "08:00 – 20:00"), ("Tuesday", "Closed"), ...]
    Returns an empty list if the hours are unknown or 24/7, since the page
    shows a single line for those instead of a table."""
    schedule = load(hours_json)
    if not schedule or schedule.get("always"):
        return []
    # A list comprehension that loops over the 7 days in order and builds one
    # pair per day. schedule[day][0] is the opening time and schedule[day][1]
    # the closing time; days stored as None (or missing) become "Closed".
    return [(DAY_NAMES[day], f"{schedule[day][0]} – {schedule[day][1]}" if schedule.get(day) else "Closed")
            for day in DAYS]
