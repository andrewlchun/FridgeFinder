"""FridgeFinder: helps people find free community fridges and food programs.

HOW A WEBSITE LIKE THIS WORKS
-----------------------------
When someone types an address like http://localhost:5000/fridges into their
browser, the browser sends a *request* to this program. Flask (the library we
use) looks at the part after the domain, "/fridges", and calls the Python
function that was registered for it with @app.route("/fridges"). Whatever that
function returns is sent back to the browser as the *response*, usually a page
of HTML.

So every page of the site is just a Python function in this file. Most of them
follow the same three steps:
    1. read what the visitor sent (search words, a form they filled in, ...)
    2. read or change the database
    3. fill in an HTML template (a file in templates/) and return it

Two kinds of requests matter here:
  - GET:  "show me a page". Typing an address or clicking a link sends a GET.
  - POST: "here is some data, do something with it". Submitting a form with
          method="post" sends a POST (posting a review, saving a fridge, ...).

Run it with:  python app.py   then open http://localhost:5000
"""
import functools   # helps us build the @admin_required "decorator" further down
import os          # to read environment variables (settings from outside the code)
import re          # "regular expressions": patterns for finding words in text

# These are pieces of the Flask library. Each is explained where it's first used.
from flask import (Flask, abort, flash, redirect, render_template, request,
                   session, url_for)
# Functions for storing passwords safely (explained in login()).
from werkzeug.security import check_password_hash, generate_password_hash

import hours                                       # our own file: hours.py
from database import close_db, get_db, init_db     # our own file: database.py

# Create the web application. __name__ tells Flask where this file is, so it
# can find the templates/ and static/ folders next to it.
app = Flask(__name__)

# The "session" (used for logging in) is stored in a cookie in the visitor's
# browser. Flask signs that cookie with this secret key, like a wax seal: if
# anyone changes the cookie, the signature no longer matches and Flask ignores
# it. os.environ.get(...) reads a setting from outside the code, falling back
# to a placeholder for local testing. Use a long random value when going online.
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-only-change-me")

# Ask Flask to call close_db() at the end of every request, so each database
# connection we open gets closed again.
app.teardown_appcontext(close_db)

# Create the database tables (and load the fridge directory) if this is the
# first time the app runs. This happens once, when the program starts.
init_db()


# ---- Choices for the dropdowns ------------------------------------------------
# Each dictionary maps   value stored in the database  ->  text shown to people.
# Storing short fixed codes ("id_required") instead of display text means we
# can change the wording later without touching the data, and it's easy to
# check that a submitted value is one of the allowed ones: `x in COSTS`.

COSTS = {"free": "Free", "pay_what_you_can": "Pay what you can",
         "low_cost": "Low cost", "unknown": "Not sure"}
ID_RULES = {"none": "No ID needed", "id_required": "ID required", "unknown": "Not sure"}
IMMIGRATION = {"no": "No immigration status questions",
               "yes": "Asks about immigration status", "unknown": "Not sure"}

# Words that block a review. It's a *set* (curly braces, no colons) rather
# than a list because checking whether something is in a set is very fast, and
# sets support "intersection" (see add_review). Kept short on purpose: the admin
# deletes anything else that's inappropriate.
BANNED_WORDS = {"fuck", "fucking", "shit", "bitch", "asshole", "bastard", "cunt", "dick", "slut", "whore"}


@app.context_processor
def template_helpers():
    """Make these names available inside every template, so templates can
    write {{ COSTS[...] }} or {% if logged_in %} without each page function
    passing them in. Flask calls this automatically before showing any page.

    "logged_in" is True when the visitor's session has a user_id in it,
    which only happens after a successful admin login (see login())."""
    return {"COSTS": COSTS, "ID_RULES": ID_RULES, "IMMIGRATION": IMMIGRATION,
            "DAYS": hours.DAYS, "DAY_NAMES": hours.DAY_NAMES,
            "logged_in": "user_id" in session}


# ---- Visitor pages --------------------------------------------------------------

