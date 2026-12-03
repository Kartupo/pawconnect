-- FR-05: an administrator manages categories. Run the whole example in one session.
START TRANSACTION;

-- CREATE a unique unused category, then READ it back.
INSERT INTO ServiceCategory (name, description)
VALUES (CONCAT('Demo ', UUID()), 'Short home visit for feeding and play');
SET @category_id = LAST_INSERT_ID();

SELECT category_id, name, description, is_active
FROM ServiceCategory WHERE category_id = @category_id;

-- UPDATE the description.
UPDATE ServiceCategory SET description = 'Home visit with a feeding update'
WHERE category_id = @category_id;
SELECT category_id, description FROM ServiceCategory WHERE category_id = @category_id;

-- Retire a category. Keep categories with offers for booking history.
UPDATE ServiceCategory SET is_active = FALSE WHERE category_id = @category_id;
DELETE FROM ServiceCategory
WHERE category_id = @category_id
  AND NOT EXISTS (SELECT 1 FROM SitterService WHERE category_id = @category_id);
SELECT COUNT(*) AS categories_after_delete FROM ServiceCategory WHERE category_id = @category_id;

-- READ: available choices for a sitter or an owner.
SELECT category_id, name FROM ServiceCategory WHERE is_active = TRUE ORDER BY name;
ROLLBACK;
