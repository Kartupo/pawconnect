--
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
--

--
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
    COUNT(b.booking_id) AS completed_bookings,
    MAX(b.end_at) AS last_completed_booking
FROM Pet p
LEFT JOIN BookingPet bp ON bp.pet_id = p.pet_id
LEFT JOIN Booking b ON b.booking_id = bp.booking_id
    AND b.status = 'completed'
WHERE p.owner_id = @q01_owner_id
GROUP BY p.pet_id, p.name
ORDER BY p.pet_id;
--

--
-- Q-02: search active sitters and rank them by visible reviews across all services (FR-06).
-- Set the minimum rating to NULL to include sitters with no reviews.
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;
SET @city = 'İstanbul', @district = 'Üsküdar', @category = 'Boarding',
    @max_price = 40.00, @min_rating = 4.0;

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
  AND p.city = @city AND p.district = @district
  AND c.name = @category AND offer.price <= @max_price
GROUP BY p.user_id, u.first_name, u.last_name, p.city, p.district,
         c.category_id, c.name, offer.price, offer.price_unit
HAVING @min_rating IS NULL OR AVG(r.rating) >= @min_rating
ORDER BY AVG(r.rating) DESC, review_count DESC, offer.price, p.user_id;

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
