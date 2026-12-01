"""Choices for fridge fields, shared by forms, filters, and templates.
Each is a list of (value stored in the database, label shown to people)."""

STATUSES = [("active", "Open"), ("paused", "Paused"), ("closed", "Closed")]

COSTS = [
    ("free", "Free"),
    ("pay_what_you_can", "Pay what you can"),
    ("low_cost", "Low cost"),
    ("unknown", "Not sure"),
]

ID_REQUIREMENTS = [
    ("none", "No ID needed"),
    ("id_requested", "ID requested, not required"),
    ("id_required", "ID required"),
    ("unknown", "Not sure"),
]

IMMIGRATION_CHECKS = [
    ("no", "No immigration status questions"),
    ("yes", "Asks about immigration status"),
    ("unknown", "Not sure"),
]

# Values that pass the "No ID required" filter: ID can't be demanded.
NO_ID_REQUIRED = ("none", "id_requested")


# Lookup tables, built once (used for validation and on every page render).
STATUS_LABELS = dict(STATUSES)
COST_LABELS = dict(COSTS)
ID_LABELS = dict(ID_REQUIREMENTS)
IMMIGRATION_LABELS = dict(IMMIGRATION_CHECKS)
_LABELS = {id(c): d for c, d in [(STATUSES, STATUS_LABELS), (COSTS, COST_LABELS),
                                  (ID_REQUIREMENTS, ID_LABELS), (IMMIGRATION_CHECKS, IMMIGRATION_LABELS)]}


def label(choices, value):
    return _LABELS[id(choices)].get(value, "Not sure")


def values(choices):
    return _LABELS[id(choices)].keys()
