# FridgeFinder

Helps people experiencing homelessness, and anyone else who needs a meal, find
community fridges and food programs in the Boston area.

## Run it

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open http://localhost:5000. The first run creates `fridgefinder.db` and loads
the 37 places in `data/directory.csv`. To start over, stop the app and delete
`fridgefinder.db`.

## What it does

**Visitors**
- Search by name, street or neighborhood; filter by city, cost, **Open now**,
  **No ID required**, and **No immigration status questions**.
- See every place on a map, and open a page for each with its hours, ID and
  immigration-status policy, contact, and a directions link.
- Post reviews (blocked if they contain a word from a short banned list).
- Suggest a place that isn't listed.

**Admin** (log in from the footer; starts as `administrator` / `Password123`)
- Add, edit, and delete places, setting the map pin by clicking the map.
- Approve or deny suggestions from visitors.
- Delete reviews.

Change the admin password before putting the site online:

```bash
flask --app app set-password
```

## How the code is organized

| File | What's in it |
|------|--------------|
| `app.py` | Every page and form (each `@app.route` is one page) |
| `database.py` | The tables, the database connection, loading `data/directory.csv` |
| `hours.py` | Reading the hours form and working out "open now" (Boston time) |
| `static/map.js` | The map on Find a Fridge and the click-to-place pin on the form |
| `templates/` | The HTML pages; `base.html` is the shared layout |
| `data/` | The directory spreadsheet (`fridge_directory_original.csv` as received, `directory.csv` cleaned up with map coordinates) |

**SQL injection:** every value from a visitor reaches the database through a
`?` placeholder (for example `db.execute("SELECT * FROM fridges WHERE id = ?", (fridge_id,))`),
never by pasting it into the SQL text, so it's always treated as data.

**Before going public:** set a long random `SECRET_KEY` environment variable,
change the admin password, and consider adding protection against forged form
submissions (CSRF) and password guessing. The previous, fuller version of this
project (in the git history on `main`) has examples of both.
