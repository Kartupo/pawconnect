-- Table 5: SitterService
-- Raw SQL CRUD operations on SitterService (FR-07), targeting rows from the imported Rover dataset.
-- Sitter 76 (Hunter Lauer, Ankara / Yenimahalle) offers Boarding (service_id 131, 10 bookings)
-- and Dog Walking (service_id 132, 22 bookings), and does not yet offer Day Care (category_id 2).

-- CREATE: add a Day Care service (category_id 2) for sitter 76 (FR-07).
INSERT INTO SitterService (sitter_id, category_id, price, price_unit, max_pets, description)
VALUES (76, 2, 32.00, 'per_day', 2, 'Daytime care with backyard play and midday walks.');

-- READ: list all services offered by sitter 76 with their category names and booking counts.
SELECT
    ss.service_id,
    ss.category_id,
    sc.name AS category_name,
    ss.price,
    ss.price_unit,
    ss.max_pets,
    ss.description,
    ss.is_active,
    (SELECT COUNT(*) FROM Booking b WHERE b.service_id = ss.service_id) AS booking_count
FROM SitterService ss
JOIN ServiceCategory sc ON sc.category_id = ss.category_id
WHERE ss.sitter_id = 76
ORDER BY ss.is_active DESC, sc.name;

-- UPDATE (edit): update the price and maximum pets of sitter 76's Day Care service.
UPDATE SitterService
SET price = 35.00,
    max_pets = 3
WHERE sitter_id = 76
  AND category_id = 2;

-- UPDATE (deactivate): pause Boarding (service_id 131) instead of deleting it,
-- because it has 10 historical bookings (DR-16 / ON DELETE RESTRICT).
UPDATE SitterService
SET is_active = FALSE
WHERE service_id = 131
  AND sitter_id = 76;

-- Restore Boarding back to active so the dataset remains in its original state.
UPDATE SitterService
SET is_active = TRUE
WHERE service_id = 131
  AND sitter_id = 76;

-- DELETE: remove sitter 76's newly added Day Care service (safe because it has no bookings).
DELETE FROM SitterService
WHERE sitter_id = 76
  AND category_id = 2;
