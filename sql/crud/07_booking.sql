-- Table 7: Booking
-- Raw SQL CRUD operations on Booking (FR-10, FR-11, FR-12, FR-16), targeting the Rover data loaded by
-- scripts/import_rover.py (reference date 2026-12-03). Every block ends with ROLLBACK, so the file can be
-- run again and leaves the database as imported.
-- Owner 12602 (Barton) has pets 2 (Lonnie) and 3 (Emely). Sitter 12342 (Alita) offers Boarding
-- (service 20960, 36.00 per night, at most 7 pets) and has a free slot on 2026-12-16 09:00-12:00 UTC.
-- Sitter 8142 (Sandy) has pending request 5147 from owner 60310, which no accepted booking overlaps.

-- CREATE: owner 12602 requests sitter 12342's Boarding service for pet 2 (FR-10, FR-11).
-- The booking and its pets are inserted in one transaction (a booking has at least one pet).
-- The sitter's SitterProfile row is locked first, the same lock the accept transaction takes, and the
-- request must lie inside one availability slot and must not overlap an accepted booking of the sitter.
-- total_price = price x started nights x pets = 36.00 x 1 x 1.
START TRANSACTION;

SELECT user_id FROM SitterProfile WHERE user_id = 12342 FOR UPDATE;

SELECT availability_id
FROM Availability
WHERE sitter_id = 12342
  AND start_at <= '2026-12-16 09:00:00'
  AND end_at >= '2026-12-16 11:00:00';            -- 131447: the request fits in this slot

SELECT COUNT(*) AS accepted_overlaps
FROM Booking b
JOIN SitterService ss ON ss.service_id = b.service_id
WHERE ss.sitter_id = 12342
  AND b.status = 'accepted'
  AND b.start_at < '2026-12-16 11:00:00'
  AND '2026-12-16 09:00:00' < b.end_at;           -- 0

INSERT INTO Booking (owner_id, service_id, start_at, end_at, total_price, status, special_instructions)
VALUES (12602, 20960, '2026-12-16 09:00:00', '2026-12-16 11:00:00', 36.00, 'pending',
        'Needs a short walk after lunch.');

SET @new_booking_id = LAST_INSERT_ID();

INSERT INTO BookingPet (booking_id, pet_id)
VALUES (@new_booking_id, 2);

-- READ: owner 12602's bookings with category, sitter and pets, newest first (DR-11).
SELECT
    b.booking_id,
    b.start_at,
    b.end_at,
    b.status,
    b.total_price,
    sc.name AS category_name,
    CONCAT(si.first_name, ' ', si.last_name) AS sitter_name,
    GROUP_CONCAT(p.name ORDER BY p.name SEPARATOR ', ') AS pets
FROM Booking b
JOIN SitterService ss ON ss.service_id = b.service_id
JOIN ServiceCategory sc ON sc.category_id = ss.category_id
JOIN User si ON si.user_id = ss.sitter_id
LEFT JOIN BookingPet bp ON bp.booking_id = b.booking_id
LEFT JOIN Pet p ON p.pet_id = bp.pet_id
WHERE b.owner_id = 12602
GROUP BY b.booking_id, sc.name, si.first_name, si.last_name
ORDER BY b.start_at DESC;

-- UPDATE: owner 12602 changes the special instructions of the new request (only while it is pending).
UPDATE Booking
SET special_instructions = 'Needs a short walk after lunch. No chicken treats.'
WHERE booking_id = @new_booking_id
  AND owner_id = 12602
  AND status = 'pending';

-- UPDATE: the owner cancels the request before it starts (FR-12). A booking is never deleted once
-- it exists, so the history stays complete (DR-16); a Pending payment would be cancelled with it.
UPDATE Booking
SET status = 'cancelled'
WHERE booking_id = @new_booking_id
  AND owner_id = 12602
  AND status IN ('pending', 'accepted')
  AND start_at > UTC_TIMESTAMP();

