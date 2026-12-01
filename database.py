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
    longitude     REAL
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
NEW_FRIDGE_COLUMNS = {"latitude": "REAL", "longitude": "REAL"}

# Placeholder rows so the pages have something to show.
# These are NOT real fridges -- replace them with verified listings.
SAMPLE_FRIDGES = [
    ("Sample Fridge A", "123 Example St", "Jamaica Plain", "Boston",
     "24/7", None, "Placeholder entry for testing.", "active", None, "Sample data",
     42.3097, -71.1151),
    ("Sample Fridge B", "45 Placeholder Ave", "Dorchester", "Boston",
     "8am-8pm", None, "Placeholder entry for testing.", "active", None, "Sample data",
     42.3016, -71.0676),
    ("Sample Fridge C", "9 Test Rd", "Central Square", "Cambridge",
     "24/7", None, "Placeholder entry for testing.", "active", None, "Sample data",
     42.3655, -71.1038),
    ("Sample Fridge D", "77 Demo St", "Union Square", "Somerville",
     None, None, "Placeholder entry for testing.", "paused", None, "Sample data",
     42.3796, -71.0935),
]


DEFAULT_ADMIN_USERNAME = "administrator"
DEFAULT_ADMIN_PASSWORD = "Password123"


def get_db():
    """Open a connection whose rows can be read like dicts (row['name'])."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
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
            " notes, status, last_verified, source, latitude, longitude)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
