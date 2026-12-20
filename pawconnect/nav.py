"""Navigation for each role.

Each entry is (label, endpoint, icon). An entry is shown only once its endpoint exists, so a
teammate's page appears in the nav as soon as its route is registered: add the route, and the
link shows up. Endpoint names follow the page plan (blueprint.function).
"""

from flask import current_app, request, url_for


NAV = {
    None: [  # guest
        ("Find a sitter", "public.search", "search"),
    ],
    "owner": [
        ("Dashboard", "owner.dashboard", "layout-dashboard"),
        ("Find a sitter", "public.search", "search"),
        ("My pets", "owner.pets", "paw-print"),
        ("My bookings", "owner.bookings", "calendar"),
        ("My account", "auth.account", "user"),
    ],
    "sitter": [
        ("Dashboard", "sitter.dashboard", "layout-dashboard"),
        ("Profile", "sitter.profile", "user"),
        ("Requests", "sitter.requests", "clipboard-list"),
        ("Services", "sitter.services", "heart-handshake"),
        ("Availability", "sitter.availability", "calendar"),
        ("Payments", "sitter.payments", "wallet"),
        ("My account", "auth.account", "user"),
    ],
    "admin": [
        ("Dashboard", "admin.dashboard", "layout-dashboard"),
        ("Users", "admin.users", "users"),
        ("Categories", "admin.categories", "tags"),
        ("Reviews", "admin.reviews", "star"),
        ("Bookings", "admin.bookings", "calendar"),
    ],
}


def nav_items(role):
    items = []
    for label, endpoint, icon in NAV.get(role, []):
        if endpoint not in current_app.view_functions:
            continue
        blueprint = endpoint.split(".")[0]
        active = request.endpoint == endpoint or (
            # sub-pages (e.g. owner.pet_edit) keep their section highlighted, except dashboards
            request.endpoint is not None
            and request.endpoint.startswith(endpoint)
            and not endpoint.endswith(".dashboard")
            and request.blueprint == blueprint
        )
        items.append({"label": label, "url": url_for(endpoint), "icon": icon, "active": active})
    return items


def init_app(app):
    @app.context_processor
    def inject_nav():
        from flask import g

        user = g.get("user")
        return {
            "nav_items": nav_items(user["role"] if user else None),
            "has_endpoint": lambda endpoint: endpoint in current_app.view_functions,
        }
