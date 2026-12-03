-- Table 6: Availability
-- Raw SQL CRUD operations on Availability

-- READ: list all availability slots of sitter 21 in chronological order.
SELECT
    availability_id,
    sitter_id,
    start_at,
    end_at
FROM Availability
WHERE sitter_id = 21
ORDER BY start_at;

-- UPDATE: 
UPDATE Availability
SET end_at = '2300-12-05'
WHERE availability_id = 3
  AND sitter_id = 21;

-- DELETE: remove sitter 21's 2026-12-14 slot (availability_id 7).
DELETE FROM Availability
WHERE availability_id = 7
  AND sitter_id = 21;
