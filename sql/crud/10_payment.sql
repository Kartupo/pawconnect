-- Table 10: Payment
-- Raw SQL CRUD operations on Payment (FR-14, FR-16), targeting rows from sql/seed/sample_data.sql.
-- Sitter 2542 (Isidro Depinho) has four payments: one Cancelled, two Paid, and one Pending.

-- READ: list the payments for sitter 2542's bookings with the booking amount and status.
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
JOIN User u ON u.user_id = b.owner_id
JOIN SitterService ss ON ss.service_id = b.service_id
WHERE ss.sitter_id = 2542
ORDER BY b.start_at;

-- UPDATE: mark the pending payment for booking 69550 as Paid after the sitter receives the money.
UPDATE Payment
SET status = 'Paid',
    paid_at = '2026-12-03 12:00:00'
WHERE payment_id = 42
  AND status = 'Pending';

-- DELETE: remove the cancelled payment record for booking 10775.
--         Normal booking cancellation updates the status to Cancelled (DR-15);
--         this DELETE is a cleanup example for a payment that will not be charged.
DELETE FROM Payment
WHERE payment_id = 8
  AND status = 'Cancelled';
