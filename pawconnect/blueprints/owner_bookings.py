"""A pet owner's bookings: list, request, view, change pets or instructions, cancel (FR-10, FR-11, FR-12).

The routes belong to the owner blueprint, so they are under /owner and need the owner role.
Every query is limited to b.owner_id = the logged-in owner, so another owner's booking returns 404
(NFR-05). The rules shared with the sitter pages are in pawconnect/bookings.py.
"""

from datetime import timedelta

from flask import abort, flash, g, redirect, render_template, request, url_for

from ..bookings import (
    BOOKING_DETAIL,
    MAX_INSTRUCTIONS,
    SITTER_ACCEPTED_IN_PERIOD,
    billable_units,
    booking_pets,
    calculate_total,
    covering_slot,
    lock_owned_pets,
    pet_conflicts,
    unit_label,
)
from ..db import query_all, query_one, transaction
from ..local_time import parse_local_input, to_local, utc_now
from .owner import bp


MAX_BOOKING_LENGTH = timedelta(days=31)
MAX_DAYS_AHEAD = timedelta(days=365)
FORM_FIELDS = ["start_at", "end_at", "pet_ids", "special_instructions"]

# Upcoming: accepted and not over yet, or pending and not started yet. Everything else is history.
UPCOMING = "((b.status = 'accepted' AND b.end_at > %s) OR (b.status = 'pending' AND b.start_at > %s))"


def fmt(value):
    local = to_local(value)
    return f"{local:%a} {local.day} {local:%b %H:%M}"


def own_booking_or_404(booking_id):
    booking = query_one(BOOKING_DETAIL + " AND b.owner_id = %s", (booking_id, g.user["user_id"]))
    if booking is None:
        abort(404)
    return booking


def bookable_service_or_404(service_id):
    service = query_one(
        """
        SELECT ss.service_id, ss.sitter_id, ss.price, ss.price_unit, ss.max_pets, ss.description,
               ss.is_active, sc.name AS category_name, sc.is_active AS category_active,
               u.first_name AS sitter_first_name, u.last_name AS sitter_last_name,
               u.is_active AS sitter_active, sp.city, sp.district
        FROM SitterService ss
        JOIN ServiceCategory sc ON sc.category_id = ss.category_id
        JOIN `User` u ON u.user_id = ss.sitter_id
        JOIN SitterProfile sp ON sp.user_id = ss.sitter_id
        WHERE ss.service_id = %s
        """,
        (service_id,),
    )
    if service is None:
        abort(404)
    return service


def active_pets():
    return query_all(
        "SELECT pet_id, name, species, size FROM Pet WHERE owner_id = %s AND is_active = TRUE ORDER BY name, pet_id",
        (g.user["user_id"],),
    )


def upcoming_slots(sitter_id):
    """The sitter's next availability slots, so the owner can pick times inside one of them.

    Q-03 (FR-09): slots that overlap an accepted booking of any of the sitter's services are
    left out. Mirrors Q-03 in sql/complex_queries.sql, without its fixed sitter and date range.
    """
    return query_all(
        """
        SELECT a.availability_id, a.start_at, a.end_at
        FROM Availability a
        WHERE a.sitter_id = %s
          AND a.end_at > %s
          AND NOT EXISTS (
              SELECT 1
              FROM Booking b
              JOIN SitterService ss ON ss.service_id = b.service_id
              WHERE ss.sitter_id = a.sitter_id
                AND b.status = 'accepted'
                AND b.start_at < a.end_at
                AND b.end_at   > a.start_at
          )
        ORDER BY a.start_at
        LIMIT 12
        """,
        (sitter_id, utc_now()),
    )


def validate_pets(form, pets, max_pets):
    """Returns (chosen pet ids, error message or None)."""
    own_ids = {p["pet_id"] for p in pets}
    chosen = []
    for raw in form.getlist("pet_ids"):
        if not raw.isdigit() or int(raw) not in own_ids:
            return [], "Choose pets from your list."
        if int(raw) not in chosen:
            chosen.append(int(raw))
    if not chosen:
        return [], "Choose at least one pet."
    if len(chosen) > max_pets:
        return chosen, f"This service takes at most {max_pets} pet{'' if max_pets == 1 else 's'} per booking."
    return chosen, None


def validate_instructions(form, errors):
    text = form.get("special_instructions", "").strip()
    if len(text) > MAX_INSTRUCTIONS:
        errors["special_instructions"] = f"Use at most {MAX_INSTRUCTIONS} characters (now {len(text)})."
    return text