@app.route("/")
def home():
    """The home page: a search box, a city dropdown, and a count of places."""
    db = get_db()

    # SELECT DISTINCT returns each city only once, even though many fridges
    # share a city. db.execute(...) gives back the matching rows one at a
    # time; the "list comprehension" below loops over them and keeps just the
    # city from each row. It's a shorter way of writing:
    #     cities = []
    #     for row in db.execute(...):
    #         cities.append(row["city"])
    cities = [row["city"] for row in db.execute("SELECT DISTINCT city FROM fridges ORDER BY city")]

    # COUNT(*) returns one row with one number in it. fetchone() gets that row,
    # and [0] takes its first (only) value.
    count = db.execute("SELECT COUNT(*) FROM fridges").fetchone()[0]

    # Fill in templates/index.html. Each name=value pair becomes a variable
    # the template can use, e.g. {{ count }}.
    return render_template("index.html", cities=cities, count=count)


@app.route("/fridges")
def fridge_list():
    """The list and map, with search and filters.

    The filters arrive in the address after a "?", for example
        /fridges?city=Cambridge&no_id=1
    request.args is a dictionary-like object holding those pairs:
        request.args.get("city")  -> "Cambridge"
        request.args.get("no_id") -> "1"
    .get(name, default) returns the default when the filter wasn't used.
    """
    search = request.args.get("q", "").strip()     # .strip() removes spaces at both ends
    city = request.args.get("city", "")
    cost = request.args.get("cost", "")
    # A ticked checkbox sends "1"; an unticked one sends nothing at all.
    # Comparing with == "1" turns that into True or False.
    open_now = request.args.get("open_now") == "1"
    no_id = request.args.get("no_id") == "1"
    no_immigration = request.args.get("no_immigration") == "1"

    # BUILDING THE SEARCH QUERY, ONE FILTER AT A TIME
    #
    # We start with a query that matches every fridge, then add one condition
    # per filter the visitor used. "WHERE 1=1" is always true, so it matches
    # everything; its only job is to let every filter below start with "AND"
    # without worrying about whether it's the first condition.
    #
    # For example, with city=Cambridge and no_id=1 we end up with:
    #   sql    = "SELECT * FROM fridges WHERE 1=1 AND city = ? AND id_requirement = 'none'
    #             ORDER BY city, name"
    #   params = ["Cambridge"]
    #
    # SQL INJECTION PROTECTION: we only ever add *fixed* text to `sql`. Anything
    # the visitor typed goes into the `params` list instead, and the database
    # puts each item in params where a ? is. The database treats those values
    # purely as data, never as SQL commands. If we instead glued the visitor's
    # text into the SQL (sql += " AND city = '" + city + "'"), typing
    #     ' OR '1'='1
    # as the city would change the meaning of the query. With a ?, it's just a
    # strange city name that matches nothing.
    sql = "SELECT * FROM fridges WHERE 1=1"
    params = []
    if search:
        # LIKE does pattern matching: % means "any text here", so "%bread%"
        # matches any value containing "bread". We check three columns, so
        # we need the pattern three times, once for each ?.
        # [x] * 3 makes a list with x repeated three times: [x, x, x].
        sql += " AND (name LIKE ? OR address LIKE ? OR neighborhood LIKE ?)"
        params += [f"%{search}%"] * 3
    if city:
        sql += " AND city = ?"
        params.append(city)
    if cost:
        sql += " AND cost = ?"
        params.append(cost)
    if no_id:
        sql += " AND id_requirement = 'none'"        # fixed text, nothing from the visitor
    if no_immigration:
        sql += " AND immigration_check = 'no'"
    sql += " ORDER BY city, name"                    # sort by city, then by name within a city

    db = get_db()
    fridges = db.execute(sql, params).fetchall()     # fetchall() = every matching row, as a list

    # "Open now" can't be done in the SQL query, because it depends on the
    # current time and on each fridge's weekly hours (see hours.py). So we
    # work it out in Python for each fridge.
    #
    # This is a "dictionary comprehension": it loops over the fridges and
    # builds a dictionary of  fridge id -> True / False / None. Written out:
    #     open_status = {}
    #     for f in fridges:
    #         open_status[f["id"]] = hours.is_open(f["hours_json"])
    open_status = {f["id"]: hours.is_open(f["hours_json"]) for f in fridges}

    # If the "Open now" box was ticked, keep only fridges that are open.
    # A list comprehension with an "if" is a filter: it keeps each f where
    # the condition is True. (None, meaning "hours unknown", counts as false,
    # so fridges with unknown hours are left out.)
    if open_now:
        fridges = [f for f in fridges if open_status[f["id"]]]

    # The map's pins. The JavaScript in static/map.js needs, for each fridge
    # that has a location, its name, address, coordinates and page address.
    # This comprehension loops over the fridges, skips any without a location
    # (the "if" at the end), and builds a small dictionary for each of the rest.
    # url_for("fridge_page", fridge_id=5) builds the address "/fridges/5".
    pins = [{"name": f["name"], "address": f["address"], "lat": f["latitude"], "lng": f["longitude"],
             "url": url_for("fridge_page", fridge_id=f["id"])}
            for f in fridges if f["latitude"] is not None]

    # Every city, for the dropdown (same as on the home page).
    cities = [row["city"] for row in db.execute("SELECT DISTINCT city FROM fridges ORDER BY city")]

    # The filter values are passed back too, so the form shows what the
    # visitor chose (e.g. the "Open now" box stays ticked).
    return render_template("fridges.html", fridges=fridges, pins=pins, open_status=open_status,
                           cities=cities, search=search, city=city, cost=cost,
                           open_now=open_now, no_id=no_id, no_immigration=no_immigration)


