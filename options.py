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

YES_NO = [("yes", "Yes"), ("no", "No"), ("unknown", "Not sure")]

SETTINGS = [("indoor", "Indoors"), ("outdoor", "Outdoors"), ("unknown", "Not sure")]

# What's usually available. Stored as comma-separated codes, e.g. "produce,halal".
OFFERINGS = [
    ("produce", "Fresh produce"),
    ("dairy", "Dairy and eggs"),
    ("bread", "Bread and baked goods"),
    ("prepared", "Prepared meals"),
    ("canned", "Canned and dry goods"),
    ("halal", "Halal options"),
    ("kosher", "Kosher options"),
    ("vegetarian", "Vegetarian options"),
    ("baby", "Baby food or formula"),
    ("hygiene", "Hygiene products"),
    ("pet", "Pet food"),
]

# Reasons a visitor can give in "Report a problem".
PROBLEM_REASONS = [
    ("gone", "The fridge is gone or has moved"),
    ("closed", "It's closed or locked when it should be open"),
    ("unsafe", "It's unsafe or unsanitary"),
    ("wrong_info", "Some information here is wrong"),
    ("other", "Something else"),
]

STALE_DAYS = 60  # listings not verified for this long are flagged for re-checking


# Lookup tables, built once (used for validation and on every page render).
STATUS_LABELS = dict(STATUSES)
COST_LABELS = dict(COSTS)
ID_LABELS = dict(ID_REQUIREMENTS)
IMMIGRATION_LABELS = dict(IMMIGRATION_CHECKS)
YES_NO_LABELS = dict(YES_NO)
SETTING_LABELS = dict(SETTINGS)
OFFERING_LABELS = dict(OFFERINGS)
PROBLEM_LABELS = dict(PROBLEM_REASONS)
_LABELS = {id(c): d for c, d in [(STATUSES, STATUS_LABELS), (COSTS, COST_LABELS),
                                  (ID_REQUIREMENTS, ID_LABELS), (IMMIGRATION_CHECKS, IMMIGRATION_LABELS),
                                  (YES_NO, YES_NO_LABELS), (SETTINGS, SETTING_LABELS),
                                  (OFFERINGS, OFFERING_LABELS), (PROBLEM_REASONS, PROBLEM_LABELS)]}


def label(choices, value):
    """The display label for a stored value, in the visitor's language."""
    from i18n import gettext  # imported here: i18n is only needed when rendering
    return gettext(_LABELS[id(choices)].get(value, "Not sure"))


def values(choices):
    return _LABELS[id(choices)].keys()


def offering_codes(stored):
    """Codes from the stored comma-separated text, in the canonical order."""
    found = set((stored or "").split(","))
    return [code for code, _ in OFFERINGS if code in found]
