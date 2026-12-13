"""Owner review submission and review retrieval on booking pages (FR-06, FR-13)."""

from flask import abort, flash, g, redirect, render_template, request, url_for
from mysql.connector.errors import IntegrityError

from ..db import query_one, transaction
from .owner import bp

REVIEW_FIELDS = ["rating", "comment"]
REVIEW_LABELS = {"rating": "Rating", "comment": "Comment"}

OWNER_BOOKING_REVIEW_SQL = """
    SELECT b.booking_id, b.owner_id, b.status, b.start_at, b.end_at,
           ss.sitter_id, sc.name AS category_name,
           si.first_name AS sitter_first_name, si.last_name AS sitter_last_name,
           r.review_id, r.rating, r.comment, r.is_visible, r.created_at AS review_created_at
    FROM Booking b
    JOIN SitterService ss ON ss.service_id = b.service_id
    JOIN ServiceCategory sc ON sc.category_id = ss.category_id
    JOIN `User` si ON si.user_id = ss.sitter_id
    LEFT JOIN Review r ON r.booking_id = b.booking_id
    WHERE b.booking_id = %s AND b.owner_id = %s
"""


@bp.get("/bookings/<int:booking_id>/review")
def booking_review(booking_id):
    booking = query_one(OWNER_BOOKING_REVIEW_SQL, (booking_id, g.user["user_id"]))
    if booking is None:
        abort(404)
    if booking["review_id"] is not None:
        return render_template(
            "owner/review_form.html",
            booking=booking,
            existing=True,
            values={"rating": str(booking["rating"]), "comment": booking["comment"] or ""},
            errors={},
            labels=REVIEW_LABELS,
        )
    eligible = booking["status"] == "completed"
    return render_template(
        "owner/review_form.html",
        booking=booking,
        existing=False,
        eligible=eligible,
        values={"rating": "", "comment": ""},
        errors={},
        labels=REVIEW_LABELS,
    )


@bp.post("/bookings/<int:booking_id>/review")
def booking_review_submit(booking_id):
    rating_raw = request.form.get("rating", "").strip()
    comment = request.form.get("comment", "").strip()
    errors = {}
    if not rating_raw.isdigit() or not 1 <= int(rating_raw) <= 5:
        errors["rating"] = "Choose a rating from 1 to 5."
    if len(comment.encode("utf-8")) > 65535:
        errors["comment"] = "The review comment is too long."

    already_exists = False
    with transaction() as cursor:
        cursor.execute(
            """
            SELECT b.booking_id, b.owner_id, b.status, r.review_id
            FROM Booking b
            LEFT JOIN Review r ON r.booking_id = b.booking_id
            WHERE b.booking_id = %s
            FOR UPDATE
            """,
            (booking_id,),
        )
        booking = cursor.fetchone()
        if booking is None or booking["owner_id"] != g.user["user_id"]:
            abort(404)
        if booking["review_id"] is not None:
            already_exists = True
            errors["booking"] = "This booking already has a review."
        elif booking["status"] != "completed":
            errors["booking"] = "Only completed bookings can be reviewed."
        if not errors:
            try:
                cursor.execute(
                    "INSERT INTO Review (booking_id, rating, comment) VALUES (%s, %s, %s)",
                    (booking_id, int(rating_raw), comment or None),
                )
            except IntegrityError:
                already_exists = True
                errors["booking"] = "This booking already has a review."

    if errors:
        detail = query_one(OWNER_BOOKING_REVIEW_SQL, (booking_id, g.user["user_id"]))
        if detail is None:
            abort(404)
        return (
            render_template(
                "owner/review_form.html",
                booking=detail,
                existing=already_exists or detail["review_id"] is not None,
                eligible=detail["status"] == "completed",
                values={"rating": rating_raw, "comment": comment},
                errors=errors,
                labels=REVIEW_LABELS,
            ),
            422,
        )

    flash("Review submitted. Thank you for sharing your feedback.", "success")
    return redirect(url_for("owner.bookings_detail", booking_id=booking_id))
