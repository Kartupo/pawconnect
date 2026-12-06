"""A sitter's availability slots: list, add, edit, delete (FR-08).

Rules (including the Milestone 2 feedback fix):
- a slot may not overlap another slot of the same sitter (touching end-to-start is fine);
- an edit may not leave an accepted booking outside the slot it was booked in;
- a slot that holds an accepted booking can't be deleted;
- past slots are history and read-only.

Each change runs in one transaction that first locks the sitter's SitterProfile row with
FOR UPDATE, the same lock the accept-booking transaction takes, so a booking can't be accepted
into a slot while that slot is being changed. The lock comes before any plain SELECT so the
checks read the latest committed rows under REPEATABLE READ.
"""

from datetime import timedelta
from itertools import groupby

from flask import abort, flash, g, redirect, render_template, request, url_for

from ..db import query_all, query_one, transaction
from ..local_time import parse_local_input, to_local, utc_now
from .sitter import bp, sitter_profile


MAX_SLOT_LENGTH = timedelta(days=31)
MAX_DAYS_AHEAD = timedelta(days=365)

# Accepted / pending bookings of this sitter (through any of their services) overlapping a slot.
BOOKINGS_IN_SLOT = """
    SELECT COUNT(*) FROM Booking b
    JOIN SitterService ss ON ss.service_id = b.service_id
    WHERE ss.sitter_id = a.sitter_id
      AND b.status = '{status}'
      AND b.start_at < a.end_at
      AND b.end_at > a.start_at
"""


def own_slot_or_404(availability_id):
    slot = query_one(
        f"""
        SELECT a.availability_id, a.start_at, a.end_at,
               ({BOOKINGS_IN_SLOT.format(status="accepted")}) AS accepted_count,
               ({BOOKINGS_IN_SLOT.format(status="pending")}) AS pending_count
        FROM Availability a
        WHERE a.availability_id = %s
          AND a.sitter_id = %s
        """,
        (availability_id, g.user["user_id"]),
    )
    if slot is None:
        abort(404)
    return slot


def accepted_bookings_in(start_at, end_at):
    return query_all(
        """
        SELECT b.booking_id, b.start_at, b.end_at, sc.name AS category_name, u.first_name AS owner_first_name
        FROM Booking b
        JOIN SitterService ss ON ss.service_id = b.service_id
        JOIN ServiceCategory sc ON sc.category_id = ss.category_id
        JOIN `User` u ON u.user_id = b.owner_id
        WHERE ss.sitter_id = %s
          AND b.status = 'accepted'
          AND b.start_at < %s
          AND b.end_at > %s
        ORDER BY b.start_at
        """,
        (g.user["user_id"], end_at, start_at),
    )


def redirect_if_past(slot):
    if slot["end_at"] <= utc_now():
        flash("This slot has already ended. Past slots are kept as history and can't be changed.", "info")
        return redirect(url_for("sitter.availability", show="past"))
    return None


def validate_slot(form, slot=None):
    values = {"start_at": form.get("start_at", "").strip(), "end_at": form.get("end_at", "").strip()}
    start_at, end_at = parse_local_input(values["start_at"]), parse_local_input(values["end_at"])
    now = utc_now()
    errors = {}

    if not values["start_at"]:
        errors["start_at"] = "Enter when the slot starts."
    elif start_at is None:
        errors["start_at"] = "Enter the start as a date and time."
    elif start_at < now and not (slot and start_at == slot["start_at"]):
        # An ongoing slot keeps its start; a new or moved start must be in the future.
        errors["start_at"] = "The start can't be in the past."
    elif start_at > now + MAX_DAYS_AHEAD:
        errors["start_at"] = "You can add slots up to one year ahead."

    if not values["end_at"]:
        errors["end_at"] = "Enter when the slot ends."
    elif end_at is None:
        errors["end_at"] = "Enter the end as a date and time."
    elif start_at and end_at <= start_at:
        errors["end_at"] = "The end must be after the start."
    elif start_at and end_at - start_at > MAX_SLOT_LENGTH:
        errors["end_at"] = "A slot can be at most 31 days long. Add another slot for a longer period."

    return values, start_at, end_at, errors


