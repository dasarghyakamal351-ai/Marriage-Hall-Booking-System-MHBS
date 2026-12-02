"""
Marriage Hall Booking System (MHBS) - ESC501 Mini Project prototype
Back-end: Flask + SQLite   |   Front-end: Jinja2 templates + vanilla JS

Pricing rules
  * Hall rent      : base rent for Morning / Evening, 1.5 x base rent for Full-Day
  * Catering cost  : guests x per-plate rate of the chosen package
  * Decor charge   : fixed charge of the chosen decor option
  * Total          : hall rent + catering + decor
  * Advance        : 30% of total, balance due = total - advance

Double-booking rules (only Confirmed bookings block a slot)
  * Same hall + same date + same session  -> blocked
  * Full-Day conflicts with Morning and Evening on that hall/date (and vice versa)
"""
import os
import re
import sqlite3
from datetime import date, datetime

from flask import (Flask, flash, g, jsonify, redirect, render_template,
                   request, url_for)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "mhbs-dev-secret-key")

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mhbs.db")

SESSIONS = ["Morning", "Evening", "Full-Day"]
FULL_DAY_MULTIPLIER = 1.5
ADVANCE_RATE = 0.30
DECOR_OPTIONS = {
    "None": 0,
    "Floral Basic": 15000,
    "Premium Mandap": 40000,
    "Royal Heritage": 80000,
}
PHONE_RE = re.compile(r"^[6-9]\d{9}$")


