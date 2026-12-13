-- Table 10: Payment
-- Raw SQL CRUD operations on Payment (FR-14, FR-16), targeting rows from the imported Rover dataset.
-- Sitter 10131 has payments across all three statuses: Pending (payment 17728 / booking 44016),
-- Paid (e.g. payment 1695 / booking 4305), and Cancelled (payment 15502 / booking 38609).
-- Booking 2 is a pending booking without a payment record yet.

-- CREATE: create a Pending payment record when a sitter accepts booking 2 (FR-16).
--         In the Flask app, this runs in the same transaction as UPDATE Booking SET status = 'accepted'.
INSERT INTO Payment (booking_id, status)
VALUES (2, 'Pending');

-- READ: list the payments for sitter 10131's bookings with the booking amount, status, and owner (FR-14).
SELECT
    p.payment_id,
    p.booking_id,
    b.start_at,
    b.end_at,
    b.total_price,
    b.status AS booking_status,
    p.status AS payment_status,
    p.created_at,
    p.paid_at,
    u.first_name AS owner_first_name,
    u.last_name AS owner_last_name
FROM Payment p
JOIN Booking b ON b.booking_id = p.booking_id
JOIN `User` u ON u.user_id = b.owner_id
JOIN SitterService ss ON ss.service_id = b.service_id
WHERE ss.sitter_id = 10131
ORDER BY b.start_at DESC;

-- UPDATE: mark pending payment 17728 (booking 44016) as Paid after receiving payment outside the platform (FR-16).
UPDATE Payment
SET status = 'Paid',
    paid_at = CURRENT_TIMESTAMP
WHERE payment_id = 17728
  AND status = 'Pending';

-- DELETE: remove cancelled payment 15502 (booking 38609).
--         Normal booking cancellation updates status to 'Cancelled' (DR-15);
--         DELETE is shown for completeness as an administrative cleanup operation.
DELETE FROM Payment
WHERE payment_id = 15502
  AND status = 'Cancelled';
