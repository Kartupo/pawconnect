-- Pet CRUD demonstration (FR-02, DR-16). All changes are rolled back.
START TRANSACTION;

INSERT INTO `User` (first_name, last_name, email, password_hash, role)
VALUES ('Pet', 'Demo', CONCAT('pet-demo-', UUID(), '@example.invalid'), 'SQL demo only', 'owner');
SET @demo_owner_id = LAST_INSERT_ID();

INSERT INTO Pet (owner_id, name, species, gender, birth_date, weight_kg, size,
                 is_spayed_neutered, is_house_trained, good_with_dogs, good_with_cats,
                 good_with_children, description)
VALUES (@demo_owner_id, 'Max', 'Dog', 'male', '2022-05-14', 18.50, 'medium',
        TRUE, TRUE, TRUE, FALSE, NULL, 'Two daily walks.');
SET @demo_pet_id = LAST_INSERT_ID();

SELECT pet_id, name, species, weight_kg FROM Pet
WHERE owner_id = @demo_owner_id AND is_active = TRUE ORDER BY name;

UPDATE Pet SET weight_kg = 19.20, description = 'Two daily walks and dry food.'
WHERE pet_id = @demo_pet_id AND owner_id = @demo_owner_id;

DELETE FROM Pet
WHERE pet_id = @demo_pet_id AND owner_id = @demo_owner_id
  AND NOT EXISTS (SELECT 1 FROM BookingPet WHERE pet_id = @demo_pet_id);

-- Associate a second temporary pet with a temporary booking on an imported service.
INSERT INTO Pet (owner_id, name) VALUES (@demo_owner_id, 'Maya');
SET @demo_booked_pet_id = LAST_INSERT_ID();
SET @demo_service_id = (SELECT MIN(service_id) FROM SitterService);
INSERT INTO Booking (owner_id, service_id, start_at, end_at, total_price, status)
SELECT @demo_owner_id, @demo_service_id, '2026-11-01 10:00:00', '2026-11-01 11:00:00', 20, 'completed'
WHERE @demo_service_id IS NOT NULL;
SET @demo_booking_id = IF(ROW_COUNT() = 1, LAST_INSERT_ID(), NULL);

INSERT INTO BookingPet (booking_id, pet_id)
SELECT @demo_booking_id, @demo_booked_pet_id WHERE @demo_booking_id IS NOT NULL;

UPDATE Pet SET is_active = FALSE
WHERE pet_id = @demo_booked_pet_id AND owner_id = @demo_owner_id
  AND EXISTS (SELECT 1 FROM BookingPet WHERE pet_id = @demo_booked_pet_id);

SELECT p.pet_id, p.is_active, bp.booking_id
FROM Pet p LEFT JOIN BookingPet bp ON bp.pet_id = p.pet_id
WHERE p.pet_id = @demo_booked_pet_id;

ROLLBACK;
