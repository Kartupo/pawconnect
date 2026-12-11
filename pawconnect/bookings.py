"""Booking and BookingPet rules shared by the owner and sitter pages (FR-10, FR-11, FR-12).

Status flow (DR-15):
    pending  -> accepted   sitter, only if Q-05 finds no overlapping accepted booking; a Payment row
                           with status Pending is created in the same transaction (FR-16)
    pending  -> rejected   sitter
    pending  -> cancelled  owner, before the booking starts
    accepted -> cancelled  owner, before the booking starts; its Payment becomes Cancelled
    accepted -> completed  sitter, after the booking has ended

Transactions that check a sitter's bookings and then write take the sitter's SitterProfile row
with FOR UPDATE first. The availability pages take the same lock, so a request can't be accepted
into a slot that is being changed, and two accepts for one sitter run one after the other (NFR-04).
Locks are always taken in the order SitterProfile -> Booking -> Pet.
"""

from decimal import Decimal
from math import ceil

from .db import query_all


STATUS_BADGES = {
    "pending": ("Pending", "warning", "clock"),
    "accepted": ("Accepted", "success", "circle-check"),
    "rejected": ("Rejected", "danger", "x"),
    "cancelled": ("Cancelled", "neutral", "x"),
    "completed": ("Completed", "info", "check"),
    "expired": ("No answer", "neutral", "clock"),
}
UNIT_NAMES = {
    "per_hour": ("hour", "hours"),
    "per_visit": ("visit", "visits"),
    "per_day": ("day", "days"),
    "per_night": ("night", "nights"),
}
MAX_INSTRUCTIONS = 1000

# Q-05 (FR-10, FR-12, NFR-04): accepted bookings of the same sitter that overlap booking request %s.
# Self-join of Booking through SitterService on the same sitter, with an interval overlap filter.
# Returns no rows when the request can be accepted.
Q05_OVERLAPPING_ACCEPTED = """
    SELECT other.booking_id, other.start_at, other.end_at, sc.name AS category_name
    FROM Booking req
    JOIN SitterService req_ss ON req_ss.service_id = req.service_id
    JOIN SitterService other_ss ON other_ss.sitter_id = req_ss.sitter_id
    JOIN Booking other ON other.service_id = other_ss.service_id
    JOIN ServiceCategory sc ON sc.category_id = other_ss.category_id
    WHERE req.booking_id = %s
      AND other.booking_id <> req.booking_id
      AND other.status = 'accepted'
      AND other.start_at < req.end_at
      AND req.start_at < other.end_at
    ORDER BY other.start_at
"""

# The same overlap test for a period that is not saved yet (a new request).
SITTER_ACCEPTED_IN_PERIOD = """
    SELECT b.booking_id, b.start_at, b.end_at
    FROM Booking b
    JOIN SitterService ss ON ss.service_id = b.service_id
    WHERE ss.sitter_id = %s
      AND b.status = 'accepted'
      AND b.start_at < %s
      AND %s < b.end_at
    ORDER BY b.start_at
"""

# One booking with its service, sitter, owner and payment. Callers add the ownership condition.
BOOKING_DETAIL = """
    SELECT b.booking_id, b.owner_id, b.service_id, b.start_at, b.end_at, b.total_price, b.status,
           b.special_instructions, b.created_at, b.updated_at,
           ss.sitter_id, ss.price, ss.price_unit, ss.max_pets, ss.is_active AS service_active,
           sc.name AS category_name,
           si.first_name AS sitter_first_name, si.last_name AS sitter_last_name,
           sp.city, sp.district,
           ow.first_name AS owner_first_name, ow.last_name AS owner_last_name,
           ow.email AS owner_email, ow.phone AS owner_phone,
           pay.status AS payment_status, pay.paid_at
    FROM Booking b
    JOIN SitterService ss ON ss.service_id = b.service_id
    JOIN ServiceCategory sc ON sc.category_id = ss.category_id
    JOIN `User` si ON si.user_id = ss.sitter_id
    JOIN SitterProfile sp ON sp.user_id = ss.sitter_id
    JOIN `User` ow ON ow.user_id = b.owner_id
    LEFT JOIN Payment pay ON pay.booking_id = b.booking_id
    WHERE b.booking_id = %s
"""


