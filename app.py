from decimal import Decimal, InvalidOperation
from pathlib import Path

from flask import Flask, jsonify, request
from mysql.connector import Error

from db import get_db_connection


app = Flask(__name__)
SEARCH_SITTERS_SQL = (Path(__file__).parent / "sql" / "search_sitters.sql").read_text(encoding="utf-8")


@app.get("/")
def index():
    return jsonify(message="Welcome to PawConnect!")


@app.get("/api/health/db")
def database_health():
    try:
        with get_db_connection() as connection, connection.cursor(dictionary=True) as cursor:
            cursor.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM `User`) AS `User`,
                    (SELECT COUNT(*) FROM `Pet`) AS `Pet`,
                    (SELECT COUNT(*) FROM `SitterProfile`) AS `SitterProfile`
                """
            )
            counts = cursor.fetchone()
    except (Error, KeyError, ValueError):
        app.logger.warning("PawConnect database health check failed.")
        return jsonify(status="unavailable", error="Database health check failed."), 503

    return jsonify(status="connected", counts=counts)


@app.get("/api/sitters")
def search_sitters():
    filters = {key: request.args.get(key, "").strip() for key in ("city", "district", "category")}
    if not all(filters.values()):
        return jsonify(error="Provide city, district and category."), 400

    try:
        max_price = Decimal(request.args.get("max_price", ""))
        min_rating = Decimal(request.args["min_rating"]) if "min_rating" in request.args else None
        if not max_price.is_finite() or not 0 <= max_price <= Decimal("999999.99"):
            raise ValueError
        if min_rating is not None and (not min_rating.is_finite() or not 0 <= min_rating <= 5):
            raise ValueError
    except (InvalidOperation, ValueError):
        return jsonify(error="Provide a max_price from 0 to 999999.99 and an optional min_rating from 0 to 5."), 400

    try:
        with get_db_connection() as connection, connection.cursor(dictionary=True) as cursor:
            cursor.execute(SEARCH_SITTERS_SQL, {**filters, "max_price": max_price, "min_rating": min_rating})
            sitters = cursor.fetchall()
    except (Error, KeyError, ValueError):
        app.logger.warning("Sitter search could not access the database.")
        return jsonify(error="Sitter search is unavailable."), 503

    return jsonify(sitters=sitters)
