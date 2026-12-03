"""The database: table definitions, opening a connection, and loading the
fridge directory from data/directory.csv the first time the app runs.

SQLite keeps the whole database in one file, fridgefinder.db. To start over,
stop the app and delete that file; it's recreated on the next run.
"""
import csv
import os
import re
import sqlite3

from flask import g
from werkzeug.security import generate_password_hash

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(HERE, "fridgefinder.db")
DIRECTORY_CSV = os.path.join(HERE, "data", "directory.csv")

# The admin account created on first run. Change the password with:
#   flask --app app set-password
DEFAULT_ADMIN = ("administrator", "Password123")

SCHEMA = """
CREATE TABLE IF NOT EXISTS fridges (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    name              TEXT NOT NULL,
    address           TEXT NOT NULL,
    neighborhood      TEXT,
    city              TEXT NOT NULL,
    hours_json        TEXT,             -- weekly hours; see hours.py (NULL = not known)
    cost              TEXT NOT NULL,    -- free / pay_what_you_can / low_cost / unknown
    id_requirement    TEXT NOT NULL,    -- none / id_required / unknown
    immigration_check TEXT NOT NULL,    -- no / yes / unknown
    notes             TEXT,
    contact           TEXT,
    latitude          REAL,             -- map pin; NULL = not on the map
    longitude         REAL,
    last_verified     TEXT              -- YYYY-MM-DD
);

-- Fridges suggested by visitors, waiting for the admin to approve or deny.
-- Same columns as fridges, minus last_verified, plus when it was sent.
CREATE TABLE IF NOT EXISTS suggestions (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    name              TEXT NOT NULL,
    address           TEXT NOT NULL,
    neighborhood      TEXT,
    city              TEXT NOT NULL,
    hours_json        TEXT,
    cost              TEXT NOT NULL,
    id_requirement    TEXT NOT NULL,
    immigration_check TEXT NOT NULL,
    notes             TEXT,
    contact           TEXT,
    latitude          REAL,
    longitude         REAL,
    created_at        TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- ON DELETE CASCADE: deleting a fridge deletes its reviews too.
CREATE TABLE IF NOT EXISTS reviews (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    fridge_id   INTEGER NOT NULL REFERENCES fridges(id) ON DELETE CASCADE,
    author_name TEXT,
    rating      INTEGER,                -- 1 to 5, or NULL for no rating
    body        TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL         -- never the password itself
);
"""


def connect():
    """Open the database. Rows come back like dictionaries: row["name"]."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")  # SQLite needs this for ON DELETE CASCADE
    return conn


def get_db():
    """The connection for the current request. Flask's `g` holds things for
    one request; close_db() closes the connection when the request ends."""
    if "db" not in g:
        g.db = connect()
    return g.db


def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Create the tables. On the very first run (no fridges yet), load the
    directory spreadsheet and create the admin account."""
    conn = connect()
    conn.executescript(SCHEMA)
    if conn.execute("SELECT COUNT(*) FROM fridges").fetchone()[0] == 0:
        load_directory(conn)
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        username, password = DEFAULT_ADMIN
        conn.execute("INSERT INTO users (username, password_hash) VALUES (?, ?)",
                     (username, generate_password_hash(password)))
    conn.commit()
    conn.close()


def load_directory(conn):
    """Add every row of data/directory.csv as a fridge.

    The spreadsheet's "requirements" column is empty when a place asks for
    nothing. If it mentions ID, the place needs ID. Anything else (proof of
    residency, registration, ...) goes in the notes and ID is "not sure".
    Places with "fridge" in the name are community fridges, which are free.
    """
    with open(DIRECTORY_CSV, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            requirements = row["requirements"].strip()
            if not requirements:
                id_requirement = "none"
            elif re.search(r"\bID\b", requirements):   # "ID" as a whole word
                id_requirement = "id_required"
            else:
                id_requirement = "unknown"
            name = row["name"].lower()
            cost = "free" if "fridge" in name or "freedge" in name else "unknown"
            notes = f"Requirements: {requirements}" if requirements else None

            # Every value goes in through a ? placeholder, never pasted into
            # the SQL text. This is what prevents SQL injection.
            conn.execute(
                "INSERT INTO fridges (name, address, neighborhood, city, cost, id_requirement,"
                " immigration_check, notes, contact, latitude, longitude)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (row["name"], row["address"], row["neighborhood"] or None, row["city"],
                 cost, id_requirement, "unknown", notes, row["contact"] or None,
                 float(row["latitude"]), float(row["longitude"])),
            )
