# FridgeFinder

Helps people experiencing homelessness, and anyone else who needs a meal,
find free community fridges nearby.

## Run it locally

```bash
pip install -r requirements.txt
python app.py
```

Then open http://localhost:5000. The database (`fridgefinder.db`) is created
on first run with a few placeholder fridges.

## Map

The "Find a Fridge" page shows every fridge with a location on a map
(using [Leaflet](https://leafletjs.com/), included in `static/vendor/leaflet`,
and [OpenStreetMap](https://www.openstreetmap.org/) map tiles). When adding or
editing a fridge, admins click the map to drop a pin where it is. Fridges
without a pin still appear in the list below the map.

## Admin accounts

Admins can log in to add, edit, and delete fridges.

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

## Deploying

- Set `SECRET_KEY` to a long random value. Without it, a key is generated
  and stored in `instance/secret_key`.
- Serve over HTTPS and set `COOKIE_SECURE=1` so login cookies are only sent
  over HTTPS.
