# FridgeFinder

**By:** _[Your name(s) here]_

FridgeFinder is a website that helps people experiencing homelessness, and
anyone else who needs a meal, find free community fridges and food programs in
the Boston area. It lists 37 places (community fridges, food pantries, and meal
programs) on a searchable map. For each one it shows the address, opening
hours, whether it asks for ID or about immigration status, how to contact it,
and a link for walking or transit directions.

Visitors can filter for places that are **open right now**, that **don't
require ID**, or that **don't ask about immigration status**, which matter a
great deal to the people this site is for. They can also leave reviews ("it was
fully stocked this morning") and suggest places that are missing. An
administrator logs in to approve or deny those suggestions, add and edit
listings, and remove inappropriate reviews.

## Video

_[Paste your video URL here]_

## Requirements

- **Python 3.10 or newer** (developed and tested with Python 3.13).
- **pip**, to install the one Python library the project needs: **Flask 3.1 or
  newer** (listed in `requirements.txt`).
- **A web browser** (Chrome, Firefox, Safari, or Edge).
- **An internet connection** while using the site: the street map images come
  from OpenStreetMap. Everything else, including the map library (Leaflet), is
  included in the project.

There's nothing to compile and no database server to install. The database is
SQLite, which is built into Python.

The project should also run in [cs50.dev](https://cs50.dev/), which already has
Python and pip; follow the same steps below in its terminal.

## Setup

Type these commands in a terminal, one at a time.

1. **Go into the project folder** (the folder containing `app.py`):

   ```bash
   cd fridgefinder
   ```

   (If you downloaded or unzipped the project under a different folder name,
   `cd` into that folder instead.)

2. **Create a virtual environment.** This is optional but recommended; it
   keeps this project's library separate from the rest of your computer.

   ```bash
   python3 -m venv .venv
   ```

   Then activate it. On macOS, Linux, or cs50.dev:

   ```bash
   source .venv/bin/activate
   ```

   On Windows:

   ```bash
   .venv\Scripts\activate
   ```

   Your prompt should now start with `(.venv)`. If you open a new terminal
   later, run the activate command again.

3. **Install the dependencies:**

   ```bash
   pip install -r requirements.txt
   ```

4. **The database.** There's nothing to do here. The first time the app
   starts, it creates `fridgefinder.db`, creates the tables, loads the 37
   places from `data/directory.csv`, and creates the admin account.

   To **reset everything** back to that starting point (for example, after
   testing), stop the app, delete the database, and start the app again:

   ```bash
   rm fridgefinder.db
   ```

## Configuration

No API keys or accounts are needed.

- **Admin login.** The app creates one admin account on its first run:

  | Username        | Password      |
  |-----------------|---------------|
  | `administrator` | `Password123` |

  To change the password, stop the app and run the command below, then type
  the new password when asked (it isn't shown as you type):

  ```bash
  flask --app app set-password
  ```

- **`SECRET_KEY` (optional for testing).** Flask uses this to sign the cookie
  that keeps the admin logged in. Without it, the app uses a built-in
  placeholder, which is fine for trying the project out. If you put the site
  online, set it to a long random value before starting the app:

  ```bash
  export SECRET_KEY="replace-with-a-long-random-string"
  ```

## Running

Start the app:

```bash
flask run
```

(`python app.py` also works.)

You should see a few lines ending in:

```
 * Running on http://127.0.0.1:5000
Press CTRL+C to quit
```

Open **http://127.0.0.1:5000** in your browser. In cs50.dev, click the link
that appears in the terminal, or open the **Ports** tab and open port 5000.

You should see the FridgeFinder home page, with the heading **"Find free food
near you"**, a search box, a city dropdown, and **"37 places listed"**.

To stop the app, press **Ctrl+C** in the terminal.

## Using FridgeFinder

Here's a walkthrough that touches every feature. It takes about five minutes.

### As a visitor

1. **Search from the home page.** Pick **Cambridge** from the city dropdown
   and click **Find a fridge**. You'll go to the **Find a Fridge** page showing
   the 10 places in Cambridge. The search box looks in names, streets, and
   neighborhoods: go back, choose **All cities**, type `Brighton`, and click
   **Find a fridge** to see the 4 places in Brighton.

2. **Explore the map.** On **Find a Fridge** (also in the top menu), the map
   shows a pin for every place in the list. Drag to move around and scroll to
   zoom. Click a pin to see the place's name and address, then click the name
   to open its page.

3. **Try the filters.** Click **Clear** to show all 37 places, then:
   - choose **Free** under **Any cost** and click **Filter**. Only the 18
     community fridges remain.
   - tick **No ID required** and click **Filter**. Places that ask for ID
     (like Arlington EATS) disappear. Each card shows tags such as
     **No ID needed** or **ID required**.
   - tick **Open now**. At first this shows **no results**, because the
     spreadsheet the listings came from didn't include opening hours. In
     step 9 you'll give a fridge hours as the admin, and it will then appear
     here.

   The filters combine: the map and list only show places matching all of them.

4. **Open a place's page.** Click any card, for example **Jamaica Plain
   Community Fridge**. You'll see its address, hours ("Not known" for now),
   cost, ID and immigration-status policy, contact details, and a **Get
   directions** button that opens Google Maps in a new tab. Food pantries with
   extra requirements show them here; try **CEOC Central Square**, which says
   "Requirements: Proof of residency, registration".

5. **Leave a review.** At the bottom of a place's page, under **Add a review**,
   type something like `Fully stocked with bread and fruit this morning.`,
   optionally add a name and a star rating, and click **Post review**. A green
   "Thanks! Your review is posted." message appears, and the review is listed
   with the newest first.

   Reviews are checked before they're saved. Try posting one that's too short
   (`ok`) or contains a swear word: you'll get a red message instead, and
   nothing is saved.

6. **Suggest a place.** Click **Suggest a fridge** in the menu. Fill in at
   least the **Name**, **Street address**, and **City** (for example `Test
   Fridge`, `1 Main St.`, `Boston`). Optionally click the small map to drop a
   pin, choose hours, and set the dropdowns. Click **Send suggestion**. The
   suggestion is saved but **doesn't appear on the site yet**; an admin has to
   approve it first.

### As the administrator

7. **Log in.** Click **Admin login** at the bottom of any page and sign in
   with `administrator` / `Password123`. You'll land on the **Suggested
   fridges** list, and the menu now also shows **+ Add fridge**,
   **Suggestions**, and **Log out**.

8. **Approve or deny a suggestion.** Click the suggestion you sent in step 6.
   It opens in the same form, so you can correct anything first. Click
   **Approve and publish** and you're taken to its new page; it's now on the
   map and in the list. (Or click **Deny and delete** to throw it away.)

9. **Edit a place, and see "Open now" work.** Open **Jamaica Plain Community
   Fridge** and click **Edit**. Under **Hours**, choose **Open 24/7** (or
   choose **Hours for each day** and enter times that include right now). You
   can also drag its pin on the map to move it. Click **Save**. Its page now
   shows a green **Open 24/7** badge and today's date as "Last verified". Go
   back to **Find a Fridge**, tick **Open now**, and click **Filter**: it
   appears.

   When entering daily hours, leave a day blank if it's closed. The closing
   time must be after the opening time (hours can't run past midnight).

10. **Add a place directly.** Click **+ Add fridge**, fill in the form, click
    the map where it is, and click **Save**. It goes live immediately, with no
    approval step.

11. **Delete things.** On any place's page, logged in as admin, each review
    has a **Delete review** link, and the place itself has a red **Delete**
    button. Deleting a place also deletes its reviews. Both ask for
    confirmation first.

12. **Log out** with **Log out** in the menu. The admin links disappear.

### Where things are stored

Everything is in `fridgefinder.db` in the project folder. Deleting that file
and restarting the app (see Setup, step 4) resets the site to the original 37
places with no reviews or suggestions.

The original list of places is in `data/fridge_directory_original.csv`, exactly
as it was received. `data/directory.csv` is the cleaned-up copy the app loads,
with each address split into street, neighborhood, and city, and with map
coordinates added.
