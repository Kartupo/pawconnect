-- Table 3: SitterProfile (FR-04, FR-06)
-- The shared key permits one profile per sitter account.
CREATE TABLE SitterProfile (
    user_id          INT              NOT NULL,
    bio              TEXT             NULL,
    experience_years TINYINT UNSIGNED NOT NULL DEFAULT 0,
    city             VARCHAR(50)      NOT NULL,
    district         VARCHAR(50)      NOT NULL,
    updated_at       DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (user_id),
    CONSTRAINT fk_sitterprofile_user FOREIGN KEY (user_id)
        REFERENCES User (user_id) ON DELETE CASCADE,
    CONSTRAINT chk_sitterprofile_experience CHECK (experience_years <= 60),
    INDEX idx_sitterprofile_location (city, district)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
