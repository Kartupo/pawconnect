from flask import flash, g, redirect, render_template, request, url_for
from mysql.connector import errorcode
from mysql.connector.errors import IntegrityError

from ..db import execute, query_one
from .sitter import bp


@bp.route("/profile", methods=["GET", "POST"])
def profile():
    user_id = g.user["user_id"]
    row = query_one(
        "SELECT bio, experience_years, city, district FROM SitterProfile WHERE user_id = %s",
        (user_id,),
    )
    values = row or {}
    errors = {}

    if request.method == "POST":
        city = request.form.get("city", "").strip()
        district = request.form.get("district", "").strip()
        bio = request.form.get("bio", "").strip()
        years = request.form.get("experience_years", "").strip()
        values = request.form

        if not city or len(city) > 50:
            errors["city"] = "Enter a city of up to 50 characters."
        if not district or len(district) > 50:
            errors["district"] = "Enter a district of up to 50 characters."
        if not years.isdecimal() or len(years) > 2 or int(years) > 60:
            errors["experience_years"] = "Enter a whole number from 0 to 60."
        if len(bio) > 2000:
            errors["bio"] = "Keep your bio under 2,001 characters."

        if not errors:
            if row is None:
                try:
                    execute(
                        """INSERT INTO SitterProfile (user_id, bio, experience_years, city, district)
                           VALUES (%s, %s, %s, %s, %s)""",
                        (user_id, bio or None, int(years), city, district),
                    )
                    flash("Profile created.", "success")
                except IntegrityError as error:
                    if error.errno != errorcode.ER_DUP_ENTRY:
                        raise
                    flash("You already have a profile. Check it before saving again.", "info")
            else:
                execute(
                    """UPDATE SitterProfile SET bio = %s, experience_years = %s, city = %s, district = %s
                       WHERE user_id = %s""",
                    (bio or None, int(years), city, district, user_id),
                )
                flash("Profile updated.", "success")
            return redirect(url_for("sitter.profile"))

    return render_template("sitter/profile.html", values=values, errors=errors, editing=row is not None)


@bp.post("/profile/delete")
def profile_delete():
    if request.form.get("confirm") != "yes":
        flash("Confirm the removal of your profile, services and slots.", "error")
        return redirect(url_for("sitter.profile"))

    try:
        execute("DELETE FROM SitterProfile WHERE user_id = %s", (g.user["user_id"],))
        flash("Profile deleted. Your account is still active.", "success")
    except IntegrityError as error:
        if error.errno != errorcode.ER_ROW_IS_REFERENCED_2:
            raise
        flash("You have booking history. Keep your profile and pause your services instead.", "error")
    return redirect(url_for("sitter.profile"))
