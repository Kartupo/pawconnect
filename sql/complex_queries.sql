--
SELECT
    a.availability_id,
    a.sitter_id,
    a.start_at,
    a.end_at
FROM Availability a
WHERE a.sitter_id = 76
  AND a.start_at >= '2026-12-01 00:00:00'
  AND a.end_at   <= '2026-12-20 00:00:00'
  AND NOT EXISTS (
      SELECT 1
      FROM Booking b
      JOIN SitterService ss ON ss.service_id = b.service_id
      WHERE ss.sitter_id = a.sitter_id
        AND b.status = 'accepted'
        AND b.start_at < a.end_at
        AND b.end_at   > a.start_at
  )
ORDER BY a.start_at;
--