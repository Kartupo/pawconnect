-- Q-01 (FR-03): completed booking statistics for a real owner with at least one pet.
SET @q01_owner_id = (
    SELECT p.owner_id FROM Pet p
    JOIN User u ON u.user_id = p.owner_id
    WHERE u.role = 'owner' AND u.is_active = TRUE
    ORDER BY p.pet_id LIMIT 1
);

SELECT
    p.pet_id,
    p.name,
    p.is_active,
    COUNT(b.booking_id) AS completed_bookings,
    MAX(b.end_at) AS last_completed_booking
FROM Pet p
LEFT JOIN BookingPet bp ON bp.pet_id = p.pet_id
LEFT JOIN Booking b ON b.booking_id = bp.booking_id
    AND b.status = 'completed'
WHERE p.owner_id = @q01_owner_id
GROUP BY p.pet_id, p.name, p.is_active
ORDER BY p.pet_id;
--

--
-- Q-02: Find sitters by location, service, price and rating (FR-06).
-- Set @min_rating to NULL to include sitters without reviews.
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;
SET @city = 'İstanbul';
SET @district = 'Üsküdar';
SET @category = 'Boarding';
SET @max_price = 40;
SET @min_rating = 4;

-- Calculate each sitter's public rating across all their services.
WITH sitter_ratings AS (
    SELECT service.sitter_id, AVG(review.rating) AS average_rating, COUNT(*) AS review_count
    FROM SitterService AS service
    JOIN Booking AS booking ON booking.service_id = service.service_id
    JOIN Review AS review ON review.booking_id = booking.booking_id
    WHERE booking.status = 'completed'
      AND review.is_visible = TRUE
    GROUP BY service.sitter_id
)
-- Find matching offers and attach those ratings.
SELECT profile.user_id AS sitter_id, account.first_name, account.last_name,
       profile.city, profile.district, category.name AS category,
       offer.price, offer.price_unit, ROUND(rating.average_rating, 2) AS average_rating,
       COALESCE(rating.review_count, 0) AS review_count
FROM SitterProfile AS profile
JOIN User AS account ON account.user_id = profile.user_id
JOIN SitterService AS offer ON offer.sitter_id = profile.user_id
JOIN ServiceCategory AS category ON category.category_id = offer.category_id
LEFT JOIN sitter_ratings AS rating ON rating.sitter_id = profile.user_id
WHERE account.role = 'sitter'
  AND account.is_active = TRUE
  AND offer.is_active = TRUE
  AND category.is_active = TRUE
  AND profile.city = @city
  AND profile.district = @district
  AND category.name = @category
  AND offer.price <= @max_price
  AND (@min_rating IS NULL OR rating.average_rating >= @min_rating)
ORDER BY rating.average_rating DESC, review_count DESC, offer.price, profile.user_id;

-- Q-03: Available time slots of sitter 76 in December 2026 with no overlapping accepted booking (FR-09, Melih Kart).
-- Correlated NOT EXISTS subquery checking accepted bookings across all of the sitter's services.
SELECT
    a.availability_id,
    a.sitter_id,
    a.start_at,
    a.end_at
FROM Availability a
WHERE a.sitter_id = 76
  AND a.start_at >= '2026-12-01 00:00:00'
  AND a.end_at   <= '2026-12-20 00:00:00'
  AND NOT EXISTS (
      SELECT 1
      FROM Booking b
      JOIN SitterService ss ON ss.service_id = b.service_id
      WHERE ss.sitter_id = a.sitter_id
        AND b.status = 'accepted'
        AND b.start_at < a.end_at
        AND b.end_at   > a.start_at
  )
ORDER BY a.start_at;

-- Q-04: Market price comparison for sitter 76's services (FR-06, FR-07, Melih Kart).
-- Compares each service against active services in the same city, category, and price_unit
-- so different billing units (per_hour, per_visit, per_day, per_night) are never mixed.
-- Mirrors the query on /sitter/services (pawconnect/blueprints/sitter_services.py).
SELECT
    ss.service_id,
    sc.name AS category_name,
    sc.is_active AS category_active,
    ss.price,
    ss.price_unit,
    ss.max_pets,
    ss.is_active,
    (SELECT COUNT(*) FROM Booking b WHERE b.service_id = ss.service_id) AS booking_count,
    market.sitter_count,
    market.min_price,
    ROUND(market.avg_price, 2) AS avg_price,
    market.max_price
