import os
import secrets

from flask import Flask, render_template, request, jsonify, abort, url_for
from database import get_db, init_db
import admin
import auth
import community
import options

app = Flask(__name__)


def load_secret_key():
    """Signs login sessions. Set SECRET_KEY in production; otherwise one is
    generated once and kept in instance/secret_key (not committed to git)."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    os.makedirs(app.instance_path, exist_ok=True)
    path = os.path.join(app.instance_path, "secret_key")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
        os.chmod(path, 0o600)
    with open(path) as f:
        return f.read().strip()


app.config.update(
    SECRET_KEY=load_secret_key(),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    # Send the login cookie only over HTTPS once deployed (set COOKIE_SECURE=1).
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "1",
)
app.register_blueprint(auth.bp)
app.register_blueprint(admin.bp)
app.register_blueprint(community.bp)


@app.context_processor
def inject_options():
    return {"opt": options}

init_db()  # make sure the tables exist when the app starts


@app.route("/")
def home():
    db = get_db()
    count = db.execute(
        "SELECT COUNT(*) FROM fridges WHERE status = 'active'"
    ).fetchone()[0]
    cities = [row["city"] for row in db.execute(
        "SELECT DISTINCT city FROM fridges ORDER BY city"
    )]
    db.close()
    return render_template("index.html", count=count, cities=cities)


@app.route("/fridges")
def fridge_list():
    city = request.args.get("city", "")
    search = request.args.get("q", "").strip()
    cost = request.args.get("cost", "")
    if cost not in options.values(options.COSTS):
        cost = ""
    no_id = request.args.get("no_id") == "1"
    no_immigration = request.args.get("no_immigration") == "1"

    sql = "SELECT * FROM fridges WHERE 1=1"
    params = []
    if city:
        sql += " AND city = ?"
        params.append(city)
    if search:
        sql += " AND (name LIKE ? OR address LIKE ? OR neighborhood LIKE ? OR city LIKE ?)"
        like = f"%{search}%"
        params += [like, like, like, like]
    if cost:
        sql += " AND cost = ?"
        params.append(cost)
    if no_id:
        sql += f" AND id_requirement IN ({', '.join('?' for _ in options.NO_ID_REQUIRED)})"
        params += list(options.NO_ID_REQUIRED)
    if no_immigration:
        sql += " AND immigration_check = 'no'"
    sql += " ORDER BY city, name"

    db = get_db()
    fridges = db.execute(sql, params).fetchall()
    cities = [row["city"] for row in db.execute(
        "SELECT DISTINCT city FROM fridges ORDER BY city"
    )]
    db.close()
    map_fridges = [
        {
            "id": f["id"], "name": f["name"], "address": f["address"],
            "neighborhood": f["neighborhood"], "city": f["city"],
            "hours": f["hours"], "status": f["status"],
            "cost": options.label(options.COSTS, f["cost"]) if f["cost"] != "unknown" else None,
            "id_label": options.label(options.ID_REQUIREMENTS, f["id_requirement"])
                        if f["id_requirement"] != "unknown" else None,
            "lat": f["latitude"], "lng": f["longitude"],
            "url": url_for("fridge_detail", fridge_id=f["id"]),
        }
        for f in fridges
        if f["latitude"] is not None and f["longitude"] is not None
    ]
    return render_template("fridges.html", fridges=fridges, cities=cities,
                           selected_city=city, search=search, selected_cost=cost,
                           no_id=no_id, no_immigration=no_immigration,
                           filtered=bool(city or search or cost or no_id or no_immigration),
                           map_fridges=map_fridges,
                           unmapped=len(fridges) - len(map_fridges))


@app.route("/fridges/<int:fridge_id>")
def fridge_detail(fridge_id):
    return community.render_fridge_detail(fridge_id)


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/api/fridges")
def api_fridges():
    """All active fridges as JSON. Useful later for a map."""
    db = get_db()
    rows = db.execute("SELECT * FROM fridges WHERE status = 'active'").fetchall()
    db.close()
    return jsonify([dict(row) for row in rows])


@app.errorhandler(403)
def forbidden(error):
    return render_template("404.html", title="Not allowed",
                           message="You don't have permission to do that."), 403


@app.errorhandler(404)
def not_found(error):
    return render_template("404.html"), 404


if __name__ == "__main__":
    app.run(debug=True)