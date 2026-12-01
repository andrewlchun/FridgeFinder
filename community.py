"""Public contributions: suggesting fridges (approved by an admin) and
reviews (screened automatically; see moderation.py)."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

import moderation
from admin import db_values, read_fridge_form, SUBMISSION_COLUMNS
from database import get_db, identifiers

bp = Blueprint("community", __name__)

HONEYPOT = "website"  # hidden field; people leave it empty, spam bots fill it in
REVIEWS_SHOWN = 50     # newest reviews listed on a fridge's page


def render_fridge_detail(fridge_id, review_values=None, status=200):
    db = get_db()
    fridge = db.execute("SELECT * FROM fridges WHERE id = ?", (fridge_id,)).fetchone()
    if fridge is None:
        abort(404)
    reviews = db.execute(
        "SELECT id, author_name, rating, body, created_at FROM reviews"
        " WHERE fridge_id = ? AND status = 'visible' ORDER BY created_at DESC, id DESC LIMIT ?",
        (fridge_id, REVIEWS_SHOWN),
    ).fetchall()
    # Totals over all visible reviews, computed in the database.
    total, rating_count, average = db.execute(
        "SELECT COUNT(*), COUNT(rating), ROUND(AVG(rating), 1) FROM reviews"
        " WHERE fridge_id = ? AND status = 'visible'", (fridge_id,)
    ).fetchone()
    return render_template("fridge_detail.html", fridge=fridge, reviews=reviews,
                           average=average, rating_count=rating_count, review_total=total,
                           review=review_values or {},
                           report_threshold=moderation.REPORT_THRESHOLD), status


_RATE_LIMITED_TABLES = {"reviews", "submissions"}


def _count_recent(db, table, visitor, fridge_id=None):
    """Posts by this visitor in the last day (optionally on one fridge).
    `table` must be one of _RATE_LIMITED_TABLES; values go in as parameters."""
    if table not in _RATE_LIMITED_TABLES:
        raise ValueError(table)
    identifiers(table)
    sql = (f"SELECT COUNT(*) FROM {table} WHERE visitor_hash = ?"  # noqa: S608 (fixed table name)
           " AND created_at >= datetime('now', '-1 day')")
    params = [visitor]
    if fridge_id is not None:
        sql += " AND fridge_id = ?"
        params.append(fridge_id)
    return db.execute(sql, params).fetchone()[0]


# ---- Suggest a fridge -------------------------------------------------------

@bp.route("/fridges/suggest", methods=["GET", "POST"])
def suggest_fridge():
    values = {"cost": "free", "id_requirement": "unknown", "immigration_check": "unknown"}
    if request.method == "POST":
        if request.form.get(HONEYPOT):
            return redirect(url_for("community.suggest_thanks"))  # quietly drop bot posts
        values, errors = read_fridge_form(request.form, public=True)
        for field, label in [("name", "Name"), ("address", "Address"), ("neighborhood", "Neighborhood"),
                             ("city", "City"), ("hours", "Hours"), ("notes", "Description"),
                             ("submitter_note", "Your note")]:
            problem = moderation.screen_text(values.get(field, ""), field=label,
                                             max_len=2000, allow_contact=field == "submitter_note")
            if problem:
                errors.append(problem)
        problem = moderation.screen_text(values.get("contact", ""), field="Contact",
                                         max_len=200, allow_contact=True, allow_links=True)
        if problem:
            errors.append(problem)

        db = get_db()
        visitor = moderation.visitor_hash()
        if not errors and _count_recent(db, "submissions", visitor) >= moderation.MAX_SUGGESTIONS_PER_DAY:
            errors.append("Thanks for all your suggestions! You've reached today's limit. "
                          "Please try again tomorrow.")
        if not errors:
            row = db_values(values)
            columns = SUBMISSION_COLUMNS + ["visitor_hash"]
            db.execute(
                f"INSERT INTO submissions ({', '.join(columns)}) "
                f"VALUES ({', '.join('?' for _ in columns)})",
                [row.get(c) for c in SUBMISSION_COLUMNS] + [visitor],
            )
            db.commit()
            return redirect(url_for("community.suggest_thanks"))
        for e in errors:
            flash(e, "error")
    return render_template("fridge_form.html", fridge=values, mode="suggest")


@bp.route("/fridges/suggest/thanks")
def suggest_thanks():
    return render_template("suggest_thanks.html")


# ---- Reviews ----------------------------------------------------------------

@bp.route("/fridges/<int:fridge_id>/reviews", methods=["POST"])
def add_review(fridge_id):
    form = request.form
    values = {
        "author_name": moderation.clean(form.get("author_name", "")),
        "rating": form.get("rating", ""),
        "body": moderation.clean(form.get("body", "")),
    }
    if form.get(HONEYPOT):
        return redirect(url_for("fridge_detail", fridge_id=fridge_id))

    errors = []
    if values["rating"] not in ("", "1", "2", "3", "4", "5"):
        errors.append("Choose a rating from 1 to 5, or leave it blank.")
    problem = moderation.screen_text(values["body"], field="Your review", min_len=10, max_len=1000)
    if problem:
        errors.append(problem)
    problem = moderation.screen_text(values["author_name"], field="Your name", max_len=50)
    if problem:
        errors.append(problem)

    db = get_db()
    if db.execute("SELECT 1 FROM fridges WHERE id = ?", (fridge_id,)).fetchone() is None:
        abort(404)
    visitor = moderation.visitor_hash()
    if not errors:
        if _count_recent(db, "reviews", visitor, fridge_id) >= moderation.MAX_REVIEWS_PER_FRIDGE_PER_DAY:
            errors.append("You've already reviewed this fridge today. Please come back tomorrow "
                          "to add more.")
        elif _count_recent(db, "reviews", visitor) >= moderation.MAX_REVIEWS_PER_DAY:
            errors.append("You've reached today's review limit. Please try again tomorrow.")
        elif db.execute("SELECT 1 FROM reviews WHERE fridge_id = ? AND lower(body) = lower(?)",
                        (fridge_id, values["body"])).fetchone():
            errors.append("This review has already been posted.")

    if errors:
        for e in errors:
            flash(e, "error")
        return render_fridge_detail(fridge_id, review_values=values, status=400)

    db.execute(
        "INSERT INTO reviews (fridge_id, author_name, rating, body, visitor_hash)"
        " VALUES (?, ?, ?, ?, ?)",
        (fridge_id, values["author_name"] or None,
         int(values["rating"]) if values["rating"] else None, values["body"], visitor),
    )
    db.commit()
    flash("Thanks! Your review is posted.")
    return redirect(url_for("fridge_detail", fridge_id=fridge_id) + "#reviews")


@bp.route("/reviews/<int:review_id>/report", methods=["POST"])
def report_review(review_id):
    db = get_db()
    review = db.execute("SELECT fridge_id FROM reviews WHERE id = ?", (review_id,)).fetchone()
    if review is None:
        abort(404)
    db.execute("INSERT OR IGNORE INTO review_reports (review_id, visitor_hash) VALUES (?, ?)",
               (review_id, moderation.visitor_hash()))
    reports = db.execute("SELECT COUNT(*) FROM review_reports WHERE review_id = ?",
                         (review_id,)).fetchone()[0]
    if reports >= moderation.REPORT_THRESHOLD:
        db.execute("UPDATE reviews SET status = 'hidden' WHERE id = ?", (review_id,))
    db.commit()
    flash("Thanks for reporting. Reviews reported by several people are hidden automatically.")
    return redirect(url_for("fridge_detail", fridge_id=review["fridge_id"]) + "#reviews")
