# Marriage Hall Booking System (MHBS)

Mini-project prototype for **ESC501**. A web application for searching marriage halls, checking availability by date and session, booking with automatic pricing, cancelling bookings, and managing halls from an admin dashboard.

**Stack:** Python 3, Flask (back-end), SQLite (database), Jinja2 templates with vanilla JavaScript (front-end).

## Features

| Area | What it does |
|---|---|
| Search and availability (`/`) | Filter by locality, minimum guests, event date and session (Morning, Evening, Full-Day). Results and the availability message update live as filters change. |
| Double-booking prevention | The same hall, date and session cannot be booked twice. Full-Day overlaps Morning and Evening. Checked in a locked database transaction. |
| Booking (`/book/<id>`) | Customer details, guests (capped at hall capacity), catering package and decor. Live price summary and live availability check. |
| Pricing | Hall rent (1.5x for Full-Day) + guests x per-plate rate + decor. Advance is 30% of the total; balance due is the remainder. |
| Bookings (`/bookings`) | Lists every booking with total, advance and balance. "Cancel and release" frees the slot again. |
| Admin (`/admin`) | KPI cards (total bookings, confirmed events, revenue, advance, cancelled) and a form to add new halls. Cancelled bookings are excluded from revenue and advance. |

Login and registration are intentionally out of scope for this prototype.

## Run locally (macOS / Linux)

```bash
cd MHBS_Prototype
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 app.py
```

Open http://127.0.0.1:5000

On Windows use `.venv\Scripts\activate` instead of `source .venv/bin/activate`.

On first start the app creates `mhbs.db` and seeds four halls (Rajbari Heritage Banquet, Ganga View Royal Mandap, Shubho Bibaho Palace, Lotus Pavilion & Lawn), three catering packages and four sample bookings. Delete `mhbs.db` to reset the data.

## Quick demo script

1. Search: locality **Salt Lake**, guests **300**.
2. Double booking: date **2026-12-18**, session **Evening**. Rajbari Heritage Banquet shows as Booked. Try booking it for Evening or Full-Day and the system blocks it.
3. Valid booking: pick a free date, choose **Full-Day**, 300 guests, a package and decor. Check the summary: 1.5x hall rent + catering + decor, with 30% advance.
4. `/bookings`: confirm the new booking, then **Cancel and release** and search again to see the slot free.
5. `/admin`: check the KPI cards and add a new hall.

## Project structure

```
MHBS_Prototype/
  app.py              Flask routes, business rules, database setup and seed data
  requirements.txt
  .gitignore
  README.md
  templates/
    base.html         Layout, styles, navigation
    index.html        Search page
    _halls.html       Hall cards and availability banner (reused for live updates)
    book.html         Booking form with live price summary
    bookings.html     Bookings list and cancellation
    admin.html        Dashboard and add-hall form
    404.html
```
