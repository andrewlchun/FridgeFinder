"""Translations for the visitor-facing site.

Text in templates and code is written in English and wrapped in _("..."):
    {{ _("Find a fridge") }}
    {{ _("{count} open fridges listed", count=n) }}
Each translations/<code>.json maps the English text to the translation. Any
text missing from a file falls back to English, so a missing translation
never breaks a page. Admin-only pages are left in English.
"""
import json
import os

from flask import Blueprint, g, has_request_context, redirect, request, url_for

LANGUAGES = [
    ("en", "English"),
    ("es", "Español"),
    ("ht", "Kreyòl ayisyen"),
    ("pt", "Português"),
    ("zh", "中文"),
    ("vi", "Tiếng Việt"),
]
LANGUAGE_CODES = [code for code, _ in LANGUAGES]
COOKIE = "lang"
_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations")


def _load():
    catalogs = {}
    for code in LANGUAGE_CODES[1:]:
        path = os.path.join(_DIR, f"{code}.json")
        with open(path, encoding="utf-8") as f:
            catalogs[code] = json.load(f)
    return catalogs


CATALOGS = _load()

bp = Blueprint("i18n", __name__)


def current_language():
    if has_request_context() and "lang" in g:
        return g.lang
    return "en"


def gettext(text, **values):
    """`text` in the visitor's language, with {placeholders} filled in."""
    translated = CATALOGS.get(current_language(), {}).get(text) or text
    if values:
        try:
            return translated.format(**values)
        except (KeyError, IndexError, ValueError):
            return text.format(**values)  # a broken translation falls back to English
    return translated


def ngettext(singular, plural, count, **values):
    return gettext(singular if count == 1 else plural, count=count, **values)


def _pick_language():
    chosen = request.cookies.get(COOKIE)
    if chosen in LANGUAGE_CODES:
        return chosen
    # First visit: the browser's preferred language, if we have it.
    best = request.accept_languages.best_match(LANGUAGE_CODES + ["zh-CN", "zh-TW", "pt-BR", "pt-PT"])
    return best.split("-")[0] if best else "en"


@bp.before_app_request
def set_language():
    g.lang = _pick_language()


@bp.app_context_processor
def inject_i18n():
    return {"_": gettext, "ngettext": ngettext, "languages": LANGUAGES, "lang": current_language()}


@bp.route("/language/<code>")
def choose_language(code):
    """Remember the visitor's language choice and go back to where they were."""
    from auth import safe_next  # imported here: auth imports this module
    if code not in LANGUAGE_CODES:
        code = "en"
    response = redirect(safe_next(request.args.get("next", ""), url_for("home")))
    response.set_cookie(COOKIE, code, max_age=365 * 24 * 3600, samesite="Lax",
                        httponly=True, secure=request.is_secure)
    return response
