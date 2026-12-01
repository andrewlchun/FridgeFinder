"""Admin login: sessions, the login_required decorator, CSRF tokens, and
the `flask create-admin` command for making admin accounts."""
import functools
import hmac
import secrets

import click
from flask import (Blueprint, abort, flash, g, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from database import get_db

bp = Blueprint("auth", __name__, cli_group=None)

# A real hash to check against when the username doesn't exist, so a wrong
# username takes as long as a wrong password and doesn't reveal which it was.
_DUMMY_HASH = generate_password_hash(secrets.token_hex(16))


@bp.before_app_request
def load_logged_in_user():
    user_id = session.get("user_id")
    g.user = None
    if user_id is not None:
        db = get_db()
        g.user = db.execute(
            "SELECT id, username, is_admin FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        db.close()
        if g.user is None:  # account was deleted
            session.clear()


@bp.before_app_request
def check_csrf():
    """Every form POST must carry the token stored in this user's session."""
    if request.method == "POST":
        sent = request.form.get("csrf_token", "")
        expected = session.get("csrf_token", "")
        if not expected or not hmac.compare_digest(sent, expected):
            abort(400, "Form expired or invalid. Go back, reload the page, and try again.")


@bp.app_context_processor
def inject_csrf_token():
    def csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return session["csrf_token"]
    return {"csrf_token": csrf_token}


def admin_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Please log in to continue.")
            return redirect(url_for("auth.login", next=request.path))
        if not g.user["is_admin"]:
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def _safe_next(target):
    """Only follow redirects to paths on this site."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return url_for("home")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        db = get_db()
        user = db.execute(
            "SELECT id, password_hash FROM users WHERE username = ?", (username,)
        ).fetchone()
        db.close()

        if user is None:
            check_password_hash(_DUMMY_HASH, password)
        elif check_password_hash(user["password_hash"], password):
            session.clear()  # new session on login
            session["user_id"] = user["id"]
            flash(f"Logged in as {username}.")
            return redirect(_safe_next(request.form.get("next")))
        flash("Incorrect username or password.")

    return render_template("login.html", next=request.args.get("next", ""))


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.")
    return redirect(url_for("home"))


@bp.cli.command("create-admin")
@click.argument("username")
@click.password_option()
def create_admin(username, password):
    """Create an admin account (or reset an existing one's password)."""
    if len(password) < 10:
        raise click.ClickException("Use a password of at least 10 characters.")
    db = get_db()
    password_hash = generate_password_hash(password)
    existing = db.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
    if existing:
        db.execute("UPDATE users SET password_hash = ?, is_admin = 1 WHERE id = ?",
                   (password_hash, existing["id"]))
        click.echo(f"Password reset for admin '{username}'.")
    else:
        db.execute("INSERT INTO users (username, password_hash, is_admin) VALUES (?, ?, 1)",
                   (username, password_hash))
        click.echo(f"Admin '{username}' created.")
    db.commit()
    db.close()
