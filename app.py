import os
import secrets

from flask import Flask, g, jsonify, render_template, request, url_for
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.routing import IntegerConverter

import admin
import auth
import community
import hours
import i18n
import options
from i18n import gettext as _
from database import close_db, get_db, init_db


class BoundedIntConverter(IntegerConverter):
    """<int:...> in URLs, capped at SQLite's largest integer, so a huge number
    in a URL is a 404 instead of a database error."""
    def __init__(self, map, *args, **kwargs):
        kwargs.setdefault("max", 2**63 - 1)
        super().__init__(map, *args, **kwargs)


app = Flask(__name__)
app.url_map.converters["int"] = BoundedIntConverter  # before any routes are added


def load_secret_key():
    """Signs login sessions. Set SECRET_KEY in production; otherwise one is
    generated once and kept in instance/secret_key (not committed to git)."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    os.makedirs(app.instance_path, exist_ok=True)
    path = os.path.join(app.instance_path, "secret_key")
    if not os.path.exists(path):
        # Create with owner-only permissions from the start.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read().strip()


HTTPS = os.environ.get("COOKIE_SECURE") == "1"

app.config.update(
    SECRET_KEY=load_secret_key(),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    # Send the login cookie only over HTTPS once deployed (set COOKIE_SECURE=1).
    SESSION_COOKIE_SECURE=HTTPS,
    # Reject request bodies over 64 KB (the largest form is a few KB).
    MAX_CONTENT_LENGTH=64 * 1024,
    MAX_FORM_MEMORY_SIZE=64 * 1024,
)

# Behind a reverse proxy (nginx, a load balancer, a hosting platform), every
# request appears to come from the proxy, so all visitors would share one set of
# rate limits and login lockouts. TRUSTED_PROXIES=1 (the number of proxies in
# front of the app) makes it use the visitor's address from X-Forwarded-For.
# Only set it when there really is a proxy: otherwise visitors could fake the header.
_proxies = os.environ.get("TRUSTED_PROXIES", "0")
if not _proxies.isdigit():
    raise RuntimeError("TRUSTED_PROXIES must be a whole number (the number of proxies).")
if int(_proxies):
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=int(_proxies), x_proto=int(_proxies),
                            x_host=int(_proxies))

app.register_blueprint(i18n.bp)  # first, so the language is set before anything renders
app.register_blueprint(auth.bp)
app.register_blueprint(admin.bp)
app.register_blueprint(community.bp)
app.teardown_appcontext(close_db)

init_db()  # make sure the tables exist when the app starts


# ---- Security headers --------------------------------------------------------

CONTENT_SECURITY_POLICY = "; ".join([
    "default-src 'self'",
    "script-src 'self'",                       # no inline or third-party scripts
    "style-src 'self'",
    "img-src 'self' data: https://tile.openstreetmap.org",
    "connect-src 'self'",
    "font-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",                  # can't be shown inside another site
])


@app.after_request
def security_headers(response):
    response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(self)"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    if HTTPS:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if getattr(g, "user", None):
        response.headers["Cache-Control"] = "no-store"  # admin pages never cached
    return response


@app.context_processor
def inject_options():
    return {"opt": options, "hours_days": hours.DAYS, "day_names": hours.DAY_NAMES}


# ---- Pages -------------------------------------------------------------------

MAX_SEARCH_LENGTH = 100


def _like_pattern(text):
    """`text` as a LIKE pattern matching it anywhere, with %, _ and \\ in
    the text matched literally instead of as wildcards."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _cities(db):
    return [row["city"] for row in db.execute("SELECT DISTINCT city FROM fridges ORDER BY city")]


@app.route("/")
def home():
    db = get_db()
    count = db.execute("SELECT COUNT(*) FROM fridges WHERE status = 'active'").fetchone()[0]
    return render_template("index.html", count=count, cities=_cities(db))