@app.route("/fridges/<int:fridge_id>")
def fridge_page(fridge_id):
    """One fridge's page. The <int:fridge_id> in the route means: whatever
    number is at the end of the address (/fridges/12) is passed to this
    function as fridge_id. Flask only matches whole numbers, so /fridges/abc
    gets a "page not found" without this function ever running."""
    db = get_db()

    # (fridge_id,) is a tuple with one item. The comma is what makes it a
    # tuple: (fridge_id) on its own would just be the number in brackets.
    # db.execute wants a list or tuple of values, one per ?.
    fridge = db.execute("SELECT * FROM fridges WHERE id = ?", (fridge_id,)).fetchone()
    if fridge is None:
        # No fridge with that id. abort(404) stops here and shows the
        # "Page not found" page (see not_found() below).
        abort(404)

    # Newest reviews first: ids count up as reviews are added, so sorting by
    # id in DESCending order puts the most recent at the top.
    reviews = db.execute("SELECT * FROM reviews WHERE fridge_id = ? ORDER BY id DESC",
                         (fridge_id,)).fetchall()

    return render_template("fridge.html", fridge=fridge, reviews=reviews,
                           open_now=hours.is_open(fridge["hours_json"]),
                           # hours.load() returns None when hours aren't known.
                           # "None or {}" gives {} (an empty dictionary), so
                           # .get("always") safely returns None instead of crashing.
                           always_open=(hours.load(fridge["hours_json"]) or {}).get("always"),
                           weekly=hours.weekly(fridge["hours_json"]))


