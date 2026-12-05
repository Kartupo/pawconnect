"""Who is logged in, and which roles may open which pages.

Roles: "owner", "sitter" and "admin" come from User.role. A guest is simply someone who is not
logged in; it is not stored in the database.

    from pawconnect.auth_utils import login_required, role_required

    @bp.get("/pets")
    @role_required("owner")
    def pets():
        ... g.user["user_id"] is the logged-in owner ...
"""

from functools import wraps
from urllib.parse import urlsplit

from flask import abort, flash, g, redirect, request, session, url_for

from .db import query_one


ROLE_HOME = {
    "owner": "owner.dashboard",
    "sitter": "sitter.dashboard",
    "admin": "admin.dashboard",
}


def load_logged_in_user():
    """Load the user on every request, so a deactivated or deleted account is logged out at once."""
    g.user = None
    user_id = session.get("user_id")
    if user_id is None:
        return
    user = query_one(
        "SELECT user_id, first_name, last_name, email, role, is_active FROM `User` WHERE user_id = %s",
        (user_id,),
    )
    if user is None or not user["is_active"]:
        session.clear()
        return
    g.user = user


def init_app(app):
    app.before_request(load_logged_in_user)

    @app.context_processor
    def inject_user():
        return {"current_user": g.get("user")}


def log_in(user):
    session.clear()  # a fresh session on login prevents session fixation
    session["user_id"] = user["user_id"]
    session["role"] = user["role"]


def home_for(user):
    return url_for(ROLE_HOME[user["role"]])


def is_safe_next(target):
    """Only allow redirects back to a path on this site (no //evil.example, no scheme)."""
    if not target:
        return False
    parts = urlsplit(target)
    return not parts.scheme and not parts.netloc and target.startswith("/") and not target.startswith("//")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Please log in to continue.", "info")
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)

    return wrapped


def role_required(*roles):
    """Allow only logged-in users with one of the given roles; others get 403."""

    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if g.user["role"] not in roles:
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator


def guest_only(view):
    """For login and register: a logged-in user is sent to their own home page."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is not None:
            return redirect(home_for(g.user))
        return view(*args, **kwargs)

    return wrapped
