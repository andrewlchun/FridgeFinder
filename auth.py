"""Admin login: sessions, the admin_required decorator, CSRF tokens, login
throttling, password changes, and the `flask create-admin` command."""
import functools
import hashlib
import hmac
import secrets
import time

import click
from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from database import DEFAULT_ADMIN_PASSWORD, get_db
from i18n import gettext as _

bp = Blueprint("auth", __name__, cli_group=None)

# A real hash to check against when the username doesn't exist, so a wrong
# username takes as long as a wrong password and doesn't reveal which it was.
_DUMMY_HASH = generate_password_hash(secrets.token_hex(16))

SESSION_HOURS = 12              # admins are logged out after this long
MAX_USERNAME = 64
MIN_PASSWORD, MAX_PASSWORD = 10, 256   # max keeps password hashing cheap
# Login throttling, per 15 minutes: failures for one username from one visitor,
# and all failures from one visitor.
LOGIN_WINDOW = 15 * 60
MAX_FAILS_PER_ACCOUNT = 5
MAX_FAILS_PER_VISITOR = 20


def _password_fingerprint(password_hash):
    """Short keyed digest of the stored password hash. Kept in the session so
    that changing the password ends every other session (e.g. a stolen one)."""
    return _hash("session", password_hash)[:32]


@bp.before_app_request
def load_logged_in_user():
    g.user = None
    if request.endpoint == "static":  # stylesheets/scripts don't need the user
        return
    user_id = session.get("user_id")
    if user_id is None:
        return
    if time.time() - session.get("login_at", 0) > SESSION_HOURS * 3600:
        session.clear()
        flash("Your admin session expired. Please log in again.")
        return
    user = get_db().execute(
        "SELECT id, username, is_admin, password_hash FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    if user is None or not hmac.compare_digest(
            session.get("pw", ""), _password_fingerprint(user["password_hash"])):
        # Account deleted, or its password changed since this session logged in.
        session.clear()
        return
    g.user = user


@bp.before_app_request
def check_csrf():
    """Every form POST must carry the token stored in this user's session."""
    if request.method == "POST":
        sent = request.form.get("csrf_token", "").encode("utf-8", "replace")
        expected = session.get("csrf_token", "").encode()
        if not expected or not hmac.compare_digest(sent, expected):
            abort(400, _("This form expired or was invalid. Go back, reload the page, and try again."))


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


def safe_next(target, fallback):
    """Only follow redirects to paths on this site. Rejects other sites
    ("//evil.com"), backslashes, and whitespace/control characters, which
    browsers strip ("/\\t/evil.com" would become "//evil.com")."""
    if (target and target.startswith("/") and not target.startswith("//")
            and "\\" not in target and all(ord(c) > 32 and ord(c) != 127 for c in target)):
        return target
    return fallback


# ---- Throttling ------------------------------------------------------------

def _hash(*parts):
    key = current_app.config["SECRET_KEY"].encode()
    return hmac.new(key, "\x00".join(parts).encode(), hashlib.sha256).hexdigest()


def _login_keys(username):
    visitor = request.remote_addr or "unknown"
    return _hash("visitor", visitor), _hash("account", visitor, username.lower())


def _too_many_failures(db, visitor_key, account_key):
    since = time.time() - LOGIN_WINDOW

    def count(key):
        return db.execute("SELECT COUNT(*) FROM login_attempts WHERE key = ? AND created_at > ?",
                          (key, since)).fetchone()[0]
    return count(account_key) >= MAX_FAILS_PER_ACCOUNT or count(visitor_key) >= MAX_FAILS_PER_VISITOR


def _record_failure(db, visitor_key, account_key):
    now = time.time()
    db.executemany("INSERT INTO login_attempts (key, created_at) VALUES (?, ?)",
                   [(visitor_key, now), (account_key, now)])
    db.execute("DELETE FROM login_attempts WHERE created_at < ?", (now - LOGIN_WINDOW,))
    db.commit()


# ---- Routes ----------------------------------------------------------------

@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()[:MAX_USERNAME]
        password = request.form.get("password", "")[:MAX_PASSWORD]
        db = get_db()
        visitor_key, account_key = _login_keys(username)
        if _too_many_failures(db, visitor_key, account_key):
            abort(429, "Too many failed login attempts. Please wait 15 minutes and try again.")

        user = db.execute(
            "SELECT id, password_hash FROM users WHERE username = ?", (username,)
        ).fetchone()
        if user is None:
            check_password_hash(_DUMMY_HASH, password)
        elif check_password_hash(user["password_hash"], password):
            db.execute("DELETE FROM login_attempts WHERE key = ?", (account_key,))
            db.commit()
            session.clear()  # new session on login (prevents session fixation)
            session["user_id"] = user["id"]
            session["login_at"] = time.time()
            session["pw"] = _password_fingerprint(user["password_hash"])
            session["default_password"] = password == DEFAULT_ADMIN_PASSWORD
            flash(f"Logged in as {username}.")
            return redirect(safe_next(request.form.get("next"), url_for("home")))
        _record_failure(db, visitor_key, account_key)
        flash("Incorrect username or password.")

    return render_template("login.html", next=request.args.get("next", "")[:200])


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.")
    return redirect(url_for("home"))


@bp.route("/admin/password", methods=["GET", "POST"])
@admin_required
def change_password():
    if request.method == "POST":
        current = request.form.get("current_password", "")[:MAX_PASSWORD]
        new = request.form.get("new_password", "")
        confirm = request.form.get("confirm_password", "")
        db = get_db()
        row = db.execute("SELECT password_hash FROM users WHERE id = ?", (g.user["id"],)).fetchone()
        problem = None
        if not check_password_hash(row["password_hash"], current):
            problem = "Your current password is incorrect."
        else:
            problem = password_problem(new)
            if not problem and new != confirm:
                problem = "The new passwords don't match."
        if problem:
            flash(problem, "error")
        else:
            new_hash = generate_password_hash(new)
            db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, g.user["id"]))
            db.commit()
            # This session stays logged in; every other session for this account ends.
            session["pw"] = _password_fingerprint(new_hash)
            session["default_password"] = False
            flash("Your password was changed.")
            return redirect(url_for("home"))
    return render_template("change_password.html",
                           min_password=MIN_PASSWORD, max_password=MAX_PASSWORD)


def password_problem(password):
    if len(password) < MIN_PASSWORD:
        return f"Use a password of at least {MIN_PASSWORD} characters."
    if len(password) > MAX_PASSWORD:
        return f"Use a password of at most {MAX_PASSWORD} characters."
    if password == DEFAULT_ADMIN_PASSWORD:
        return "That's the public default password. Please choose a different one."
    return None


@bp.cli.command("create-admin")
@click.argument("username")
@click.password_option()
def create_admin(username, password):
    """Create an admin account (or reset an existing one's password)."""
    username = username.strip()
    if not username or len(username) > MAX_USERNAME:
        raise click.ClickException(f"Usernames must be 1 to {MAX_USERNAME} characters.")
    problem = password_problem(password)
    if problem:
        raise click.ClickException(problem)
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
