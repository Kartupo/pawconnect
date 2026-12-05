"""Admin pages. Every route here needs a logged-in user with role 'admin'."""

from flask import Blueprint, render_template

from ..auth_utils import role_required


bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.before_request
@role_required("admin")
def require_admin():
    """Runs before every route in this blueprint, so new pages are protected automatically."""


@bp.get("")
def dashboard():
    return render_template("admin/dashboard.html")
