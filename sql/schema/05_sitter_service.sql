-- Table 5: SitterService
-- Depends on: SitterProfile (03), ServiceCategory (04)
-- Junction table of the M:N relationship between SitterProfile and ServiceCategory.

CREATE TABLE SitterService (
    service_id  INT              NOT NULL AUTO_INCREMENT,
    sitter_id   INT              NOT NULL,
    category_id INT              NOT NULL,
    price       DECIMAL(8,2)     NOT NULL,
    price_unit  ENUM('per_hour', 'per_visit', 'per_day', 'per_night') NOT NULL,
    max_pets    TINYINT UNSIGNED NOT NULL DEFAULT 1,
    description VARCHAR(500)     NULL,
    is_active   BOOLEAN          NOT NULL DEFAULT TRUE,
    created_at  DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (service_id),

    CONSTRAINT fk_sitterservice_sitter FOREIGN KEY (sitter_id)
        REFERENCES SitterProfile (user_id) ON DELETE CASCADE,

    CONSTRAINT fk_sitterservice_category FOREIGN KEY (category_id)
        REFERENCES ServiceCategory (category_id) ON DELETE RESTRICT,

    CONSTRAINT uq_sitterservice_sitter_category UNIQUE (sitter_id, category_id),
    CONSTRAINT chk_sitterservice_price CHECK (price > 0),
    CONSTRAINT chk_sitterservice_max_pets CHECK (max_pets BETWEEN 1 AND 10)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
