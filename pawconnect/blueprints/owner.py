"""Pet owner pages. Every route here needs a logged-in user with role 'owner'."""

from flask import Blueprint, render_template

from ..auth_utils import role_required


bp = Blueprint("owner", __name__, url_prefix="/owner")


@bp.before_request
@role_required("owner")
def require_owner():
    """Runs before every route in this blueprint, so new pages are protected automatically."""


@bp.get("")
def dashboard():
    return render_template("owner/dashboard.html")
