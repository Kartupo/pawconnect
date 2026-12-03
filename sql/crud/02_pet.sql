
-- Table 2: Pet
-- Raw SQL CRUD operations on Pet

-- CREATE: add a new pet for owner 1.
INSERT INTO Pet (
    owner_id,
    name,
    species,
    gender,
    birth_date,
    weight_kg,
    size,
    is_spayed_neutered,
    is_house_trained,
    good_with_dogs,
    good_with_cats,
    good_with_children,
    description
)
VALUES (
    1,
    'Max',
    'Dog',
    'male',
    '2022-05-14',
    18.50,
    'medium',
    TRUE,
    TRUE,
    TRUE,
    FALSE,
    TRUE,
    'Friendly dog that requires two daily walks.'
);

-- READ: list all active pets belonging to owner 1.
SELECT *
FROM Pet
WHERE owner_id = 1
    AND is_active = TRUE
ORDER BY name;

-- UPDATE: update the information of pet 10.
UPDATE Pet
SET weight_kg = 19.20,
    description = 'Requires two daily walks and dry food.'
WHERE pet_id = 10
    AND owner_id = 1;

-- DELETE: remove a pet without booking history.
DELETE FROM Pet
WHERE pet_id = 10
    AND owner_id = 1
    AND NOT EXISTS (
        SELECT 1
        FROM BookingPet bp
        WHERE bp.pet_id = 10
    );

-- SOFT DELETE: deactivate a pet with booking history (DR-16).
UPDATE Pet
SET is_active = FALSE
WHERE pet_id = 11
    AND owner_id = 1
    AND EXISTS (
        SELECT 1
        FROM BookingPet bp
        WHERE bp.pet_id = 11
    );
