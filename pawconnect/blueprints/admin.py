"""Admin pages. Every route here needs a logged-in user with role 'admin'."""

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from mysql.connector import errorcode
from mysql.connector.errors import IntegrityError

from ..auth_utils import role_required
from ..db import query_all, query_one, transaction


bp = Blueprint("admin", __name__, url_prefix="/admin")
from . import admin_categories, admin_reviews  # noqa: E402,F401

ROLES = ("owner", "sitter", "admin")
PAGE_SIZE = 25
USER_FIELDS = "user_id, first_name, last_name, email, role, is_active, created_at"
BOOKING_HISTORY = """
    SELECT (
        EXISTS (SELECT 1 FROM Booking WHERE owner_id = %s)
        OR EXISTS (
            SELECT 1 FROM SitterProfile sp
            JOIN SitterService ss ON ss.sitter_id = sp.user_id
            JOIN Booking b ON b.service_id = ss.service_id
            WHERE sp.user_id = %s
        )
        OR EXISTS (
            SELECT 1 FROM Pet p JOIN BookingPet bp ON bp.pet_id = p.pet_id
            WHERE p.owner_id = %s
        )
    ) AS has_history
"""


@bp.before_request
@role_required("admin")
def require_admin():
    """Runs before every route in this blueprint, so new pages are protected automatically."""


@bp.get("")
def dashboard():
    return render_template("admin/dashboard.html")


@bp.get("/users")
def users():
    role = request.args.get("role", "")
    active = request.args.get("active", "")
    search = request.args.get("q", "").strip()[:255]
    role = role if role in ROLES else ""
    active = active if active in ("0", "1") else ""
    conditions, params = [], []
    if role:
        conditions.append("role = %s")
        params.append(role)
    if active:
        conditions.append("is_active = %s")
        params.append(int(active))
    if search:
        conditions.append("(email LIKE %s ESCAPE '!' OR CONCAT_WS(' ', first_name, last_name) LIKE %s ESCAPE '!')")
        term = "%" + search.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"
        params.extend((term, term))

    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    total = query_one("SELECT COUNT(*) AS total FROM `User`" + where, tuple(params))["total"]
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(request.args.get("page", 1, type=int), 1), pages)
    records = query_all(
        "SELECT " + USER_FIELDS + " FROM `User`" + where + " ORDER BY user_id LIMIT %s OFFSET %s",
        (*params, PAGE_SIZE, (page - 1) * PAGE_SIZE),
    )
    return render_template(
        "admin/users.html", users=records, roles=ROLES, role=role, active=active, q=search,
        total=total, page=page, pages=pages,
    )


@bp.post("/users/<int:user_id>/active")
def users_active(user_id):
    active = request.form.get("is_active")
    if active not in ("0", "1"):
        abort(400)
    if active == "0" and user_id == g.user["user_id"]:
        abort(403)
    with transaction() as cursor:
        cursor.execute("SELECT user_id FROM `User` WHERE user_id = %s FOR UPDATE", (user_id,))
        if cursor.fetchone() is None:
            abort(404)
        cursor.execute("UPDATE `User` SET is_active = %s WHERE user_id = %s", (int(active), user_id))
    flash("Account activated." if active == "1" else "Account deactivated.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:user_id>/delete", methods=["GET", "POST"])
def users_delete(user_id):
    if user_id == g.user["user_id"]:
        abort(403)
    key = (user_id,)
    user_sql = "SELECT " + USER_FIELDS + " FROM `User` WHERE user_id = %s"
    if request.method == "GET":
        user = query_one(user_sql, key)
        if user is None:
            abort(404)
        blocked = query_one(BOOKING_HISTORY, key * 3)["has_history"]
        return render_template("admin/user_delete.html", user=user, blocked=blocked)

    try:
        with transaction() as cursor:
            cursor.execute(user_sql + " FOR UPDATE", key)
            user = cursor.fetchone()
            if user is None:
                abort(404)
            cursor.execute(BOOKING_HISTORY, key * 3)
            blocked = cursor.fetchone()["has_history"]
            if not blocked:
                # Restrictive foreign keys also cover bookings committed after the history check.
                cursor.execute("DELETE FROM `User` WHERE user_id = %s", key)
    except IntegrityError as error:
        if error.errno != errorcode.ER_ROW_IS_REFERENCED_2:
            raise
        blocked = True

    if blocked:
        return render_template("admin/user_delete.html", user=user, blocked=True), 409
    flash("Account permanently deleted.", "success")
    return redirect(url_for("admin.users"))
