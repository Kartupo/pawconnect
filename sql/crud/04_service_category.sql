-- FR-05. Run these steps in one MySQL session. ROLLBACK clears the demo records.
START TRANSACTION;

-- Create a temporary category and remember its ID.
INSERT INTO ServiceCategory (name, description) VALUES (CONCAT('Demo ', UUID()), 'Short home visit for feeding and play');
SET @category_id = LAST_INSERT_ID();

-- Read the category and update its description.
SELECT category_id, name, description, is_active FROM ServiceCategory WHERE category_id = @category_id;
UPDATE ServiceCategory SET description = 'Home visit with a feeding update' WHERE category_id = @category_id;
SELECT category_id, description FROM ServiceCategory WHERE category_id = @category_id;

-- Deactivate the category. Delete it only if no sitter offers it.
UPDATE ServiceCategory SET is_active = FALSE WHERE category_id = @category_id;
DELETE FROM ServiceCategory WHERE category_id = @category_id AND NOT EXISTS (SELECT 1 FROM SitterService WHERE category_id = @category_id);
SELECT COUNT(*) AS categories_after_delete FROM ServiceCategory WHERE category_id = @category_id;

-- Show the categories available for new offers.
SELECT category_id, name FROM ServiceCategory WHERE is_active = TRUE ORDER BY name;

ROLLBACK;
