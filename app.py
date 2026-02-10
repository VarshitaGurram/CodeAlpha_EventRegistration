from flask import Flask, render_template, request, redirect, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
from datetime import datetime
import os
from werkzeug.utils import secure_filename

app = Flask(__name__)
UPLOAD_FOLDER = "static/uploads"
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

app.secret_key = "supersecretkey"
DATABASE = "events.db"


def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    c = conn.cursor()

    c.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        email TEXT UNIQUE,
        password TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        date TEXT,
        location TEXT,
        description TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS registrations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_id INTEGER,
        email TEXT,
        UNIQUE(event_id, email)
    )
    """)

    # 🔥 Add image column if not exists
    try:
        c.execute("ALTER TABLE users ADD COLUMN image TEXT")
    except:
        pass

    conn.commit()
    conn.close()


init_db()

# ---------------- HOME ----------------
@app.route("/")
def home():
    conn = get_db()

    total_events = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    total_regs = conn.execute("SELECT COUNT(*) FROM registrations").fetchone()[0]

    upcoming = conn.execute("""
        SELECT * FROM events
        ORDER BY date ASC
        LIMIT 3
    """).fetchall()

    conn.close()

    return render_template(
        "home.html",
        total_events=total_events,
        total_regs=total_regs,
        upcoming=upcoming
    )

# ---------------- EVENTS ----------------
@app.route("/events")
def events():
    search = request.args.get("search", "")

    conn = get_db()

    if search:
        data = conn.execute(
            "SELECT * FROM events WHERE name LIKE ?",
            (f"%{search}%",)
        ).fetchall()
    else:
        data = conn.execute("SELECT * FROM events").fetchall()

    registered_events = []

    if "user_email" in session:
        rows = conn.execute(
            "SELECT event_id FROM registrations WHERE email=?",
            (session["user_email"],)
        ).fetchall()

        registered_events = [row["event_id"] for row in rows]

    conn.close()

    return render_template(
        "public_events.html",
        events=data,
        registered_events=registered_events,
        today=datetime.now().date()
    )


@app.route("/event/<int:id>")
def event_detail(id):
    conn = get_db()
    event = conn.execute("SELECT * FROM events WHERE id=?", (id,)).fetchone()
    count = conn.execute("SELECT COUNT(*) FROM registrations WHERE event_id=?", (id,)).fetchone()[0]
    conn.close()
    return render_template("public_event_detail.html", event=event, count=count)


@app.route("/register/<int:id>", methods=["POST"])
def register(id):
    if "user_email" not in session:
        flash("Login first!")
        return redirect("/login")

    try:
        conn = get_db()
        conn.execute(
            "INSERT INTO registrations VALUES (NULL, ?, ?)",
            (id, session["user_email"])
        )
        conn.commit()
        conn.close()
        flash("Registered successfully 🎉")
    except:
        flash("Already registered 🚫")

    return redirect(f"/event/{id}")


# ---------------- SIGNUP ----------------
@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        try:
            conn = get_db()

            conn.execute(
                "INSERT INTO users VALUES (NULL, ?, ?, ?)",
                (
                    request.form["name"],
                    request.form["email"].lower(),
                    generate_password_hash(request.form["password"])
                )
            )

            conn.commit()
            conn.close()

            # 🔥 AUTO LOGIN AFTER SIGNUP
            session["user_email"] = request.form["email"].lower()
            session["user_name"] = request.form["name"]

            flash("Welcome! Account created 🎉")
            return redirect("/events")

        except:
            flash("Email already exists 🚫")

    return render_template("signup.html")

# ---------------- LOGIN ----------------
@app.route("/login", methods=["GET", "POST"])
def login():

    if "user_email" in session:
        return redirect("/dashboard")

    if request.method == "POST":
        conn = get_db()
        user = conn.execute(
            "SELECT * FROM users WHERE email=?",
            (request.form["email"].lower(),)
        ).fetchone()
        conn.close()

        if user and check_password_hash(user["password"], request.form["password"]):
            session["user_email"] = user["email"]
            session["user_name"] = user["name"]
            return redirect("/dashboard")

        flash("Invalid credentials ❌")

    return render_template("user_login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


# ---------------- HISTORY ----------------
@app.route("/my-registrations")
def history():
    if "user_email" not in session:
        return redirect("/login")

    conn = get_db()
    data = conn.execute("""
        SELECT events.name, events.date, events.location
        FROM registrations
        JOIN events ON events.id = registrations.event_id
        WHERE registrations.email=?
    """, (session["user_email"],)).fetchall()
    conn.close()
    return render_template("my_registrations.html", data=data)

@app.route("/cancel/<int:id>", methods=["POST"])
def cancel_registration(id):
    if "user_email" not in session:
        return redirect("/login")

    conn = get_db()
    conn.execute(
        "DELETE FROM registrations WHERE event_id=? AND email=?",
        (id, session["user_email"])
    )
    conn.commit()
    conn.close()

    flash("Registration cancelled ❌")
    return redirect(f"/event/{id}")

@app.route("/analytics")
def analytics():

    conn = get_db()

    data = conn.execute("""
        SELECT events.name, COUNT(registrations.id) as total
        FROM events
        LEFT JOIN registrations
        ON events.id = registrations.event_id
        GROUP BY events.id
    """).fetchall()

    conn.close()

    labels = [row["name"] for row in data]
    values = [row["total"] for row in data]

    return render_template(
        "analytics.html",
        labels=labels,
        values=values
    )

@app.route("/profile", methods=["GET", "POST"])
def profile():

    if "user_email" not in session:
        return redirect("/login")

    conn = get_db()

    if request.method == "POST":

        # Update Name
        new_name = request.form.get("name")
        if new_name:
            conn.execute(
                "UPDATE users SET name=? WHERE email=?",
                (new_name, session["user_email"])
            )
            session["user_name"] = new_name

        # Change Password
        new_password = request.form.get("password")
        if new_password:
            conn.execute(
                "UPDATE users SET password=? WHERE email=?",
                (generate_password_hash(new_password),
                 session["user_email"])
            )

        # Upload Image
        file = request.files.get("image")
        if file and file.filename != "":
            filename = secure_filename(file.filename)

            filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)
            file.save(filepath)

            conn.execute(
                "UPDATE users SET image=? WHERE email=?",
                (filename, session["user_email"])
            )

        conn.commit()
        flash("Profile updated successfully ✅")

    # 🔥 FETCH USER AFTER UPDATE
    user = conn.execute(
        "SELECT * FROM users WHERE email=?",
        (session["user_email"],)
    ).fetchone()

    total_regs = conn.execute(
        "SELECT COUNT(*) FROM registrations WHERE email=?",
        (session["user_email"],)
    ).fetchone()[0]

    conn.close()

    return render_template(
        "profile.html",
        user=user,
        total_regs=total_regs
    )

@app.route("/dashboard")
def dashboard():

    if "user_email" not in session:
        return redirect("/login")

    conn = get_db()

    total_regs = conn.execute(
        "SELECT COUNT(*) FROM registrations WHERE email=?",
        (session["user_email"],)
    ).fetchone()[0]

    upcoming = conn.execute("""
        SELECT events.*
        FROM registrations
        JOIN events ON events.id = registrations.event_id
        WHERE registrations.email=?
        ORDER BY events.date ASC
        LIMIT 3
    """, (session["user_email"],)).fetchall()

    conn.close()

    return render_template(
        "dashboard.html",
        total_regs=total_regs,
        upcoming=upcoming,
        is_new_user=(total_regs == 0)
    )

if __name__ == "__main__":
    app.run(debug=True)