def validate_new_booking(form, service, pets):
    values = {name: form.get(name, "").strip() for name in ("start_at", "end_at")}
    start_at, end_at = parse_local_input(values["start_at"]), parse_local_input(values["end_at"])
    now = utc_now()
    errors = {}

    if not values["start_at"]:
        errors["start_at"] = "Enter when the care starts."
    elif start_at is None:
        errors["start_at"] = "Enter the start as a date and time."
    elif start_at <= now:
        errors["start_at"] = "The start must be in the future."
    elif start_at > now + MAX_DAYS_AHEAD:
        errors["start_at"] = "You can book up to one year ahead."

    if not values["end_at"]:
        errors["end_at"] = "Enter when the care ends."
    elif end_at is None:
        errors["end_at"] = "Enter the end as a date and time."
    elif start_at and end_at <= start_at:
        errors["end_at"] = "The end must be after the start."
    elif start_at and end_at - start_at > MAX_BOOKING_LENGTH:
        errors["end_at"] = "A booking can be at most 31 days long."

    pet_ids, pet_error = validate_pets(form, pets, service["max_pets"])
    if pet_error:
        errors["pet_ids"] = pet_error
    values["pet_ids"] = pet_ids
    values["special_instructions"] = validate_instructions(form, errors)
    return values, start_at, end_at, errors


def create_booking(service, start_at, end_at, pet_ids, instructions):
    """FR-10, FR-11: insert the Booking and its BookingPet rows in one transaction.

    Returns (booking_id, []) on success, or (None, conflict messages).
    """
    owner_id = g.user["user_id"]
    with transaction() as cursor:
        # Same lock as accepting a request and changing availability, so the checks below stay true.
        cursor.execute("SELECT user_id FROM SitterProfile WHERE user_id = %s FOR UPDATE", (service["sitter_id"],))
        cursor.fetchall()
        cursor.execute(
            """
            SELECT ss.price, ss.price_unit, ss.max_pets
            FROM SitterService ss
            JOIN ServiceCategory sc ON sc.category_id = ss.category_id
            JOIN `User` u ON u.user_id = ss.sitter_id
            WHERE ss.service_id = %s
              AND ss.is_active = TRUE
              AND sc.is_active = TRUE
              AND u.is_active = TRUE
            """,
            (service["service_id"],),
        )
        current = cursor.fetchone()
        if current is None:
            return None, ["This service is no longer taking bookings."]
        if len(pet_ids) > current["max_pets"]:
            return None, [f"This service now takes at most {current['max_pets']} pets per booking."]

        if len(lock_owned_pets(cursor, owner_id, pet_ids)) != len(pet_ids):
            return None, ["One of the chosen pets was removed. Reload the page and choose again."]

        if covering_slot(cursor, service["sitter_id"], start_at, end_at) is None:
            return None, ["The sitter isn't available for this whole time. Choose times inside one of the slots listed below."]

        cursor.execute(SITTER_ACCEPTED_IN_PERIOD, (service["sitter_id"], end_at, start_at))
        taken = cursor.fetchall()
        if taken:
            return None, [
                f"The sitter is already booked from {fmt(b['start_at'])} to {fmt(b['end_at'])}." for b in taken
            ]

        busy_pets = pet_conflicts(cursor, pet_ids, start_at, end_at)
        if busy_pets:
            return None, [
                f"{b['name']} already has accepted booking #{b['booking_id']} "
                f"from {fmt(b['start_at'])} to {fmt(b['end_at'])}."
                for b in busy_pets
            ]

        total = calculate_total(current["price"], current["price_unit"], start_at, end_at, len(pet_ids))
        cursor.execute(
            """
            INSERT INTO Booking (owner_id, service_id, start_at, end_at, total_price, status, special_instructions)
            VALUES (%s, %s, %s, %s, %s, 'pending', %s)
            """,
            (owner_id, service["service_id"], start_at, end_at, total, instructions or None),
        )
        booking_id = cursor.lastrowid
        cursor.executemany(
            "INSERT INTO BookingPet (booking_id, pet_id) VALUES (%s, %s)",
            [(booking_id, pet_id) for pet_id in pet_ids],
        )
    return booking_id, []


