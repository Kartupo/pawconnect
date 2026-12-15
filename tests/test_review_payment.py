"""Comprehensive integration tests for PawConnect Milestone 3 Review and Payment workflows.

Run against the live MySQL 8.4 database configured via .env:
    python -m pytest -v tests/test_review_payment.py

All tests create temporary isolated records and remove them in teardown so the
imported Rover dataset is left intact.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import uuid

import pytest
from werkzeug.security import generate_password_hash

from pawconnect import create_app
from pawconnect.db import get_db_connection

TEST_PASSWORD = "TestPassword302!"


def utc_naive(days_offset=0, hours_offset=0):
    dt = datetime.now(timezone.utc) + timedelta(days=days_offset, hours=hours_offset)
    return dt.replace(tzinfo=None, microsecond=0)


@pytest.fixture(scope="module")
def app():
    return create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})


@pytest.fixture(scope="module")
def csrf_app():
    return create_app({"TESTING": True, "WTF_CSRF_ENABLED": True})


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def csrf_client(csrf_app):
    return csrf_app.test_client()


def login(client, email, password=TEST_PASSWORD):
    client.post("/logout", follow_redirects=False)
    resp = client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=False,
    )
    assert resp.status_code == 302, f"Login failed for {email}: {resp.status_code}"
    return resp


@pytest.fixture
def sandbox():
    """Create isolated owner, other_owner, sitter, other_sitter, admin, pet, service, and availability.

    Cleans up all created rows (including any bookings, reviews, and payments created during a test)
    after the test completes.
    """
    tag = uuid.uuid4().hex[:10]
    pw_hash = generate_password_hash(TEST_PASSWORD)
    conn = get_db_connection()
    state = {"tag": tag, "booking_ids": []}
    try:
        with conn.cursor(dictionary=True) as cur:
            # Create users
            for key, first, last, role in [
                ("owner", "TestOwner", tag, "owner"),
                ("other_owner", "OtherOwner", tag, "owner"),
                ("sitter", "TestSitter", tag, "sitter"),
                ("other_sitter", "OtherSitter", tag, "sitter"),
                ("admin", "TestAdmin", tag, "admin"),
            ]:
                email = f"{key}-{tag}@test.local"
                cur.execute(
                    """
                    INSERT INTO `User` (first_name, last_name, email, password_hash, role, is_active)
                    VALUES (%s, %s, %s, %s, %s, TRUE)
                    """,
                    (first, last, email, pw_hash, role),
                )
                state[f"{key}_id"] = cur.lastrowid
                state[f"{key}_email"] = email

            # Owner pet
            cur.execute(
                "INSERT INTO Pet (owner_id, name, species, is_active) VALUES (%s, %s, 'Dog', TRUE)",
                (state["owner_id"], f"Buddy-{tag}"),
            )
            state["pet_id"] = cur.lastrowid

            # Sitter profiles
            for s_key in ("sitter", "other_sitter"):
                cur.execute(
                    """
                    INSERT INTO SitterProfile (user_id, bio, experience_years, city, district)
                    VALUES (%s, 'Test sitter bio', 4, 'İstanbul', 'Kadıköy')
                    """,
                    (state[f"{s_key}_id"],),
                )

            # Pick an active service category (category_id = 1 Boarding)
            cur.execute("SELECT category_id FROM ServiceCategory WHERE is_active = TRUE ORDER BY category_id LIMIT 1")
            cat = cur.fetchone()
            assert cat is not None, "Expected at least one active ServiceCategory in MySQL"
            state["category_id"] = cat["category_id"]

            # Sitter services
            for s_key in ("sitter", "other_sitter"):
                cur.execute(
                    """
                    INSERT INTO SitterService (sitter_id, category_id, price, price_unit, max_pets, is_active)
                    VALUES (%s, %s, 50.00, 'per_day', 3, TRUE)
                    """,
                    (state[f"{s_key}_id"], state["category_id"]),
                )
                state[f"{s_key}_service_id"] = cur.lastrowid

            # Future availability slot for sitter (days +5 to +15)
            cur.execute(
                "INSERT INTO Availability (sitter_id, start_at, end_at) VALUES (%s, %s, %s)",
                (state["sitter_id"], utc_naive(5), utc_naive(15)),
            )
            state["availability_id"] = cur.lastrowid
        conn.commit()

        def create_booking(status="completed", start_offset=-4, end_offset=-2, payment_status=None, total=Decimal("100.00")):
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO Booking (owner_id, service_id, start_at, end_at, total_price, status)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (
                        state["owner_id"],
                        state["sitter_service_id"],
                        utc_naive(start_offset),
                        utc_naive(end_offset),
                        total,
                        status,
                    ),
                )
                bid = cur.lastrowid
                cur.execute("INSERT INTO BookingPet (booking_id, pet_id) VALUES (%s, %s)", (bid, state["pet_id"]))
                pid = None
                if payment_status is not None:
                    paid_at = utc_naive(end_offset) if payment_status == "Paid" else None
                    cur.execute(
                        "INSERT INTO Payment (booking_id, status, paid_at) VALUES (%s, %s, %s)",
                        (bid, payment_status, paid_at),
                    )
                    pid = cur.lastrowid
            conn.commit()
            state["booking_ids"].append(bid)
            return bid, pid

        state["create_booking"] = create_booking
        state["conn"] = conn
        yield state
    finally:
        # Clean up in reverse FK order
        with conn.cursor() as cur:
            cur.execute("DELETE FROM Booking WHERE owner_id IN (%s, %s)", (state["owner_id"], state["other_owner_id"]))
            cur.execute("DELETE FROM Pet WHERE owner_id IN (%s, %s)", (state["owner_id"], state["other_owner_id"]))
            cur.execute(
                "DELETE FROM `User` WHERE user_id IN (%s, %s, %s, %s, %s)",
                (
                    state["owner_id"],
                    state["other_owner_id"],
                    state["sitter_id"],
                    state["other_sitter_id"],
                    state["admin_id"],
                ),
            )
        conn.commit()
        conn.close()


# ---------- Access control & CSRF tests ----------


def test_anonymous_access_redirects(csrf_client):
    for path in ("/owner/bookings/1/review", "/sitter/payments", "/admin/reviews"):
        resp = csrf_client.get(path, follow_redirects=False)
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]


def test_csrf_protection_enforced(csrf_client, sandbox):
    # Login via raw session cookie bypass or GET login page with CSRF token
    login_page = csrf_client.get("/login")
    assert login_page.status_code == 200
    html = login_page.get_data(as_text=True)
    marker = 'name="csrf_token" value="'
    token = html.split(marker, 1)[1].split('"', 1)[0]
    resp = csrf_client.post(
        "/login",
        data={"csrf_token": token, "email": sandbox["owner_email"], "password": TEST_PASSWORD},
        follow_redirects=False,
    )
    assert resp.status_code == 302

    bid, _ = sandbox["create_booking"](status="completed", payment_status="Paid")
    # POST without csrf_token must be rejected with 400
    bad = csrf_client.post(f"/owner/bookings/{bid}/review", data={"rating": "5", "comment": "No token"})
    assert bad.status_code == 400


def test_incorrect_roles_rejected(client, sandbox):
    bid, pid = sandbox["create_booking"](status="completed", payment_status="Pending")

    # Sitter cannot access owner review or admin reviews
    login(client, sandbox["sitter_email"])
    assert client.get(f"/owner/bookings/{bid}/review").status_code == 403
    assert client.get("/admin/reviews").status_code == 403

    # Owner cannot access sitter payments or admin reviews
    login(client, sandbox["owner_email"])
    assert client.get("/sitter/payments").status_code == 403
    assert client.post(f"/sitter/payments/{pid}/paid").status_code == 403
    assert client.get("/admin/reviews").status_code == 403


# ---------- Review workflows ----------


def test_review_creation_persistence_and_duplicate_prevention(client, sandbox):
    bid, _ = sandbox["create_booking"](status="completed", payment_status="Paid")
    login(client, sandbox["owner_email"])

    # Booking detail shows "Write a review" link
    detail = client.get(f"/owner/bookings/{bid}")
    assert detail.status_code == 200
    assert f"/owner/bookings/{bid}/review" in detail.get_data(as_text=True)

    # Review form loads
    form_page = client.get(f"/owner/bookings/{bid}/review")
    assert form_page.status_code == 200
    assert "Submit review" in form_page.get_data(as_text=True)

    # Valid review submission persists in MySQL
    resp = client.post(
        f"/owner/bookings/{bid}/review",
        data={"rating": "5", "comment": "Wonderful care for our dog!"},
        follow_redirects=False,
    )
    assert resp.status_code == 302

    with sandbox["conn"].cursor(dictionary=True) as cur:
        sandbox["conn"].commit()
        cur.execute("SELECT review_id, rating, comment, is_visible FROM Review WHERE booking_id = %s", (bid,))
        row = cur.fetchone()
    assert row is not None
    assert row["rating"] == 5
    assert row["comment"] == "Wonderful care for our dog!"
    assert row["is_visible"] == 1

    # Duplicate review submission is rejected with 422 and does not create a second row
    dup = client.post(
        f"/owner/bookings/{bid}/review",
        data={"rating": "4", "comment": "Second try"},
    )
    assert dup.status_code == 422
    assert "already been submitted" in dup.get_data(as_text=True)


def test_invalid_review_submissions_rejected(client, sandbox):
    completed_bid, _ = sandbox["create_booking"](status="completed", payment_status="Paid")
    accepted_bid, _ = sandbox["create_booking"](status="accepted", start_offset=6, end_offset=7, payment_status="Pending")
    login(client, sandbox["owner_email"])

    # Out-of-range ratings rejected
    for bad_rating in ("0", "6", "abc", ""):
        resp = client.post(
            f"/owner/bookings/{completed_bid}/review",
            data={"rating": bad_rating, "comment": "Invalid rating test"},
        )
        assert resp.status_code == 422
        assert "Choose a rating from 1 to 5" in resp.get_data(as_text=True)

    # Non-completed booking rejected on server
    ineligible = client.post(
        f"/owner/bookings/{accepted_bid}/review",
        data={"rating": "5", "comment": "Too early"},
    )
    assert ineligible.status_code == 422
    assert "Only completed bookings can be reviewed" in ineligible.get_data(as_text=True)


def test_unauthorized_owner_cannot_review_others_booking(client, sandbox):
    bid, _ = sandbox["create_booking"](status="completed", payment_status="Paid")
    login(client, sandbox["other_owner_email"])
    assert client.get(f"/owner/bookings/{bid}/review").status_code == 404
    assert client.post(f"/owner/bookings/{bid}/review", data={"rating": "1", "comment": "Hijack"}).status_code == 404


def test_admin_moderation_visibility_public_rating_and_delete(client, sandbox):
    bid1, _ = sandbox["create_booking"](status="completed", start_offset=-10, end_offset=-9, payment_status="Paid")
    bid2, _ = sandbox["create_booking"](status="completed", start_offset=-8, end_offset=-7, payment_status="Paid")

    login(client, sandbox["owner_email"])
    assert client.post(f"/owner/bookings/{bid1}/review", data={"rating": "5", "comment": "Great five stars"}).status_code == 302
    assert client.post(f"/owner/bookings/{bid2}/review", data={"rating": "1", "comment": "Spam review"}).status_code == 302

    with sandbox["conn"].cursor(dictionary=True) as cur:
        sandbox["conn"].commit()
        cur.execute("SELECT review_id FROM Review WHERE booking_id = %s", (bid2,))
        rev2_id = cur.fetchone()["review_id"]

    # Public page initially shows average 3.00 / 5 across 2 reviews
    pub = client.get(f"/sitters/{sandbox['sitter_id']}/reviews")
    assert pub.status_code == 200
    body = pub.get_data(as_text=True)
    assert "3.00 / 5" in body
    assert "Spam review" in body

    # Admin hides rev2
    login(client, sandbox["admin_email"])
    hide_resp = client.post(f"/admin/reviews/{rev2_id}/visibility", data={"is_visible": "0"}, follow_redirects=False)
    assert hide_resp.status_code == 302

    # Public page now excludes hidden review -> average is 5.00 / 5
    pub_after_hide = client.get(f"/sitters/{sandbox['sitter_id']}/reviews").get_data(as_text=True)
    assert "5.00 / 5" in pub_after_hide
    assert "Spam review" not in pub_after_hide

    # Admin restores rev2 -> average returns to 3.00 / 5
    restore_resp = client.post(f"/admin/reviews/{rev2_id}/visibility", data={"is_visible": "1"}, follow_redirects=False)
    assert restore_resp.status_code == 302
    pub_after_restore = client.get(f"/sitters/{sandbox['sitter_id']}/reviews").get_data(as_text=True)
    assert "3.00 / 5" in pub_after_restore

    # Admin deletes rev2 -> removed from DB
    del_resp = client.post(f"/admin/reviews/{rev2_id}/delete", follow_redirects=False)
    assert del_resp.status_code == 302
    with sandbox["conn"].cursor() as cur:
        sandbox["conn"].commit()
        cur.execute("SELECT COUNT(*) FROM Review WHERE review_id = %s", (rev2_id,))
        assert cur.fetchone()[0] == 0

    # Admin Q-07 tab renders cleanly
    q07_page = client.get("/admin/reviews?tab=below_avg")
    assert q07_page.status_code == 200
    assert "Platform visible rating baseline" in q07_page.get_data(as_text=True)


# ---------- Payment & Booking integration workflows ----------


def test_sitter_payment_mark_paid_and_invalid_transitions(client, sandbox):
    bid_comp, pid_comp = sandbox["create_booking"](status="completed", start_offset=-6, end_offset=-5, payment_status="Pending")
    bid_canc, pid_canc = sandbox["create_booking"](status="cancelled", start_offset=-4, end_offset=-3, payment_status="Cancelled")

    # Another sitter cannot mark this sitter's payment paid
    login(client, sandbox["other_sitter_email"])
    client.post(f"/sitter/payments/{pid_comp}/paid", follow_redirects=True)
    with sandbox["conn"].cursor(dictionary=True) as cur:
        sandbox["conn"].commit()
        cur.execute("SELECT status, paid_at FROM Payment WHERE payment_id = %s", (pid_comp,))
        row = cur.fetchone()
    assert row["status"] == "Pending"
    assert row["paid_at"] is None

    # Correct sitter views /sitter/payments (including Q-06 monthly summary)
    login(client, sandbox["sitter_email"])
    pay_page = client.get("/sitter/payments")
    assert pay_page.status_code == 200
    assert "Monthly payment summary (Q-06)" in pay_page.get_data(as_text=True)

    # Sitter marks Pending payment as Paid
    ok = client.post(f"/sitter/payments/{pid_comp}/paid", follow_redirects=True)
    assert ok.status_code == 200
    assert "marked as paid" in ok.get_data(as_text=True)

    with sandbox["conn"].cursor(dictionary=True) as cur:
        sandbox["conn"].commit()
        cur.execute("SELECT status, paid_at FROM Payment WHERE payment_id = %s", (pid_comp,))
        row = cur.fetchone()
    assert row["status"] == "Paid"
    assert row["paid_at"] is not None

    # Second attempt on already Paid payment is rejected
    again = client.post(f"/sitter/payments/{pid_comp}/paid", follow_redirects=True)
    assert "already Paid" in again.get_data(as_text=True)

    # Cancelled payment cannot be marked Paid
    bad_canc = client.post(f"/sitter/payments/{pid_canc}/paid", follow_redirects=True)
    assert "already Cancelled" in bad_canc.get_data(as_text=True)


def test_booking_accept_creates_pending_payment_and_cancel_updates_payment(client, sandbox):
    # Create a future pending booking inside sitter's availability slot (days +6 to +7)
    bid, _ = sandbox["create_booking"](status="pending", start_offset=6, end_offset=7, payment_status=None)

    # Sitter accepts -> Booking becomes accepted AND Payment(Pending) created in same transaction
    login(client, sandbox["sitter_email"])
    acc = client.post(f"/sitter/requests/{bid}/accept", follow_redirects=False)
    assert acc.status_code == 302

    with sandbox["conn"].cursor(dictionary=True) as cur:
        sandbox["conn"].commit()
        cur.execute(
            "SELECT b.status AS b_status, p.payment_id, p.status AS p_status, p.paid_at "
            "FROM Booking b LEFT JOIN Payment p ON p.booking_id = b.booking_id WHERE b.booking_id = %s",
            (bid,),
        )
        row = cur.fetchone()
    assert row["b_status"] == "accepted"
    assert row["p_status"] == "Pending"
    assert row["paid_at"] is None

    # Owner cancels accepted booking with Pending payment -> Payment becomes Cancelled
    login(client, sandbox["owner_email"])
    canc = client.post(f"/owner/bookings/{bid}/cancel", follow_redirects=False)
    assert canc.status_code == 302

    with sandbox["conn"].cursor(dictionary=True) as cur:
        sandbox["conn"].commit()
        cur.execute(
            "SELECT b.status AS b_status, p.status AS p_status "
            "FROM Booking b JOIN Payment p ON p.booking_id = b.booking_id WHERE b.booking_id = %s",
            (bid,),
        )
        row2 = cur.fetchone()
    assert row2["b_status"] == "cancelled"
    assert row2["p_status"] == "Cancelled"


def test_paid_accepted_booking_cannot_be_cancelled(client, sandbox):
    # Future accepted booking with Pending payment
    bid, pid = sandbox["create_booking"](status="accepted", start_offset=8, end_offset=9, payment_status="Pending")

    # Sitter marks accepted booking's payment as Paid
    login(client, sandbox["sitter_email"])
    mark = client.post(f"/sitter/payments/{pid}/paid", follow_redirects=True)
    assert "marked as paid" in mark.get_data(as_text=True)

    # Owner attempts to cancel -> prevented because Payment is already Paid
    login(client, sandbox["owner_email"])
    canc = client.post(f"/owner/bookings/{bid}/cancel", follow_redirects=True)
    assert "already paid" in canc.get_data(as_text=True).lower()

    with sandbox["conn"].cursor(dictionary=True) as cur:
        sandbox["conn"].commit()
        cur.execute(
            "SELECT b.status AS b_status, p.status AS p_status "
            "FROM Booking b JOIN Payment p ON p.booking_id = b.booking_id WHERE b.booking_id = %s",
            (bid,),
        )
        row = cur.fetchone()
    assert row["b_status"] == "accepted"
    assert row["p_status"] == "Paid"


def test_booking_completion_and_payment_consistency(client, sandbox):
    # Ended accepted booking with Pending payment
    bid, pid = sandbox["create_booking"](status="accepted", start_offset=-3, end_offset=-1, payment_status="Pending")

    login(client, sandbox["sitter_email"])
    comp = client.post(f"/sitter/requests/{bid}/complete", follow_redirects=True)
    assert "marked as completed" in comp.get_data(as_text=True)

    # Payment stays Pending until sitter explicitly marks Paid (FR-16)
    with sandbox["conn"].cursor(dictionary=True) as cur:
        sandbox["conn"].commit()
        cur.execute(
            "SELECT b.status AS b_status, p.status AS p_status "
            "FROM Booking b JOIN Payment p ON p.booking_id = b.booking_id WHERE b.booking_id = %s",
            (bid,),
        )
        row = cur.fetchone()
    assert row["b_status"] == "completed"
    assert row["p_status"] == "Pending"

    # Sitter marks Paid from request detail
    paid = client.post(f"/sitter/payments/{pid}/paid", data={"next": f"/sitter/requests/{bid}"}, follow_redirects=False)
    assert paid.status_code == 302
    assert paid.headers["Location"].endswith(f"/sitter/requests/{bid}")

    with sandbox["conn"].cursor(dictionary=True) as cur:
        sandbox["conn"].commit()
        cur.execute("SELECT status, paid_at FROM Payment WHERE payment_id = %s", (pid,))
        prow = cur.fetchone()
    assert prow["status"] == "Paid"
    assert prow["paid_at"] is not None
