-- Table 4: ServiceCategory (FR-05)
CREATE TABLE ServiceCategory (
    category_id INT          NOT NULL AUTO_INCREMENT,
    name        VARCHAR(50)  NOT NULL,
    description VARCHAR(255) NULL,
    is_active   BOOLEAN      NOT NULL DEFAULT TRUE,

    PRIMARY KEY (category_id),
    CONSTRAINT uq_servicecategory_name UNIQUE (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
