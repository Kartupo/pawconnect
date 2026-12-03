-- Table 9: Review
-- Raw SQL CRUD operations on Review (FR-06, FR-13, FR-15), targeting rows from sql/seed/sample_data.sql.
-- Sitter 296 (Markus Eggins) has three reviews; review 10158 is the 1-star review.

-- READ: list the reviews of sitter 296 with the reviewer, booking dates, rating, and visibility.
SELECT
    r.review_id,
    r.booking_id,
    b.start_at,
    b.end_at,
    u.first_name AS reviewer_first_name,
    u.last_name AS reviewer_last_name,
    r.rating,
    r.comment,
    r.is_visible,
    r.created_at
FROM Review r
JOIN Booking b ON b.booking_id = r.booking_id
JOIN User u ON u.user_id = b.owner_id
JOIN SitterService ss ON ss.service_id = b.service_id
WHERE ss.sitter_id = 296
ORDER BY r.created_at DESC;

-- UPDATE: hide the 1-star review (review 10158) during moderation.
UPDATE Review
SET is_visible = FALSE
WHERE review_id = 10158;

-- DELETE: remove the hidden review after it is confirmed as spam.
--         Normal moderation only sets is_visible = FALSE (FR-15).
DELETE FROM Review
WHERE review_id = 10158;