UPDATE Payment
SET status = 'Cancelled'
WHERE booking_id = @new_booking_id
  AND status = 'Pending';

ROLLBACK;

-- READ: sitter 8142's booking requests with owner, pets, dates, status and payment status (DR-18).
SELECT
    b.booking_id,
    b.start_at,
    b.end_at,
    b.status,
    b.total_price,
    CONCAT(ow.first_name, ' ', ow.last_name) AS owner_name,
    GROUP_CONCAT(p.name ORDER BY p.name SEPARATOR ', ') AS pets,
    pay.status AS payment_status
FROM Booking b
JOIN SitterService ss ON ss.service_id = b.service_id
JOIN User ow ON ow.user_id = b.owner_id
LEFT JOIN BookingPet bp ON bp.booking_id = b.booking_id
LEFT JOIN Pet p ON p.pet_id = bp.pet_id
LEFT JOIN Payment pay ON pay.booking_id = b.booking_id
WHERE ss.sitter_id = 8142
GROUP BY b.booking_id, ow.first_name, ow.last_name, pay.status
ORDER BY b.start_at DESC;

-- UPDATE: sitter 8142 accepts pending request 5147 without double booking (FR-12, FR-16, NFR-04).
-- The sitter's profile row is locked first, so two accepts for the same sitter run one at a time.
-- The status changes only if no accepted booking of the same sitter overlaps the request (Q-05),
-- and then a payment record with status Pending is created.
START TRANSACTION;

SELECT user_id
FROM SitterProfile
WHERE user_id = 8142
FOR UPDATE;

-- Q-05 inside the transaction: count accepted bookings of sitter 8142 that overlap request 5147.
SELECT COUNT(*) INTO @overlaps
FROM Booking req
JOIN SitterService req_ss ON req_ss.service_id = req.service_id
JOIN SitterService other_ss ON other_ss.sitter_id = req_ss.sitter_id
JOIN Booking other ON other.service_id = other_ss.service_id
WHERE req.booking_id = 5147
  AND other.booking_id <> req.booking_id
  AND other.status = 'accepted'
  AND other.start_at < req.end_at
  AND req.start_at < other.end_at;

UPDATE Booking b
JOIN SitterService ss ON ss.service_id = b.service_id
SET b.status = 'accepted'
WHERE b.booking_id = 5147
  AND ss.sitter_id = 8142
  AND b.status = 'pending'
  AND @overlaps = 0;

INSERT INTO Payment (booking_id, status)
SELECT booking_id, 'Pending'
FROM Booking
WHERE booking_id = 5147
  AND status = 'accepted'
  AND NOT EXISTS (SELECT 1 FROM Payment WHERE booking_id = 5147);

SELECT b.status, pay.status AS payment_status
FROM Booking b
LEFT JOIN Payment pay ON pay.booking_id = b.booking_id
WHERE b.booking_id = 5147;                         -- accepted | Pending

-- UPDATE: after the stay, the sitter marks it completed (FR-12). Shown here on the same request;
-- the web page only allows it once end_at has passed.
UPDATE Booking
SET status = 'completed'
WHERE booking_id = 5147
  AND status = 'accepted';

ROLLBACK;

-- UPDATE: a sitter rejects a pending request (FR-12).
START TRANSACTION;

UPDATE Booking b
JOIN SitterService ss ON ss.service_id = b.service_id
SET b.status = 'rejected'
WHERE b.booking_id = 5147
  AND ss.sitter_id = 8142
  AND b.status = 'pending';

ROLLBACK;

-- DELETE: Booking rows are not deleted by the application (DR-16). The FK rules are shown here:
-- BookingPet, Review and Payment rows go with the booking (ON DELETE CASCADE).
START TRANSACTION;

DELETE FROM Booking
WHERE booking_id = 5147;

SELECT COUNT(*) AS pets_left FROM BookingPet WHERE booking_id = 5147;   -- 0

ROLLBACK;
