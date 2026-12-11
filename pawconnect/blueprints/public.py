"""Pages anyone can open, logged in or not."""

from flask import Blueprint, current_app, jsonify, render_template
from mysql.connector import Error

from ..db import query_one


bp = Blueprint("public", __name__)


@bp.get("/")
def index():
    return render_template("public/index.html")


@bp.get("/api/health/db")
def database_health():
    try:
        counts = query_one(
            """
            SELECT
                (SELECT COUNT(*) FROM `User`) AS `User`,
                (SELECT COUNT(*) FROM `Pet`) AS `Pet`,
                (SELECT COUNT(*) FROM `SitterProfile`) AS `SitterProfile`
            """
        )
    except (Error, KeyError, ValueError):
        current_app.logger.warning("PawConnect database health check failed.")
        return jsonify(status="unavailable", error="Database health check failed."), 503

    return jsonify(status="connected", counts=counts)
