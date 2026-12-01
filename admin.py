"""Admin-only pages for adding, editing, and deleting fridges."""
from datetime import date

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from auth import admin_required
from database import get_db

bp = Blueprint("admin", __name__, url_prefix="/admin")

STATUSES = ["active", "paused", "closed"]
TEXT_FIELDS = ["name", "address", "neighborhood", "city", "hours", "contact",
               "notes", "source", "last_verified"]
MAX_LENGTHS = {"notes": 2000}  # everything else: 200


def _read_form(form):
    """Return (values, errors) from a submitted fridge form."""
    values = {f: form.get(f, "").strip() for f in TEXT_FIELDS}
    values["status"] = form.get("status", "active")
    values["latitude"] = form.get("latitude", "").strip()
    values["longitude"] = form.get("longitude", "").strip()
    errors = []

    for field in ("name", "address", "city"):
        if not values[field]:
            errors.append(f"{field.capitalize()} is required.")
    for field in TEXT_FIELDS:
        if len(values[field]) > MAX_LENGTHS.get(field, 200):
            errors.append(f"{field.replace('_', ' ').capitalize()} is too long.")
    if values["status"] not in STATUSES:
        errors.append("Choose a valid status.")
    if values["last_verified"]:
        try:
            date.fromisoformat(values["last_verified"])
        except ValueError:
            errors.append("Last verified must be a date.")

    lat, lng = values["latitude"], values["longitude"]
    if bool(lat) != bool(lng):
        errors.append("Enter both latitude and longitude, or leave both blank.")
    elif lat:
        try:
            lat_f, lng_f = float(lat), float(lng)
            if not (-90 <= lat_f <= 90 and -180 <= lng_f <= 180):
                raise ValueError
        except ValueError:
            errors.append("Latitude must be between -90 and 90, longitude between -180 and 180.")

    return values, errors


def _db_values(values):
    """Form values as stored in the database: blanks become NULL."""
    row = {k: (v or None) for k, v in values.items()}
    for k in ("latitude", "longitude"):
        row[k] = float(row[k]) if row[k] else None
    return row


COLUMNS = TEXT_FIELDS + ["status", "latitude", "longitude"]


@bp.route("/fridges/new", methods=["GET", "POST"])
@admin_required
def new_fridge():
    values = {"status": "active", "last_verified": date.today().isoformat()}
    if request.method == "POST":
        values, errors = _read_form(request.form)
        if not errors:
            row = _db_values(values)
            db = get_db()
            cur = db.execute(
                f"INSERT INTO fridges ({', '.join(COLUMNS)}) "
                f"VALUES ({', '.join('?' for _ in COLUMNS)})",
                [row[c] for c in COLUMNS],
            )
            db.commit()
            new_id = cur.lastrowid
            db.close()
            flash(f"Added {values['name']}.")
            return redirect(url_for("fridge_detail", fridge_id=new_id))
        for e in errors:
            flash(e, "error")
    return render_template("fridge_form.html", fridge=values, statuses=STATUSES, editing=False)


@bp.route("/fridges/<int:fridge_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_fridge(fridge_id):
    db = get_db()
    fridge = db.execute("SELECT * FROM fridges WHERE id = ?", (fridge_id,)).fetchone()
    if fridge is None:
        db.close()
        abort(404)
    values = {k: ("" if fridge[k] is None else fridge[k]) for k in fridge.keys()}

    if request.method == "POST":
        values, errors = _read_form(request.form)
        if not errors:
            row = _db_values(values)
            db.execute(
                f"UPDATE fridges SET {', '.join(f'{c} = ?' for c in COLUMNS)} WHERE id = ?",
                [row[c] for c in COLUMNS] + [fridge_id],
            )
            db.commit()
            db.close()
            flash(f"Saved changes to {values['name']}.")
            return redirect(url_for("fridge_detail", fridge_id=fridge_id))
        for e in errors:
            flash(e, "error")
    db.close()
    values["id"] = fridge_id
    return render_template("fridge_form.html", fridge=values, statuses=STATUSES, editing=True)


@bp.route("/fridges/<int:fridge_id>/delete", methods=["POST"])
@admin_required
def delete_fridge(fridge_id):
    db = get_db()
    fridge = db.execute("SELECT name FROM fridges WHERE id = ?", (fridge_id,)).fetchone()
    if fridge is None:
        db.close()
        abort(404)
    db.execute("DELETE FROM fridges WHERE id = ?", (fridge_id,))
    db.commit()
    db.close()
    flash(f"Deleted {fridge['name']}.")
    return redirect(url_for("fridge_list"))
