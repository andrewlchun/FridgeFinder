# FridgeFinder

Helps people experiencing homelessness, and anyone else who needs a meal,
find free community fridges nearby.

## Run it locally

```bash
pip install -r requirements.txt
python app.py
```

Then open http://localhost:5000. The database (`fridgefinder.db`) is created
on first run and filled from the fridge and food-program directory in
`data/directory.csv` (37 entries). `data/fridge_directory_original.csv` is the
spreadsheet as received; `directory.csv` has the same rows with each address
split into street, neighborhood, and city. The directory is loaded once per
database, so later edits and deletions by admins are kept.

Entries with no ID or other requirements in the sheet are marked "No ID
needed"; entries requiring ID are marked "ID required"; other requirements
(residency, registration, income) are shown on the listing. Community fridges
are marked free; other costs, hours, map pins, and details are blank until an
admin fills them in.

## Map

The "Find a Fridge" page shows every fridge with a location on a map
(using [Leaflet](https://leafletjs.com/), included in `static/vendor/leaflet`,
and [OpenStreetMap](https://www.openstreetmap.org/) map tiles). When adding or
editing a fridge, admins click the map to drop a pin where it is. Fridges
without a pin still appear in the list below the map.

## Filters

Visitors can filter fridges by cost (free, pay what you can, low cost), by
"Open now", "No ID required", "No immigration status questions", "Wheelchair
accessible", and by what's usually available (produce, halal, baby formula,
hygiene products, ...). "Not sure" never counts as passing a filter.

**Nearest first** sorts the list by distance from the visitor. Their location is
used only in their browser (`static/nearby.js`) and never sent to the server.

## Fridge details

- **Hours:** open 24/7, a weekly schedule (one opening per day; a closing time
  before the opening time runs past midnight), or unknown. "Open now" uses
  Boston time; set `FRIDGEFINDER_TZ` (e.g. `America/Chicago`) to change it.
- **Access:** cost, ID requirement, immigration-status questions, wheelchair
  access, lighting at night, indoors/outdoors.
- **Usually available:** produce, dairy, bread, prepared meals, canned goods,
  halal, kosher, vegetarian, baby food/formula, hygiene products, pet food.

## Keeping listings current

- A listing not verified in **60 days** (or never) shows visitors a note that
  details may be out of date, and appears on the admin **Re-check** page. Admins
  click **Verified today** (also on each fridge's page) after checking it.
- Visitors can **Report a problem** on any fridge (gone or moved, closed when
  it should be open, unsafe, wrong information). Reports are screened like
  reviews, limited to 1 per fridge per visitor per day, never shown publicly,
  and listed on the admin **Problems** page until resolved.

## Languages

The visitor-facing site is available in English, Spanish, Haitian Creole,
Portuguese, Chinese (Simplified), and Vietnamese. Visitors pick a language in
the header (remembered in a cookie); first-time visitors get their browser's
preferred language if it's one of these. Admin pages are in English.

Translations live in `translations/<code>.json`, mapping the English text to the
translation; anything missing falls back to English. **They were machine-written
and should be reviewed by native speakers** before launch, especially Haitian
Creole and Vietnamese. To change wording, edit the English text in the template
or code (wrapped in `_("...")`) and the matching key in each translation file.

## Community contributions

- **Suggest a fridge** (`/fridges/suggest`): anyone can submit a fridge. It
  goes into the admin queue and isn't public until approved.
- **Reviews**: anyone can add a review (with an optional 1-5 rating) on a
  fridge's page. Reviews post immediately after automatic screening. Each
  fridge's page lists its newest 50 reviews; the average rating counts all.

### Automatic screening (no admin needed)

Implemented in `moderation.py`:

- **Blocked before posting:** offensive language (including disguised
  spellings like "sh1t"), links, phone numbers and email addresses (for
  privacy), mostly-capital-letter shouting, repeated characters or words, and
  text that isn't really words. The visitor is told what to fix; blocked text
  is never saved.
- **Limits per visitor:** 1 review per fridge per day, 5 reviews per day,
  3 fridge suggestions per day, and 5 problem reports per day (1 per fridge).
  Duplicate reviews are rejected.
- **Bot trap:** a hidden form field that people never see; posts that fill it
  in are dropped.
- **Community reports:** any visitor can report a review. Once 3 different
  visitors report it, it's hidden automatically.

Visitors are identified only by a salted hash of their IP address; raw IP
addresses are never stored. If you deploy behind a proxy or load balancer, set
`TRUSTED_PROXIES` (see [Deploying](#deploying)) so each visitor gets their own
limits.

## Admin accounts

Admins can log in to:

- add, edit, and delete fridges directly;
- work through the **Queue** of suggested fridges: edit the details, then
  **Approve and publish** (adds it to the site) or **Deny and delete**;
- see **Hidden reviews** (hidden by community reports) and restore or delete
  them. This is optional; hidden reviews stay hidden on their own;
- work through **Problems** reported by visitors, and the **Re-check** list of
  listings that haven't been verified in 60 days.

### Default admin login

When the app starts and no admin accounts exist yet, it creates this one:

| Username        | Password      |
|-----------------|---------------|
| `administrator` | `Password123` |

> **Change this password before the site goes live.** This README is public,
> so anyone can read these details and log in to edit or delete fridges.
> To set a new password, run
> `flask --app app create-admin administrator` and enter a new one.

### Adding more admins

Create an admin from the command line (you'll be asked for a password of at
least 10 characters):

```bash
flask --app app create-admin USERNAME
```

Running it again for an existing username resets that admin's password.
Log in at `/login` (there's also an "Admin login" link in the footer).

## Security

- **SQL injection:** every value from a visitor goes into SQL as a `?`
  parameter, never pasted into SQL text. The few places that build SQL from
  column or table names only use names from the code, checked by
  `database.identifiers()`. Search treats `%` and `_` literally.
- **Cross-site scripting:** templates escape all text, the map inserts names
  as plain text, and a Content-Security-Policy blocks inline and third-party
  scripts.
- **Forged forms (CSRF):** every form carries a per-session token.
- **Admin login:** passwords are hashed; 5 wrong passwords for an account (or
  20 for any accounts) from one visitor locks them out for 15 minutes; admin
  sessions end after 12 hours, and changing a password logs out that
  account's other sessions; admins are warned while the default password is
  still in use and can change it at **Password** in the menu.
- **Other:** requests over 64 KB are refused, links can't redirect off-site
  after login, the site can't be embedded in other sites' frames, error pages
  never show internal details, and invisible/control characters are removed
  from submitted text.

## Deploying

- Set `SECRET_KEY` to a long random value. Without it, a key is generated
  and stored in `instance/secret_key`.
- Serve over HTTPS and set `COOKIE_SECURE=1` so login cookies are only sent
  over HTTPS (this also turns on HSTS).
- Change the default admin password first.
- Use a production server instead of `python app.py`, e.g.
  `pip install waitress` then `waitress-serve --listen=127.0.0.1:8000 app:app`,
  behind a web server that handles HTTPS.
- If the app runs behind a proxy (nginx, a load balancer, or a hosting
  platform's router), set `TRUSTED_PROXIES=1` (the number of proxies in front
  of it). Otherwise every visitor looks like the proxy and they all share one
  set of rate limits and login lockouts. Don't set it without a proxy: then
  visitors could fake their address.
- Never set `FLASK_DEBUG=1` on a public server: debug mode runs an
  interactive debugger that can execute code.
