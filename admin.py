"""Admin-only pages: add/edit/delete fridges, the queue of fridges suggested
by the public, and reviews hidden by community reports."""
from datetime import date

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

import moderation
import options
from auth import admin_required, safe_next
from database import get_db, identifiers

bp = Blueprint("admin", __name__, url_prefix="/admin")

TEXT_FIELDS = ["name", "address", "neighborhood", "city", "hours", "contact",
               "notes", "source", "last_verified"]
CHOICE_FIELDS = {
    "status": options.STATUSES,
    "cost": options.COSTS,
    "id_requirement": options.ID_REQUIREMENTS,
    "immigration_check": options.IMMIGRATION_CHECKS,
}
MAX_LENGTHS = {"notes": 2000, "submitter_note": 1000}  # everything else: 200

# Fields the public may fill in when suggesting a fridge (no status/source/date).
PUBLIC_FIELDS = ["name", "address", "neighborhood", "city", "hours", "contact", "notes",
                 "latitude", "longitude", "cost", "id_requirement", "immigration_check"]
FRIDGE_COLUMNS = TEXT_FIELDS + list(CHOICE_FIELDS) + ["latitude", "longitude"]
SUBMISSION_COLUMNS = PUBLIC_FIELDS + ["submitter_note"]
# What an admin's "Save edits for later" stores on a queued suggestion.
SUBMISSION_ADMIN_COLUMNS = PUBLIC_FIELDS + ["status", "source", "last_verified"]
identifiers(*FRIDGE_COLUMNS, *SUBMISSION_COLUMNS, *SUBMISSION_ADMIN_COLUMNS)  # checked at startup


def read_fridge_form(form, public=False):
    """Return (values, errors) from a submitted fridge form.
    With public=True, only the fields a visitor may set are read."""
    fields = [f for f in TEXT_FIELDS if not public or f in PUBLIC_FIELDS]
    if public:
        fields.append("submitter_note")
    values = {f: moderation.clean(form.get(f, "")) for f in fields}
    for field in CHOICE_FIELDS:
        if public and field not in PUBLIC_FIELDS:
            continue
        values[field] = form.get(field, "unknown" if field != "status" else "active")
    values["latitude"] = form.get("latitude", "").strip()[:30]
    values["longitude"] = form.get("longitude", "").strip()[:30]
    errors = []

    for field in ("name", "address", "city"):
        if not values[field]:
            errors.append(f"{field.capitalize()} is required.")
    for field in fields:
        if len(values[field]) > MAX_LENGTHS.get(field, 200):
            errors.append(f"{field.replace('_', ' ').capitalize()} is too long.")
    for field, choices in CHOICE_FIELDS.items():
        if field in values and values[field] not in options.values(choices):
            errors.append(f"Choose a valid {field.replace('_', ' ')}.")
    if values.get("last_verified"):
        try:
            # Store one format (YYYY-MM-DD), even if typed as e.g. 20261201.
            values["last_verified"] = date.fromisoformat(values["last_verified"]).isoformat()
        except ValueError:
            errors.append("Last verified must be a date (YYYY-MM-DD).")

    lat, lng = values["latitude"], values["longitude"]
    if bool(lat) != bool(lng):
        errors.append("Enter both latitude and longitude, or leave both blank.")
    elif lat:
        try:
            lat_f, lng_f = float(lat), float(lng)
            # (NaN fails both comparisons, so "nan" is rejected too.)
            if not (-90 <= lat_f <= 90 and -180 <= lng_f <= 180):
                raise ValueError
        except ValueError:
            errors.append("Latitude must be between -90 and 90, longitude between -180 and 180.")

    return values, errors


def db_values(values):
    """Form values as stored in the database: blanks become NULL."""
    row = {k: (v or None) for k, v in values.items()}
    for k in ("latitude", "longitude"):
        if k in row:
            row[k] = float(row[k]) if row[k] else None
    return row


