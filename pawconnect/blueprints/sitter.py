"""Pet sitter pages. Every route here needs a logged-in user with role 'sitter'."""

from flask import Blueprint, render_template

from ..auth_utils import role_required


bp = Blueprint("sitter", __name__, url_prefix="/sitter")


@bp.before_request
@role_required("sitter")
def require_sitter():
    """Runs before every route in this blueprint, so new pages are protected automatically."""


@bp.get("")
def dashboard():
    return render_template("sitter/dashboard.html")