def save_slot(start_at, end_at, slot=None):
    """Insert a new slot or update `slot`. Returns a list of conflict messages; empty on success."""
    sitter_id = g.user["user_id"]
    availability_id = slot["availability_id"] if slot else 0
    with transaction() as cursor:
        cursor.execute("SELECT user_id FROM SitterProfile WHERE user_id = %s FOR UPDATE", (sitter_id,))
        if cursor.fetchone() is None:
            return ["Create your sitter profile before adding availability."]

        if slot:
            cursor.execute(
                "SELECT start_at, end_at FROM Availability WHERE availability_id = %s AND sitter_id = %s FOR UPDATE",
                (availability_id, sitter_id),
            )
            current = cursor.fetchone()
            if current is None:
                abort(404)  # deleted in another tab

        cursor.execute(
            """
            SELECT start_at, end_at
            FROM Availability
            WHERE sitter_id = %s
              AND availability_id <> %s
              AND start_at < %s
              AND end_at > %s
            ORDER BY start_at
            """,
            (sitter_id, availability_id, end_at, start_at),
        )
        overlapping = cursor.fetchall()
        if overlapping:
            return [
                "This overlaps your slot from {} to {}. Change the times, or edit that slot instead.".format(
                    fmt(overlapping[0]["start_at"]), fmt(overlapping[0]["end_at"])
                )
            ]

        if slot:
            # Feedback fix: every accepted booking that was inside this slot must still fit in it.
            cursor.execute(
                """
                SELECT b.booking_id, b.start_at, b.end_at
                FROM Booking b
                JOIN SitterService ss ON ss.service_id = b.service_id
                WHERE ss.sitter_id = %s
                  AND b.status = 'accepted'
                  AND b.start_at < %s
                  AND b.end_at > %s
                  AND NOT (b.start_at >= %s AND b.end_at <= %s)
                ORDER BY b.start_at
                """,
                (sitter_id, current["end_at"], current["start_at"], start_at, end_at),
            )
            stranded = cursor.fetchall()
            if stranded:
                earliest = min(b["start_at"] for b in stranded)
                latest = max(b["end_at"] for b in stranded)
                return [
                    f"Accepted booking #{b['booking_id']} ({fmt(b['start_at'])} to {fmt(b['end_at'])}) "
                    "would no longer be inside this slot."
                    for b in stranded
                ] + [f"Keep the slot from {fmt(earliest)} or earlier, until {fmt(latest)} or later."]

            cursor.execute(
                "UPDATE Availability SET start_at = %s, end_at = %s WHERE availability_id = %s AND sitter_id = %s",
                (start_at, end_at, availability_id, sitter_id),
            )
        else:
            cursor.execute(
                "INSERT INTO Availability (sitter_id, start_at, end_at) VALUES (%s, %s, %s)",
                (sitter_id, start_at, end_at),
            )
    return []


def fmt(value):
    local = to_local(value)
    return f"{local:%a} {local.day} {local:%b %H:%M}"


@bp.get("/availability")
def availability():
    show = "past" if request.args.get("show") == "past" else "upcoming"
    profile = sitter_profile()
    slots = []
    if profile:
        slots = query_all(
            f"""
            SELECT a.availability_id, a.start_at, a.end_at,
                   ({BOOKINGS_IN_SLOT.format(status="accepted")}) AS accepted_count,
                   ({BOOKINGS_IN_SLOT.format(status="pending")}) AS pending_count
            FROM Availability a
            WHERE a.sitter_id = %s
              AND {"a.end_at <= %s" if show == "past" else "a.end_at > %s"}
            ORDER BY a.start_at {"DESC" if show == "past" else "ASC"}
            LIMIT 200
            """,
            (g.user["user_id"], utc_now()),
        )

    def week_of(slot):
        day = to_local(slot["start_at"]).date()
        return day - timedelta(days=day.weekday())

    weeks = [(monday, list(group)) for monday, group in groupby(slots, key=week_of)]
    now = utc_now()
    return render_template(
        "sitter/availability.html", profile=profile, weeks=weeks, show=show, now=now, slot_count=len(slots)
    )


