-- Table 6: Availability
-- Depends on: SitterProfile (03)

CREATE TABLE Availability (
    availability_id INT      NOT NULL AUTO_INCREMENT,
    sitter_id       INT      NOT NULL,
    start_at        DATETIME NOT NULL,
    end_at          DATETIME NOT NULL,

    PRIMARY KEY (availability_id),
    CONSTRAINT fk_availability_sitter FOREIGN KEY (sitter_id)
        REFERENCES SitterProfile (user_id) ON DELETE CASCADE,
    CONSTRAINT uq_availability_sitter_start UNIQUE (sitter_id, start_at),
    CONSTRAINT chk_availability_period CHECK (end_at > start_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
