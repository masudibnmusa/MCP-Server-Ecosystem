import sqlite3
from contextlib import closing

from icalendar import Calendar

from data import seed


def test_seeding_preserves_existing_database_and_calendar(tmp_path, monkeypatch):
    db_path = tmp_path / "demo.sqlite"
    calendar_path = tmp_path / "demo.ics"
    monkeypatch.setattr(seed, "DB", db_path)
    monkeypatch.setattr(seed, "ICS", calendar_path)

    seed.seed_demo()
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("INSERT INTO customers (name) VALUES ('Added customer')")
    calendar = Calendar.from_ical(calendar_path.read_bytes())
    calendar.add("X-OWNER", "Added owner")
    updated_calendar = calendar.to_ical()
    calendar_path.write_bytes(updated_calendar)

    seed.seed_demo()
    assert calendar_path.read_bytes() == updated_calendar
    with closing(sqlite3.connect(db_path)) as db:
        assert db.execute("SELECT name FROM customers WHERE name = 'Added customer'").fetchone()

    calendar_path.unlink()
    seed.seed_demo()
    assert Calendar.from_ical(calendar_path.read_bytes())
