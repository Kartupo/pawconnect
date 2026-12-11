-- FR-04. Run these steps in one MySQL session. ROLLBACK clears the demo records.
START TRANSACTION;

-- Create a temporary active sitter account and remember its ID.
INSERT INTO User (first_name, last_name, email, password_hash, role) VALUES ('Demo', 'Sitter', CONCAT(UUID(), '@example.test'), '!disabled', 'sitter');
SET @sitter_id = LAST_INSERT_ID();

-- Create the profile for that active sitter.
INSERT INTO SitterProfile (user_id, bio, experience_years, city, district) SELECT user_id, 'Evening walks and home visits', 2, 'İstanbul', 'Kadıköy' FROM User WHERE user_id = @sitter_id AND role = 'sitter' AND is_active = TRUE;

-- Read the profile, then change its experience from 2 to 3 years.
SELECT user_id, bio, experience_years, city, district FROM SitterProfile WHERE user_id = @sitter_id;
UPDATE SitterProfile SET experience_years = 3 WHERE user_id = @sitter_id;
SELECT user_id, experience_years FROM SitterProfile WHERE user_id = @sitter_id;

-- Delete the temporary profile and check that it is gone.
DELETE FROM SitterProfile WHERE user_id = @sitter_id;
SELECT COUNT(*) AS profiles_after_delete FROM SitterProfile WHERE user_id = @sitter_id;

ROLLBACK;
