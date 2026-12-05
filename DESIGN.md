# FridgeFinder: Design

A technical tour of how FridgeFinder works and why it's built the way it is.
For how to install and use it, see `README.md`.

## 1. Overview

FridgeFinder is a Flask web app backed by a single SQLite database file. The
server renders every page as HTML with Jinja templates; the only JavaScript is
the map.

```
 browser ──request──▶ app.py ──────────▶ templates/*.html ──HTML──▶ browser
                        │  ▲                                          │
             get_db()   │  │ rows                         static/map.js (map, pin picker)
                        ▼  │
                    database.py ──▶ fridgefinder.db  (fridges, suggestions, reviews, users)
                        ▲
     data/directory.csv ┘ (loaded once, on first run)

 hours.py: used by app.py to read the hours form and decide "open now"
```

| File | Responsible for |
|------|-----------------|
| `app.py` | Every route, plus form validation (`read_fridge_form()`), the login check (`admin_required`), and the `set-password` command. |
| `database.py` | The schema (`SCHEMA`), per-request connections (`get_db()` / `close_db()`), and first-run setup (`init_db()`, `load_directory()`). |
| `hours.py` | Converting the hours form to and from the stored format (`from_form()`, `load()`), deciding whether a place is open now (`is_open()`), and the weekly table (`weekly()`). |
| `static/map.js` | The Leaflet map on **Find a Fridge** and the click-to-place pin on the fridge form. |
| `templates/` | `base.html` (shared layout and menu), one page template per route, and `fridge_form.html`, which is shared by four routes. |
| `data/` | `fridge_directory_original.csv` (the spreadsheet as received) and `directory.csv` (the cleaned copy with coordinates that the app loads). |

**Routes.** The visitor routes are `/` (`home()`), `/fridges` (`fridge_list()`),
`/fridges/<id>` (`fridge_page()`), `POST /fridges/<id>/reviews`
(`add_review()`), `/suggest` (`suggest()`), and `/about`. The admin routes are
`/login`, `POST /logout`, `/admin/fridges/new` (`add_fridge()`),
`/admin/fridges/<id>/edit` (`edit_fridge()`), `POST /admin/fridges/<id>/delete`,
`/admin/suggestions` (`admin_suggestions()`), `/admin/suggestions/<id>`
(`review_suggestion()`), `POST /admin/suggestions/<id>/deny`, and
`POST /admin/reviews/<id>/delete`. Every admin route is wrapped in the
`admin_required` decorator, which redirects to `/login` unless
`session["user_id"]` is set.

**Tables.** `fridges` holds the live listings. `suggestions` has the same
columns minus `last_verified`, plus `created_at`. `reviews` has a `fridge_id`
foreign key with `ON DELETE CASCADE`. `users` stores a `password_hash`, never
the password itself.

**A typical request: `/fridges?city=Cambridge&no_id=1&open_now=1`.**
`fridge_list()` builds a `SELECT` by appending one fixed `AND ...` clause per
filter, with the visitor's values collected separately in `params` for the `?`
placeholders. It runs the query, calls `hours.is_open()` on each row to build
`open_status` (a dictionary from fridge id to True/False/None), drops the
closed ones because "Open now" is ticked, builds a `pins` list for the map,
and renders `fridges.html`. That template writes the pins into the page as
JSON (`{{ pins|tojson }}`), and `map.js` reads it back with `JSON.parse` to
draw the markers.

## 2. Key design decisions

### Suggestions live in their own table, not in `fridges` with a status column

**Chose:** a separate `suggestions` table. Approving one in
`review_suggestion()` calls `insert_fridge()` to copy it into `fridges`, then
deletes it from `suggestions`.

**Alternative:** a single `fridges` table with an `approved` (or `status`)
column.

**Why:** every public query (`home()`, `fridge_list()`, `fridge_page()`, the
map) can read `fridges` without remembering to add `WHERE approved = 1`.
Forgetting that clause in even one place would put unreviewed, possibly
malicious content on the public site. With two tables, unapproved data can't
leak by mistake. It also keeps the admin's queue a simple
`SELECT * FROM suggestions`.

**Tradeoffs:** the two tables duplicate their column definitions, so a new
field has to be added to both, and approval is a copy-then-delete rather than
a single `UPDATE`. A visitor's suggestion also doesn't keep its original
`created_at` once approved; the fridge's `last_verified` becomes the approval
date instead.

### Weekly hours are stored as JSON in one column, and "open now" is computed in Python

**Chose:** `fridges.hours_json` holds text like
`{"mon": ["08:00", "20:00"], "tue": null, ...}`, or `{"always": true}`, or
NULL for unknown. `hours.from_form()` builds it from the 14 time inputs, and
`hours.is_open()` reads it.

**Alternatives:** a separate `hours` table (`fridge_id, day, opens, closes`)
with one row per open day, or seven pairs of columns on `fridges`.