@app.route("/fridges/<int:fridge_id>/reviews", methods=["POST"])
def add_review(fridge_id):
    """Save a review posted from a fridge's page. methods=["POST"] means this
    address only accepts form submissions, not someone just visiting it.

    request.form holds what was typed into the form, by each field's name="..."."""
    body = request.form.get("body", "").strip()
    author = request.form.get("author_name", "").strip()
    rating = request.form.get("rating", "")

    # CHECKING FOR BANNED WORDS
    #
    # 1. Join the review and the name, and make it all lowercase, so "SHIT"
    #    and "Shit" are caught too.
    # 2. re.findall(r"[a-z]+", text) finds every run of letters: the pattern
    #    [a-z] means "one letter from a to z" and + means "one or more of them".
    #    So "It's great!" becomes ["it", "s", "great"]. This splits the text
    #    into words and drops punctuation.
    # 3. set(...) removes duplicate words.
    # 4. words & BANNED_WORDS is the set *intersection*: the words that are in
    #    both sets. If it's empty, nothing was banned. An empty set counts as
    #    False in an if, and a non-empty one as True.
    #
    # Matching whole words (not searching for "dick" anywhere in the text)
    # means innocent words that contain a banned word, like "Dickens", still pass.
    words = set(re.findall(r"[a-z]+", (body + " " + author).lower()))

    # Check the rules in order and stop at the first problem. flash() stores a
    # message to show on the next page the visitor sees (base.html shows it).
    if len(body) < 10:
        flash("Please write at least a sentence.", "error")
    elif len(body) > 1000:
        flash("Please keep reviews under 1,000 characters.", "error")
    elif words & BANNED_WORDS:
        flash("Please keep reviews respectful.", "error")
    elif rating not in ("", "1", "2", "3", "4", "5"):
        # The dropdown only offers these values, but anyone can send a
        # hand-made request, so we check anyway.
        flash("Choose a rating from 1 to 5.", "error")
    else:
        # Everything is fine: save it. "author or None" stores NULL (no value)
        # instead of an empty name. The rating arrives as text ("4"), so int()
        # turns it into a number; no rating is stored as None.
        db = get_db()
        db.execute("INSERT INTO reviews (fridge_id, author_name, rating, body) VALUES (?, ?, ?, ?)",
                   (fridge_id, author or None, int(rating) if rating else None, body))
        # Changes to the database aren't saved permanently until commit().
        db.commit()
        flash("Thanks! Your review is posted.")

    # Either way, send the browser back to the fridge's page. redirect() tells
    # the browser "go to this address now", so refreshing the page afterwards
    # doesn't submit the review a second time.
    return redirect(url_for("fridge_page", fridge_id=fridge_id))


