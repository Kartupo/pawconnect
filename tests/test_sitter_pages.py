from uuid import uuid4

import pytest

from pawconnect import create_app
from pawconnect.db import execute, query_one


@pytest.fixture
def demo():
    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})
    tag = uuid4().hex[:10]
    ids = {}
    name = "Visits " + tag
    with app.app_context():
        for role in ("owner", "admin", "sitter"):
            ids[role] = execute(
                """INSERT INTO User (first_name, last_name, email, password_hash, role)
                   VALUES ('Test', %s, %s, '!disabled', %s)""",
                (tag, role + tag + "@example.test", role),
            )

    def client(role):
        browser = app.test_client()
        with browser.session_transaction() as session:
            session["user_id"] = ids[role]
        return browser

    with app.app_context():
        try:
            yield client, ids, name
        finally:
            execute("DELETE FROM Booking WHERE owner_id = %s", (ids["owner"],))
            execute("DELETE FROM User WHERE user_id IN (%s, %s, %s)", tuple(ids.values()))
            execute("DELETE FROM ServiceCategory WHERE name = %s", (name,))


def test_roles(demo):
    client, ids, name = demo
    assert client("owner").get("/sitter/profile").status_code == 403
    assert client("sitter").post("/admin/categories/new", data={"name": name}).status_code == 403
    assert client("admin").post("/sitter/profile/delete").status_code == 403


def test_profile(demo):
    client, ids, name = demo
    sitter = client("sitter")
    data = dict(city="İstanbul", district="Kadıköy", experience_years="61", user_id=ids["owner"])
    assert b"0 to 60" in sitter.post("/sitter/profile", data=data).data
    data["experience_years"] = "0"
    assert b"Profile created" in sitter.post("/sitter/profile", data=data, follow_redirects=True).data
    assert b'value="0"' in sitter.get("/sitter/profile").data
    data["experience_years"] = "3"
    sitter.post("/sitter/profile", data=data)
    read = "SELECT experience_years FROM SitterProfile WHERE user_id = %s"
    assert query_one(read, (ids["sitter"],))["experience_years"] == 3
    assert query_one(read, (ids["owner"],)) is None
    sitter.post("/sitter/profile/delete")
    assert query_one(read, (ids["sitter"],)) is not None
    sitter.post("/sitter/profile/delete", data={"confirm": "yes"})
    assert query_one(read, (ids["sitter"],)) is None


def test_category(demo):
    client, ids, name = demo
    admin = client("admin")
    admin.post("/admin/categories/new", data={"name": name})
    duplicate = admin.post("/admin/categories/new", data={"name": name})
    assert b"already exists" in duplicate.data
    row = query_one("SELECT category_id FROM ServiceCategory WHERE name = %s", (name,))
    url = "/admin/categories/" + str(row["category_id"])
    admin.post(url + "/edit", data={"name": name, "description": "Feed the cat"})
    assert b"Feed the cat" in admin.get("/admin/categories").data
    admin.post(url + "/delete")
    assert name.encode() not in admin.get("/admin/categories").data


def test_search_and_history(demo):
    client, ids, name = demo
    admin = client("admin")
    sitter = client("sitter")
    owner = client("owner")
    sitter.post("/sitter/profile", data=dict(city="İstanbul", district="Üsküdar", experience_years="2"))
    category = execute("INSERT INTO ServiceCategory (name) VALUES (%s)", (name,))
    url = "/admin/categories/" + str(category)
    service = execute(
        """INSERT INTO SitterService (sitter_id, category_id, price, price_unit)
           VALUES (%s, %s, 35, 'per_day')""", (ids["sitter"], category),
    )
    filters = dict(city="İstanbul", district="Üsküdar", category=name, max_price="35")
    link = f"/owner/bookings/new?service_id={service}".encode()
    assert link in owner.get("/search", query_string=filters).data
    assert link not in owner.get("/search", query_string=dict(filters, max_price="34")).data
    filters["min_rating"] = "4"
    assert link not in owner.get("/search", query_string=filters).data
    booking = execute(
        """INSERT INTO Booking (owner_id, service_id, start_at, end_at, total_price, status)
           VALUES (%s, %s, '2026-01-01', '2026-01-02', 35, 'completed')""",
        (ids["owner"], service),
    )
    execute("INSERT INTO Review (booking_id, rating) VALUES (%s, 4)", (booking,))
    assert link in owner.get("/search", query_string=filters).data
    execute("UPDATE Review SET is_visible = FALSE WHERE booking_id = %s", (booking,))
    assert link not in owner.get("/search", query_string=filters).data
    denied = sitter.post("/sitter/profile/delete", data={"confirm": "yes"}, follow_redirects=True)
    assert b"booking history" in denied.data
    assert b"has offers" in admin.post(url + "/delete", follow_redirects=True).data
    admin.post(url + "/status", data={"is_active": "0"})
    assert name.encode() not in owner.get("/search").data
    assert query_one("SELECT status FROM Booking WHERE booking_id = %s", (booking,))["status"] == "completed"
    admin.post(url + "/status", data={"is_active": "1"})
    assert link in owner.get("/search", query_string={"category": name}).data