def _insert_fridge(db, values):
    row = db_values(values)
    row.setdefault("status", "active")
    cur = db.execute(
        f"INSERT INTO fridges ({', '.join(FRIDGE_COLUMNS)}) "
        f"VALUES ({', '.join('?' for _ in FRIDGE_COLUMNS)})",
        [row.get(c) for c in FRIDGE_COLUMNS],
    )
    return cur.lastrowid


def _blank_if_none(row):
    return {k: ("" if row[k] is None else row[k]) for k in row.keys()}  # noqa: SIM118 (sqlite3.Row)


@bp.app_context_processor
def inject_admin_counts():
    if not getattr(g, "user", None):
        return {}
    pending, hidden = get_db().execute(
        "SELECT (SELECT COUNT(*) FROM submissions),"
        " (SELECT COUNT(*) FROM reviews WHERE status = 'hidden')"
    ).fetchone()
    return {"pending_submissions": pending, "hidden_reviews": hidden}


# ---- Fridges ---------------------------------------------------------------

@bp.route("/fridges/new", methods=["GET", "POST"])
@admin_required
def new_fridge():
    values = {"status": "active", "last_verified": date.today().isoformat(),
              "cost": "free", "id_requirement": "unknown", "immigration_check": "unknown"}
    if request.method == "POST":
        values, errors = read_fridge_form(request.form)
        if not errors:
            db = get_db()
            new_id = _insert_fridge(db, values)
            db.commit()
            flash(f"Added {values['name']}.")
            return redirect(url_for("fridge_detail", fridge_id=new_id))
        for e in errors:
            flash(e, "error")
    return render_template("fridge_form.html", fridge=values, mode="new")