def billable_units(price_unit, start_at, end_at):
    """Hours for per_hour; otherwise started 24-hour periods (nights, days or daily visits), at least 1.

    This matches the Rover data: a 10-night stay at 34.00 per night for one dog costs 340.00.
    """
    seconds = (end_at - start_at).total_seconds()
    period = 3600 if price_unit == "per_hour" else 86400
    return max(1, ceil(seconds / period))


def calculate_total(price, price_unit, start_at, end_at, pet_count):
    """total_price at booking time: price x billable units x number of pets."""
    return (Decimal(price) * billable_units(price_unit, start_at, end_at) * pet_count).quantize(Decimal("0.01"))


def unit_label(price_unit, count):
    singular, plural = UNIT_NAMES[price_unit]
    return f"{count} {singular if count == 1 else plural}"


def display_status(booking, now):
    """A pending request whose start has passed can't be accepted any more; show it as unanswered."""
    if booking["status"] == "pending" and booking["start_at"] <= now:
        return "expired"
    return booking["status"]


def booking_pets(booking_id):
    return query_all(
        """
        SELECT p.pet_id, p.name, p.species, p.size, p.weight_kg, p.gender, p.is_active,
               p.good_with_dogs, p.good_with_cats, p.good_with_children, p.is_house_trained,
               p.description
        FROM BookingPet bp
        JOIN Pet p ON p.pet_id = bp.pet_id
        WHERE bp.booking_id = %s
        ORDER BY p.name, p.pet_id
        """,
        (booking_id,),
    )


def placeholders(values):
    return ", ".join(["%s"] * len(values))


def lock_owned_pets(cursor, owner_id, pet_ids):
    """Lock the chosen pets (FOR UPDATE) and return the ones that are the owner's active pets."""
    cursor.execute(
        f"""
        SELECT pet_id, name FROM Pet
        WHERE owner_id = %s AND is_active = TRUE AND pet_id IN ({placeholders(pet_ids)})
        ORDER BY pet_id
        FOR UPDATE
        """,
        (owner_id, *pet_ids),
    )
    return cursor.fetchall()


def pet_conflicts(cursor, pet_ids, start_at, end_at, exclude_booking_id=0):
    """Accepted bookings in which one of the pets is already looked after at an overlapping time."""
    cursor.execute(
        f"""
        SELECT p.name, b.booking_id, b.start_at, b.end_at
        FROM BookingPet bp
        JOIN Booking b ON b.booking_id = bp.booking_id
        JOIN Pet p ON p.pet_id = bp.pet_id
        WHERE bp.pet_id IN ({placeholders(pet_ids)})
          AND b.booking_id <> %s
          AND b.status = 'accepted'
          AND b.start_at < %s
          AND %s < b.end_at
        ORDER BY b.start_at
        """,
        (*pet_ids, exclude_booking_id, end_at, start_at),
    )
    return cursor.fetchall()


def covering_slot(cursor, sitter_id, start_at, end_at):
    """The availability slot of the sitter that contains the whole period, or None (FR-10)."""
    cursor.execute(
        """
        SELECT availability_id, start_at, end_at
        FROM Availability
        WHERE sitter_id = %s
          AND start_at <= %s
          AND end_at >= %s
        LIMIT 1
        """,
        (sitter_id, start_at, end_at),
    )
    return cursor.fetchone()


def init_app(app):
    app.add_template_global(STATUS_BADGES, "booking_badges")
    app.add_template_global(display_status, "booking_status")
    app.add_template_global(unit_label, "unit_label")
    app.add_template_global(billable_units, "billable_units")
