from flask import Flask, jsonify
from mysql.connector import Error

from db import get_db_connection


app = Flask(__name__)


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
