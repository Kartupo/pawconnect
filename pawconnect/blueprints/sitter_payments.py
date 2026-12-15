"""Sitter-facing Payment history, monthly summary (Q-06), and simulated Paid transition (FR-14, FR-16)."""

from flask import flash, g, redirect, render_template, request, url_for

from ..db import query_all, query_one, transaction
from .sitter import bp

VALID_STATUSES = ("Pending", "Paid", "Cancelled")

# Q-06 (FR-14, FR-16): Monthly payment summary of a sitter.
Q06_MONTHLY_SUMMARY = """
    SELECT YEAR(b.start_at) AS booking_year,
           MONTH(b.start_at) AS booking_month,
           COUNT(*) AS booking_count,
           SUM(CASE WHEN p.status = 'Paid' THEN b.total_price ELSE 0 END) AS paid_amount,
           SUM(CASE WHEN p.status = 'Pending' THEN b.total_price ELSE 0 END) AS pending_amount,
           SUM(CASE WHEN p.status = 'Cancelled' THEN b.total_price ELSE 0 END) AS cancelled_amount
    FROM Payment p
    JOIN Booking b ON b.booking_id = p.booking_id
    JOIN SitterService ss ON ss.service_id = b.service_id
    WHERE ss.sitter_id = %s
    GROUP BY YEAR(b.start_at), MONTH(b.start_at)
    ORDER BY booking_year DESC, booking_month DESC
"""


@bp.get("/payments")
def payments():
    status = request.args.get("status", "")
    status = status if status in VALID_STATUSES else ""
    condition = "AND p.status = %s" if status else ""
    params = (g.user["user_id"], status) if status else (g.user["user_id"],)

    rows = query_all(
        f"""
        SELECT p.payment_id, p.booking_id, p.status, p.created_at, p.paid_at,
               b.start_at, b.end_at, b.total_price, b.status AS booking_status,
               sc.name AS category_name,
               ow.first_name AS owner_first_name, ow.last_name AS owner_last_name
        FROM Payment p
        JOIN Booking b ON b.booking_id = p.booking_id
        JOIN SitterService ss ON ss.service_id = b.service_id
        JOIN ServiceCategory sc ON sc.category_id = ss.category_id
        JOIN `User` ow ON ow.user_id = b.owner_id
        WHERE ss.sitter_id = %s
          {condition}
        ORDER BY p.created_at DESC, p.payment_id DESC
        LIMIT 200
        """,
        params,
    )
    totals = query_one(
        """
        SELECT COUNT(*) AS payment_count,
               COALESCE(SUM(p.status = 'Paid'), 0) AS paid_count,
               COALESCE(SUM(p.status = 'Pending'), 0) AS pending_count,
               COALESCE(SUM(p.status = 'Cancelled'), 0) AS cancelled_count,
               COALESCE(SUM(CASE WHEN p.status = 'Paid' THEN b.total_price ELSE 0 END), 0) AS paid_amount,
               COALESCE(SUM(CASE WHEN p.status = 'Pending' THEN b.total_price ELSE 0 END), 0) AS pending_amount
        FROM Payment p
        JOIN Booking b ON b.booking_id = p.booking_id
        JOIN SitterService ss ON ss.service_id = b.service_id
        WHERE ss.sitter_id = %s
        """,
        (g.user["user_id"],),
    )
    monthly = query_all(Q06_MONTHLY_SUMMARY, (g.user["user_id"],))
    return render_template(
        "sitter/payments.html",
        payments=rows,
        status=status,
        totals=totals,
        monthly=monthly,
    )


@bp.post("/payments/<int:payment_id>/paid")
def payment_mark_paid(payment_id):
    """FR-16: Pending -> Paid with paid_at timestamp for an accepted or completed booking."""
    problem = None
    with transaction() as cursor:
        # Lock Booking then Payment to match owner_bookings.bookings_cancel and avoid deadlocks.
        cursor.execute(
            """
            SELECT p.payment_id, p.booking_id, p.status, b.status AS booking_status
            FROM Booking b
            JOIN Payment p ON p.booking_id = b.booking_id
            JOIN SitterService ss ON ss.service_id = b.service_id
            WHERE p.payment_id = %s
              AND ss.sitter_id = %s
            FOR UPDATE
            """,
            (payment_id, g.user["user_id"]),
        )
        payment = cursor.fetchone()
        if payment is None:
            flash("Payment not found.", "error")
            return redirect(url_for("sitter.payments"))
        if payment["status"] != "Pending":
            problem = f"This payment is already {payment['status']}."
        elif payment["booking_status"] not in ("accepted", "completed"):
            problem = "Only a payment for an accepted or completed booking can be marked paid."
        else:
            cursor.execute(
                """
                UPDATE Payment
                SET status = 'Paid', paid_at = CURRENT_TIMESTAMP
                WHERE payment_id = %s AND status = 'Pending'
                """,
                (payment_id,),
            )

    if problem:
        flash(problem, "error")
    else:
        flash(f"Payment #{payment_id} marked as paid.", "success")

    next_url = request.form.get("next", "")
    if next_url.startswith("/sitter/"):
        return redirect(next_url)
    return redirect(url_for("sitter.payments"))
