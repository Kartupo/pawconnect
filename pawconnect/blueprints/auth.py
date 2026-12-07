"""Register, log in and log out (FR-01, NFR-01)."""

import re

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from mysql.connector import errorcode
from mysql.connector.errors import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from ..auth_utils import guest_only, home_for, is_safe_next, log_in, login_required, role_required
from ..db import execute, query_one, transaction


bp = Blueprint("auth", __name__)

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_PATTERN = re.compile(r"^\+?[0-9 ()-]{7,20}$")
PASSWORD_MIN_LENGTH = 8
# Checked when the email is unknown, so a wrong email takes as long as a wrong password.
DUMMY_HASH = generate_password_hash("not-a-real-password")


def validate_profile(form):
    values = {
        "first_name": form.get("first_name", "").strip(),
        "last_name": form.get("last_name", "").strip(),
        "email": form.get("email", "").strip().lower(),
        "phone": form.get("phone", "").strip(),
    }
    errors = {}

    for field, label in (("first_name", "first name"), ("last_name", "last name")):
        if not values[field]:
            errors[field] = f"Enter your {label}."
        elif len(values[field]) > 50:
            errors[field] = f"Your {label} can be at most 50 characters."

    if not values["email"]:
        errors["email"] = "Enter your email address."
    elif len(values["email"]) > 255 or not EMAIL_PATTERN.match(values["email"]):
        errors["email"] = "Enter an email address like name@example.com."

    phone = values["phone"]
    if phone and (len(phone) > 20 or not PHONE_PATTERN.fullmatch(phone) or sum(c.isdigit() for c in phone) < 7):
        errors["phone"] = "Use at least 7 digits and at most 20 characters, for example +90 555 123 45 67."

    return values, errors


def validate_registration(form):
    values, errors = validate_profile(form)
    values["role"] = form.get("role", "")
    password = form.get("password", "")
    if len(password) < PASSWORD_MIN_LENGTH:
        errors["password"] = f"Use at least {PASSWORD_MIN_LENGTH} characters."
    elif len(password) > 128:
        errors["password"] = "Use at most 128 characters."

    if values["role"] not in ("owner", "sitter"):
        errors["role"] = "Choose whether you own a pet or want to care for pets."

    return values, password, errors


@bp.route("/register", methods=["GET", "POST"])
@guest_only
def register():
    values, errors = {"role": request.args.get("role", "owner")}, {}

    if request.method == "POST":
        values, password, errors = validate_registration(request.form)
        if not errors:
            try:
                user_id = execute(
                    """
                    INSERT INTO `User` (first_name, last_name, email, password_hash, phone, role)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (
                        values["first_name"],
                        values["last_name"],
                        values["email"],
                        generate_password_hash(password),
                        values["phone"] or None,
                        values["role"],
                    ),
                )
            except IntegrityError as error:
                if error.errno != errorcode.ER_DUP_ENTRY:
                    raise
                errors["email"] = "An account with this email already exists. Log in instead."
            else:
                log_in({"user_id": user_id, "role": values["role"]})
                flash(f"Welcome to PawConnect, {values['first_name']}! Your account is ready.", "success")
                return redirect(url_for("auth.after_login"))

    return render_template("auth/register.html", values=values, errors=errors), 422 if errors else 200


@bp.route("/login", methods=["GET", "POST"])
@guest_only
def login():
    email, error = "", None
    next_url = request.values.get("next", "")

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = None
        if email and password:
            user = query_one(
                "SELECT user_id, first_name, role, password_hash, is_active FROM `User` WHERE email = %s",
                (email,),
            )
        if not email or not password:
            error = "Enter your email and password."
        elif user is None:
            check_password_hash(DUMMY_HASH, password)
            error = "The email or password is incorrect."
        elif not check_password_hash(user["password_hash"], password):
            error = "The email or password is incorrect."
        elif not user["is_active"]:
            error = "This account has been deactivated. Please contact an administrator."
        else:
            log_in(user)
            flash(f"Welcome back, {user['first_name']}!", "success")
            if is_safe_next(next_url):
                return redirect(next_url)
            return redirect(url_for("auth.after_login"))

    return render_template("auth/login.html", email=email, error=error, next_url=next_url), 401 if error else 200


@bp.get("/welcome")
@login_required
def after_login():
    """Send each role to its own home page."""
    return redirect(home_for(g.user))


@bp.post("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("public.index"))


@bp.route("/account", methods=["GET", "POST"])
@role_required("owner", "sitter")
def account():
    user_id = g.user["user_id"]
    errors = {}
    if request.method == "GET":
        values = query_one(
            "SELECT first_name, last_name, email, phone FROM `User` WHERE user_id = %s",
            (user_id,),
        )
        if values is None:
            return redirect(url_for("auth.login"))
    else:
        values, errors = validate_profile(request.form)
        new_password = request.form.get("new_password", "")
        if new_password and not PASSWORD_MIN_LENGTH <= len(new_password) <= 128:
            errors["new_password"] = f"Use {PASSWORD_MIN_LENGTH} to 128 characters."

        if not errors:
            profile = (values["first_name"], values["last_name"], values["email"], values["phone"] or None)
            try:
                with transaction() as cursor:
                    cursor.execute(
                        "SELECT password_hash FROM `User` WHERE user_id = %s AND is_active = TRUE FOR UPDATE",
                        (user_id,),
                    )
                    user = cursor.fetchone()
                    if user is None:
                        return redirect(url_for("auth.login"))
                    if new_password:
                        current_password = request.form.get("current_password", "")
                        if not check_password_hash(user["password_hash"], current_password):
                            errors["current_password"] = "Enter your correct current password."
                        else:
                            cursor.execute(
                                """
                                UPDATE `User` SET first_name = %s, last_name = %s, email = %s, phone = %s,
                                    password_hash = %s
                                WHERE user_id = %s
                                """,
                                (*profile, generate_password_hash(new_password), user_id),
                            )
                    else:
                        cursor.execute(
                            """
                            UPDATE `User` SET first_name = %s, last_name = %s, email = %s, phone = %s
                            WHERE user_id = %s
                            """,
                            (*profile, user_id),
                        )
            except IntegrityError as error:
                if error.errno != errorcode.ER_DUP_ENTRY:
                    raise
                errors["email"] = "An account with this email already exists."
            if not errors:
                flash("Account updated.", "success")
                return redirect(url_for("auth.account"))

    return render_template("auth/account.html", values=values, errors=errors), 422 if errors else 200
