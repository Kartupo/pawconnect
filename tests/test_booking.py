"""Integration tests for the Booking and BookingPet workflows (FR-10, FR-11, FR-12, FR-16, NFR-04, NFR-05).

Run against the live MySQL 8.4 database configured via .env:
    python -m pytest -v tests/test_booking.py

Every test works on its own temporary accounts, which are removed afterwards, so the imported
Rover dataset is left intact.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from threading import Barrier, Thread
import uuid

import pytest
from werkzeug.security import generate_password_hash

from pawconnect import create_app
from pawconnect.blueprints.owner_bookings import upcoming_slots
from pawconnect.bookings import billable_units, calculate_total
from pawconnect.db import get_db_connection
from pawconnect.local_time import to_local

PASSWORD = "TestPassword302!"


def at(days, hours=0):
    """Noon UTC, some days from today, as stored in the database."""
    noon = datetime.now(timezone.utc).replace(hour=12, minute=0, second=0, microsecond=0, tzinfo=None)
    return noon + timedelta(days=days, hours=hours)


def local_input(value):
    return to_local(value).strftime("%Y-%m-%dT%H:%M")


class World:
    """Two owners and two sitters; each sitter has a 50.00 per day service and one slot (days 5 to 15)."""

    def __init__(self, conn):
        self.conn = conn
        self.ids = {}
        self.emails = {}

    def run(self, sql, params=()):
        with self.conn.cursor(dictionary=True) as cur:
            cur.execute(sql, params)
            rows = cur.fetchall() if cur.with_rows else []
            last_id = cur.lastrowid
        self.conn.commit()
        return rows if rows or not last_id else last_id

    def build(self):
        tag = uuid.uuid4().hex[:10]
        password_hash = generate_password_hash(PASSWORD)
        for key, role in [("owner", "owner"), ("owner2", "owner"), ("sitter", "sitter"), ("sitter2", "sitter")]:
            self.emails[key] = f"{key}-{tag}@test.local"
            self.ids[key] = self.run(
                "INSERT INTO `User` (first_name, last_name, email, password_hash, role) VALUES (%s, %s, %s, %s, %s)",
                (key.title(), tag, self.emails[key], password_hash, role),
            )
        for key, owner in [("rex", "owner"), ("luna", "owner"), ("milo", "owner"), ("other_pet", "owner2")]:
            self.ids[key] = self.run("INSERT INTO Pet (owner_id, name) VALUES (%s, %s)", (self.ids[owner], key.title()))
        category = self.run("SELECT category_id FROM ServiceCategory WHERE is_active = TRUE ORDER BY category_id LIMIT 1")
        for key in ("sitter", "sitter2"):
            self.run(
                "INSERT INTO SitterProfile (user_id, city, district) VALUES (%s, 'İstanbul', 'Kadıköy')",
                (self.ids[key],),
            )
            self.ids[f"{key}_service"] = self.run(
                "INSERT INTO SitterService (sitter_id, category_id, price, price_unit, max_pets) "
                "VALUES (%s, %s, 50.00, 'per_day', 2)",
                (self.ids[key], category[0]["category_id"]),
            )
            self.run(
                "INSERT INTO Availability (sitter_id, start_at, end_at) VALUES (%s, %s, %s)",
                (self.ids[key], at(5), at(15)),
            )

    def booking(self, status="pending", start=6, end=8, sitter="sitter", owner="owner", pets=("rex",)):
        booking_id = self.run(
            "INSERT INTO Booking (owner_id, service_id, start_at, end_at, total_price, status) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (self.ids[owner], self.ids[f"{sitter}_service"], at(start), at(end), 100 * len(pets), status),
        )
        for pet in pets:
            self.run("INSERT INTO BookingPet (booking_id, pet_id) VALUES (%s, %s)", (booking_id, self.ids[pet]))
        return booking_id

    def state(self, booking_id):
        """(booking status, payment status or None)"""
        row = self.run(
            "SELECT b.status, p.status AS payment FROM Booking b "
            "LEFT JOIN Payment p ON p.booking_id = b.booking_id WHERE b.booking_id = %s",
            (booking_id,),
        )[0]
        return row["status"], row["payment"]

    def pets(self, booking_id):
        return {r["pet_id"] for r in self.run("SELECT pet_id FROM BookingPet WHERE booking_id = %s", (booking_id,))}

    def count(self):
        return self.run("SELECT COUNT(*) AS n FROM Booking WHERE owner_id = %s", (self.ids["owner"],))[0]["n"]

    def remove(self):
        self.conn.rollback()
        for key in ("owner", "owner2"):
            if key in self.ids:
                self.run("DELETE FROM Booking WHERE owner_id = %s", (self.ids[key],))
        for key in ("owner", "owner2", "sitter", "sitter2"):
            if key in self.ids:
                self.run("DELETE FROM `User` WHERE user_id = %s", (self.ids[key],))


@pytest.fixture(scope="module")
def app():
    return create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})


@pytest.fixture
def world():
    conn = get_db_connection()
    w = World(conn)
    try:
        w.build()
        yield w
    finally:
        w.remove()
        conn.close()


@pytest.fixture
def login(app, world):
    def _login(key):
        client = app.test_client()
        resp = client.post("/login", data={"email": world.emails[key], "password": PASSWORD})
        assert resp.status_code == 302
        return client

    return _login


def request_form(world, start=6, end=8, pets=("rex",), **extra):
    return {
        "service_id": world.ids["sitter_service"],
        "start_at": local_input(at(start)),
        "end_at": local_input(at(end)),
        "pet_ids": [world.ids[p] for p in pets],
        **extra,
    }


# ---------- Price ----------


def test_total_price_is_price_times_started_units_times_pets():
    assert billable_units("per_night", at(0), at(10)) == 10
    assert billable_units("per_day", at(0), at(1, 1)) == 2
    assert billable_units("per_hour", at(0), at(0, 3)) == 3
    assert calculate_total("34.00", "per_night", at(0), at(10), 1) == Decimal("340.00")
    assert calculate_total("50.00", "per_day", at(0), at(2), 2) == Decimal("200.00")


# ---------- Create (FR-10, FR-11) ----------


def test_create_saves_booking_and_pets_together(login, world):
    resp = login("owner").post(
        "/owner/bookings/new", data=request_form(world, pets=("rex", "luna"), special_instructions="Two walks a day.")
    )
    assert resp.status_code == 302
    booking_id = int(resp.headers["Location"].rsplit("/", 1)[1])
    row = world.run("SELECT * FROM Booking WHERE booking_id = %s", (booking_id,))[0]
    assert (row["status"], row["total_price"]) == ("pending", Decimal("200.00"))
    assert (row["start_at"], row["end_at"]) == (at(6), at(8))
    assert row["special_instructions"] == "Two walks a day."
    assert world.pets(booking_id) == {world.ids["rex"], world.ids["luna"]}


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"pets": ()}, "Choose at least one pet."),
        ({"pets": ("rex", "luna", "milo")}, "at most 2 pets"),
        ({"pets": ("other_pet",)}, "Choose pets from your list."),
        ({"start": -2, "end": 6}, "The start must be in the future."),
        ({"start": 8, "end": 6}, "The end must be after the start."),
        ({"start": 14, "end": 17}, "available for this whole time"),
    ],
)
def test_invalid_requests_save_nothing(login, world, changes, message):
    resp = login("owner").post("/owner/bookings/new", data=request_form(world, **changes))
    assert resp.status_code == 422
    assert message in resp.get_data(as_text=True)
    assert world.count() == 0


def test_create_refused_when_sitter_or_pet_is_already_booked(login, world):
    world.booking("accepted", owner="owner2", pets=("other_pet",))
    owner = login("owner")
    assert "already booked from" in owner.post("/owner/bookings/new", data=request_form(world)).get_data(as_text=True)

    world.booking("accepted", start=10, end=12, sitter="sitter2")
    resp = owner.post("/owner/bookings/new", data=request_form(world, start=11, end=13))
    assert "already has accepted booking" in resp.get_data(as_text=True)
    assert world.count() == 1


# ---------- Read and access control (NFR-05) ----------


def test_only_the_owner_and_the_sitter_can_open_a_booking(login, world):
    booking_id = world.booking()
    owner, sitter = login("owner"), login("sitter")
    assert f"/owner/bookings/{booking_id}" in owner.get("/owner/bookings").get_data(as_text=True)
    assert owner.get(f"/owner/bookings/{booking_id}").status_code == 200
    assert sitter.get(f"/sitter/requests/{booking_id}").status_code == 200

    assert login("owner2").get(f"/owner/bookings/{booking_id}").status_code == 404
    assert login("owner2").post(f"/owner/bookings/{booking_id}/cancel").status_code == 404
    assert login("sitter2").post(f"/sitter/requests/{booking_id}/accept").status_code == 404
    assert owner.post(f"/sitter/requests/{booking_id}/accept").status_code == 403
    assert world.state(booking_id) == ("pending", None)


# ---------- Update ----------


def test_edit_replaces_pets_and_total_while_pending(login, world):
    booking_id = world.booking(pets=("rex",))
    owner = login("owner")
    form = {"pet_ids": [world.ids["luna"], world.ids["milo"]], "special_instructions": "New note"}
    assert owner.post(f"/owner/bookings/{booking_id}/edit", data=form).status_code == 302
    row = world.run("SELECT total_price, special_instructions FROM Booking WHERE booking_id = %s", (booking_id,))[0]
    assert (row["total_price"], row["special_instructions"]) == (Decimal("200.00"), "New note")
    assert world.pets(booking_id) == {world.ids["luna"], world.ids["milo"]}

    login("sitter").post(f"/sitter/requests/{booking_id}/reject")
    owner.post(f"/owner/bookings/{booking_id}/edit", data={"pet_ids": [world.ids["rex"]]})
    assert world.pets(booking_id) == {world.ids["luna"], world.ids["milo"]}


def test_accept_then_cancel_keeps_payment_in_step(login, world):
    booking_id = world.booking()
    login("sitter").post(f"/sitter/requests/{booking_id}/accept")
    assert world.state(booking_id) == ("accepted", "Pending")
    login("owner").post(f"/owner/bookings/{booking_id}/cancel")
    assert world.state(booking_id) == ("cancelled", "Cancelled")


def test_q05_refuses_overlap_but_allows_back_to_back(login, world):
    world.booking("accepted", start=6, end=8, owner="owner2", pets=("other_pet",))
    overlapping, adjacent = world.booking(start=7, end=9), world.booking(start=8, end=10)
    sitter = login("sitter")
    resp = sitter.post(f"/sitter/requests/{overlapping}/accept", follow_redirects=True)
    assert "You already accepted booking" in resp.get_data(as_text=True)
    assert world.state(overlapping) == ("pending", None)
    sitter.post(f"/sitter/requests/{adjacent}/accept")
    assert world.state(adjacent) == ("accepted", "Pending")


def test_q03_upcoming_slots_hide_slots_with_an_accepted_booking(app, world):
    """Q-03 (FR-09): the owner's slot list leaves out slots that overlap an accepted booking."""
    later = world.run(
        "INSERT INTO Availability (sitter_id, start_at, end_at) VALUES (%s, %s, %s)",
        (world.ids["sitter"], at(20), at(25)),
    )

    def slot_ids():
        with app.app_context():
            return [s["availability_id"] for s in upcoming_slots(world.ids["sitter"])]

    first = slot_ids()[0]
    assert slot_ids() == [first, later]

    # Pending, rejected and back-to-back bookings, or another sitter's accepted one, hide nothing.
    world.booking("pending", start=6, end=8)
    world.booking("rejected", start=9, end=10)
    world.booking("accepted", start=3, end=5)
    world.booking("accepted", start=6, end=8, sitter="sitter2", owner="owner2", pets=("other_pet",))
    assert slot_ids() == [first, later]

    # One accepted day inside the 10-day slot hides the whole slot, as Q-03 does.
    world.booking("accepted", start=11, end=12, owner="owner2", pets=("other_pet",))
    assert slot_ids() == [later]


