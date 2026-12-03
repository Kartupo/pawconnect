-- FR-04: manage a sitter's own profile. Run the whole example in one session.
START TRANSACTION;

-- Give this demonstration its own sitter account. Authentication is outside this example.
INSERT INTO User (first_name, last_name, email, password_hash, role)
VALUES ('Demo', 'Sitter', CONCAT(UUID(), '@example.test'), '!disabled', 'sitter');
SET @sitter_id = LAST_INSERT_ID();

-- CREATE: only active sitter accounts can create a profile.
INSERT INTO SitterProfile (user_id, bio, experience_years, city, district)
SELECT user_id, 'Evening walks and home visits', 2, 'İstanbul', 'Kadıköy'
FROM User
WHERE user_id = @sitter_id AND role = 'sitter' AND is_active = TRUE;

-- READ and UPDATE: use the same sitter ID for both operations.
SELECT user_id, bio, experience_years, city, district
FROM SitterProfile WHERE user_id = @sitter_id;

UPDATE SitterProfile SET experience_years = 3 WHERE user_id = @sitter_id;
SELECT user_id, experience_years FROM SitterProfile WHERE user_id = @sitter_id;

-- DELETE: this demo sitter has no bookings. Booking's FK protects booked services.
DELETE FROM SitterProfile WHERE user_id = @sitter_id;
SELECT COUNT(*) AS profiles_after_delete FROM SitterProfile WHERE user_id = @sitter_id;
ROLLBACK;
