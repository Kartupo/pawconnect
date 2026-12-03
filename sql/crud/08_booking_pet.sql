-- Table 8: BookingPet
-- Raw SQL CRUD operations on BookingPet (FR-11), targeting rows from sql/seed/sample_data.sql.
-- Pending booking 27815 of owner 45800 includes pets 49800 and 49801 (service 16387 allows 4 pets).

-- READ: the pets included in booking 27815.
SELECT
    bp.booking_id,
    p.pet_id,
    p.name,
    p.species,
    p.size
FROM BookingPet bp
JOIN Pet p ON p.pet_id = bp.pet_id
WHERE bp.booking_id = 27815
ORDER BY p.name;

-- DELETE: owner 45800 removes pet 49801 from the booking (only while it is pending).
DELETE bp
FROM BookingPet bp
JOIN Booking b ON b.booking_id = bp.booking_id
WHERE bp.booking_id = 27815
  AND bp.pet_id = 49801
  AND b.owner_id = 45800
  AND b.status = 'pending';

-- CREATE: owner 45800 adds pet 49801 back. The pet must belong to the booking's owner and be active,
-- the booking must be pending, and the number of pets must stay within the service's max_pets.
INSERT INTO BookingPet (booking_id, pet_id)
SELECT b.booking_id, p.pet_id
FROM Booking b
JOIN SitterService ss ON ss.service_id = b.service_id
JOIN Pet p ON p.owner_id = b.owner_id
WHERE b.booking_id = 27815
  AND b.status = 'pending'
  AND p.pet_id = 49801
  AND p.is_active = TRUE
  AND (SELECT COUNT(*) FROM BookingPet WHERE booking_id = b.booking_id) < ss.max_pets;

-- UPDATE: BookingPet has only key columns, so changing a booking's pet is done by the
-- DELETE and CREATE above (the pet rows of a pending booking are replaced).