@bp.route("/fridges/<int:fridge_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_fridge(fridge_id):
    db = get_db()
    fridge = db.execute("SELECT * FROM fridges WHERE id = ?", (fridge_id,)).fetchone()
    if fridge is None:
        abort(404)
    values = _blank_if_none(fridge)

    if request.method == "POST":
        values, errors = read_fridge_form(request.form)
        if not errors:
            row = db_values(values)
            db.execute(
                f"UPDATE fridges SET {', '.join(f'{c} = ?' for c in FRIDGE_COLUMNS)} WHERE id = ?",
                [row.get(c) for c in FRIDGE_COLUMNS] + [fridge_id],
            )
            db.commit()
            flash(f"Saved changes to {values['name']}.")
            return redirect(url_for("fridge_detail", fridge_id=fridge_id))
        for e in errors:
            flash(e, "error")
    values["id"] = fridge_id
    return render_template("fridge_form.html", fridge=values, mode="edit")


@bp.route("/fridges/<int:fridge_id>/delete", methods=["POST"])
@admin_required
def delete_fridge(fridge_id):
    db = get_db()
    fridge = db.execute("SELECT name FROM fridges WHERE id = ?", (fridge_id,)).fetchone()
    if fridge is None:
        abort(404)
    db.execute("DELETE FROM fridges WHERE id = ?", (fridge_id,))
    db.commit()
    flash(f"Deleted {fridge['name']}.")
    return redirect(url_for("fridge_list"))


# ---- Queue of fridges suggested by the public -------------------------------

@bp.route("/submissions")
@admin_required
def submissions():
    db = get_db()
    rows = db.execute(
        "SELECT id, name, address, neighborhood, city, submitter_note, created_at,"
        " latitude IS NOT NULL AS has_pin FROM submissions ORDER BY created_at, id"
    ).fetchall()
    return render_template("admin_submissions.html", submissions=rows)


@bp.route("/submissions/<int:submission_id>", methods=["GET", "POST"])
@admin_required
def review_submission(submission_id):
    """Edit a suggested fridge, then save it for later or approve it."""
    db = get_db()
    sub = db.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
    if sub is None:
        abort(404)
    values = _blank_if_none(sub)
    # Defaults for fields the visitor couldn't set, unless an admin already saved them.
    values["status"] = values.get("status") or "active"
    values["source"] = values.get("source") or "Community submission"
    values["last_verified"] = values.get("last_verified") or values["created_at"][:10]

    if request.method == "POST":
        action = request.form.get("action")
        values, errors = read_fridge_form(request.form)
        values["submitter_note"] = sub["submitter_note"] or ""
        if not errors and action == "approve":
            # Remove from the queue and publish in one transaction. If two
            # approvals race, only the one that removed the row publishes.
            if db.execute("DELETE FROM submissions WHERE id = ?", (submission_id,)).rowcount != 1:
                db.rollback()
                flash("That suggestion was already handled.")
                return redirect(url_for("admin.submissions"))
            new_id = _insert_fridge(db, values)
            db.commit()
            flash(f"Approved {values['name']}. It's now live on the site.")
            return redirect(url_for("fridge_detail", fridge_id=new_id))
        if not errors and action not in ("approve", "save"):
            errors.append("Choose Approve or Save.")
        if not errors and action == "save":
            row = db_values(values)
            db.execute(
                f"UPDATE submissions SET {', '.join(f'{c} = ?' for c in SUBMISSION_ADMIN_COLUMNS)}"
                " WHERE id = ?",
                [row.get(c) for c in SUBMISSION_ADMIN_COLUMNS] + [submission_id],
            )
            db.commit()
            flash(f"Saved your edits to {values['name']}. It's still waiting for approval.")
            return redirect(url_for("admin.review_submission", submission_id=submission_id))
        for e in errors:
            flash(e, "error")
    values["id"] = submission_id
    values["created_at"] = sub["created_at"]
    return render_template("fridge_form.html", fridge=values, mode="review")


@bp.route("/submissions/<int:submission_id>/deny", methods=["POST"])
@admin_required
def deny_submission(submission_id):
    db = get_db()
    sub = db.execute("SELECT name FROM submissions WHERE id = ?", (submission_id,)).fetchone()
    if sub is None:
        abort(404)
    db.execute("DELETE FROM submissions WHERE id = ?", (submission_id,))
    db.commit()
    flash(f"Denied and deleted the suggestion for {sub['name']}.")
    return redirect(url_for("admin.submissions"))


# ---- Reviews ----------------------------------------------------------------

@bp.route("/reviews")
@admin_required
def reviews():
    """Reviews hidden automatically by community reports. Optional to check:
    hidden reviews stay hidden unless an admin restores them."""
    db = get_db()
    rows = db.execute(
        "SELECT r.id, r.author_name, r.rating, r.body, r.created_at, r.fridge_id,"
        " f.name AS fridge_name,"
        " (SELECT COUNT(*) FROM review_reports rr WHERE rr.review_id = r.id) AS reports"
        " FROM reviews r JOIN fridges f ON f.id = r.fridge_id"
        " WHERE r.status = 'hidden' ORDER BY r.created_at DESC"
    ).fetchall()
    return render_template("admin_reviews.html", reviews=rows)


@bp.route("/reviews/<int:review_id>/restore", methods=["POST"])
@admin_required
def restore_review(review_id):
    db = get_db()
    if db.execute("UPDATE reviews SET status = 'visible' WHERE id = ?", (review_id,)).rowcount == 0:
        abort(404)
    db.execute("DELETE FROM review_reports WHERE review_id = ?", (review_id,))
    db.commit()
    flash("Review restored.")
    return redirect(_local_next())


@bp.route("/reviews/<int:review_id>/delete", methods=["POST"])
@admin_required
def delete_review(review_id):
    db = get_db()
    if db.execute("DELETE FROM reviews WHERE id = ?", (review_id,)).rowcount == 0:
        abort(404)
    db.commit()
    flash("Review deleted.")
    return redirect(_local_next())


def _local_next():
    """Where to go after a review action: a page on this site, or the reviews list."""
    return safe_next(request.form.get("next", ""), url_for("admin.reviews"))
