"""A sitter's own services: list with market prices (Q-04), add, edit, activate/deactivate, delete (FR-07).

The routes belong to the sitter blueprint, so they are under /sitter and need the sitter role.
"""

from decimal import Decimal, InvalidOperation

from flask import abort, flash, g, redirect, render_template, request, url_for
from mysql.connector import errorcode
from mysql.connector.errors import IntegrityError

from ..db import execute, query_all, query_one
from .sitter import bp, sitter_profile


PRICE_UNITS = {
    "per_hour": "per hour",
    "per_visit": "per visit",
    "per_day": "per day",
    "per_night": "per night",
}
MAX_PRICE = Decimal("999999.99")  # DECIMAL(8,2)
FORM_FIELDS = ["category_id", "price", "price_unit", "max_pets", "description"]


def own_service_or_404(service_id):
    service = query_one(
        """
        SELECT ss.service_id, ss.category_id, sc.name AS category_name, ss.price, ss.price_unit,
               ss.max_pets, ss.description, ss.is_active,
               (SELECT COUNT(*) FROM Booking b WHERE b.service_id = ss.service_id) AS booking_count
        FROM SitterService ss
        JOIN ServiceCategory sc ON sc.category_id = ss.category_id
        WHERE ss.service_id = %s
          AND ss.sitter_id = %s
        """,
        (service_id, g.user["user_id"]),
    )
    if service is None:
        abort(404)  # also for another sitter's service, so ids can't be probed (NFR-05)
    return service


def categories_to_offer():
    """Active categories this sitter doesn't offer yet (one service per category)."""
    return query_all(
        """
        SELECT sc.category_id, sc.name, sc.description
        FROM ServiceCategory sc
        WHERE sc.is_active = TRUE
          AND NOT EXISTS (
              SELECT 1 FROM SitterService ss
              WHERE ss.category_id = sc.category_id AND ss.sitter_id = %s
          )
        ORDER BY sc.name
        """,
        (g.user["user_id"],),
    )


def validate_service(form, category_ids=None):
    """category_ids is the set of categories the sitter may pick; None on edit (category is fixed)."""
    values = {name: form.get(name, "").strip() for name in FORM_FIELDS}
    errors = {}

    if category_ids is not None:
        if not values["category_id"]:
            errors["category_id"] = "Choose the kind of service you offer."
        elif not values["category_id"].isdigit() or int(values["category_id"]) not in category_ids:
            errors["category_id"] = "Choose one of the listed categories."

    try:
        price = Decimal(values["price"].replace(",", "."))
        if not price.is_finite():
            raise InvalidOperation
    except InvalidOperation:
        price = None
    if not values["price"]:
        errors["price"] = "Enter your price."
    elif price is None:
        errors["price"] = "Enter the price as a number, for example 25 or 25.50."
    elif price <= 0:
        errors["price"] = "The price must be more than 0."
    elif price > MAX_PRICE:
        errors["price"] = "The price can be at most 999,999.99."
    elif price != price.quantize(Decimal("0.01")):
        errors["price"] = "Use at most two decimal places."

    if values["price_unit"] not in PRICE_UNITS:
        errors["price_unit"] = "Choose how the price is charged."

    if not values["max_pets"].isdigit() or not 1 <= int(values["max_pets"]) <= 10:
        errors["max_pets"] = "Enter a whole number from 1 to 10."

    if len(values["description"]) > 500:
        errors["description"] = f"Use at most 500 characters (now {len(values['description'])})."

    return values, errors


def service_params(values):
    return (
        Decimal(values["price"].replace(",", ".")).quantize(Decimal("0.01")),
        values["price_unit"],
        int(values["max_pets"]),
        values["description"] or None,
    )


@bp.get("/services")
def services():
    profile = sitter_profile()
    rows = []
    if profile:
        # Q-04: compare each of my services with every active service in my city that has the
        # same category AND the same price unit (a per-hour price can't be compared with per-night).
        rows = query_all(
            """
            SELECT ss.service_id, sc.name AS category_name, sc.is_active AS category_active,
                   ss.price, ss.price_unit, ss.max_pets, ss.description, ss.is_active,
                   (SELECT COUNT(*) FROM Booking b WHERE b.service_id = ss.service_id) AS booking_count,
                   market.sitter_count, market.min_price, market.avg_price, market.max_price
            FROM SitterService ss
            JOIN ServiceCategory sc ON sc.category_id = ss.category_id
            JOIN SitterProfile sp ON sp.user_id = ss.sitter_id
            LEFT JOIN (
                SELECT p.city, s.category_id, s.price_unit,
                       COUNT(DISTINCT s.sitter_id) AS sitter_count,
                       MIN(s.price) AS min_price,
                       AVG(s.price) AS avg_price,
                       MAX(s.price) AS max_price
                FROM SitterService s
                JOIN SitterProfile p ON p.user_id = s.sitter_id
                WHERE s.is_active = TRUE
                  AND p.city = %s
                GROUP BY p.city, s.category_id, s.price_unit
            ) AS market
              ON market.city = sp.city
             AND market.category_id = ss.category_id
             AND market.price_unit = ss.price_unit
            WHERE ss.sitter_id = %s
            ORDER BY ss.is_active DESC, sc.name
            """,
            (profile["city"], g.user["user_id"]),
        )
    return render_template(
        "sitter/services.html",
        profile=profile,
        services=rows,
        price_units=PRICE_UNITS,
        can_add=bool(profile) and bool(categories_to_offer()),
    )


