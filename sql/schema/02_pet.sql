-- Table 2: Pet
-- Depends on: User (01)
--

CREATE TABLE Pet (
    pet_id              INT           NOT NULL AUTO_INCREMENT,
    owner_id            INT           NOT NULL,
    name                VARCHAR(50)   NOT NULL,
    species             VARCHAR(30)   NOT NULL DEFAULT 'Dog',
    gender              ENUM('male', 'female') NULL,
    birth_date          DATE          NULL,
    weight_kg           DECIMAL(5,2)  NULL,
    size                ENUM('small', 'medium', 'large') NULL,
    is_spayed_neutered   BOOLEAN       NULL,
    is_house_trained     BOOLEAN       NULL,
    good_with_dogs       BOOLEAN       NULL,
    good_with_cats       BOOLEAN       NULL,
    good_with_children   BOOLEAN       NULL,
    description         TEXT          NULL,
    is_active           BOOLEAN       NOT NULL DEFAULT TRUE,

    PRIMARY KEY (pet_id),
    CONSTRAINT fk_pet_owner FOREIGN KEY (owner_id)
        REFERENCES User (user_id) ON DELETE CASCADE,
    CONSTRAINT chk_pet_weight CHECK (weight_kg > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
