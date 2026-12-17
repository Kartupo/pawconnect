-- Table 6: Availability
-- Raw SQL CRUD operations on Availability (FR-08), targeting rows from the imported Rover dataset.
-- Sitter 76 (Hunter Lauer) has slots up to 2026-12-15 17:00 UTC (slot 2003 holds an accepted booking
-- and therefore cannot be deleted or shrunk past that booking, while slots 2004-2008 have no bookings).

-- CREATE: add a non-overlapping future availability slot for sitter 76 (all timestamps in UTC).
INSERT INTO Availability (sitter_id, start_at, end_at)
VALUES (76, '2026-12-21 09:00:00', '2026-12-21 15:00:00');

-- READ: list sitter 76's December 2026 availability slots with accepted booking counts.
SELECT
    a.availability_id,
    a.sitter_id,
    a.start_at,
    a.end_at,
    (
        SELECT COUNT(*)
        FROM Booking b
        JOIN SitterService ss ON ss.service_id = b.service_id
        WHERE ss.sitter_id = a.sitter_id
          AND b.status = 'accepted'
          AND b.start_at < a.end_at
          AND b.end_at > a.start_at
    ) AS accepted_count
FROM Availability a
WHERE a.sitter_id = 76
  AND a.start_at >= '2026-12-01 00:00:00'
ORDER BY a.start_at;

-- UPDATE: extend the new slot's end time (uniquely identified by uq_availability_sitter_start).
-- In the Flask app, edits also check for overlaps with other slots and stranded accepted bookings.
UPDATE Availability
SET end_at = '2026-12-21 18:00:00'
WHERE sitter_id = 76
  AND start_at = '2026-12-21 09:00:00';

-- DELETE: remove the new slot (safe because it has no accepted bookings).
DELETE FROM Availability
WHERE sitter_id = 76
  AND start_at = '2026-12-21 09:00:00';
