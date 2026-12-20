"""Booking requests for a sitter's services: list, view, accept, reject, complete (FR-10, FR-12, FR-16).

The routes belong to the sitter blueprint, so they are under /sitter and need the sitter role.
Every query is limited to ss.sitter_id = the logged-in sitter, so another sitter's booking
returns 404 (NFR-05).

Accepting runs Q-05 inside one transaction after locking the sitter's SitterProfile row, so two
overlapping requests can never both be accepted, even when they are accepted at the same moment
(NFR-04). The same transaction creates the Payment row with status Pending.
"""

from flask import abort, flash, g, redirect, render_template, request, url_for

from ..bookings import (
    BOOKING_DETAIL,
    Q05_OVERLAPPING_ACCEPTED,
    billable_units,
    booking_pets,
    covering_slot,
    pet_conflicts,
    unit_label,
)
from ..db import query_all, query_one, transaction
from ..local_time import to_local, utc_now
from .sitter import bp


TABS = {
    # tab: (WHERE condition, ORDER BY, needs now)
    "pending": ("b.status = 'pending' AND b.start_at > %s", "b.start_at ASC", True),
    "accepted": ("b.status = 'accepted'", "b.start_at ASC", False),
    "history": ("(b.status IN ('rejected', 'cancelled', 'completed') OR (b.status = 'pending' AND b.start_at <= %s))",
                "b.start_at DESC", True),
}


def fmt(value):
    local = to_local(value)
    return f"{local:%a} {local.day} {local:%b %H:%M}"


def own_request_or_404(booking_id):
    booking = query_one(BOOKING_DETAIL + " AND ss.sitter_id = %s", (booking_id, g.user["user_id"]))
    if booking is None:
        abort(404)
    return booking


def lock_own_request(cursor, booking_id):
    """Lock the sitter's profile row, then the booking row. Returns the booking or aborts with 404."""
    cursor.execute("SELECT user_id FROM SitterProfile WHERE user_id = %s FOR UPDATE", (g.user["user_id"],))
    cursor.fetchall()
    cursor.execute(
        """
        SELECT b.booking_id, b.status, b.start_at, b.end_at
        FROM Booking b
        JOIN SitterService ss ON ss.service_id = b.service_id
        WHERE b.booking_id = %s
          AND ss.sitter_id = %s
        FOR UPDATE
        """,
        (booking_id, g.user["user_id"]),
    )
    booking = cursor.fetchone()
    if booking is None:
        abort(404)
    return booking


def lock_booking_pets(cursor, booking_id):
    """Lock the pets of the booking (FOR UPDATE) and return their ids."""
    cursor.execute(
        """
        SELECT p.pet_id
        FROM BookingPet bp
        JOIN Pet p ON p.pet_id = bp.pet_id
        WHERE bp.booking_id = %s
        ORDER BY p.pet_id
        FOR UPDATE
        """,
        (booking_id,),
    )
    return [row["pet_id"] for row in cursor.fetchall()]


@bp.get("/requests")
def requests():
    show = request.args.get("show") if request.args.get("show") in TABS else "pending"
    condition, order, needs_now = TABS[show]
    now = utc_now()
    rows = query_all(
        f"""
        SELECT b.booking_id, b.start_at, b.end_at, b.status, b.total_price,
               sc.name AS category_name, ow.first_name AS owner_first_name, ow.last_name AS owner_last_name,
               COUNT(bp.pet_id) AS pet_count,
               GROUP_CONCAT(p.name ORDER BY p.name SEPARATOR ', ') AS pets,
               pay.status AS payment_status,
               (SELECT COUNT(*)
                FROM SitterService os
                JOIN Booking o ON o.service_id = os.service_id
                WHERE os.sitter_id = ss.sitter_id
                  AND o.booking_id <> b.booking_id
                  AND o.status = 'accepted'
                  AND o.start_at < b.end_at
                  AND b.start_at < o.end_at) AS overlapping_accepted
        FROM Booking b
        JOIN SitterService ss ON ss.service_id = b.service_id
        JOIN ServiceCategory sc ON sc.category_id = ss.category_id
        JOIN `User` ow ON ow.user_id = b.owner_id
        LEFT JOIN BookingPet bp ON bp.booking_id = b.booking_id
        LEFT JOIN Pet p ON p.pet_id = bp.pet_id
        LEFT JOIN Payment pay ON pay.booking_id = b.booking_id
        WHERE ss.sitter_id = %s
          AND {condition}
        GROUP BY b.booking_id, b.start_at, b.end_at, b.status, b.total_price, sc.name,
                 ow.first_name, ow.last_name, pay.status, ss.sitter_id
        ORDER BY {order}, b.booking_id
        LIMIT 200
        """,
        (g.user["user_id"], now) if needs_now else (g.user["user_id"],),
    )
    counts = query_one(
        """
        SELECT SUM(b.status = 'pending' AND b.start_at > %s) AS pending,
               SUM(b.status = 'accepted') AS accepted
        FROM Booking b
        JOIN SitterService ss ON ss.service_id = b.service_id
        WHERE ss.sitter_id = %s
        """,
        (now, g.user["user_id"]),
    )
    return render_template("sitter/requests.html", bookings=rows, show=show, now=now, counts=counts)