@bp.route("/availability/new", methods=["GET", "POST"])
def availability_new():
    if not sitter_profile():
        flash("Create your sitter profile first, then add the times you're available.", "info")
        return redirect(url_for("sitter.availability"))

    values, errors, conflicts = {}, {}, []
    if request.method == "POST":
        values, start_at, end_at, errors = validate_slot(request.form)
        if not errors:
            conflicts = save_slot(start_at, end_at)
            if not conflicts:
                flash(f"Slot added: {fmt(start_at)} to {fmt(end_at)}.", "success")
                return redirect(url_for("sitter.availability"))

    return render_template(
        "sitter/availability_form.html", slot=None, values=values, errors=errors, conflicts=conflicts, bookings=[]
    ), 422 if errors or conflicts else 200


@bp.route("/availability/<int:availability_id>/edit", methods=["GET", "POST"])
def availability_edit(availability_id):
    slot = own_slot_or_404(availability_id)
    if response := redirect_if_past(slot):
        return response

    values = {"start_at": to_local(slot["start_at"]).strftime("%Y-%m-%dT%H:%M"),
              "end_at": to_local(slot["end_at"]).strftime("%Y-%m-%dT%H:%M")}
    errors, conflicts = {}, []
    if request.method == "POST":
        values, start_at, end_at, errors = validate_slot(request.form, slot)
        if not errors:
            conflicts = save_slot(start_at, end_at, slot)
            if not conflicts:
                flash(f"Slot updated: {fmt(start_at)} to {fmt(end_at)}.", "success")
                return redirect(url_for("sitter.availability"))

    return render_template(
        "sitter/availability_form.html",
        slot=slot,
        values=values,
        errors=errors,
        conflicts=conflicts,
        bookings=accepted_bookings_in(slot["start_at"], slot["end_at"]),
    ), 422 if errors or conflicts else 200


@bp.route("/availability/<int:availability_id>/delete", methods=["GET", "POST"])
def availability_delete(availability_id):
    slot = own_slot_or_404(availability_id)
    if response := redirect_if_past(slot):
        return response

    if request.method == "POST":
        with transaction() as cursor:
            cursor.execute("SELECT user_id FROM SitterProfile WHERE user_id = %s FOR UPDATE", (g.user["user_id"],))
            cursor.fetchall()
            # Feedback fix: never delete a slot an accepted booking relies on. Re-checked under the lock.
            cursor.execute(
                f"""
                SELECT ({BOOKINGS_IN_SLOT.format(status="accepted")}) AS accepted_count
                FROM Availability a
                WHERE a.availability_id = %s
                  AND a.sitter_id = %s
                """,
                (availability_id, g.user["user_id"]),
            )
            row = cursor.fetchone()
            if row and not row["accepted_count"]:
                cursor.execute(
                    "DELETE FROM Availability WHERE availability_id = %s AND sitter_id = %s",
                    (availability_id, g.user["user_id"]),
                )
        if row and row["accepted_count"]:
            flash("This slot has an accepted booking, so it can't be deleted.", "error")
            return redirect(url_for("sitter.availability_delete", availability_id=availability_id))
        flash(f"Slot deleted: {fmt(slot['start_at'])} to {fmt(slot['end_at'])}.", "success")
        return redirect(url_for("sitter.availability"))

    return render_template(
        "sitter/availability_delete.html",
        slot=slot,
        bookings=accepted_bookings_in(slot["start_at"], slot["end_at"]),
    )
