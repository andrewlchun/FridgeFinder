import csv
import os
import re
import sqlite3

from flask import g, has_app_context
from werkzeug.security import generate_password_hash

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fridgefinder.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS fridges (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    address       TEXT NOT NULL,
    neighborhood  TEXT,
    city          TEXT NOT NULL,
    hours         TEXT,
    contact       TEXT,
    notes         TEXT,
    status        TEXT NOT NULL DEFAULT 'active',  -- active, paused, closed
    last_verified TEXT,                              -- YYYY-MM-DD
    source        TEXT,
    latitude      REAL,
    longitude     REAL,
    cost              TEXT NOT NULL DEFAULT 'unknown',  -- see options.COSTS
    id_requirement    TEXT NOT NULL DEFAULT 'unknown',  -- see options.ID_REQUIREMENTS
    immigration_check TEXT NOT NULL DEFAULT 'unknown'   -- see options.IMMIGRATION_CHECKS
);

-- Fridges suggested by the public, waiting for an admin to approve or deny.
CREATE TABLE IF NOT EXISTS submissions (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    name              TEXT NOT NULL,
    address           TEXT NOT NULL,
    neighborhood      TEXT,
    city              TEXT NOT NULL,
    hours             TEXT,
    contact           TEXT,
    notes             TEXT,
    latitude          REAL,
    longitude         REAL,
    cost              TEXT NOT NULL DEFAULT 'unknown',
    id_requirement    TEXT NOT NULL DEFAULT 'unknown',
    immigration_check TEXT NOT NULL DEFAULT 'unknown',
    submitter_note    TEXT,
    visitor_hash      TEXT,
    created_at        TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS reviews (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    fridge_id    INTEGER NOT NULL REFERENCES fridges(id) ON DELETE CASCADE,
    author_name  TEXT,
    rating       INTEGER CHECK (rating BETWEEN 1 AND 5),
    body         TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'visible',  -- visible, hidden (auto-hidden by reports)
    visitor_hash TEXT,
    created_at   TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- One row per visitor per review they reported; enough distinct reports hide it.
CREATE TABLE IF NOT EXISTS review_reports (
    review_id    INTEGER NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    visitor_hash TEXT NOT NULL,
    created_at   TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (review_id, visitor_hash)
);

-- "Report a problem" submissions from visitors, for admins to act on.
CREATE TABLE IF NOT EXISTS problem_reports (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    fridge_id    INTEGER NOT NULL REFERENCES fridges(id) ON DELETE CASCADE,
    reason       TEXT NOT NULL,       -- see options.PROBLEM_REASONS
    details      TEXT,
    visitor_hash TEXT,
    created_at   TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS problem_reports_fridge ON problem_reports (fridge_id);
CREATE INDEX IF NOT EXISTS problem_reports_visitor ON problem_reports (visitor_hash, created_at);

-- Small settings, e.g. which version of the directory has been loaded.
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);

-- Failed logins, for throttling password guessing (see auth.py).
CREATE TABLE IF NOT EXISTS login_attempts (
    key        TEXT NOT NULL,   -- hashed visitor, or hashed visitor + username
    created_at REAL NOT NULL    -- unix time
);
CREATE INDEX IF NOT EXISTS login_attempts_key ON login_attempts (key, created_at);

-- Indexes for the common lookups.
CREATE INDEX IF NOT EXISTS fridges_city_name ON fridges (city, name);
CREATE INDEX IF NOT EXISTS fridges_status ON fridges (status);
DROP INDEX IF EXISTS reviews_fridge;  -- replaced by reviews_fridge_recent
CREATE INDEX IF NOT EXISTS reviews_fridge_recent ON reviews (fridge_id, status, created_at);
CREATE INDEX IF NOT EXISTS reviews_visitor ON reviews (visitor_hash, created_at);
CREATE INDEX IF NOT EXISTS submissions_visitor ON submissions (visitor_hash, created_at);

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    is_admin      INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

# Columns added after the first version; added to older databases on startup.
# Details added for hours, accessibility, and what's stocked (fridges and suggestions).
DETAIL_COLUMNS = {
    "hours_json": "TEXT",                                   # see hours.py; NULL = unknown
    "wheelchair": "TEXT NOT NULL DEFAULT 'unknown'",        # yes / no / unknown
    "lit_at_night": "TEXT NOT NULL DEFAULT 'unknown'",      # yes / no / unknown
    "setting": "TEXT NOT NULL DEFAULT 'unknown'",           # indoor / outdoor / unknown
    "offerings": "TEXT NOT NULL DEFAULT ''",                # e.g. "produce,halal"
}
NEW_SUBMISSION_COLUMNS = {
    # So "Save edits for later" in the admin queue keeps these too.
    "status": "TEXT",
    "source": "TEXT",
    "last_verified": "TEXT",
    **DETAIL_COLUMNS,
}
NEW_FRIDGE_COLUMNS = {
    "latitude": "REAL",
    "longitude": "REAL",
    "cost": "TEXT NOT NULL DEFAULT 'unknown'",
    "id_requirement": "TEXT NOT NULL DEFAULT 'unknown'",
    "immigration_check": "TEXT NOT NULL DEFAULT 'unknown'",
    **DETAIL_COLUMNS,
}

# The fridge and food-program directory loaded into new databases (see
# load_directory). data/fridge_directory_original.csv is the spreadsheet as
# received; data/directory.csv is the same rows with the address split into
# street, neighborhood, and city, plus map coordinates looked up from
# OpenStreetMap (Nominatim). "0 Garden St." only matched the street, so its
# pin is approximate.
DIRECTORY_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "directory.csv")
DIRECTORY_SOURCE = "Fridge Finder Directory spreadsheet"
DIRECTORY_VERSION = "directory-2026-12-coordinates"


DEFAULT_ADMIN_USERNAME = "administrator"
DEFAULT_ADMIN_PASSWORD = "Password123"


_IDENTIFIER_RE = re.compile(r"^[a-z_][a-z0-9_]*$")


def identifiers(*names):
    """Guard for the few places SQL text is built from column or table names
    (values always go in as ? parameters). Names come from constants in the
    code; this refuses anything that isn't a plain identifier, so user input
    can never end up in SQL text even if a later change slips."""
    for name in names:
        if not isinstance(name, str) or not _IDENTIFIER_RE.match(name):
            raise ValueError(f"Not a safe SQL identifier: {name!r}")
    return names


def _connect():
    conn = sqlite3.connect(DB_PATH, timeout=5)  # wait up to 5s if another request is writing
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")  # so deleting a fridge deletes its reviews
    return conn


def get_db():
    """The database connection for this request (opened once, reused, and
    closed automatically when the request ends). Outside a request, a new
    connection the caller must close."""
    if not has_app_context():
        return _connect()
    if "db" not in g:
        g.db = _connect()
    return g.db


def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        if error is not None:
            db.rollback()  # never leave half a change behind after an error
        db.close()


def _add_missing_columns(conn, table, columns):
    identifiers(table, *columns)
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
    for column, col_type in columns.items():
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")


def init_db():
    """Create the tables (upgrading older ones) and load the directory once."""
    conn = _connect()
    # WAL lets pages be read while another request is writing.
    conn.execute("PRAGMA journal_mode = WAL")
    _add_missing_columns_before_indexes(conn)
    conn.executescript(SCHEMA)
    _add_missing_columns(conn, "fridges", NEW_FRIDGE_COLUMNS)  # fresh databases too
    _add_missing_columns(conn, "submissions", NEW_SUBMISSION_COLUMNS)
    load_directory(conn)
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        # Default admin so a fresh install can log in. The password is public
        # (it's in the README): change it with `flask --app app create-admin administrator`.
        conn.execute(
            "INSERT INTO users (username, password_hash, is_admin) VALUES (?, ?, 1)",
            (DEFAULT_ADMIN_USERNAME, generate_password_hash(DEFAULT_ADMIN_PASSWORD)),
        )
    conn.commit()
    conn.close()


def _add_missing_columns_before_indexes(conn):
    """Older databases need new columns before the schema's indexes on them
    can be created."""
    tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "fridges" in tables:
        _add_missing_columns(conn, "fridges", NEW_FRIDGE_COLUMNS)


if __name__ == "__main__":
    init_db()
    print(f"Database ready at {DB_PATH}")


def _directory_row(row):
    """A directory spreadsheet row as fridge columns."""
    requirements = row["requirements"].strip()
    if not requirements:
        id_requirement = "none"           # the sheet lists no ID or other requirements
    elif re.search(r"\bID\b", requirements):
        id_requirement = "id_required"
    else:
        id_requirement = "unknown"         # other requirements (residency, registration, ...)
    is_fridge = bool(re.search(r"fridge|freedge", row["name"], re.I))
    return {
        "name": row["name"].strip(),
        "address": row["address"].strip(),
        "neighborhood": row["neighborhood"].strip() or None,
        "city": row["city"].strip(),
        "contact": row["contact"].strip() or None,
        "notes": f"Requirements: {requirements}" if requirements else None,
        "status": "active",
        "source": DIRECTORY_SOURCE,
        "cost": "free" if is_fridge else "unknown",   # community fridges are free by definition
        "id_requirement": id_requirement,
        "latitude": float(row["latitude"]) if row.get("latitude") else None,
        "longitude": float(row["longitude"]) if row.get("longitude") else None,
    }


def load_directory(conn):
    """Load data/directory.csv once per database: removes the old placeholder
    fridges and adds every directory entry not already listed (same name and
    address). Runs only once, so listings an admin later edits or deletes
    stay that way."""
    done = conn.execute("SELECT value FROM meta WHERE key = 'directory'").fetchone()
    if done and done["value"] == DIRECTORY_VERSION:
        return
    conn.execute("DELETE FROM fridges WHERE source = 'Sample data'")  # old placeholders (and their reviews)
    columns = ["name", "address", "neighborhood", "city", "contact", "notes", "status", "source",
               "cost", "id_requirement", "latitude", "longitude"]
    with open(DIRECTORY_CSV, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            fridge = _directory_row(row)
            exists = conn.execute("SELECT 1 FROM fridges WHERE name = ? AND address = ?",
                                  (fridge["name"], fridge["address"])).fetchone()
            if exists:
                # Loaded before coordinates were added: fill in the pin if it has none.
                conn.execute("UPDATE fridges SET latitude = ?, longitude = ? WHERE name = ? AND address = ?"
                             " AND latitude IS NULL",
                             (fridge["latitude"], fridge["longitude"], fridge["name"], fridge["address"]))
            else:
                conn.execute(f"INSERT INTO fridges ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})",
                             [fridge[c] for c in columns])
    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('directory', ?)", (DIRECTORY_VERSION,))