**Why:** hours are always read and written as a whole week alongside the rest
of the listing, never queried day by day. One column means `insert_fridge()`,
the `UPDATE` in `edit_fridge()`, and the suggestions table handle hours like
any other field, with no joins and no extra table to keep in sync. Times are
stored as zero-padded `"HH:MM"` strings so that ordinary string comparison
gives the same answer as comparing times (`"08:30" < "17:00"`). That makes the
whole "open now" check one line:
`return opens <= now.strftime("%H:%M") < closes`.

**Tradeoffs:** SQL can't see inside the JSON, so the "Open now" filter can't be
part of the `WHERE` clause. `fridge_list()` runs the SQL filters first, then
filters the results in Python. That's fine for dozens of listings, but it
wouldn't scale to thousands with pagination. I also chose **not** to support
hours that run past midnight (8pm–2am): they would need `is_open()` to check
the previous day's hours as well, and none of the current listings need it.
`from_form()` rejects a closing time that isn't after the opening time.

### Fixed codes in the database, display labels in Python dictionaries

**Chose:** columns like `id_requirement` store short codes (`none`,
`id_required`, `unknown`). The text people see lives in the `COSTS`,
`ID_RULES`, and `IMMIGRATION` dictionaries at the top of `app.py`. Templates
receive them through `template_helpers()` and look up `ID_RULES[fridge['id_requirement']]`.

**Alternatives:** storing the display text directly, or a lookup table in SQL.

**Why:** filters compare against a stable code (`AND id_requirement = 'none'`),
so rewording a label never breaks a query or existing data. Validation is just
dictionary membership: `read_fridge_form()` keeps a submitted value only
`if form.get("cost") in COSTS`, and otherwise falls back to `"unknown"`, so a
hand-crafted request can't store an arbitrary value. The dropdowns in
`fridge_form.html` are generated from the same dictionaries by the `dropdown()`
macro, so the choices are written down exactly once.

**Tradeoff:** the database alone doesn't say what `pay_what_you_can` looks like
on screen; you need `app.py` for that. A Python dictionary felt clearer than a
lookup table for three short lists.

### One form, one validator, four uses

**Chose:** `fridge_form.html` and `read_fridge_form()` serve visitor
suggestions (`suggest()`), adding (`add_fridge()`), editing (`edit_fridge()`),
and reviewing a suggestion (`review_suggestion()`). A `mode` variable switches
the page title and buttons.

**Alternative:** separate forms for visitors and admins.

**Why:** the fields are identical, so any change to a field (adding one,
tightening validation) happens in one template and one function, and an
approved suggestion is guaranteed to pass the same checks as an admin-entered
listing. `read_fridge_form()` returns `(values, errors)`, and every route
follows the same pattern: save and redirect if `errors` is empty, otherwise
`flash()` each error and re-render the form with `values`, so nothing typed is
lost. `hours_form_values()` and `form_values_from_row()` convert between the
stored row and the form's fields in both directions.

**Tradeoff:** the template has a few `{% if mode == ... %}` branches, which is
slightly harder to read than four separate simple forms.

### The directory is pre-cleaned and pre-geocoded, then loaded once

**Chose:** the original spreadsheet (`fridge_directory_original.csv`) had
addresses in mixed formats, such as `"Lynn & Beach Street, 155 Beach St.,
Malden"` and `"420 Eastern Ave."` with no city. I cleaned it once into
`data/directory.csv` with separate `address`, `neighborhood`, and `city`
columns, and looked up each address's coordinates ahead of time using
OpenStreetMap's Nominatim geocoder. `init_db()` calls `load_directory()` only
when `fridges` is empty, so it runs exactly once per database.

**Alternatives:** parsing the original file with heuristics at startup,
geocoding at runtime, or having the admin enter all 37 places by hand.

**Why:** geocoding at runtime would need network access and an outside service
every time the database is created, and parsing inconsistent addresses
automatically is error-prone. A cleaned file is easy to check by eye and
reproducible. `load_directory()` still interprets the "requirements" column
when loading: blank means `id_requirement = 'none'`, a whole-word "ID"
(`re.search(r"\bID\b", ...)`) means `'id_required'`, and anything else becomes
`'unknown'` with the text kept in `notes`. Names containing "fridge" or
"freedge" are marked free.

**Tradeoffs:** if the spreadsheet changes, `directory.csv` has to be
regenerated by hand. One address, "0 Garden St.", only matched the street, so
its pin is approximate.

### Deliberately small scope, but every query is parameterized

**Chose:** an earlier version of this project had translations into five
languages, automatic review moderation with rate limits, problem reports,
CSRF tokens, login throttling, session expiry, and security headers, in about
4,500 lines. I cut it down to about 1,100 lines (before comments) so that I can
read, understand, and explain every part. The one protection I kept
everywhere is parameterized SQL: every value from a visitor reaches
`db.execute()` through a `?` placeholder, and the only strings ever appended to
SQL are fixed literals (see `fridge_list()`).

**Tradeoffs:** the site is fine for a class project and a demo, but not ready
for the public internet. Without CSRF tokens, another site could make a
logged-in admin's browser submit a delete form. Without login throttling,
someone could guess passwords indefinitely. Reviews are only checked against a
ten-word `BANNED_WORDS` set, so the admin removes anything else by hand. The
earlier version, still in the git history, has working examples of each
protection.