FROM SitterService ss
JOIN ServiceCategory sc ON sc.category_id = ss.category_id
JOIN SitterProfile sp ON sp.user_id = ss.sitter_id
LEFT JOIN (
    SELECT
        p.city,
        s.category_id,
        s.price_unit,
        COUNT(DISTINCT s.sitter_id) AS sitter_count,
        MIN(s.price) AS min_price,
        AVG(s.price) AS avg_price,
        MAX(s.price) AS max_price
    FROM SitterService s
    JOIN SitterProfile p ON p.user_id = s.sitter_id
    WHERE s.is_active = TRUE
      AND p.city = (SELECT city FROM SitterProfile WHERE user_id = 76)
    GROUP BY p.city, s.category_id, s.price_unit
) AS market
  ON market.city = sp.city
 AND market.category_id = ss.category_id
 AND market.price_unit = ss.price_unit
WHERE ss.sitter_id = 76
ORDER BY ss.is_active DESC, sc.name;

-- Q-05: accepted bookings of the same sitter that overlap booking request 61820 (FR-10, FR-12, NFR-04).
-- Self-join of Booking through SitterService on the same sitter, with an interval overlap filter.
-- Returns accepted booking 461 of sitter 7922 for request 61820, and no rows when the request can be
-- accepted (for example, request 5147). The Flask accept route runs it after locking the sitter's
-- SitterProfile row (pawconnect/bookings.py, sitter_requests.py).
SELECT
    other.booking_id,
    other.start_at,
    other.end_at,
    other.status,
    sc.name AS category_name
FROM Booking req
JOIN SitterService req_ss ON req_ss.service_id = req.service_id
JOIN SitterService other_ss ON other_ss.sitter_id = req_ss.sitter_id
JOIN Booking other ON other.service_id = other_ss.service_id
JOIN ServiceCategory sc ON sc.category_id = other_ss.category_id
WHERE req.booking_id = 61820
  AND other.booking_id <> req.booking_id
  AND other.status = 'accepted'
  AND other.start_at < req.end_at
  AND req.start_at < other.end_at
ORDER BY other.start_at;
--

-- Q-06: Monthly payment summary of a sitter (Bedirhan Öztürk).
-- Shows, for each month of the booking's start date, the number of bookings
-- and the total amount in Paid, Pending, and Cancelled status for sitter 10131.
SELECT
    YEAR(b.start_at) AS booking_year,
    MONTH(b.start_at) AS booking_month,
    COUNT(*) AS booking_count,
    SUM(CASE WHEN p.status = 'Paid' THEN b.total_price ELSE 0 END) AS paid_amount,
    SUM(CASE WHEN p.status = 'Pending' THEN b.total_price ELSE 0 END) AS pending_amount,
    SUM(CASE WHEN p.status = 'Cancelled' THEN b.total_price ELSE 0 END) AS cancelled_amount
FROM Payment p
JOIN Booking b ON b.booking_id = p.booking_id
JOIN SitterService ss ON ss.service_id = b.service_id
WHERE ss.sitter_id = 10131
GROUP BY YEAR(b.start_at), MONTH(b.start_at)
ORDER BY booking_year, booking_month;

-- Q-07: Sitters whose visible average rating is below the platform visible average (Bedirhan Öztürk).
-- Only sitters with at least three visible completed-booking reviews are considered;
-- the platform average is computed with a scalar subquery over visible completed-booking reviews.
SELECT
    ss.sitter_id,
    u.first_name,
    u.last_name,
    ROUND(AVG(r.rating), 2) AS average_rating,
    COUNT(*) AS review_count
FROM Review r
JOIN Booking b ON b.booking_id = r.booking_id
JOIN SitterService ss ON ss.service_id = b.service_id
JOIN `User` u ON u.user_id = ss.sitter_id
WHERE r.is_visible = TRUE
  AND b.status = 'completed'
GROUP BY ss.sitter_id, u.first_name, u.last_name
HAVING COUNT(*) >= 3
   AND AVG(r.rating) < (
       SELECT AVG(r2.rating)
       FROM Review r2
       JOIN Booking b2 ON b2.booking_id = r2.booking_id
       WHERE r2.is_visible = TRUE
         AND b2.status = 'completed'
   )
ORDER BY average_rating ASC, review_count DESC;
