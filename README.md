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

## Admin accounts

Admins can log in to add, edit, and delete fridges. Create an admin from the
command line (you'll be asked for a password of at least 10 characters):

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
