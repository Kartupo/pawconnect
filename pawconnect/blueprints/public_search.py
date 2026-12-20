import re
from decimal import Decimal

from flask import render_template, request

from ..db import query_all
from .public import bp


PAGE_SIZE = 12

SEARCH_SQL = """
WITH sitter_ratings AS (
    SELECT s.sitter_id, AVG(r.rating) AS average_rating, COUNT(*) AS review_count
    FROM SitterService s
    JOIN Booking b ON b.service_id = s.service_id
    JOIN Review r ON r.booking_id = b.booking_id
    WHERE b.status = 'completed' AND r.is_visible = TRUE
    GROUP BY s.sitter_id
)
SELECT p.user_id AS sitter_id, u.first_name, u.last_name, p.city, p.district,
       c.name AS category, o.service_id, o.price, o.price_unit, o.max_pets,
       ROUND(t.average_rating, 2) AS average_rating,
       COALESCE(t.review_count, 0) AS review_count
FROM SitterProfile p
JOIN User u ON u.user_id = p.user_id
JOIN SitterService o ON o.sitter_id = p.user_id
JOIN ServiceCategory c ON c.category_id = o.category_id
LEFT JOIN sitter_ratings t ON t.sitter_id = p.user_id
WHERE u.role = 'sitter' AND u.is_active = TRUE
  AND o.is_active = TRUE AND c.is_active = TRUE
  AND (%s = '' OR p.city = %s)
  AND (%s = '' OR p.district = %s)
  AND (%s = '' OR c.name = %s)
  AND (%s IS NULL OR o.price <= %s)
  AND (%s IS NULL OR t.average_rating >= %s)
ORDER BY t.average_rating DESC, review_count DESC, o.price, p.user_id, o.service_id
LIMIT %s OFFSET %s
"""


@bp.get("/search")
def search():
    categories = query_all("SELECT name FROM ServiceCategory WHERE is_active = TRUE ORDER BY name")
    options = [(row["name"], row["name"]) for row in categories]
    city = request.args.get("city", "").strip()
    district = request.args.get("district", "").strip()
    category = request.args.get("category", "").strip()
    price = request.args.get("max_price", "").strip()
    rating = request.args.get("min_rating", "").strip()
    page = request.args.get("page", 1, type=int)
    errors = {}
    if len(city) > 50:
        errors["city"] = "Enter at most 50 characters."
    if len(district) > 50:
        errors["district"] = "Enter at most 50 characters."
    if category and category not in [row["name"] for row in categories]:
        errors["category"] = "Choose an active category."
    if price and (not re.fullmatch(r"[0-9]{1,6}(\.[0-9]{1,2})?", price) or Decimal(price) <= 0):
        errors["max_price"] = "Enter a price between 0.01 and 999999.99."
    if rating and (not re.fullmatch(r"[1-5](\.[0-9]{1,2})?", rating) or Decimal(rating) > 5):
        errors["min_rating"] = "Enter a rating from 1 to 5."
    if page < 1 or page > 1000000:
        page = 1

    offers = []
    if not errors:
        max_price = Decimal(price) if price else None
        min_rating = Decimal(rating) if rating else None
        offset = (page - 1) * PAGE_SIZE
        offers = query_all(
            SEARCH_SQL,
            (city, city, district, district, category, category,
             max_price, max_price, min_rating, min_rating, PAGE_SIZE + 1, offset),
        )
    filters = dict(city=city, district=district, category=category, max_price=price, min_rating=rating)
    return render_template(
        "public/search.html", filters=filters, options=options, errors=errors,
        offers=offers[:PAGE_SIZE], page=page, has_next=len(offers) > PAGE_SIZE,
    )
