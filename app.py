"""FridgeFinder: helps people find free community fridges and food programs.

Every page of the site is a function below, marked with @app.route(...).
Flask calls the function when someone visits that address and sends back
what it returns (usually an HTML page built from a file in templates/).

Run it with:  python app.py   then open http://localhost:5000
"""
import functools
import os
import re

from flask import (Flask, abort, flash, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import hours
from database import close_db, get_db, init_db

app = Flask(__name__)
# Flask signs the login cookie with this key so it can't be faked.
# Set a long random SECRET_KEY environment variable when the site goes online.
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-only-change-me")
app.teardown_appcontext(close_db)   # close the database after every request
init_db()                           # create tables (and load the directory) if needed


# ---- Choices for the dropdowns ------------------------------------------------
# The first part is what's stored in the database, the second is what people see.

COSTS = {"free": "Free", "pay_what_you_can": "Pay what you can",
         "low_cost": "Low cost", "unknown": "Not sure"}
ID_RULES = {"none": "No ID needed", "id_required": "ID required", "unknown": "Not sure"}
IMMIGRATION = {"no": "No immigration status questions",
               "yes": "Asks about immigration status", "unknown": "Not sure"}

# Words that block a review. Kept short on purpose: the admin deletes anything
# else that's inappropriate.
BANNED_WORDS = {"fuck", "fucking", "shit", "bitch", "asshole", "bastard", "cunt", "dick", "slut", "whore"}


@app.context_processor
def template_helpers():
    """Make these available inside every template."""
    return {"COSTS": COSTS, "ID_RULES": ID_RULES, "IMMIGRATION": IMMIGRATION,
            "DAYS": hours.DAYS, "DAY_NAMES": hours.DAY_NAMES,
            "logged_in": "user_id" in session}


# ---- Visitor pages --------------------------------------------------------------

@app.route("/")
def home():
    db = get_db()
    cities = [row["city"] for row in db.execute("SELECT DISTINCT city FROM fridges ORDER BY city")]
    count = db.execute("SELECT COUNT(*) FROM fridges").fetchone()[0]
    return render_template("index.html", cities=cities, count=count)


@app.route("/fridges")
def fridge_list():
    """The list and map, with search and filters from the address bar
    (e.g. /fridges?city=Cambridge&no_id=1)."""
    search = request.args.get("q", "").strip()
    city = request.args.get("city", "")
    cost = request.args.get("cost", "")
    open_now = request.args.get("open_now") == "1"
    no_id = request.args.get("no_id") == "1"
    no_immigration = request.args.get("no_immigration") == "1"

    # Build the query one filter at a time. Only fixed SQL text is added here;
    # whatever the visitor typed goes into `params` and reaches the database
    # through the ? placeholders. That's the SQL injection protection.
    sql = "SELECT * FROM fridges WHERE 1=1"   # 1=1 is always true, so each filter can start with AND
    params = []
    if search:
        sql += " AND (name LIKE ? OR address LIKE ? OR neighborhood LIKE ?)"
        params += [f"%{search}%"] * 3
    if city:
        sql += " AND city = ?"
        params.append(city)
    if cost:
        sql += " AND cost = ?"
        params.append(cost)
    if no_id:
        sql += " AND id_requirement = 'none'"
    if no_immigration:
        sql += " AND immigration_check = 'no'"
    sql += " ORDER BY city, name"

    db = get_db()
    fridges = db.execute(sql, params).fetchall()
    # "Open now" depends on the current time, so it's checked in Python.
    open_status = {f["id"]: hours.is_open(f["hours_json"]) for f in fridges}
    if open_now:
        fridges = [f for f in fridges if open_status[f["id"]]]

    # The map's pins, as a list the JavaScript in static/map.js can read.
    pins = [{"name": f["name"], "address": f["address"], "lat": f["latitude"], "lng": f["longitude"],
             "url": url_for("fridge_page", fridge_id=f["id"])}
            for f in fridges if f["latitude"] is not None]

    cities = [row["city"] for row in db.execute("SELECT DISTINCT city FROM fridges ORDER BY city")]
    return render_template("fridges.html", fridges=fridges, pins=pins, open_status=open_status,
                           cities=cities, search=search, city=city, cost=cost,
                           open_now=open_now, no_id=no_id, no_immigration=no_immigration)


@app.route("/fridges/<int:fridge_id>")
def fridge_page(fridge_id):
    db = get_db()
    fridge = db.execute("SELECT * FROM fridges WHERE id = ?", (fridge_id,)).fetchone()
    if fridge is None:
        abort(404)
    reviews = db.execute("SELECT * FROM reviews WHERE fridge_id = ? ORDER BY id DESC",
                         (fridge_id,)).fetchall()
    return render_template("fridge.html", fridge=fridge, reviews=reviews,
                           open_now=hours.is_open(fridge["hours_json"]),
                           always_open=(hours.load(fridge["hours_json"]) or {}).get("always"),
                           weekly=hours.weekly(fridge["hours_json"]))


@app.route("/fridges/<int:fridge_id>/reviews", methods=["POST"])
def add_review(fridge_id):
    body = request.form.get("body", "").strip()
    author = request.form.get("author_name", "").strip()
    rating = request.form.get("rating", "")

    words = set(re.findall(r"[a-z]+", (body + " " + author).lower()))
    if len(body) < 10:
        flash("Please write at least a sentence.", "error")
    elif len(body) > 1000:
        flash("Please keep reviews under 1,000 characters.", "error")
    elif words & BANNED_WORDS:   # & = the words found in both sets
        flash("Please keep reviews respectful.", "error")
    elif rating not in ("", "1", "2", "3", "4", "5"):
        flash("Choose a rating from 1 to 5.", "error")
    else:
        db = get_db()
        db.execute("INSERT INTO reviews (fridge_id, author_name, rating, body) VALUES (?, ?, ?, ?)",
                   (fridge_id, author or None, int(rating) if rating else None, body))
        db.commit()
        flash("Thanks! Your review is posted.")
    return redirect(url_for("fridge_page", fridge_id=fridge_id))


@app.route("/suggest", methods=["GET", "POST"])
def suggest():
    """Visitors suggest a fridge. It's saved to the suggestions table and only
    appears on the site once the admin approves it."""
    if request.method == "POST":
        values, errors = read_fridge_form(request.form)
        if not errors:
            db = get_db()
            db.execute(
                "INSERT INTO suggestions (name, address, neighborhood, city, hours_json, cost,"
                " id_requirement, immigration_check, notes, contact, latitude, longitude)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [values[c] for c in FRIDGE_FIELDS])
            db.commit()
            flash("Thank you! An administrator will check your suggestion before it appears on the site.")
            return redirect(url_for("fridge_list"))
        for error in errors:
            flash(error, "error")
        return render_template("fridge_form.html", fridge=values, mode="suggest")
    return render_template("fridge_form.html", fridge=EMPTY_FRIDGE, mode="suggest")


@app.route("/about")
def about():
    return render_template("about.html")


@app.errorhandler(404)
def not_found(error):
    return render_template("404.html"), 404


# ---- The fridge form (used by "suggest", "add", "edit" and "review suggestion") ----

FRIDGE_FIELDS = ["name", "address", "neighborhood", "city", "hours_json", "cost",
                 "id_requirement", "immigration_check", "notes", "contact", "latitude", "longitude"]
EMPTY_FRIDGE = {"cost": "unknown", "id_requirement": "unknown", "immigration_check": "unknown",
                "hours_mode": "unknown"}


def read_fridge_form(form):
    """Read and check the fridge form. Returns (values, errors); values are
    ready to save (blank text becomes None, coordinates become numbers)."""
    values = {name: form.get(name, "").strip() or None
              for name in ["name", "address", "neighborhood", "city", "notes", "contact"]}
    values["cost"] = form.get("cost") if form.get("cost") in COSTS else "unknown"
    values["id_requirement"] = form.get("id_requirement") if form.get("id_requirement") in ID_RULES else "unknown"
    values["immigration_check"] = form.get("immigration_check") if form.get("immigration_check") in IMMIGRATION else "unknown"
    values["hours_json"], errors = hours.from_form(form)

    for field in ["name", "address", "city"]:
        if not values[field]:
            errors.append(f"Please fill in the {field}.")

    # Coordinates are optional; if given, they must be numbers on the map.
    values["latitude"] = values["longitude"] = None
    lat, lng = form.get("latitude", "").strip(), form.get("longitude", "").strip()
    if lat or lng:
        try:
            values["latitude"], values["longitude"] = float(lat), float(lng)
            if not (-90 <= values["latitude"] <= 90 and -180 <= values["longitude"] <= 180):
                raise ValueError
        except ValueError:
            errors.append("The map location isn't valid. Click the map to set it.")

    values.update(hours_form_values(values["hours_json"], form))  # to redisplay what was typed
    return values, errors


def hours_form_values(hours_json, form=None):
    """Values for the hours part of the form: what was just typed (form),
    or else what's stored (hours_json)."""
    if form is not None:
        values = {"hours_mode": form.get("hours_mode", "unknown")}
        for day in hours.DAYS:
            values[f"{day}_open"] = form.get(f"{day}_open", "")
            values[f"{day}_close"] = form.get(f"{day}_close", "")
        return values
    schedule = hours.load(hours_json)
    if schedule is None:
        return {"hours_mode": "unknown"}
    if schedule.get("always"):
        return {"hours_mode": "always"}
    values = {"hours_mode": "weekly"}
    for day in hours.DAYS:
        if schedule.get(day):
            values[f"{day}_open"], values[f"{day}_close"] = schedule[day]
    return values


def form_values_from_row(row):
    """A database row as values for the form."""
    values = dict(row)
    values.update(hours_form_values(row["hours_json"]))
    return values


# ---- Admin: logging in ------------------------------------------------------------

def admin_required(view):
    """Put @admin_required above a page to make it admin-only. Visitors who
    aren't logged in are sent to the login page instead."""
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = get_db().execute("SELECT * FROM users WHERE username = ?",
                                (request.form.get("username", ""),)).fetchone()
        # The database only has a hash of the password. check_password_hash
        # hashes what was typed the same way and compares the two.
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            session.clear()
            session["user_id"] = user["id"]   # stored in a signed cookie
            return redirect(url_for("admin_suggestions"))
        flash("Wrong username or password.", "error")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("home"))


@app.cli.command("set-password")
def set_password():
    """Change the admin password:  flask --app app set-password"""
    import getpass
    password = getpass.getpass("New password for 'administrator': ")
    db = get_db()
    db.execute("UPDATE users SET password_hash = ? WHERE username = 'administrator'",
               (generate_password_hash(password),))
    db.commit()
    print("Password changed.")


# ---- Admin: fridges ---------------------------------------------------------------

@app.route("/admin/fridges/new", methods=["GET", "POST"])
@admin_required
def add_fridge():
    if request.method == "POST":
        values, errors = read_fridge_form(request.form)
        if not errors:
            fridge_id = insert_fridge(values)
            flash(f"Added {values['name']}.")
            return redirect(url_for("fridge_page", fridge_id=fridge_id))
        for error in errors:
            flash(error, "error")
        return render_template("fridge_form.html", fridge=values, mode="add")
    return render_template("fridge_form.html", fridge=EMPTY_FRIDGE, mode="add")


@app.route("/admin/fridges/<int:fridge_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_fridge(fridge_id):
    db = get_db()
    fridge = db.execute("SELECT * FROM fridges WHERE id = ?", (fridge_id,)).fetchone()
    if fridge is None:
        abort(404)
    if request.method == "POST":
        values, errors = read_fridge_form(request.form)
        if not errors:
            db.execute(
                "UPDATE fridges SET name = ?, address = ?, neighborhood = ?, city = ?, hours_json = ?,"
                " cost = ?, id_requirement = ?, immigration_check = ?, notes = ?, contact = ?,"
                " latitude = ?, longitude = ?, last_verified = date('now') WHERE id = ?",
                [values[c] for c in FRIDGE_FIELDS] + [fridge_id])
            db.commit()
            flash("Saved.")
            return redirect(url_for("fridge_page", fridge_id=fridge_id))
        for error in errors:
            flash(error, "error")
        return render_template("fridge_form.html", fridge={**values, "id": fridge_id}, mode="edit")
    return render_template("fridge_form.html", fridge=form_values_from_row(fridge), mode="edit")


@app.route("/admin/fridges/<int:fridge_id>/delete", methods=["POST"])
@admin_required
def delete_fridge(fridge_id):
    db = get_db()
    db.execute("DELETE FROM fridges WHERE id = ?", (fridge_id,))   # its reviews go too (CASCADE)
    db.commit()
    flash("Fridge deleted.")
    return redirect(url_for("fridge_list"))


def insert_fridge(values):
    """Save a new fridge and return its id."""
    db = get_db()
    cursor = db.execute(
        "INSERT INTO fridges (name, address, neighborhood, city, hours_json, cost, id_requirement,"
        " immigration_check, notes, contact, latitude, longitude, last_verified)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, date('now'))",
        [values[c] for c in FRIDGE_FIELDS])
    db.commit()
    return cursor.lastrowid


# ---- Admin: suggestions and reviews ----------------------------------------------

@app.route("/admin/suggestions")
@admin_required
def admin_suggestions():
    suggestions = get_db().execute("SELECT * FROM suggestions ORDER BY id").fetchall()
    return render_template("admin_suggestions.html", suggestions=suggestions)


@app.route("/admin/suggestions/<int:suggestion_id>", methods=["GET", "POST"])
@admin_required
def review_suggestion(suggestion_id):
    """Show a suggestion in the fridge form so the admin can fix anything,
    then approve it (copy it into fridges, delete the suggestion)."""
    db = get_db()
    suggestion = db.execute("SELECT * FROM suggestions WHERE id = ?", (suggestion_id,)).fetchone()
    if suggestion is None:
        abort(404)
    if request.method == "POST":
        values, errors = read_fridge_form(request.form)
        if not errors:
            fridge_id = insert_fridge(values)
            db.execute("DELETE FROM suggestions WHERE id = ?", (suggestion_id,))
            db.commit()
            flash(f"Approved {values['name']}. It's now on the site.")
            return redirect(url_for("fridge_page", fridge_id=fridge_id))
        for error in errors:
            flash(error, "error")
        return render_template("fridge_form.html", fridge={**values, "id": suggestion_id}, mode="review")
    return render_template("fridge_form.html", fridge=form_values_from_row(suggestion), mode="review")


@app.route("/admin/suggestions/<int:suggestion_id>/deny", methods=["POST"])
@admin_required
def deny_suggestion(suggestion_id):
    db = get_db()
    db.execute("DELETE FROM suggestions WHERE id = ?", (suggestion_id,))
    db.commit()
    flash("Suggestion deleted.")
    return redirect(url_for("admin_suggestions"))


@app.route("/admin/reviews/<int:review_id>/delete", methods=["POST"])
@admin_required
def delete_review(review_id):
    db = get_db()
    review = db.execute("SELECT fridge_id FROM reviews WHERE id = ?", (review_id,)).fetchone()
    if review is None:
        abort(404)
    db.execute("DELETE FROM reviews WHERE id = ?", (review_id,))
    db.commit()
    flash("Review deleted.")
    return redirect(url_for("fridge_page", fridge_id=review["fridge_id"]))


if __name__ == "__main__":
    app.run(debug=False)
