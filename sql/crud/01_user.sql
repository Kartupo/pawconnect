-- User CRUD demonstration (FR-01, FR-15). All changes are rolled back.
START TRANSACTION;

-- The demo hash is a placeholder. This record is only for SQL demonstration.
INSERT INTO `User` (first_name, last_name, email, password_hash, role)
VALUES ('Deniz', 'Yilmaz', CONCAT('user-demo-', UUID(), '@example.invalid'), 'SQL demo only', 'owner');
SET @demo_user_id = LAST_INSERT_ID();

SELECT user_id, first_name, last_name, email, phone, role, is_active, created_at
FROM `User` WHERE user_id = @demo_user_id;

UPDATE `User`
SET last_name = 'Kaya', phone = '05550000456'
WHERE user_id = @demo_user_id;

UPDATE `User` SET is_active = FALSE WHERE user_id = @demo_user_id;

-- Delete only the temporary user, and only when there is no booking history.
DELETE FROM `User`
WHERE user_id = @demo_user_id
  AND NOT EXISTS (SELECT 1 FROM Booking WHERE owner_id = @demo_user_id)
  AND NOT EXISTS (
      SELECT 1 FROM SitterProfile sp
      JOIN SitterService ss ON ss.sitter_id = sp.user_id
      JOIN Booking b ON b.service_id = ss.service_id
      WHERE sp.user_id = @demo_user_id
  )
  AND NOT EXISTS (
      SELECT 1 FROM Pet p JOIN BookingPet bp ON bp.pet_id = p.pet_id
      WHERE p.owner_id = @demo_user_id
  );

ROLLBACK;
