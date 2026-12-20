"""Pet sitter pages. Every route here needs a logged-in user with role 'sitter'."""

from flask import Blueprint, g, render_template

from ..auth_utils import role_required
from ..db import query_one


bp = Blueprint("sitter", __name__, url_prefix="/sitter")


@bp.before_request
@role_required("sitter")
def require_sitter():
    """Runs before every route in this blueprint, so new pages are protected automatically."""


def sitter_profile():
    """The logged-in sitter's profile row, or None if they haven't created one yet."""
    return query_one(
        "SELECT user_id, city, district FROM SitterProfile WHERE user_id = %s",
        (g.user["user_id"],),
    )


@bp.get("")
def dashboard():
    return render_template("sitter/dashboard.html")


# Pages kept in their own modules; importing them registers their routes on this blueprint.
from . import sitter_availability, sitter_payments, sitter_profile_page, sitter_requests, sitter_services  # noqa: E402,F401
