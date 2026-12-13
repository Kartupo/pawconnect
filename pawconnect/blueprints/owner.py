"""Pet owner pages. Every route here needs a logged-in user with role 'owner'."""

import re
from datetime import date, datetime
from decimal import Decimal

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from mysql.connector import errorcode
from mysql.connector.errors import IntegrityError

from ..auth_utils import role_required
from ..db import execute, query_all, query_one, transaction
from ..local_time import LOCAL_TZ


bp = Blueprint("owner", __name__, url_prefix="/owner")

from . import owner_reviews  # noqa: E402,F401

CARE_FIELDS = {
    "is_spayed_neutered": "Spayed or neutered",
    "is_house_trained": "House trained",
    "good_with_dogs": "Good with dogs",
    "good_with_cats": "Good with cats",
    "good_with_children": "Good with children",
}
PET_OPTIONS = {
    "gender": ("male", "female"),
    "size": ("small", "medium", "large"),
}
PET_FIELDS = ("name", "species", "gender", "birth_date", "weight_kg", "size", *CARE_FIELDS, "description")
OWNED_ACTIVE_PET = "WHERE pet_id = %s AND owner_id = %s AND is_active = TRUE"


@bp.before_request
@role_required("owner")
def require_owner():
    """Runs before every route in this blueprint, so new pages are protected automatically."""


@bp.get("")
def dashboard():
    stats = query_all(
        """
        SELECT p.pet_id, p.name, p.is_active, COUNT(b.booking_id) AS completed_bookings,
               MAX(b.end_at) AS last_completed_booking
        FROM Pet p
        LEFT JOIN BookingPet bp ON bp.pet_id = p.pet_id
        LEFT JOIN Booking b ON b.booking_id = bp.booking_id AND b.status = 'completed'
        WHERE p.owner_id = %s
        GROUP BY p.pet_id, p.name, p.is_active
        ORDER BY p.pet_id
        """,
        (g.user["user_id"],),
    )
    return render_template("owner/dashboard.html", stats=stats)


@bp.get("/pets")
def pets():
    records = query_all(
        """
        SELECT pet_id, name, species, gender, birth_date, weight_kg, size,
               is_spayed_neutered, is_house_trained, good_with_dogs, good_with_cats,
               good_with_children, description
        FROM Pet WHERE owner_id = %s AND is_active = TRUE
        ORDER BY name, pet_id
        """,
        (g.user["user_id"],),
    )
    return render_template("owner/pets.html", pets=records, care_fields=CARE_FIELDS)


def validate_pet(form):
    values = {field: form.get(field, "").strip() for field in PET_FIELDS}
    values["species"] = values["species"] or "Dog"
    data = {field: value or None for field, value in values.items()}
    errors = {}

    if not values["name"]:
        errors["name"] = "Enter your pet's name."
    elif len(values["name"]) > 50:
        errors["name"] = "Use at most 50 characters for the name."
    if len(values["species"]) > 30:
        errors["species"] = "Use at most 30 characters for the species."
    if len(values["description"].encode("utf-8")) > 65535:
        errors["description"] = "The description must fit within 65,535 UTF-8 bytes."

    for field, options in PET_OPTIONS.items():
        if values[field] and values[field] not in options:
            errors[field] = f"Choose a listed {field}."
    for field in CARE_FIELDS:
        if values[field] in ("0", "1"):
            data[field] = values[field] == "1"
        elif values[field]:
            errors[field] = "Choose Yes, No, or Unknown."

    weight = values["weight_kg"]
    if weight:
        if re.fullmatch(r"(?:[0-9]{1,3}(?:\.[0-9]{1,2})?|\.[0-9]{1,2})", weight) and Decimal(weight) > 0:
            data["weight_kg"] = Decimal(weight)
        else:
            errors["weight_kg"] = "Enter a weight from 0.01 to 999.99 kg with up to two decimal places."

    if values["birth_date"]:
        try:
            birth_date = date.fromisoformat(values["birth_date"])
            if birth_date.isoformat() != values["birth_date"] or birth_date.year < 1000:
                raise ValueError
            data["birth_date"] = birth_date
        except ValueError:
            errors["birth_date"] = "Enter a valid birth date."
        else:
            if birth_date > datetime.now(LOCAL_TZ).date():
                errors["birth_date"] = "The birth date cannot be in the future."
    return values, tuple(data[field] for field in PET_FIELDS), errors


