-- Table 5: SitterService
-- Raw SQL CRUD operations on SitterService (FR-07), targeting rows from sql/seed/sample_data.sql.
-- Sitter 21 offers Boarding (service_id 40, has bookings) and Day Care (service_id 41, no bookings).

-- READ: list all services offered by sitter 21 with their category names.
SELECT
    ss.service_id,
    ss.category_id,
    sc.name AS category_name,
    ss.price,
    ss.price_unit,
    ss.max_pets,
    ss.description,
    ss.is_active
FROM SitterService ss
JOIN ServiceCategory sc ON sc.category_id = ss.category_id
WHERE ss.sitter_id = 21
ORDER BY sc.name;

-- UPDATE: update the price and maximum pets of sitter 21's Day Care service.
UPDATE SitterService
SET price = 34.00,
    max_pets = 4
WHERE service_id = 41
  AND sitter_id = 21;

-- DELETE: remove service 41 (safe to delete because it has no bookings in sample_data.sql;
--         services with bookings are deactivated via is_active = FALSE instead per DR-16).
DELETE FROM SitterService
WHERE service_id = 41
  AND sitter_id = 21;