@app.route("/suggest", methods=["GET", "POST"])
def suggest():
    """Visitors suggest a fridge. It's saved to the suggestions table and only
    appears on the site once the admin approves it.

    This function handles both kinds of request:
      - GET  (visiting /suggest): show an empty form.
      - POST (submitting the form): check it, then save it or show the errors.
    """
    if request.method == "POST":
        values, errors = read_fridge_form(request.form)   # see read_fridge_form below
        if not errors:   # an empty list counts as False, so "not errors" means "no errors"
            db = get_db()
            # FRIDGE_FIELDS lists the column names in the same order as the
            # columns below. The comprehension pulls each value out of the
            # dictionary in that order, so each one lines up with its ?.
            db.execute(
                "INSERT INTO suggestions (name, address, neighborhood, city, hours_json, cost,"
                " id_requirement, immigration_check, notes, contact, latitude, longitude)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [values[c] for c in FRIDGE_FIELDS])
            db.commit()
            flash("Thank you! An administrator will check your suggestion before it appears on the site.")
            return redirect(url_for("fridge_list"))

        # There were problems: show each one, and show the form again with
        # what the visitor typed (so they don't have to start over).
        for error in errors:
            flash(error, "error")
        return render_template("fridge_form.html", fridge=values, mode="suggest")

    # A GET request: show an empty form.
    return render_template("fridge_form.html", fridge=EMPTY_FRIDGE, mode="suggest")


@app.route("/about")
def about():
    return render_template("about.html")


@app.errorhandler(404)
def not_found(error):
    """Shown whenever a page doesn't exist (or abort(404) was called).
    Returning (page, 404) sends the page with the status code 404, which
    tells the browser "not found" rather than "OK"."""
    return render_template("404.html"), 404


# ---- The fridge form (used by "suggest", "add", "edit" and "review suggestion") ----

# The database columns the form fills in, in a fixed order. Several SQL
# statements below list their columns in this same order, so
# [values[c] for c in FRIDGE_FIELDS] produces the values in the right order.
FRIDGE_FIELDS = ["name", "address", "neighborhood", "city", "hours_json", "cost",
                 "id_requirement", "immigration_check", "notes", "contact", "latitude", "longitude"]

# What an empty form starts with: the dropdowns on "Not sure" and hours on
# "Hours not known". Fields not listed here simply start blank.
EMPTY_FRIDGE = {"cost": "unknown", "id_requirement": "unknown", "immigration_check": "unknown",
                "hours_mode": "unknown"}


def read_fridge_form(form):
    """Read and check the fridge form.

    Returns two things (a function can return a tuple, and the caller unpacks
    it with  values, errors = read_fridge_form(...)):
      - values: a dictionary ready to save. Blank text becomes None (stored
        as NULL), and coordinates become numbers.
      - errors: a list of messages for the visitor. Empty means all good.
    """
    # A dictionary comprehension: for each plain text field, take what was
    # typed and remove surrounding spaces. `x or None` gives None when x is
    # an empty string (because "" counts as False), so blanks become None.
    values = {name: form.get(name, "").strip() or None
              for name in ["name", "address", "neighborhood", "city", "notes", "contact"]}

    # For each dropdown: keep the submitted value only if it's one of the
    # allowed codes (a key in the dictionary); otherwise use "unknown". This
    # stops anyone saving a made-up value with a hand-made request.
    values["cost"] = form.get("cost") if form.get("cost") in COSTS else "unknown"
    values["id_requirement"] = form.get("id_requirement") if form.get("id_requirement") in ID_RULES else "unknown"
    values["immigration_check"] = form.get("immigration_check") if form.get("immigration_check") in IMMIGRATION else "unknown"

    # The hours part of the form is handled in hours.py. It also returns a
    # list of errors, which becomes the start of our own list.
    values["hours_json"], errors = hours.from_form(form)

    # Three fields are required. Loop over them and add a message for each blank one.
    for field in ["name", "address", "city"]:
        if not values[field]:
            errors.append(f"Please fill in the {field}.")

    # MAP COORDINATES
    # They're optional (a place can have no pin). If given, both must be
    # numbers, and they must be a real place on Earth: latitude runs from -90
    # (South Pole) to 90 (North Pole), longitude from -180 to 180.
    values["latitude"] = values["longitude"] = None   # start with "no pin"
    lat, lng = form.get("latitude", "").strip(), form.get("longitude", "").strip()
    if lat or lng:
        # try/except: run the code in "try"; if any line raises a ValueError,
        # jump straight to "except" instead of crashing. float("abc") raises
        # ValueError, and so does our own `raise ValueError` for out-of-range
        # numbers, so both problems end up at the same error message.
        try:
            values["latitude"], values["longitude"] = float(lat), float(lng)
            if not (-90 <= values["latitude"] <= 90 and -180 <= values["longitude"] <= 180):
                raise ValueError
        except ValueError:
            errors.append("The map location isn't valid. Click the map to set it.")

    # Also keep the raw hours inputs (mon_open, mon_close, ...) so that, if
    # there were errors, the form can show the times the person typed.
    # .update() copies every key/value pair from one dictionary into another.
    values.update(hours_form_values(values["hours_json"], form))
    return values, errors


def hours_form_values(hours_json, form=None):
    """The values for the hours part of the form (the radio buttons and the
    7 rows of times). There are two places they can come from:
      - form given: what the person just typed, to show it again after an error.
      - no form:    the hours stored in the database, to fill in the Edit form.
    """
    if form is not None:
        values = {"hours_mode": form.get("hours_mode", "unknown")}
        # Loop over the 7 days and copy each day's two times.
        # f"{day}_open" builds the field name, e.g. "mon_open".
        for day in hours.DAYS:
            values[f"{day}_open"] = form.get(f"{day}_open", "")
            values[f"{day}_close"] = form.get(f"{day}_close", "")
        return values

    # Otherwise, turn the stored hours back into form values.
    schedule = hours.load(hours_json)
    if schedule is None:                 # hours not known
        return {"hours_mode": "unknown"}
    if schedule.get("always"):           # open 24/7
        return {"hours_mode": "always"}
    values = {"hours_mode": "weekly"}
    for day in hours.DAYS:
        if schedule.get(day):            # None (closed) is skipped, so the inputs stay blank
            # schedule[day] is a list of two times, e.g. ["08:00", "20:00"].
            # Assigning it to two names at once "unpacks" it: the first item
            # goes into mon_open and the second into mon_close.
            values[f"{day}_open"], values[f"{day}_close"] = schedule[day]
    return values


def form_values_from_row(row):
    """A database row (a fridge or a suggestion) as values for the form.
    dict(row) turns the row into an ordinary dictionary, then the hours
    values are added on top."""
    values = dict(row)
    values.update(hours_form_values(row["hours_json"]))
    return values


# ---- Admin: logging in ------------------------------------------------------------

def admin_required(view):
    """A *decorator*: a function that takes a page function and returns a new,
    wrapped version of it. Writing

        @admin_required
        def add_fridge(): ...

    is short for  add_fridge = admin_required(add_fridge).  From then on,
    calling add_fridge() actually runs wrapped() below, which first checks for
    a login and only then calls the real add_fridge(). That way the login
    check is written once instead of being copied into every admin page.

    *args and **kwargs collect whatever arguments the page receives (such as
    fridge_id) and pass them through unchanged. functools.wraps copies the
    original function's name onto the wrapper, which Flask needs to tell the
    pages apart.
    """
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))   # not logged in: go to the login page
        return view(*args, **kwargs)            # logged in: run the real page
    return wrapped


