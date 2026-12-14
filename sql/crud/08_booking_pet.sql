-- Table 8: BookingPet
-- Raw SQL CRUD operations on BookingPet (FR-11), targeting the Rover data loaded by scripts/import_rover.py.
-- Pending request 5147 of owner 60310 includes pets 71574 (Elinor) and 71575 (Tawny); its service
-- 13833 (Boarding, 32.00 per night) allows 3 pets. All changes are rolled back.

START TRANSACTION;

-- READ: the pets included in booking 5147.
SELECT
    bp.booking_id,
    p.pet_id,
    p.name,
    p.species,
    p.size
FROM BookingPet bp
JOIN Pet p ON p.pet_id = bp.pet_id
WHERE bp.booking_id = 5147
ORDER BY p.name;

-- DELETE: owner 60310 removes pet 71575 from the request (only while it is pending).
DELETE bp
FROM BookingPet bp
JOIN Booking b ON b.booking_id = bp.booking_id
WHERE bp.booking_id = 5147
  AND bp.pet_id = 71575
  AND b.owner_id = 60310
  AND b.status = 'pending';

-- CREATE: owner 60310 adds pet 71575 back. The pet must belong to the booking's owner and be active,
-- the booking must be pending, and the number of pets must stay within the service's max_pets.
INSERT INTO BookingPet (booking_id, pet_id)
SELECT b.booking_id, p.pet_id
FROM Booking b
JOIN SitterService ss ON ss.service_id = b.service_id
JOIN Pet p ON p.owner_id = b.owner_id
WHERE b.booking_id = 5147
  AND b.status = 'pending'
  AND p.pet_id = 71575
  AND p.is_active = TRUE
  AND (SELECT COUNT(*) FROM BookingPet WHERE booking_id = b.booking_id) < ss.max_pets;

-- UPDATE: BookingPet has only key columns, so changing a booking's pets is done by the
-- DELETE and CREATE above (the pet rows of a pending booking are replaced). The Flask page
-- updates total_price in the same transaction, keeping the price per pet from booking time.

ROLLBACK;
