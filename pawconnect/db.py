"""MySQL access with raw, parameterized SQL (mysql-connector-python, no ORM).

One connection per request, opened on first use and closed when the request ends.

    from pawconnect.db import query_one, query_all, execute

    user = query_one("SELECT * FROM `User` WHERE email = %s", (email,))
    new_id = execute("INSERT INTO Pet (...) VALUES (%s, ...)", (...,))

For several statements that must succeed or fail together, use transaction():

    with transaction() as cursor:
        cursor.execute("SELECT ... FOR UPDATE", (...,))
        cursor.execute("INSERT ...", (...,))
"""

import os
from contextlib import contextmanager
from pathlib import Path

import mysql.connector
from dotenv import load_dotenv
from flask import g


load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def get_db_connection():
    """Open a new MySQL connection. The caller is responsible for closing it."""
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "3308")),
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        database=os.environ["DB_NAME"],
        time_zone="+00:00",
        connection_timeout=5,
    )


def get_db():
    """The connection for the current request."""
    if "db" not in g:
        g.db = get_db_connection()
    return g.db


def close_db(exception=None):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def init_app(app):
    app.teardown_appcontext(close_db)


def query_all(sql, params=()):
    with get_db().cursor(dictionary=True) as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall()


def query_one(sql, params=()):
    with get_db().cursor(dictionary=True) as cursor:
        cursor.execute(sql, params)
        row = cursor.fetchone()
        cursor.fetchall()  # drain any extra rows so the connection stays usable
        return row


def execute(sql, params=()):
    """Run one INSERT, UPDATE or DELETE and commit it. Returns the new AUTO_INCREMENT id, if any."""
    connection = get_db()
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            last_id = cursor.lastrowid
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return last_id


@contextmanager
def transaction():
    """Yield a dictionary cursor inside one transaction; commit on success, roll back on any error."""
    connection = get_db()
    if connection.in_transaction:
        connection.commit()
    connection.start_transaction()
    try:
        with connection.cursor(dictionary=True) as cursor:
            yield cursor
        connection.commit()
    except Exception:
        connection.rollback()
        raise