@app.route("/login", methods=["GET", "POST"])
def login():
    """Log the admin in.

    HOW PASSWORDS ARE STORED
    The database never contains the password itself, only a *hash* of it.
    A hash function scrambles text into a fixed-length string in a way that
    can't be reversed: you can't get "Password123" back from its hash. To
    check a login, we hash what was typed in the same way and compare the two.
    So even someone who copies the database file can't read anyone's password.
    (Each hash also includes a random "salt", so two people with the same
    password get different hashes.)
    """
    if request.method == "POST":
        user = get_db().execute("SELECT * FROM users WHERE username = ?",
                                (request.form.get("username", ""),)).fetchone()
        # `and` stops early: if no user was found (user is None), the password
        # check is skipped and the whole condition is False.
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            # session works like a dictionary that Flask keeps in a signed
            # cookie in the browser. Storing the user's id there is what
            # "being logged in" means: every later request carries the cookie,
            # and admin_required checks for user_id in it.
            session.clear()
            session["user_id"] = user["id"]
            return redirect(url_for("admin_suggestions"))
        # Same message whether the username or the password was wrong, so
        # nobody can use this page to find out which usernames exist.
        flash("Wrong username or password.", "error")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()   # forget the user_id, so the browser is no longer logged in
    return redirect(url_for("home"))


@app.cli.command("set-password")
def set_password():
    """A command you run in the terminal (not a web page) to change the
    admin password:   flask --app app set-password
    getpass() reads the password without showing it on the screen."""
    import getpass
    password = getpass.getpass("New password for 'administrator': ")
    db = get_db()
    db.execute("UPDATE users SET password_hash = ? WHERE username = 'administrator'",
               (generate_password_hash(password),))
    db.commit()
    print("Password changed.")


# ---- Admin: fridges ---------------------------------------------------------------
# Each page below has @admin_required under its @app.route, so only a
# logged-in admin can use it. Each one follows the same GET/POST pattern as
# suggest(): GET shows the form, POST checks it and either saves it or shows
# the form again with the errors.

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
            # UPDATE changes the existing row instead of adding a new one.
            # The 12 values from FRIDGE_FIELDS fill the first 12 ?s, and
            # `+ [fridge_id]` adds one more item for the ? in "WHERE id = ?".
            # date('now') is SQLite's own function for today's date, so saving
            # also records when the listing was last checked.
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
        # {**values, "id": fridge_id} makes a new dictionary with everything
        # from values plus an "id" key (the form needs the id).
        return render_template("fridge_form.html", fridge={**values, "id": fridge_id}, mode="edit")
    # GET: fill the form with the fridge's current details.
    return render_template("fridge_form.html", fridge=form_values_from_row(fridge), mode="edit")


