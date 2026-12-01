import os
import sqlite3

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
CREATE INDEX IF NOT EXISTS reviews_fridge ON reviews (fridge_id, status);

-- One row per visitor per review they reported; enough distinct reports hide it.
CREATE TABLE IF NOT EXISTS review_reports (
    review_id    INTEGER NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    visitor_hash TEXT NOT NULL,
    created_at   TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (review_id, visitor_hash)
);

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    is_admin      INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

# Columns added after the first version; added to older databases on startup.
NEW_FRIDGE_COLUMNS = {
    "latitude": "REAL",
    "longitude": "REAL",
    "cost": "TEXT NOT NULL DEFAULT 'unknown'",
    "id_requirement": "TEXT NOT NULL DEFAULT 'unknown'",
    "immigration_check": "TEXT NOT NULL DEFAULT 'unknown'",
}

# Placeholder rows so the pages have something to show.
# These are NOT real fridges -- replace them with verified listings.
SAMPLE_FRIDGES = [
    ("Sample Fridge A", "123 Example St", "Jamaica Plain", "Boston",
     "24/7", None, "Placeholder entry for testing.", "active", None, "Sample data",
     42.3097, -71.1151, "free", "none", "no"),
    ("Sample Fridge B", "45 Placeholder Ave", "Dorchester", "Boston",
     "8am-8pm", None, "Placeholder entry for testing.", "active", None, "Sample data",
     42.3016, -71.0676, "pay_what_you_can", "id_requested", "no"),
    ("Sample Fridge C", "9 Test Rd", "Central Square", "Cambridge",
     "24/7", None, "Placeholder entry for testing.", "active", None, "Sample data",
     42.3655, -71.1038, "free", "none", "unknown"),
    ("Sample Fridge D", "77 Demo St", "Union Square", "Somerville",
     None, None, "Placeholder entry for testing.", "paused", None, "Sample data",
     42.3796, -71.0935, "low_cost", "id_required", "yes"),
]


DEFAULT_ADMIN_USERNAME = "administrator"
DEFAULT_ADMIN_PASSWORD = "Password123"


def get_db():
    """Open a connection whose rows can be read like dicts (row['name'])."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")  # so deleting a fridge deletes its reviews
    return conn


def init_db():
    """Create the tables (upgrading older ones), and add sample fridges if empty."""
    conn = get_db()
    conn.executescript(SCHEMA)
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(fridges)")}
    for column, col_type in NEW_FRIDGE_COLUMNS.items():
        if column not in existing:
            conn.execute(f"ALTER TABLE fridges ADD COLUMN {column} {col_type}")
    if conn.execute("SELECT COUNT(*) FROM fridges").fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO fridges (name, address, neighborhood, city, hours, contact,"
            " notes, status, last_verified, source, latitude, longitude,"
            " cost, id_requirement, immigration_check)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            SAMPLE_FRIDGES,
        )
    else:
        # Databases made before sample fridges had coordinates: fill them in.
        for sample in SAMPLE_FRIDGES:
            conn.execute(
                "UPDATE fridges SET latitude = ?, longitude = ? WHERE name = ?"
                " AND source = 'Sample data' AND latitude IS NULL",
                (sample[10], sample[11], sample[0]),
            )
            conn.execute(
                "UPDATE fridges SET cost = ?, id_requirement = ?, immigration_check = ?"
                " WHERE name = ? AND source = 'Sample data' AND cost = 'unknown'"
                " AND id_requirement = 'unknown' AND immigration_check = 'unknown'",
                (sample[12], sample[13], sample[14], sample[0]),
            )
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        # Default admin so a fresh install can log in. The password is public
        # (it's in the README): change it with `flask --app app create-admin administrator`.
        from werkzeug.security import generate_password_hash
        conn.execute(
            "INSERT INTO users (username, password_hash, is_admin) VALUES (?, ?, 1)",
            (DEFAULT_ADMIN_USERNAME, generate_password_hash(DEFAULT_ADMIN_PASSWORD)),
        )
    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_db()
    print(f"Database ready at {DB_PATH}")
