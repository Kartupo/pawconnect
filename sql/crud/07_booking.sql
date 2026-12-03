-- Table 7: Booking
-- Raw SQL CRUD operations on Booking (FR-10, FR-11, FR-12), targeting rows from sql/seed/sample_data.sql.
-- Owner 22751 has pets 15207 and 15208. Sitter 21 offers Boarding (service_id 40, 36.00 per night, max 3 pets)
-- and has a free availability slot on 2026-12-10 09:00-15:00. Sitter 2542 has pending request 44610.

-- CREATE: owner 22751 books sitter 21's Boarding service for pet 15207.
-- The booking and its pets are inserted in one transaction (a booking has at least one pet).
-- total_price is calculated from the service price at booking time: 1 night x 36.00.
START TRANSACTION;

INSERT INTO Booking (owner_id, service_id, start_at, end_at, total_price, status, special_instructions)
VALUES (22751, 40, '2026-12-10 10:00:00', '2026-12-10 14:00:00', 36.00, 'pending',
        'Needs a short walk after lunch.');

SET @new_booking_id = LAST_INSERT_ID();

INSERT INTO BookingPet (booking_id, pet_id)
VALUES (@new_booking_id, 15207);

COMMIT;

-- READ: owner 22751's bookings for the dashboard (DR-11), with category, sitter and pets, newest first.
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
WHERE b.owner_id = 22751
GROUP BY b.booking_id, sc.name, si.first_name, si.last_name
ORDER BY b.start_at DESC;

-- READ: sitter 2542's booking requests with owner, pets, dates, status and payment status (DR-18).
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
WHERE ss.sitter_id = 2542
GROUP BY b.booking_id, ow.first_name, ow.last_name, pay.status
ORDER BY b.start_at;

-- UPDATE: owner 22751 changes the special instructions of the new booking (only while it is pending).
UPDATE Booking
SET special_instructions = 'Needs a short walk after lunch. No chicken treats.'
WHERE booking_id = @new_booking_id
  AND owner_id = 22751
  AND status = 'pending';

-- UPDATE: sitter 2542 accepts pending request 44610 without double booking (FR-12, FR-16, NFR-04).
-- The sitter's profile row is locked first, so two accepts for the same sitter run one at a time.
-- The status changes only if no accepted booking of the same sitter overlaps the request (Q-05),
-- and then a payment record with status Pending is created.
START TRANSACTION;

SELECT user_id
FROM SitterProfile
WHERE user_id = 2542
FOR UPDATE;

-- Q-05 inside the transaction: count accepted bookings of sitter 2542 that overlap request 44610.
SELECT COUNT(*) INTO @overlaps
FROM Booking req
JOIN SitterService req_ss ON req_ss.service_id = req.service_id
JOIN SitterService other_ss ON other_ss.sitter_id = req_ss.sitter_id
JOIN Booking other ON other.service_id = other_ss.service_id
WHERE req.booking_id = 44610
  AND other.booking_id <> req.booking_id
  AND other.status = 'accepted'
  AND other.start_at < req.end_at
  AND req.start_at < other.end_at;

UPDATE Booking b
JOIN SitterService ss ON ss.service_id = b.service_id
SET b.status = 'accepted'
WHERE b.booking_id = 44610
  AND ss.sitter_id = 2542
  AND b.status = 'pending'
  AND @overlaps = 0;

INSERT INTO Payment (booking_id, status)
SELECT booking_id, 'Pending'
FROM Booking
WHERE booking_id = 44610
  AND status = 'accepted'
  AND NOT EXISTS (SELECT 1 FROM Payment WHERE booking_id = 44610);

COMMIT;

-- DELETE: owner 22751 withdraws the new pending request.
-- Its BookingPet rows are removed by ON DELETE CASCADE. Bookings that are no longer pending
-- are kept as history and cancelled instead (DR-16).
DELETE FROM Booking
WHERE booking_id = @new_booking_id
  AND owner_id = 22751
  AND status = 'pending';