@app.route("/fridges")
def fridge_list():
    city = request.args.get("city", "")[:MAX_SEARCH_LENGTH]
    search = request.args.get("q", "").strip()[:MAX_SEARCH_LENGTH]
    cost = request.args.get("cost", "")
    if cost not in options.COST_LABELS:
        cost = ""
    no_id = request.args.get("no_id") == "1"
    no_immigration = request.args.get("no_immigration") == "1"
    open_now = request.args.get("open_now") == "1"
    wheelchair = request.args.get("wheelchair") == "1"
    has = request.args.get("has", "")
    if has not in options.OFFERING_LABELS:
        has = ""

    # Only fixed SQL fragments are added here; every user value is a ? parameter.
    sql = "SELECT * FROM fridges WHERE 1=1"
    params = []
    if city:
        sql += " AND city = ?"
        params.append(city)
    if search:
        sql += (" AND (name LIKE ? ESCAPE '\\' OR address LIKE ? ESCAPE '\\'"
                " OR neighborhood LIKE ? ESCAPE '\\' OR city LIKE ? ESCAPE '\\')")
        params += [_like_pattern(search)] * 4
    if cost:
        sql += " AND cost = ?"
        params.append(cost)
    if no_id:
        sql += f" AND id_requirement IN ({', '.join('?' for _ in options.NO_ID_REQUIRED)})"
        params += list(options.NO_ID_REQUIRED)
    if no_immigration:
        sql += " AND immigration_check = 'no'"
    if wheelchair:
        sql += " AND wheelchair = 'yes'"
    if has:
        sql += " AND instr(',' || offerings || ',', ?) > 0"
        params.append(f",{has},")
    sql += " ORDER BY city, name"

    db = get_db()
    fridges = db.execute(sql, params).fetchall()
    # Open right now (None = hours unknown); computed once per fridge.
    at = hours.now()
    open_status = {f["id"]: (hours.is_open(hours.load(f["hours_json"]), at) if f["status"] == "active" else False)
                   for f in fridges}
    if open_now:
        fridges = [f for f in fridges if open_status[f["id"]]]
    # Build fridge links from one template URL instead of url_for() per fridge.
    detail_url = url_for("fridge_detail", fridge_id=0)[:-1]
    map_fridges = [
        {
            "id": f["id"], "name": f["name"], "address": f["address"],
            "neighborhood": f["neighborhood"], "city": f["city"],
            "hours": f["hours"], "status": f["status"],
            "cost": options.COST_LABELS.get(f["cost"]) if f["cost"] != "unknown" else None,
            "id_label": options.ID_LABELS.get(f["id_requirement"])
                        if f["id_requirement"] != "unknown" else None,
            "lat": f["latitude"], "lng": f["longitude"],
            "open": open_status[f["id"]],
            "url": f"{detail_url}{f['id']}",
        }
        for f in fridges
        if f["latitude"] is not None and f["longitude"] is not None
    ]
    return render_template("fridges.html", fridges=fridges, cities=_cities(db),
                           selected_city=city, search=search, selected_cost=cost,
                           no_id=no_id, no_immigration=no_immigration, open_now=open_now,
                           wheelchair=wheelchair, has=has, open_status=open_status,
                           filtered=bool(city or search or cost or no_id or no_immigration
                                         or open_now or wheelchair or has),
                           map_fridges=map_fridges,
                           unmapped=len(fridges) - len(map_fridges))


@app.route("/fridges/<int:fridge_id>")
def fridge_detail(fridge_id):
    return community.render_fridge_detail(fridge_id)


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/api/fridges")
def api_fridges():
    """All active fridges as JSON (public data only)."""
    rows = get_db().execute(
        "SELECT id, name, address, neighborhood, city, hours, contact, notes, status,"
        " last_verified, latitude, longitude, cost, id_requirement, immigration_check,"
        " hours_json, wheelchair, lit_at_night, setting, offerings"
        " FROM fridges WHERE status = 'active' ORDER BY id"
    ).fetchall()
    return jsonify([dict(row) for row in rows])


# ---- Error pages (never show internal details) -------------------------------

def _error_page(status, title, message):
    return render_template("404.html", title=title, message=message), status


_DEFAULT_400 = "The browser (or proxy) sent a request that this server could not understand."


@app.errorhandler(400)
def bad_request(error):
    description = getattr(error, "description", None)
    return _error_page(400, _("Something went wrong"),
                       description if description and description != _DEFAULT_400
                       else _("That request didn't look right."))


@app.errorhandler(403)
def forbidden(error):
    return _error_page(403, _("Not allowed"), _("You don't have permission to do that."))


@app.errorhandler(404)
def not_found(error):
    return _error_page(404, _("Page not found"),
                       _("We couldn't find that page. It may have moved, like some fridges do."))


@app.errorhandler(405)
def method_not_allowed(error):
    return _error_page(405, _("Not allowed"), _("That page can't be used that way."))


@app.errorhandler(413)
def too_large(error):
    return _error_page(413, _("Too much text"), _("That was more than we can accept. Please shorten it."))


@app.errorhandler(429)
def too_many(error):
    return _error_page(429, _("Slow down"), getattr(error, "description", None)
                       or _("Too many attempts. Please wait a few minutes and try again."))


@app.errorhandler(500)
def server_error(error):
    return _error_page(500, _("Something went wrong"),
                       _("Sorry, that didn't work. Please try again in a moment."))


if __name__ == "__main__":
    # Debug mode runs an interactive debugger that can execute code, so it's
    # off unless FLASK_DEBUG=1, and the server only listens on this computer.
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", host="127.0.0.1")