@bp.route("/services/new", methods=["GET", "POST"])
def services_new():
    if not sitter_profile():
        flash("Create your sitter profile first, so owners know where you offer your services.", "info")
        return redirect(url_for("sitter.services"))

    categories = categories_to_offer()
    if not categories:
        flash("You already offer a service in every category. Edit one of your services instead.", "info")
        return redirect(url_for("sitter.services"))

    values, errors = {"price_unit": "per_visit", "max_pets": "1"}, {}
    if request.method == "POST":
        values, errors = validate_service(request.form, {c["category_id"] for c in categories})
        if not errors:
            try:
                execute(
                    """
                    INSERT INTO SitterService (sitter_id, category_id, price, price_unit, max_pets, description)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (g.user["user_id"], int(values["category_id"]), *service_params(values)),
                )
            except IntegrityError as error:
                if error.errno != errorcode.ER_DUP_ENTRY:
                    raise
                errors["category_id"] = "You already offer this service. Edit it from your services list."
            else:
                name = next(c["name"] for c in categories if c["category_id"] == int(values["category_id"]))
                flash(f"{name} added. Owners can now book it.", "success")
                return redirect(url_for("sitter.services"))

    return render_template(
        "sitter/service_form.html",
        service=None,
        categories=categories,
        price_units=PRICE_UNITS,
        values=values,
        errors=errors,
    ), 422 if errors else 200


@bp.route("/services/<int:service_id>/edit", methods=["GET", "POST"])
def services_edit(service_id):
    service = own_service_or_404(service_id)
    values = {
        "price": f"{service['price']:.2f}",
        "price_unit": service["price_unit"],
        "max_pets": str(service["max_pets"]),
        "description": service["description"] or "",
    }
    errors = {}
    if request.method == "POST":
        values, errors = validate_service(request.form)
        if not errors:
            # Existing bookings keep the total_price they were made with.
            execute(
                """
                UPDATE SitterService
                SET price = %s, price_unit = %s, max_pets = %s, description = %s
                WHERE service_id = %s
                  AND sitter_id = %s
                """,
                (*service_params(values), service_id, g.user["user_id"]),
            )
            flash(f"{service['category_name']} updated.", "success")
            return redirect(url_for("sitter.services"))

    return render_template(
        "sitter/service_form.html",
        service=service,
        categories=[],
        price_units=PRICE_UNITS,
        values=values,
        errors=errors,
    ), 422 if errors else 200


@bp.post("/services/<int:service_id>/active")
def services_toggle(service_id):
    service = own_service_or_404(service_id)
    make_active = request.form.get("is_active") == "1"
    execute(
        "UPDATE SitterService SET is_active = %s WHERE service_id = %s AND sitter_id = %s",
        (make_active, service_id, g.user["user_id"]),
    )
    if make_active:
        flash(f"{service['category_name']} is active again and shows up in search.", "success")
    else:
        flash(f"{service['category_name']} is paused. It no longer shows up in search; its bookings are kept.", "success")
    return redirect(url_for("sitter.services"))


@bp.route("/services/<int:service_id>/delete", methods=["GET", "POST"])
def services_delete(service_id):
    service = own_service_or_404(service_id)
    if request.method == "POST":
        if service["booking_count"]:
            # DR-16: a service that appears in bookings is deactivated, never deleted.
            flash("This service has bookings, so it can't be deleted. Pause it instead.", "error")
            return redirect(url_for("sitter.services_delete", service_id=service_id))
        try:
            execute(
                "DELETE FROM SitterService WHERE service_id = %s AND sitter_id = %s",
                (service_id, g.user["user_id"]),
            )
        except IntegrityError as error:
            # A booking was made between the check and the delete (FK ON DELETE RESTRICT).
            if error.errno != errorcode.ER_ROW_IS_REFERENCED_2:
                raise
            flash("This service just got a booking, so it can't be deleted. Pause it instead.", "error")
            return redirect(url_for("sitter.services_delete", service_id=service_id))
        flash(f"{service['category_name']} deleted.", "success")
        return redirect(url_for("sitter.services"))

    return render_template("sitter/service_delete.html", service=service, price_units=PRICE_UNITS)
