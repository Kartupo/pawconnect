"""Auth and role checks. They need the imported Rover database (see README) and run with:

    .venv/bin/python -m pytest tests
"""

import re
import uuid

import pytest

from pawconnect import create_app
from pawconnect.db import get_db_connection


DEMO_PASSWORD = "PawConnectDemo302!"


@pytest.fixture
def app():
    return create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})


@pytest.fixture
def client(app):
    return app.test_client()


def demo_email(role):
    if role == "admin":
        return "admin@example.test"
    connection = get_db_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT email FROM `User` WHERE role = %s AND is_active = TRUE ORDER BY user_id LIMIT 1", (role,)
            )
            return cursor.fetchone()[0]
    finally:
        connection.close()


def log_in(client, email, password=DEMO_PASSWORD, **extra):
    return client.post("/login", data={"email": email, "password": password, **extra})


@pytest.mark.parametrize("role", ["owner", "sitter", "admin"])
def test_login_sends_each_role_to_its_dashboard(client, role):
    response = log_in(client, demo_email(role))
    assert response.status_code == 302
    response = client.get(response.headers["Location"])
    assert response.headers["Location"] == f"/{role}"
    assert client.get(f"/{role}").status_code == 200


def test_wrong_password_is_rejected(client):
    response = log_in(client, demo_email("owner"), "wrong-password")
    assert response.status_code == 401
    assert b"The email or password is incorrect." in response.data
    assert client.get("/owner").status_code == 302  # still logged out


def test_unknown_email_gets_the_same_message(client):
    response = log_in(client, "nobody@example.test")
    assert response.status_code == 401
    assert b"The email or password is incorrect." in response.data


def test_guest_is_sent_to_login_with_next(client):
    response = client.get("/sitter")
    assert response.status_code == 302
    assert response.headers["Location"].startswith("/login?next=/sitter")


def test_next_redirect_only_allows_local_paths(client):
    response = log_in(client, demo_email("owner"), next="//evil.example/")
    assert response.headers["Location"] == "/welcome"
    client.post("/logout")
    response = log_in(client, demo_email("owner"), next="/owner")
    assert response.headers["Location"] == "/owner"


@pytest.mark.parametrize("role, forbidden", [("owner", "/sitter"), ("owner", "/admin"), ("sitter", "/owner"), ("sitter", "/admin"), ("admin", "/owner")])
def test_wrong_role_gets_403(client, role, forbidden):
    log_in(client, demo_email(role))
    assert client.get(forbidden).status_code == 403


def test_logout_ends_the_session(client):
    log_in(client, demo_email("owner"))
    assert client.get("/owner").status_code == 200
    assert client.post("/logout").status_code == 302
    assert client.get("/owner").status_code == 302


def test_register_creates_an_account_and_logs_in(client):
    email = f"test-{uuid.uuid4().hex[:12]}@example.test"
    try:
        response = client.post("/register", data={
            "first_name": "Ada", "last_name": "Test", "email": email.upper(), "phone": "",
            "password": "a-long-password", "role": "sitter",
        })
        assert response.status_code == 302
        assert client.get("/sitter").status_code == 200
        client.post("/logout")
        # stored lower-case, and the new password works
        assert log_in(client, email, "a-long-password").status_code == 302
    finally:
        connection = get_db_connection()
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM `User` WHERE email = %s", (email,))
        connection.commit()
        connection.close()


def test_register_shows_errors_and_keeps_values(client):
    response = client.post("/register", data={
        "first_name": "Ada", "last_name": "", "email": "admin@example.test", "phone": "abc",
        "password": "short", "role": "admin",
    })
    assert response.status_code == 422
    html = response.data.decode()
    assert "Enter your last name." in html
    assert "Use at least 8 characters." in html
    assert "Choose whether you own a pet" in html  # nobody can sign up as admin
    assert 'value="Ada"' in html


def test_register_duplicate_email(client):
    response = client.post("/register", data={
        "first_name": "Ada", "last_name": "Test", "email": "admin@example.test",
        "password": "a-long-password", "role": "owner",
    })
    assert response.status_code == 422
    assert b"An account with this email already exists" in response.data


def test_deactivated_account_cannot_log_in(client):
    email = demo_email("owner")
    connection = get_db_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute("UPDATE `User` SET is_active = FALSE WHERE email = %s", (email,))
        connection.commit()
        response = log_in(client, email)
        assert response.status_code == 401
        assert b"deactivated" in response.data
    finally:
        with connection.cursor() as cursor:
            cursor.execute("UPDATE `User` SET is_active = TRUE WHERE email = %s", (email,))
        connection.commit()
        connection.close()


def test_post_without_csrf_token_is_rejected():
    client = create_app({"TESTING": True}).test_client()
    response = client.post("/login", data={"email": "admin@example.test", "password": DEMO_PASSWORD})
    assert response.status_code == 400
    assert b"This form has expired" in response.data


def test_login_page_has_csrf_token():
    client = create_app({"TESTING": True}).test_client()
    html = client.get("/login").data.decode()
    assert re.search(r'name="csrf_token" value="[^"]+"', html)