# --------------------------------------------------------------------------
# Database helpers
# --------------------------------------------------------------------------
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH, isolation_level=None)  # manual transactions
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS halls (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    locality    TEXT NOT NULL,
    capacity    INTEGER NOT NULL CHECK (capacity > 0),
    base_rent   INTEGER NOT NULL CHECK (base_rent > 0),
    description TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS packages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL UNIQUE,
    price_per_plate INTEGER NOT NULL CHECK (price_per_plate > 0),
    description     TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS bookings (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    hall_id       INTEGER NOT NULL REFERENCES halls(id),
    package_id    INTEGER NOT NULL REFERENCES packages(id),
    customer_name TEXT NOT NULL,
    phone         TEXT NOT NULL,
    event_date    TEXT NOT NULL,
    session       TEXT NOT NULL,
    guests        INTEGER NOT NULL,
    decor         TEXT NOT NULL,
    hall_rent     INTEGER NOT NULL,
    catering_cost INTEGER NOT NULL,
    decor_charge  INTEGER NOT NULL,
    total         INTEGER NOT NULL,
    advance       INTEGER NOT NULL,
    balance       INTEGER NOT NULL,
    status        TEXT NOT NULL DEFAULT 'Confirmed',
    created_at    TEXT NOT NULL
);
"""


def init_db():
    db = sqlite3.connect(DB_PATH, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)

    if db.execute("SELECT COUNT(*) FROM halls").fetchone()[0] == 0:
        db.executemany(
            "INSERT INTO halls (name, locality, capacity, base_rent, description) VALUES (?,?,?,?,?)",
            [
                ("Rajbari Heritage Banquet", "Salt Lake", 400, 120000,
                 "Restored zamindar-style hall with chandeliers, a marble courtyard and a separate bride's suite."),
                ("Ganga View Royal Mandap", "Howrah", 600, 180000,
                 "Open-air mandap on the riverfront with a covered banquet floor for rain-proof receptions."),
                ("Shubho Bibaho Palace", "New Town", 800, 250000,
                 "Large air-conditioned palace hall with stage, valet parking and in-house kitchen."),
                ("Lotus Pavilion & Lawn", "Behala", 300, 90000,
                 "Garden lawn and small pavilion, suited to intimate ceremonies and engagement functions."),
            ],
        )
    if db.execute("SELECT COUNT(*) FROM packages").fetchone()[0] == 0:
        db.executemany(
            "INSERT INTO packages (name, price_per_plate, description) VALUES (?,?,?)",
            [
                ("Classic Vegetarian", 650, "Seven-course Bengali vegetarian thali with sweets."),
                ("Bengali Wedding Feast", 950, "Fish, mutton and vegetarian courses with mishti doi and rosogolla."),
                ("Royal Multi-Cuisine", 1400, "Bengali, North Indian and Continental live counters with dessert bar."),
            ],
        )
    if db.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 0:
        seeds = [
            (1, 2, "Ananya Sen", "9830012345", "2026-12-18", "Evening", 350, "Premium Mandap"),
            (2, 3, "Rahul Banerjee", "9831098765", "2027-01-22", "Full-Day", 450, "Royal Heritage"),
            (3, 1, "Sneha Ghosh", "9433011223", "2027-02-06", "Morning", 500, "Floral Basic"),
            (4, 1, "Debashis Roy", "9051122334", "2026-12-20", "Evening", 200, "None"),
        ]
        for hall_id, pkg_id, name, phone, d, sess, guests, decor in seeds:
            hall = db.execute("SELECT * FROM halls WHERE id=?", (hall_id,)).fetchone()
            pkg = db.execute("SELECT * FROM packages WHERE id=?", (pkg_id,)).fetchone()
            q = compute_quote(hall["base_rent"], sess, guests, pkg["price_per_plate"], decor)
            db.execute(
                """INSERT INTO bookings (hall_id, package_id, customer_name, phone, event_date, session,
                   guests, decor, hall_rent, catering_cost, decor_charge, total, advance, balance,
                   status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (hall_id, pkg_id, name, phone, d, sess, guests, decor, q["hall_rent"],
                 q["catering"], q["decor"], q["total"], q["advance"], q["balance"],
                 "Confirmed", datetime.now().isoformat(timespec="seconds")),
            )
    db.close()


# --------------------------------------------------------------------------
# Business logic
# --------------------------------------------------------------------------
def compute_quote(base_rent, session, guests, price_per_plate, decor_key):
    """Return the full price breakdown for a booking."""
    multiplier = FULL_DAY_MULTIPLIER if session == "Full-Day" else 1.0
    hall_rent = round(base_rent * multiplier)
    catering = round(guests * price_per_plate)
    decor = DECOR_OPTIONS.get(decor_key, 0)
    total = hall_rent + catering + decor
    advance = round(total * ADVANCE_RATE)
    return {
        "hall_rent": hall_rent,
        "catering": catering,
        "decor": decor,
        "total": total,
        "advance": advance,
        "balance": total - advance,
    }


def is_available(db, hall_id, event_date, session):
    """A slot is free unless a Confirmed booking overlaps it."""
    blocking = SESSIONS if session == "Full-Day" else [session, "Full-Day"]
    marks = ",".join("?" * len(blocking))
    row = db.execute(
        f"""SELECT COUNT(*) FROM bookings
            WHERE hall_id=? AND event_date=? AND status='Confirmed' AND session IN ({marks})""",
        (hall_id, event_date, *blocking),
    ).fetchone()
    return row[0] == 0


def parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def parse_int(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def validate_booking(db, hall, form):
    """Validate booking input. Returns (errors, cleaned_values)."""
    errors = []
    name = (form.get("customer_name") or "").strip()
    phone = (form.get("phone") or "").strip()
    event_date = (form.get("event_date") or "").strip()
    session = (form.get("session") or "").strip()
    package_id = parse_int(form.get("package_id"))
    decor = (form.get("decor") or "None").strip()
    guests = parse_int(form.get("guests"))

    if not name:
        errors.append("Enter the customer name.")
    if not PHONE_RE.match(phone):
        errors.append("Enter a valid 10-digit mobile number (starting with 6-9).")

    d = parse_date(event_date)
    if d is None:
        errors.append("Choose the event date.")
    elif d < date.today():
        errors.append("The event date cannot be in the past.")

    if session not in SESSIONS:
        errors.append("Choose a session: Morning, Evening or Full-Day.")

    if guests is None or guests < 1:
        errors.append("Guest count must be at least 1.")
    elif guests > hall["capacity"]:
        errors.append(f"{hall['name']} holds up to {hall['capacity']} guests. Reduce the guest count or choose a larger hall.")

    package = None
    if package_id is not None:
        package = db.execute("SELECT * FROM packages WHERE id=?", (package_id,)).fetchone()
    if package is None:
        errors.append("Choose a catering package.")

    if decor not in DECOR_OPTIONS:
        errors.append("Choose a valid decor option.")

    cleaned = dict(name=name, phone=phone, event_date=event_date, session=session,
                   guests=guests, package=package, decor=decor)
    return errors, cleaned


# --------------------------------------------------------------------------
# Template filters
# --------------------------------------------------------------------------
@app.template_filter("inr")
def inr(value):
    n = round(float(value or 0))
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        s = f"{head},{tail}"
    return ("-" if n < 0 else "") + "₹" + s


@app.template_filter("fdate")
def fdate(value):
    d = parse_date(value)
    return d.strftime("%d %b %Y") if d else value


# --------------------------------------------------------------------------
# Public pages: search & availability
# --------------------------------------------------------------------------
@app.route("/")
def index():
    db = get_db()
    locality = (request.args.get("locality") or "").strip()
    guests_raw = (request.args.get("guests") or "").strip()
    event_date = (request.args.get("event_date") or "").strip()
    session = (request.args.get("session") or "").strip()

    notice = None
    guests = None
    if guests_raw:
        guests = parse_int(guests_raw)
        if guests is None or guests < 1:
            notice = "Guest count must be a whole number of at least 1."
            guests = None

    d = None
    if event_date:
        d = parse_date(event_date)
        if d is None:
            notice = "Enter a valid event date."
        elif d < date.today():
            notice = "That date has already passed. Choose today or a later date."
            d = None
    if session and session not in SESSIONS:
        session = ""

    sql, params = "SELECT * FROM halls WHERE 1=1", []
    if locality:
        sql += " AND locality = ?"
        params.append(locality)
    if guests:
        sql += " AND capacity >= ?"
        params.append(guests)
    sql += " ORDER BY name"
    halls = [dict(h) for h in db.execute(sql, params).fetchall()]

    checking = bool(d and session)
    for h in halls:
        h["available"] = is_available(db, h["id"], event_date, session) if checking else None

    message = None
    if notice:
        message = notice
    elif checking:
        free = sum(1 for h in halls if h["available"])
        label = f"{fdate(event_date)}, {session} session"
        if not halls:
            message = "No halls match these filters."
        elif free == 0:
            message = f"All {len(halls)} matching halls are booked for {label}. Try another session or date."
        else:
            message = f"{free} of {len(halls)} matching halls are free for {label}."
    elif d and not session:
        message = "Choose a session to see which halls are free on that date."
    elif not halls:
        message = "No halls match these filters."

    ctx = dict(halls=halls, message=message, notice=bool(notice),
               event_date=event_date if d else "", session=session)
    if request.args.get("partial"):
        return render_template("_halls.html", **ctx)

    localities = [r[0] for r in db.execute("SELECT DISTINCT locality FROM halls ORDER BY locality")]
    return render_template("index.html", localities=localities, sessions=SESSIONS,
                           today=date.today().isoformat(),
                           f_locality=locality, f_guests=guests_raw,
                           f_date=event_date, f_session=session, **ctx)


@app.route("/api/availability")
def api_availability():
    db = get_db()
    hall_id = parse_int(request.args.get("hall_id"))
    event_date = request.args.get("event_date", "")
    session = request.args.get("session", "")
    d = parse_date(event_date)
    hall = db.execute("SELECT * FROM halls WHERE id=?", (hall_id,)).fetchone() if hall_id else None
    if hall is None or d is None or session not in SESSIONS:
        return jsonify(available=None, message="Choose a date and session to check availability.")
    if d < date.today():
        return jsonify(available=False, message="That date has already passed.")
    free = is_available(db, hall["id"], event_date, session)
    msg = (f"{hall['name']} is free for {fdate(event_date)}, {session} session."
           if free else
           f"{hall['name']} is already booked for {fdate(event_date)}, {session} session. Pick another session or date.")
    return jsonify(available=free, message=msg)


@app.route("/api/quote")
def api_quote():
    db = get_db()
    hall = db.execute("SELECT * FROM halls WHERE id=?", (parse_int(request.args.get("hall_id")),)).fetchone()
    pkg = db.execute("SELECT * FROM packages WHERE id=?", (parse_int(request.args.get("package_id")),)).fetchone()
    guests = parse_int(request.args.get("guests"))
    session = request.args.get("session", "")
    decor = request.args.get("decor", "None")
    if not hall or not pkg or not guests or guests < 1 or session not in SESSIONS or decor not in DECOR_OPTIONS:
        return jsonify(ok=False)
    q = compute_quote(hall["base_rent"], session, guests, pkg["price_per_plate"], decor)
    q["ok"] = True
    q["rate"] = pkg["price_per_plate"]
    q["multiplier"] = FULL_DAY_MULTIPLIER if session == "Full-Day" else 1
    return jsonify(q)


# --------------------------------------------------------------------------
# Booking
# --------------------------------------------------------------------------
@app.route("/book/<int:hall_id>", methods=["GET", "POST"])
def book(hall_id):
    db = get_db()
    hall = db.execute("SELECT * FROM halls WHERE id=?", (hall_id,)).fetchone()
    if hall is None:
        flash("That hall does not exist.", "error")
        return redirect(url_for("index"))
    packages = db.execute("SELECT * FROM packages ORDER BY price_per_plate").fetchall()

    def render(values, errors=None, status=200):
        return render_template("book.html", hall=hall, packages=packages, sessions=SESSIONS,
                               decor_options=DECOR_OPTIONS, today=date.today().isoformat(),
                               v=values, errors=errors or [], multiplier=FULL_DAY_MULTIPLIER,
                               advance_pct=int(ADVANCE_RATE * 100)), status

    if request.method == "GET":
        return render({"event_date": request.args.get("event_date", ""),
                       "session": request.args.get("session", ""),
                       "decor": "None"})

    errors, c = validate_booking(db, hall, request.form)
    values = request.form.to_dict()
    if errors:
        return render(values, errors, 400)

    # Check and insert inside one write transaction so two requests cannot both take a slot.
    db.execute("BEGIN IMMEDIATE")
    try:
        if not is_available(db, hall["id"], c["event_date"], c["session"]):
            db.execute("ROLLBACK")
            return render(values, [
                f"{hall['name']} is already booked on {fdate(c['event_date'])} and the {c['session']} session overlaps "
                "an existing booking. Choose another session, date or hall."], 409)
        q = compute_quote(hall["base_rent"], c["session"], c["guests"],
                          c["package"]["price_per_plate"], c["decor"])
        db.execute(
            """INSERT INTO bookings (hall_id, package_id, customer_name, phone, event_date, session,
               guests, decor, hall_rent, catering_cost, decor_charge, total, advance, balance,
               status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (hall["id"], c["package"]["id"], c["name"], c["phone"], c["event_date"], c["session"],
             c["guests"], c["decor"], q["hall_rent"], q["catering"], q["decor"], q["total"],
             q["advance"], q["balance"], "Confirmed", datetime.now().isoformat(timespec="seconds")),
        )
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise

    flash(f"Booking confirmed for {hall['name']} on {fdate(c['event_date'])} ({c['session']}). "
          f"Advance due: {inr(q['advance'])}.", "success")
    return redirect(url_for("bookings"))


@app.route("/bookings")
def bookings():
    db = get_db()
    rows = db.execute(
        """SELECT b.*, h.name AS hall_name, h.locality, p.name AS package_name
           FROM bookings b JOIN halls h ON h.id=b.hall_id JOIN packages p ON p.id=b.package_id
           ORDER BY b.event_date, b.id"""
    ).fetchall()
    return render_template("bookings.html", bookings=rows)


@app.route("/bookings/<int:booking_id>/cancel", methods=["POST"])
def cancel_booking(booking_id):
    db = get_db()
    cur = db.execute("UPDATE bookings SET status='Cancelled' WHERE id=? AND status='Confirmed'", (booking_id,))
    if cur.rowcount:
        flash(f"Booking #{booking_id} cancelled. The hall slot is available again.", "success")
    else:
        flash(f"Booking #{booking_id} is already cancelled or does not exist.", "error")
    return redirect(url_for("bookings"))


# --------------------------------------------------------------------------
# Admin
# --------------------------------------------------------------------------
@app.route("/admin")
def admin():
    db = get_db()
    stats = db.execute(
        """SELECT COUNT(*) AS total_bookings,
                  SUM(status='Confirmed') AS confirmed,
                  SUM(status='Cancelled') AS cancelled,
                  COALESCE(SUM(CASE WHEN status='Confirmed' THEN total END),0)   AS revenue,
                  COALESCE(SUM(CASE WHEN status='Confirmed' THEN advance END),0) AS advance
           FROM bookings"""
    ).fetchone()
    halls = db.execute(
        """SELECT h.*, (SELECT COUNT(*) FROM bookings b WHERE b.hall_id=h.id AND b.status='Confirmed') AS confirmed
           FROM halls h ORDER BY h.name"""
    ).fetchall()
    return render_template("admin.html", stats=stats, halls=halls, v={}, errors=[])


@app.route("/admin/halls", methods=["POST"])
def add_hall():
    db = get_db()
    name = (request.form.get("name") or "").strip()
    locality = (request.form.get("locality") or "").strip()
    capacity = parse_int(request.form.get("capacity"))
    base_rent = parse_int(request.form.get("base_rent"))
    description = (request.form.get("description") or "").strip()

    errors = []
    if not name:
        errors.append("Enter the hall name.")
    if not locality:
        errors.append("Enter the locality.")
    if capacity is None or capacity < 1:
        errors.append("Capacity must be a whole number greater than 0.")
    if base_rent is None or base_rent < 1:
        errors.append("Base rent must be a whole number greater than 0.")
    if name and db.execute("SELECT 1 FROM halls WHERE LOWER(name)=LOWER(?)", (name,)).fetchone():
        errors.append("A hall with this name already exists.")

    if errors:
        stats = db.execute(
            """SELECT COUNT(*) AS total_bookings, SUM(status='Confirmed') AS confirmed,
                      SUM(status='Cancelled') AS cancelled,
                      COALESCE(SUM(CASE WHEN status='Confirmed' THEN total END),0) AS revenue,
                      COALESCE(SUM(CASE WHEN status='Confirmed' THEN advance END),0) AS advance
               FROM bookings""").fetchone()
        halls = db.execute(
            """SELECT h.*, (SELECT COUNT(*) FROM bookings b WHERE b.hall_id=h.id AND b.status='Confirmed') AS confirmed
               FROM halls h ORDER BY h.name""").fetchall()
        return render_template("admin.html", stats=stats, halls=halls,
                               v=request.form.to_dict(), errors=errors), 400

    db.execute("INSERT INTO halls (name, locality, capacity, base_rent, description) VALUES (?,?,?,?,?)",
               (name, locality, capacity, base_rent, description))
    flash(f"{name} added. It is now listed for search and booking.", "success")
    return redirect(url_for("admin"))


@app.errorhandler(404)
def not_found(_e):
    return render_template("404.html"), 404


init_db()

if __name__ == "__main__":
    app.run(debug=True, port=5000)
