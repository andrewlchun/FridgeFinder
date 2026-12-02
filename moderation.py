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
import os
import re
import unicodedata

import better_profanity
from flask import current_app, request

from i18n import gettext as _

REPORT_THRESHOLD = 3          # distinct reports that hide a review
MAX_REVIEWS_PER_DAY = 5       # per visitor, across all fridges
MAX_REVIEWS_PER_FRIDGE_PER_DAY = 1
MAX_SUGGESTIONS_PER_DAY = 3   # per visitor
MAX_PROBLEMS_PER_DAY = 5      # "Report a problem", per visitor
MAX_PROBLEMS_PER_FRIDGE_PER_DAY = 1

# ---- Cleaning ----------------------------------------------------------------

# Invisible characters people use to slip words past filters (zero-width
# spaces/joiners, soft hyphen, word joiner, BOM, bidi controls).
_INVISIBLE_RE = re.compile(r"[\u00ad\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")
# Control characters other than tab/newline.
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def clean(text):
    """Text as it should be stored: trimmed, invisible/control characters removed."""
    text = unicodedata.normalize("NFC", text or "")
    text = _INVISIBLE_RE.sub("", text)
    text = _CONTROL_RE.sub("", text).replace("\r\n", "\n")
    return text.strip()


def _for_checks(text):
    """Text as the filters see it: lookalike characters (e.g. full-width
    letters) folded to plain ones."""
    return unicodedata.normalize("NFKC", text)


# ---- Offensive language ------------------------------------------------------
# Uses better-profanity's word list, but checks each word with a set lookup
# instead of the library's per-word scan of every list entry (about 100x faster
# on a long review). Lookalike spellings are folded to one canonical form, on
# both the word list and the text, so "sh1t", "$hit", and "s.h.i.t" all match.

_LOOKALIKES = str.maketrans({
    "0": "o", "1": "i", "l": "i", "!": "i", "3": "e", "4": "a",
    "5": "s", "$": "s", "7": "t", "+": "t", "v": "u",
})
_SEPARATORS_RE = re.compile(r"[-._]")
# A "word": a run of letters/digits plus the symbols used as letter lookalikes.
_TOKEN_RE = re.compile(r"[\w@$*!+'\-.]+")


def _canonical(word):
    return _SEPARATORS_RE.sub("", word.lower()).translate(_LOOKALIKES).strip("'")


def _load_wordlist():
    path = os.path.join(os.path.dirname(better_profanity.__file__), "profanity_wordlist.txt")
    with open(path, encoding="utf-8") as f:
        words = [line.strip() for line in f if line.strip()]
    single, phrases = set(), set()
    for w in words:
        if " " in w:
            phrases.add(" ".join(_canonical(part) for part in w.split()))
        else:
            single.add(_canonical(w))
    longest = max(len(w.split()) for w in words)
    return single, phrases, longest


_BAD_WORDS, _BAD_PHRASES, _MAX_PHRASE_WORDS = _load_wordlist()
# Ordinary words that only match the list because lookalike spellings are folded
# together (e.g. list entry "s0b" vs the word "sob"). Found by checking a
# 170,000-word English dictionary against the original library.
# Compared with the word as typed (lowercased, plain letters only), so "s0b" is
# still caught. "god" is allowed on its own ("God bless the volunteers", "thank
# god it was open"); combinations like "goddamn" are still blocked.
_ALLOWED = {"sob", "sobs", "pastille", "pastilles", "ieper", "illust", "god"}
_WILDCARD_FILLS = "aeiou"


def _variants(word):
    """`word` with ambiguous symbols expanded: '@' can be a or o, '*' any vowel."""
    if "@" not in word and "*" not in word:
        return (word,)
    out = [""]
    for ch in word:
        options = "ao" if ch == "@" else _WILDCARD_FILLS if ch == "*" else ch
        out = [prefix + o for prefix in out for o in options]
        if len(out) > 64:  # pathological input: stop expanding, check what we have
            break
    return out


