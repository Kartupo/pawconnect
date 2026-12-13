"""Admin review moderation (FR-15) and below-average sitter report (Q-07)."""

from flask import flash, redirect, render_template, request, url_for

from ..db import query_all, query_one, transaction
from .admin import bp

# Q-07 (FR-15): Sitters with >= 3 visible completed-booking reviews whose average rating
# is below the platform visible average.
Q07_BELOW_AVERAGE_SITTERS = """
    SELECT ss.sitter_id,
           u.first_name,
           u.last_name,
           sp.city,
           sp.district,
           ROUND(AVG(r.rating), 2) AS average_rating,
           COUNT(*) AS review_count
    FROM Review r
    JOIN Booking b ON b.booking_id = r.booking_id
    JOIN SitterService ss ON ss.service_id = b.service_id
    JOIN `User` u ON u.user_id = ss.sitter_id
    JOIN SitterProfile sp ON sp.user_id = ss.sitter_id
    WHERE r.is_visible = TRUE
      AND b.status = 'completed'
    GROUP BY ss.sitter_id, u.first_name, u.last_name, sp.city, sp.district
    HAVING COUNT(*) >= 3
       AND AVG(r.rating) < (
           SELECT AVG(r2.rating)
           FROM Review r2
           JOIN Booking b2 ON b2.booking_id = r2.booking_id
           WHERE r2.is_visible = TRUE
             AND b2.status = 'completed'
       )
    ORDER BY average_rating ASC, review_count DESC, ss.sitter_id ASC
    LIMIT 100
"""

PLATFORM_AVERAGE_SQL = """
    SELECT ROUND(AVG(r.rating), 2) AS avg_rating, COUNT(*) AS visible_count
    FROM Review r
    JOIN Booking b ON b.booking_id = r.booking_id
    WHERE r.is_visible = TRUE
      AND b.status = 'completed'
"""


@bp.get("/reviews")
def reviews():
    tab = request.args.get("tab", "")
    visible = request.args.get("visible", "")
    visible = visible if visible in ("0", "1") else ""

    counts = query_one(
        """
        SELECT COUNT(*) AS total,
               COALESCE(SUM(is_visible = TRUE), 0) AS visible_count,
               COALESCE(SUM(is_visible = FALSE), 0) AS hidden_count
        FROM Review
        """
    )

    if tab == "below_avg":
        platform = query_one(PLATFORM_AVERAGE_SQL)
        below_avg = query_all(Q07_BELOW_AVERAGE_SITTERS)
        return render_template(
            "admin/reviews.html",
            tab="below_avg",
            visible="",
            counts=counts,
            reviews=[],
            platform=platform,
            below_avg=below_avg,
        )

    where = ""
    params = []
    if visible:
        where = " WHERE r.is_visible = %s"
        params.append(int(visible))

    rows = query_all(
        """
        SELECT r.review_id, r.booking_id, r.rating, r.comment, r.is_visible, r.created_at,
               b.status AS booking_status,
               ss.sitter_id,
               sc.name AS category_name,
               ow.first_name AS owner_first_name, ow.last_name AS owner_last_name,
               si.first_name AS sitter_first_name, si.last_name AS sitter_last_name
        FROM Review r
        JOIN Booking b ON b.booking_id = r.booking_id
        JOIN SitterService ss ON ss.service_id = b.service_id
        JOIN ServiceCategory sc ON sc.category_id = ss.category_id
        JOIN `User` ow ON ow.user_id = b.owner_id
        JOIN `User` si ON si.user_id = ss.sitter_id
        """
        + where
        + " ORDER BY r.created_at DESC, r.review_id DESC LIMIT 200",
        tuple(params),
    )
    return render_template(
        "admin/reviews.html",
        tab="list",
        visible=visible,
        counts=counts,
        reviews=rows,
        platform=None,
        below_avg=[],
    )


@bp.post("/reviews/<int:review_id>/visibility")
def review_visibility(review_id):
    visible = request.form.get("is_visible")
    if visible not in ("0", "1"):
        flash("Invalid visibility option.", "error")
        return redirect(url_for("admin.reviews"))

    with transaction() as cursor:
        cursor.execute("SELECT review_id FROM Review WHERE review_id = %s FOR UPDATE", (review_id,))
        if cursor.fetchone() is None:
            flash("Review not found.", "error")
            return redirect(url_for("admin.reviews"))
        cursor.execute("UPDATE Review SET is_visible = %s WHERE review_id = %s", (int(visible), review_id))

    flash(f"Review #{review_id} hidden from public ratings." if visible == "0" else f"Review #{review_id} restored.", "success")
    return redirect(url_for("admin.reviews"))


@bp.post("/reviews/<int:review_id>/delete")
def review_delete(review_id):
    """FR-15: permanently delete a review (e.g. confirmed spam or abuse)."""
    deleted = False
    with transaction() as cursor:
        cursor.execute("SELECT review_id FROM Review WHERE review_id = %s FOR UPDATE", (review_id,))
        if cursor.fetchone() is not None:
            cursor.execute("DELETE FROM Review WHERE review_id = %s", (review_id,))
            deleted = True

    if not deleted:
        flash("Review not found.", "error")
    else:
        flash(f"Review #{review_id} permanently deleted.", "success")
    return redirect(url_for("admin.reviews"))