@bp.get("/bookings")
def bookings():
    show = "past" if request.args.get("show") == "past" else "upcoming"
    now = utc_now()
    rows = query_all(
        f"""
        SELECT b.booking_id, b.service_id, b.start_at, b.end_at, b.status, b.total_price,
               sc.name AS category_name, si.first_name AS sitter_first_name, si.last_name AS sitter_last_name,
               sp.district, sp.city,
               GROUP_CONCAT(p.name ORDER BY p.name SEPARATOR ', ') AS pets,
               pay.status AS payment_status
        FROM Booking b
        JOIN SitterService ss ON ss.service_id = b.service_id
        JOIN ServiceCategory sc ON sc.category_id = ss.category_id
        JOIN `User` si ON si.user_id = ss.sitter_id
        JOIN SitterProfile sp ON sp.user_id = ss.sitter_id
        LEFT JOIN BookingPet bp ON bp.booking_id = b.booking_id
        LEFT JOIN Pet p ON p.pet_id = bp.pet_id
        LEFT JOIN Payment pay ON pay.booking_id = b.booking_id
        WHERE b.owner_id = %s
          AND {UPCOMING if show == "upcoming" else "NOT " + UPCOMING}
        GROUP BY b.booking_id, b.service_id, b.start_at, b.end_at, b.status, b.total_price,
                 sc.name, si.first_name, si.last_name, sp.district, sp.city, pay.status
        ORDER BY b.start_at {"ASC" if show == "upcoming" else "DESC"}, b.booking_id
        LIMIT 100
        """,
        (g.user["user_id"], now, now),
    )
    return render_template("owner/bookings.html", bookings=rows, show=show, now=now)


@bp.route("/bookings/new", methods=["GET", "POST"])
def bookings_new():
    service_id = request.values.get("service_id", "")
    if not service_id.isdigit():
        flash("Choose a sitter's service first, then pick the times and your pets.", "info")
        return redirect(url_for("owner.bookings"))
    service = bookable_service_or_404(int(service_id))
    if not (service["is_active"] and service["category_active"] and service["sitter_active"]):
        flash("This service is not taking bookings at the moment.", "info")
        return redirect(url_for("owner.bookings"))

    pets = active_pets()
    if not pets:
        flash("Add your pet first, then you can book care for it.", "info")
        return redirect(url_for("owner.pets_new"))

    values = {"pet_ids": [pets[0]["pet_id"]] if len(pets) == 1 else []}
    errors, conflicts = {}, []
    if request.method == "POST":
        values, start_at, end_at, errors = validate_new_booking(request.form, service, pets)
        if not errors:
            booking_id, conflicts = create_booking(
                service, start_at, end_at, values["pet_ids"], values["special_instructions"]
            )
            if booking_id:
                flash(f"Request #{booking_id} sent to {service['sitter_first_name']}. "
                      "You'll see here when they accept it.", "success")
                return redirect(url_for("owner.bookings_detail", booking_id=booking_id))

    return render_template(
        "owner/booking_form.html",
        booking=None,
        service=service,
        pets=pets,
        slots=upcoming_slots(service["sitter_id"]),
        values=values,
        errors=errors,
        conflicts=conflicts,
        fields=FORM_FIELDS,
    ), 422 if errors or conflicts else 200


@bp.get("/bookings/<int:booking_id>")
def bookings_detail(booking_id):
    booking = own_booking_or_404(booking_id)
    units = billable_units(booking["price_unit"], booking["start_at"], booking["end_at"])
    review = query_one(
        "SELECT review_id, rating, comment, is_visible, created_at FROM Review WHERE booking_id = %s",
        (booking_id,),
    )
    return render_template(
        "owner/booking_detail.html",
        booking=booking,
        pets=booking_pets(booking_id),
        review=review,
        units=unit_label(booking["price_unit"], units),
        now=utc_now(),
    )


@bp.route("/bookings/<int:booking_id>/edit", methods=["GET", "POST"])
def bookings_edit(booking_id):
    """FR-11: while a request is pending, replace its pets and change its special instructions."""
    booking = own_booking_or_404(booking_id)
    if booking["status"] != "pending" or booking["start_at"] <= utc_now():
        flash("Only a pending request that hasn't started yet can be changed.", "info")
        return redirect(url_for("owner.bookings_detail", booking_id=booking_id))

    pets = active_pets()
    current_pets = booking_pets(booking_id)
    values = {
        "pet_ids": [p["pet_id"] for p in current_pets if p["is_active"]],
        "special_instructions": booking["special_instructions"] or "",
    }
    errors, conflicts = {}, []
    if request.method == "POST":
        values = {}
        values["pet_ids"], pet_error = validate_pets(request.form, pets, booking["max_pets"])
        if pet_error:
            errors["pet_ids"] = pet_error
        values["special_instructions"] = validate_instructions(request.form, errors)
        if not errors:
            conflicts = update_booking(booking, len(current_pets), values["pet_ids"], values["special_instructions"])
            if not conflicts:
                flash(f"Request #{booking_id} updated.", "success")
                return redirect(url_for("owner.bookings_detail", booking_id=booking_id))

    return render_template(
        "owner/booking_form.html",
        booking=booking,
        service=booking,
        pets=pets,
        slots=[],
        values=values,
        errors=errors,
        conflicts=conflicts,
        fields=FORM_FIELDS,
    ), 422 if errors or conflicts else 200


