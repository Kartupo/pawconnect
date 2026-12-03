SELECT p.user_id AS sitter_id, u.first_name, u.last_name, p.city, p.district,
       c.name AS category, offer.price, offer.price_unit,
       ROUND(AVG(r.rating), 2) AS average_rating, COUNT(r.review_id) AS review_count
FROM SitterProfile p
JOIN User u ON u.user_id = p.user_id
JOIN SitterService offer ON offer.sitter_id = p.user_id
JOIN ServiceCategory c ON c.category_id = offer.category_id
LEFT JOIN SitterService history ON history.sitter_id = p.user_id
LEFT JOIN Booking b ON b.service_id = history.service_id AND b.status = 'completed'
LEFT JOIN Review r ON r.booking_id = b.booking_id AND r.is_visible = TRUE
WHERE u.role = 'sitter' AND u.is_active = TRUE
  AND offer.is_active = TRUE AND c.is_active = TRUE
  AND p.city = %(city)s AND p.district = %(district)s
  AND c.name = %(category)s AND offer.price <= %(max_price)s
GROUP BY p.user_id, u.first_name, u.last_name, p.city, p.district,
         c.category_id, c.name, offer.price, offer.price_unit
HAVING %(min_rating)s IS NULL OR AVG(r.rating) >= %(min_rating)s
ORDER BY AVG(r.rating) DESC, review_count DESC, offer.price, p.user_id;