def contains_profanity(text):
    raw, tokens = [], []
    for found in _TOKEN_RE.findall(_for_checks(text).lower()):
        t = found.rstrip("!") or found  # trailing "!" is punctuation ("shit!!"), not a lookalike letter
        canon = _canonical(t)
        if canon:
            raw.append(t.strip("'.-_"))
            tokens.append(canon)
    for i, token in enumerate(tokens):
        # Allowed words are matched on the letters as typed (also with stretched
        # letters collapsed: "goooood" -> "god"), never on the folded lookalike
        # form, so "leper" isn't excused by the allowed town name "Ieper".
        typed = {raw[i]}
        if _REPEATS_RE.search(raw[i]):
            typed |= {_REPEATS_RE.sub(r"\1", raw[i]), _REPEATS_RE.sub(r"\1\1", raw[i])}
        if typed & _ALLOWED:
            continue
        if any(v in _BAD_WORDS for v in _forms(token)):
            return True
        for n in range(2, _MAX_PHRASE_WORDS + 1):  # listed phrases, e.g. "son of a ..."
            if " ".join(tokens[i:i + n]) in _BAD_PHRASES:
                return True
    # Spaced-out letters: "f u c k" -> "fuck". Only single characters are joined,
    # so ordinary phrases ("the pen is here") are never glued into words.
    letters = " ".join(t if len(t) == 1 else "|" for t in tokens).split("|")
    for run in letters:
        joined = run.replace(" ", "")
        if len(joined) >= 3 and any(v in _BAD_WORDS for v in _forms(joined)):
            return True
    return False


_REPEATS_RE = re.compile(r"(.)\1{2,}")


def _forms(token):
    """The token's spellings to look up: lookalike expansions, and stretched
    letters collapsed ("fuuuck" -> "fuck" / "fuuck")."""
    forms = set(_variants(token))
    if _REPEATS_RE.search(token):
        forms.add(_REPEATS_RE.sub(r"\1", token))
        forms.add(_REPEATS_RE.sub(r"\1\1", token))
    return forms


# ---- Other content rules -----------------------------------------------------

# Patterns only start at the beginning of a run (lookbehind) and never give
# characters back (possessive "++"), so crafted input can't make them slow.
URL_RE = re.compile(
    r"(?:https?://|www\.)\S|(?<![\w-])[\w-]++\.(?:com|net|org|io|ly|co|info|biz|xyz|ru)\b", re.I)
EMAIL_RE = re.compile(r"(?<![\w.+-])[\w.+-]++@[\w-]++\.\w")
# Phone numbers: (617) 555-0123, 617.555.0123, +1 617 555 0123, or 10+ digits in a row.
# Built so it can't match inside longer numbers (dates, times, addresses).
PHONE_RE = re.compile(
    r"(?<![\d-])(?:\+?\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?![\d-])|\d{10,}"
)
REPEATED_CHAR_RE = re.compile(r"(.)\1{5,}")
_WORD_RE = re.compile(r"\w+")


def screen_text(text, *, field="Your review", min_len=0, max_len=1000,
                allow_contact=False, allow_links=False):
    """Return a message explaining why `text` can't be posted, or None if it's fine.
    `field` names the form field in the visitor's language (e.g. _("Your review")).
    Pass text through clean() first; that's what gets stored."""
    if len(text) < min_len:
        return _("{field} is too short. Please add a little more detail.", field=field)
    if len(text) > max_len:
        return _("{field} is too long (limit {limit} characters).", field=field, limit=max_len)
    if not text:
        return None
    checked = _for_checks(text)
    if contains_profanity(checked):
        return _("{field} contains language that isn't allowed. Please keep it respectful.", field=field)
    if not allow_contact and (EMAIL_RE.search(checked) or PHONE_RE.search(checked)):
        return _("{field} can't include phone numbers or email addresses, for everyone's privacy.", field=field)
    if not allow_links and URL_RE.search(checked):
        return _("{field} can't include links or web addresses.", field=field)
    letters = [c for c in checked if c.isalpha()]
    if len(letters) >= 20 and sum(c.isupper() for c in letters) / len(letters) > 0.7:
        return _("{field} is mostly capital letters. Please write it in normal case.", field=field)
    if REPEATED_CHAR_RE.search(checked):
        return _("{field} looks like spam (repeated characters).", field=field)
    words = _WORD_RE.findall(checked.lower())
    if len(words) >= 6 and len(set(words)) / len(words) < 0.3:
        return _("{field} looks like spam (the same words repeated).", field=field)
    if len(checked) >= 20 and len(letters) / len(checked) < 0.5:
        return _("{field} doesn't look like a written message.", field=field)
    return None


def visitor_hash():
    """A stable, anonymous ID for the current visitor (salted hash of their IP)."""
    ip = request.remote_addr or "unknown"
    key = current_app.config["SECRET_KEY"].encode()
    return hmac.new(key, ip.encode(), hashlib.sha256).hexdigest()
