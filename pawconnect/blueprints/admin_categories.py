from flask import abort, flash, redirect, render_template, request, url_for
from mysql.connector import errorcode
from mysql.connector.errors import IntegrityError

from ..db import execute, query_all, query_one
from .admin import bp


@bp.get("/categories")
def categories():
    rows = query_all(
        """SELECT c.category_id, c.name, c.description, c.is_active, COUNT(s.service_id) AS offers
           FROM ServiceCategory c
           LEFT JOIN SitterService s ON s.category_id = c.category_id
           GROUP BY c.category_id, c.name, c.description, c.is_active
           ORDER BY c.name"""
    )
    return render_template("admin/categories.html", categories=rows)


@bp.route("/categories/new", methods=["GET", "POST"])
@bp.route("/categories/<int:category_id>/edit", methods=["GET", "POST"])
def categories_form(category_id=None):
    values = {}
    errors = {}
    if category_id is not None:
        values = query_one(
            "SELECT name, description FROM ServiceCategory WHERE category_id = %s",
            (category_id,),
        )
        if values is None:
            abort(404)

    if request.method == "POST":
        values = request.form
        name = values.get("name", "").strip()
        description = values.get("description", "").strip()
        if not name or len(name) > 50:
            errors["name"] = "Enter a category name of up to 50 characters."
        if len(description) > 255:
            errors["description"] = "Enter at most 255 characters."

        if not errors:
            try:
                if category_id is None:
                    execute(
                        "INSERT INTO ServiceCategory (name, description) VALUES (%s, %s)",
                        (name, description or None),
                    )
                    flash("Category added.", "success")
                else:
                    execute(
                        "UPDATE ServiceCategory SET name = %s, description = %s WHERE category_id = %s",
                        (name, description or None, category_id),
                    )
                    flash("Category updated.", "success")
                return redirect(url_for("admin.categories"))
            except IntegrityError as error:
                if error.errno != errorcode.ER_DUP_ENTRY:
                    raise
                errors["name"] = "A category with this name already exists."

    return render_template("admin/category_form.html", values=values, errors=errors, editing=category_id is not None)


@bp.post("/categories/<int:category_id>/status")
def categories_status(category_id):
    active = request.form.get("is_active")
    if active not in ("0", "1"):
        abort(400)
    execute("UPDATE ServiceCategory SET is_active = %s WHERE category_id = %s", (int(active), category_id))
    flash("Category activated." if active == "1" else "Category deactivated.", "success")
    return redirect(url_for("admin.categories"))


@bp.post("/categories/<int:category_id>/delete")
def categories_delete(category_id):
    try:
        execute("DELETE FROM ServiceCategory WHERE category_id = %s", (category_id,))
        flash("Category deleted.", "success")
    except IntegrityError as error:
        if error.errno != errorcode.ER_ROW_IS_REFERENCED_2:
            raise
        flash("This category has offers. Deactivate it to keep existing records.", "error")
    return redirect(url_for("admin.categories"))