def test_closed_bookings_cannot_change_status(login, world):
    rejected, future = world.booking("rejected"), world.booking("accepted", start=9, end=10)
    started = world.booking("accepted", start=-2, end=2, pets=("luna",))
    sitter, owner = login("sitter"), login("owner")
    sitter.post(f"/sitter/requests/{rejected}/accept")
    sitter.post(f"/sitter/requests/{future}/complete")
    owner.post(f"/owner/bookings/{started}/cancel")
    assert world.state(rejected)[0] == "rejected"
    assert world.state(future)[0] == "accepted"
    assert world.state(started)[0] == "accepted"


# ---------- Concurrency (NFR-04) ----------


def test_two_overlapping_accepts_at_the_same_moment(login, world):
    first = world.booking(start=6, end=8)
    second = world.booking(start=7, end=9, owner="owner2", pets=("other_pet",))
    clients = [login("sitter"), login("sitter")]
    barrier = Barrier(2)

    def accept(client, booking_id):
        barrier.wait()
        client.post(f"/sitter/requests/{booking_id}/accept")

    threads = [Thread(target=accept, args=pair) for pair in zip(clients, (first, second))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted([world.state(first), world.state(second)], key=str) == [("accepted", "Pending"), ("pending", None)]


def test_same_pet_is_not_accepted_by_two_sitters_at_the_same_moment(login, world):
    """sitter2 accepts Rex's other booking while sitter's accept is waiting for the lock on Rex."""
    mine, theirs = world.booking(start=6, end=8), world.booking(start=7, end=9, sitter="sitter2")
    client = login("sitter")
    thread = Thread(target=lambda: client.post(f"/sitter/requests/{mine}/accept"))
    with world.conn.cursor() as cur:
        cur.execute("SELECT pet_id FROM Pet WHERE pet_id = %s FOR UPDATE", (world.ids["rex"],))
        cur.fetchall()
        thread.start()
        thread.join(timeout=2)
        assert thread.is_alive(), "the accept should wait for the pet lock"
        cur.execute("UPDATE Booking SET status = 'accepted' WHERE booking_id = %s", (theirs,))
    world.conn.commit()
    thread.join()
    assert world.state(theirs)[0] == "accepted"
    assert world.state(mine) == ("pending", None)