def pet_form(pet=None):
    values = dict(pet) if pet else {"species": "Dog"}
    for field in CARE_FIELDS:
        if values.get(field) is not None:
            values[field] = "1" if values[field] else "0"
    errors = {}
    if request.method == "POST":
        values, params, errors = validate_pet(request.form)
        if not errors:
            owner_id = g.user["user_id"]
            if pet is None:
                execute(
                    """
                    INSERT INTO Pet (name, species, gender, birth_date, weight_kg, size,
                                     is_spayed_neutered, is_house_trained, good_with_dogs,
                                     good_with_cats, good_with_children, description, owner_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (*params, owner_id),
                )
                flash("Pet added.", "success")
            else:
                execute(
                    """
                    UPDATE Pet SET name = %s, species = %s, gender = %s, birth_date = %s,
                        weight_kg = %s, size = %s, is_spayed_neutered = %s, is_house_trained = %s,
                        good_with_dogs = %s, good_with_cats = %s, good_with_children = %s,
                        description = %s
                    """ + OWNED_ACTIVE_PET,
                    (*params, pet["pet_id"], owner_id),
                )
                flash("Pet updated.", "success")
            return redirect(url_for("owner.pets"))
    return render_template(
        "owner/pet_form.html", pet=pet, values=values, errors=errors,
        care_fields=CARE_FIELDS, enums=PET_OPTIONS, fields=PET_FIELDS,
    ), 422 if errors else 200


@bp.route("/pets/new", methods=["GET", "POST"])
def pets_new():
    return pet_form()


@bp.route("/pets/<int:pet_id>/edit", methods=["GET", "POST"])
def pets_edit(pet_id):
    pet = query_one("SELECT * FROM Pet " + OWNED_ACTIVE_PET, (pet_id, g.user["user_id"]))
    if pet is None:
        abort(404)
    return pet_form(pet)


@bp.route("/pets/<int:pet_id>/delete", methods=["GET", "POST"])
def pets_delete(pet_id):
    key = (pet_id, g.user["user_id"])
    pet_sql = "SELECT pet_id, name FROM Pet " + OWNED_ACTIVE_PET
    history_sql = "SELECT EXISTS (SELECT 1 FROM BookingPet WHERE pet_id = %s) AS has_history"
    deactivate_sql = "UPDATE Pet SET is_active = FALSE " + OWNED_ACTIVE_PET

    if request.method == "GET":
        pet = query_one(pet_sql, key)
        if pet is None:
            abort(404)
        history = query_one(history_sql, (pet_id,))["has_history"]
        return render_template("owner/pet_delete.html", pet=pet, history=history)

    try:
        with transaction() as cursor:
            # InnoDB foreign-key checks must take a shared lock on this same pet row.
            cursor.execute(pet_sql + " FOR UPDATE", key)
            if cursor.fetchone() is None:
                abort(404)
            cursor.execute(history_sql, (pet_id,))
            history = cursor.fetchone()["has_history"]
            cursor.execute(deactivate_sql if history else "DELETE FROM Pet " + OWNED_ACTIVE_PET, key)
    except IntegrityError as error:
        if error.errno != errorcode.ER_ROW_IS_REFERENCED_2:
            raise
        execute(deactivate_sql, key)
        history = True
    flash("Pet deactivated. Booking history was preserved." if history else "Pet permanently deleted.", "success")
    return redirect(url_for("owner.pets"))


# Pages kept in their own modules; importing them registers their routes on this blueprint.
from . import owner_bookings  # noqa: E402,F401