@bp.get("/requests/<int:booking_id>")
def requests_detail(booking_id):
    booking = own_request_or_404(booking_id)
    now = utc_now()
    overlaps = []
    if booking["status"] == "pending":
        overlaps = query_all(Q05_OVERLAPPING_ACCEPTED, (booking_id,))  # Q-05, shown before accepting
    units = billable_units(booking["price_unit"], booking["start_at"], booking["end_at"])
    payment = query_one(
        "SELECT payment_id, status, created_at, paid_at FROM Payment WHERE booking_id = %s",
        (booking_id,),
    )
    review = None
    if booking["status"] == "completed":
        review = query_one(
            """
            SELECT r.review_id, r.rating, r.comment, r.created_at, ow.first_name AS reviewer_first_name
            FROM Review r
            JOIN Booking b ON b.booking_id = r.booking_id
            JOIN `User` ow ON ow.user_id = b.owner_id
            WHERE r.booking_id = %s AND r.is_visible = TRUE
            """,
            (booking_id,),
        )
    return render_template(
        "sitter/request_detail.html",
        booking=booking,
        pets=booking_pets(booking_id),
        overlaps=overlaps,
        payment=payment,
        review=review,
        units=unit_label(booking["price_unit"], units),
        now=now,
    )


@bp.post("/requests/<int:booking_id>/accept")
def requests_accept(booking_id):
    """FR-12, FR-16, NFR-04: lock, check with Q-05, accept, and create the Pending payment."""
    problems = []
    with transaction() as cursor:
        booking = lock_own_request(cursor, booking_id)
        # All locks come before the first plain SELECT: InnoDB takes the transaction's snapshot there, so
        # a later lock could miss a booking of the same pet that another sitter has just accepted.
        pet_ids = lock_booking_pets(cursor, booking_id)
        if booking["status"] != "pending":
            problems = [f"This request is already {booking['status']}."]
        elif booking["start_at"] <= utc_now():
            problems = ["This request has already started, so it can't be accepted any more. Reject it instead."]
        else:
            cursor.execute(Q05_OVERLAPPING_ACCEPTED, (booking_id,))
            problems = [
                f"You already accepted booking #{o['booking_id']} ({o['category_name']}) "
                f"from {fmt(o['start_at'])} to {fmt(o['end_at'])}."
                for o in cursor.fetchall()
            ]
        if not problems and covering_slot(cursor, g.user["user_id"], booking["start_at"], booking["end_at"]) is None:
            problems = ["This request is no longer inside one of your availability slots. "
                        "Add a slot for these times, or reject the request."]
        if not problems:
            problems = [
                f"{b['name']} is already booked with another sitter from {fmt(b['start_at'])} to {fmt(b['end_at'])}."
                for b in pet_conflicts(cursor, pet_ids, booking["start_at"], booking["end_at"], booking_id)
            ]
        if not problems:
            cursor.execute(
                "UPDATE Booking SET status = 'accepted' WHERE booking_id = %s AND status = 'pending'",
                (booking_id,),
            )
            cursor.execute("INSERT INTO Payment (booking_id, status) VALUES (%s, 'Pending')", (booking_id,))

    if problems:
        flash("This request can't be accepted. " + " ".join(problems), "error")
    else:
        flash(f"Request #{booking_id} accepted. The owner can see it, and its payment is now pending.", "success")
    return redirect(url_for("sitter.requests_detail", booking_id=booking_id))


@bp.post("/requests/<int:booking_id>/reject")
def requests_reject(booking_id):
    """FR-12: pending -> rejected."""
    with transaction() as cursor:
        booking = lock_own_request(cursor, booking_id)
        if booking["status"] == "pending":
            cursor.execute(
                "UPDATE Booking SET status = 'rejected' WHERE booking_id = %s AND status = 'pending'", (booking_id,)
            )
    if booking["status"] != "pending":
        flash(f"This request is already {booking['status']}.", "error")
        return redirect(url_for("sitter.requests_detail", booking_id=booking_id))
    flash(f"Request #{booking_id} rejected.", "success")
    return redirect(url_for("sitter.requests"))


@bp.post("/requests/<int:booking_id>/complete")
def requests_complete(booking_id):
    """FR-12: accepted -> completed, once the booking has ended. Payment is marked paid separately (FR-16)."""
    with transaction() as cursor:
        booking = lock_own_request(cursor, booking_id)
        can_complete = booking["status"] == "accepted" and booking["end_at"] <= utc_now()
        if can_complete:
            cursor.execute(
                "UPDATE Booking SET status = 'completed' WHERE booking_id = %s AND status = 'accepted'", (booking_id,)
            )
    if not can_complete:
        if booking["status"] == "accepted":
            flash(f"This booking ends on {fmt(booking['end_at'])}. You can mark it completed after that.", "error")
        else:
            flash(f"Only an accepted booking can be completed; this one is {booking['status']}.", "error")
    else:
        flash(f"Booking #{booking_id} marked as completed. The owner can now review it.", "success")
    return redirect(url_for("sitter.requests_detail", booking_id=booking_id))