def update_booking(booking, old_pet_count, pet_ids, instructions):
    """Replace the BookingPet rows (DELETE + INSERT) and update the Booking in one transaction."""
    owner_id = g.user["user_id"]
    with transaction() as cursor:
        cursor.execute(
            "SELECT status, total_price FROM Booking WHERE booking_id = %s AND owner_id = %s FOR UPDATE",
            (booking["booking_id"], owner_id),
        )
        current = cursor.fetchone()
        if current is None:
            abort(404)
        if current["status"] != "pending":
            return ["The sitter has already answered this request, so it can't be changed any more."]
        if len(lock_owned_pets(cursor, owner_id, pet_ids)) != len(pet_ids):
            return ["One of the chosen pets was removed. Reload the page and choose again."]
        busy_pets = pet_conflicts(cursor, pet_ids, booking["start_at"], booking["end_at"], booking["booking_id"])
        if busy_pets:
            return [
                f"{b['name']} already has accepted booking #{b['booking_id']} "
                f"from {fmt(b['start_at'])} to {fmt(b['end_at'])}."
                for b in busy_pets
            ]

        # Keep the price per pet from booking time; only the number of pets changes.
        total = (current["total_price"] / old_pet_count * len(pet_ids)).quantize(current["total_price"])
        cursor.execute("DELETE FROM BookingPet WHERE booking_id = %s", (booking["booking_id"],))
        cursor.executemany(
            "INSERT INTO BookingPet (booking_id, pet_id) VALUES (%s, %s)",
            [(booking["booking_id"], pet_id) for pet_id in pet_ids],
        )
        cursor.execute(
            """
            UPDATE Booking SET special_instructions = %s, total_price = %s
            WHERE booking_id = %s AND owner_id = %s AND status = 'pending'
            """,
            (instructions or None, total, booking["booking_id"], owner_id),
        )
    return []


@bp.route("/bookings/<int:booking_id>/cancel", methods=["GET", "POST"])
def bookings_cancel(booking_id):
    """FR-12, FR-16: pending or accepted -> cancelled before the start; the Payment follows."""
    booking = own_booking_or_404(booking_id)
    if request.method == "POST":
        with transaction() as cursor:
            cursor.execute(
                """
                SELECT b.status, b.start_at, pay.status AS payment_status
                FROM Booking b
                LEFT JOIN Payment pay ON pay.booking_id = b.booking_id
                WHERE b.booking_id = %s AND b.owner_id = %s
                FOR UPDATE
                """,
                (booking_id, g.user["user_id"]),
            )
            current = cursor.fetchone()
            problem = cancel_problem(current)
            if problem is None:
                cursor.execute(
                    "UPDATE Booking SET status = 'cancelled' WHERE booking_id = %s AND owner_id = %s",
                    (booking_id, g.user["user_id"]),
                )
                cursor.execute(
                    "UPDATE Payment SET status = 'Cancelled' WHERE booking_id = %s AND status = 'Pending'",
                    (booking_id,),
                )
        if problem:
            flash(problem, "error")
            return redirect(url_for("owner.bookings_detail", booking_id=booking_id))
        flash(f"Booking #{booking_id} cancelled.", "success")
        return redirect(url_for("owner.bookings"))

    return render_template(
        "owner/booking_cancel.html", booking=booking, pets=booking_pets(booking_id), problem=cancel_problem(booking)
    )


def cancel_problem(booking):
    """Why the booking can't be cancelled, or None."""
    if booking["status"] not in ("pending", "accepted"):
        return f"This booking is already {booking['status']}."
    if booking["start_at"] <= utc_now():
        return "This booking has already started, so it can't be cancelled here. Please talk to your sitter."
    if booking["payment_status"] == "Paid":
        return "This booking is already paid. Please talk to your sitter about cancelling it."
    return None