@app.route("/admin/fridges/<int:fridge_id>/delete", methods=["POST"])
@admin_required
def delete_fridge(fridge_id):
    db = get_db()
    # Its reviews are deleted automatically too, because of "ON DELETE
    # CASCADE" in the reviews table (see database.py).
    db.execute("DELETE FROM fridges WHERE id = ?", (fridge_id,))
    db.commit()
    flash("Fridge deleted.")
    return redirect(url_for("fridge_list"))


def insert_fridge(values):
    """Save a new fridge and return its id. Used both when the admin adds a
    fridge and when they approve a suggestion."""
    db = get_db()
    cursor = db.execute(
        "INSERT INTO fridges (name, address, neighborhood, city, hours_json, cost, id_requirement,"
        " immigration_check, notes, contact, latitude, longitude, last_verified)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, date('now'))",
        [values[c] for c in FRIDGE_FIELDS])
    db.commit()
    # The database picks the new row's id itself (AUTOINCREMENT, see
    # database.py). lastrowid tells us which id it picked, so we can send the
    # admin to the new fridge's page.
    return cursor.lastrowid


# ---- Admin: suggestions and reviews ----------------------------------------------

@app.route("/admin/suggestions")
@admin_required
def admin_suggestions():
    """The list of suggestions waiting for a decision, oldest first."""
    suggestions = get_db().execute("SELECT * FROM suggestions ORDER BY id").fetchall()
    return render_template("admin_suggestions.html", suggestions=suggestions)


@app.route("/admin/suggestions/<int:suggestion_id>", methods=["GET", "POST"])
@admin_required
def review_suggestion(suggestion_id):
    """Show a suggestion in the fridge form so the admin can fix anything.
    Submitting the form approves it: the (possibly corrected) details are
    copied into the fridges table, and the suggestion is deleted."""
    db = get_db()
    suggestion = db.execute("SELECT * FROM suggestions WHERE id = ?", (suggestion_id,)).fetchone()
    if suggestion is None:
        abort(404)
    if request.method == "POST":
        values, errors = read_fridge_form(request.form)
        if not errors:
            fridge_id = insert_fridge(values)   # step 1: add it as a real fridge
            db.execute("DELETE FROM suggestions WHERE id = ?", (suggestion_id,))   # step 2: remove it from the queue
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
    """Denying a suggestion just deletes it."""
    db = get_db()
    db.execute("DELETE FROM suggestions WHERE id = ?", (suggestion_id,))
    db.commit()
    flash("Suggestion deleted.")
    return redirect(url_for("admin_suggestions"))


@app.route("/admin/reviews/<int:review_id>/delete", methods=["POST"])
@admin_required
def delete_review(review_id):
    db = get_db()
    # Look the review up first: we need its fridge_id to send the admin back
    # to the right fridge's page after deleting it.
    review = db.execute("SELECT fridge_id FROM reviews WHERE id = ?", (review_id,)).fetchone()
    if review is None:
        abort(404)
    db.execute("DELETE FROM reviews WHERE id = ?", (review_id,))
    db.commit()
    flash("Review deleted.")
    return redirect(url_for("fridge_page", fridge_id=review["fridge_id"]))


# This block only runs when you start the program with  python app.py  (not
# when another file imports it). app.run() starts a small web server on your
# computer at http://localhost:5000. debug=False keeps Flask's interactive
# debugger off; it's useful while developing but lets anyone who can reach the
# page run code on your computer.
if __name__ == "__main__":
    app.run(debug=False)
