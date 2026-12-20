"""Pages anyone can open, logged in or not."""

from flask import Blueprint, abort, current_app, jsonify, render_template
from mysql.connector import Error

from ..db import query_all, query_one


bp = Blueprint("public", __name__)
from . import public_search  # noqa: E402,F401


@bp.get("/")
def index():
    return render_template("public/index.html")


@bp.get("/api/health/db")
def database_health():
    try:
        counts = query_one(
            """
            SELECT
                (SELECT COUNT(*) FROM `User`) AS `User`,
                (SELECT COUNT(*) FROM `Pet`) AS `Pet`,
                (SELECT COUNT(*) FROM `SitterProfile`) AS `SitterProfile`
            """
        )
    except (Error, KeyError, ValueError):
        current_app.logger.warning("PawConnect database health check failed.")
        return jsonify(status="unavailable", error="Database health check failed."), 503

    return jsonify(status="connected", counts=counts)


@bp.get("/sitters/<int:sitter_id>/reviews")
def sitter_reviews(sitter_id):
    """FR-06, FR-13: public visible reviews and visible rating summary for a sitter."""
    sitter = query_one(
        """
        SELECT u.user_id, u.first_name, u.last_name,
               sp.bio, sp.experience_years, sp.city, sp.district
        FROM `User` u
        JOIN SitterProfile sp ON sp.user_id = u.user_id
        WHERE u.user_id = %s
          AND u.role = 'sitter'
          AND u.is_active = TRUE
        """,
        (sitter_id,),
    )
    if sitter is None:
        abort(404)

    summary = query_one(
        """
        SELECT ROUND(AVG(r.rating), 2) AS average_rating,
               COUNT(r.review_id) AS review_count
        FROM Review r
        JOIN Booking b ON b.booking_id = r.booking_id
        JOIN SitterService ss ON ss.service_id = b.service_id
        WHERE ss.sitter_id = %s
          AND b.status = 'completed'
          AND r.is_visible = TRUE
        """,
        (sitter_id,),
    )
    reviews = query_all(
        """
        SELECT r.review_id, r.rating, r.comment, r.created_at,
               ow.first_name AS reviewer_first_name,
               sc.name AS category_name
        FROM Review r
        JOIN Booking b ON b.booking_id = r.booking_id
        JOIN SitterService ss ON ss.service_id = b.service_id
        JOIN ServiceCategory sc ON sc.category_id = ss.category_id
        JOIN `User` ow ON ow.user_id = b.owner_id
        WHERE ss.sitter_id = %s
          AND b.status = 'completed'
          AND r.is_visible = TRUE
        ORDER BY r.created_at DESC, r.review_id DESC
        LIMIT 100
        """,
        (sitter_id,),
    )
    return render_template("public/sitter_reviews.html", sitter=sitter, summary=summary, reviews=reviews)