## 3. A challenge I overcame

**Symptom.** While testing the earlier version of the map, an automated
browser test gave a fridge the name `<img src=x onerror=alert(1)> Test`, to
check that names are treated as text. The fridge page and the list displayed
the name safely, but simply **hovering** over the fridge's pin on the map
caused a JavaScript alert box to pop up. In other words, a fridge name was
being run as code in the visitor's browser, which is a cross-site scripting
(XSS) hole.

**Finding the cause.** The server-side pages were safe, because Jinja escapes
everything printed with `{{ }}`. That pointed to the JavaScript. The popup
(shown on click) was built safely, so the difference had to be in what
appeared on hover: the pin's tooltip. The code called
`marker.bindTooltip(fridge.name)`. Leaflet's documentation shows that when a
tooltip or popup is given a **string**, Leaflet inserts it as HTML, so the
`<img onerror=...>` was parsed and its `onerror` handler ran. The data was
correctly escaped in the JSON, but `JSON.parse` turns it back into the original
string, which Leaflet then treated as markup.

**Fix.** Never hand Leaflet a string built from data. Instead, create DOM
elements and set their text with `textContent`, which always displays text
literally, and pass the element to Leaflet. The current `static/map.js` builds
every popup this way (`document.createElement`, `link.textContent = pin.name`,
`popup.append(...)`), with a comment explaining why. The lesson I took away is
that escaping is about **where** data ends up. Data that's safe inside a Jinja
template can become dangerous again once JavaScript puts it into the page.

**A smaller one.** While adding explanatory comments to `templates/base.html`,
I wrote a Jinja comment that described Jinja's comment syntax and included the
characters `#}` as an example. That ended the comment early, so the rest of my
explanation would have appeared as visible text at the top of every page. I
caught it by checking that each template's output was identical with and
without its comments, and fixed it by describing the closing marker in words.

## 4. Looking back

**What I'd do differently.**
- **Start small.** I built the large version first and then removed about 75%
  of it. Starting from the core (map, listings, suggestions, admin) and adding
  features only when I understood them would have saved a lot of time.
- **Write automated tests that stay in the repository.** Most testing was done
  with throwaway scripts. A small `pytest` suite covering `read_fridge_form()`,
  `hours.is_open()`, and the suggestion approval flow would make changes safer.
- **Structure the requirements data.** Requirements like "proof of residency"
  only appear as text in `notes`, so they can't be filtered. A
  `requirements` field with fixed choices would allow a filter like "No
  residency proof needed".

**What I'd add with more time.**
- CSRF protection and login rate limiting (as in the earlier version), so the
  site could go online safely.
- Hours that run past midnight, and opening hours for all 37 places, so
  "Open now" is useful immediately.
- Quick "Is it stocked?" reports (Full / Running low / Empty), which visitors
  care about most.
- Sorting by distance from the visitor, and a text-only or offline version for
  people with limited phone data.
- Translations (Spanish and Haitian Creole first), reviewed by native speakers.

## 5. AI disclosure

> _Edit this section so it accurately describes your own process. The
> examples below reflect what happened in the AI-assisted sessions used to
> build this project._

**Tools used.** Claude Code (Anthropic's AI coding assistant) for most of the
implementation: writing features, cleaning and geocoding the data, debugging,
testing, simplifying the code, writing the explanatory code comments, and
drafting this documentation. I chose the features and priorities, provided the
fridge directory spreadsheet, made the design calls (including what to cut),
and reviewed the results by running the site.

**Representative examples.**

1. **Review moderation.** I asked for a way to screen inappropriate reviews
   without an administrator having to check every one. The AI built a
   moderation system: a profanity filter with handling for look-alike
   spellings, blocking of phone numbers, emails, and links, per-visitor rate
   limits, a hidden bot-trap field, and reviews that hide themselves after
   reports from three different visitors. It worked, but I later decided it was
   too complex for me to understand and explain fully, so I **rejected** it in
   the final version in favor of a ten-word `BANNED_WORDS` set in `app.py`,
   with the admin deleting anything else by hand.

2. **Importing the directory.** I uploaded a spreadsheet of 37 fridges and
   food programs and asked for it to replace the placeholder data, then for
   map coordinates. The AI cleaned the inconsistent addresses into separate
   columns (inferring missing cities from place names), wrote
   `load_directory()`, and looked up coordinates with OpenStreetMap's
   geocoder, reporting that one address ("0 Garden St.") only matched
   approximately. I **used this with checks**: I kept the original file
   alongside the cleaned one so the two can be compared, and noted the
   approximate pin.

3. **Simplifying and commenting the code.** I asked which features to keep if
   I wanted to understand and explain every line. The AI proposed a keep/cut
   list, and I **modified** it: I kept the "Open now", ID, immigration status,
   and cost filters and reviews, which it had suggested could go, and agreed
   to drop the hours that run past midnight. It then rewrote the app at about
   a quarter of the size, and later added comments explaining each algorithm
   and loop. It checked automatically that the comments didn't change any
   code, which is how the `base.html` comment bug in section 3 was caught.
