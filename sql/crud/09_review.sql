-- Table 9: Review
-- Raw SQL CRUD operations on Review (FR-06, FR-13, FR-15), targeting rows from the imported Rover dataset.
-- Booking 6 is a completed booking without a review (owner 64388, sitter 8690 Ron Lebel).
-- Sitter 945 (Kassandra Chilinskas) has review 4 (booking 13, 1-star rating).

-- CREATE: submit an owner review for completed booking 6 (FR-13).
INSERT INTO Review (booking_id, rating, comment)
VALUES (6, 5, 'Ron took wonderful care of our dog and sent regular updates.');

-- READ: list visible public reviews of sitter 945 with reviewer first name, service category, and date (FR-06, FR-13).
SELECT
    r.review_id,
    r.booking_id,
    sc.name AS category_name,
    u.first_name AS reviewer_first_name,
    r.rating,
    r.comment,
    r.is_visible,
    r.created_at
FROM Review r
JOIN Booking b ON b.booking_id = r.booking_id
JOIN `User` u ON u.user_id = b.owner_id
JOIN SitterService ss ON ss.service_id = b.service_id
JOIN ServiceCategory sc ON sc.category_id = ss.category_id
WHERE ss.sitter_id = 945
  AND b.status = 'completed'
  AND r.is_visible = TRUE
ORDER BY r.created_at DESC;

-- UPDATE: hide review 4 during administrative moderation so it is excluded from public ratings (FR-15).
UPDATE Review
SET is_visible = FALSE
WHERE review_id = 4;

-- DELETE: permanently remove review 4 if confirmed as spam or abuse (FR-15).
--         Normal moderation hides a review with is_visible = FALSE.
DELETE FROM Review
WHERE review_id = 4;
