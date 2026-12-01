"""Automatic screening for text the public submits (reviews and fridge
suggestions), so inappropriate posts are stopped without an admin.

Layers:
1. Content rules (screen_text): offensive language, links, personal contact
   details, all-caps shouting, and spam patterns. Failing text is never saved;
   the person is told what to change.
2. Rate limits (see community.py): caps on posts per visitor per day.
3. Community reports: a review reported by REPORT_THRESHOLD different visitors
   is hidden automatically.

Visitors are tracked only by a salted hash of their IP address (visitor_hash),
never the address itself.
"""
import hashlib
import hmac
import re

from better_profanity import profanity
from flask import current_app, request

profanity.load_censor_words()

REPORT_THRESHOLD = 3          # distinct reports that hide a review
MAX_REVIEWS_PER_DAY = 5       # per visitor, across all fridges
MAX_REVIEWS_PER_FRIDGE_PER_DAY = 1
MAX_SUGGESTIONS_PER_DAY = 3   # per visitor

URL_RE = re.compile(r"(https?://|www\.)\S+|\b[\w-]+\.(com|net|org|io|ly|co|info|biz|xyz|ru)\b", re.I)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
# 10+ digits once spaces, dots, dashes, and parentheses are removed: a phone number.
PHONE_RE = re.compile(r"(?:\+?\d[\s().-]*){10,}")
REPEATED_CHAR_RE = re.compile(r"(.)\1{5,}")


def screen_text(text, *, field="Your review", min_len=0, max_len=1000,
                allow_contact=False, allow_links=False):
    """Return a message explaining why `text` can't be posted, or None if it's fine."""
    text = text.strip()
    if len(text) < min_len:
        return f"{field} is too short. Please add a little more detail."
    if len(text) > max_len:
        return f"{field} is too long (limit {max_len} characters)."
    if not text:
        return None
    if profanity.contains_profanity(text):
        return f"{field} contains language that isn't allowed. Please keep it respectful."
    if not allow_contact and (EMAIL_RE.search(text) or PHONE_RE.search(text)):
        return (f"For everyone's privacy, {field.lower()} can't include phone numbers "
                "or email addresses.")
    if not allow_links and URL_RE.search(text):
        return f"{field} can't include links or web addresses."
    letters = [c for c in text if c.isalpha()]
    if len(letters) >= 20 and sum(c.isupper() for c in letters) / len(letters) > 0.7:
        return f"{field} is mostly capital letters. Please write it in normal case."
    if REPEATED_CHAR_RE.search(text):
        return f"{field} looks like spam (repeated characters)."
    words = re.findall(r"\w+", text.lower())
    if len(words) >= 6 and len(set(words)) / len(words) < 0.3:
        return f"{field} looks like spam (the same words repeated)."
    if len(text) >= 20 and len(letters) / len(text) < 0.5:
        return f"{field} doesn't look like a written message."
    return None


def visitor_hash():
    """A stable, anonymous ID for the current visitor (salted hash of their IP)."""
    ip = request.remote_addr or "unknown"
    key = current_app.config["SECRET_KEY"].encode()
    return hmac.new(key, ip.encode(), hashlib.sha256).hexdigest()
