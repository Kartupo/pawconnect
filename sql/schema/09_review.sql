-- Table 9: Review
-- Depends on: Booking (07)

CREATE TABLE Review (
    review_id  INT              NOT NULL AUTO_INCREMENT,
    booking_id INT              NOT NULL,
    rating     TINYINT UNSIGNED NOT NULL,
    comment    TEXT             NULL,
    is_visible BOOLEAN          NOT NULL DEFAULT TRUE,
    created_at DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (review_id),
    CONSTRAINT uq_review_booking UNIQUE (booking_id),
    CONSTRAINT fk_review_booking FOREIGN KEY (booking_id)
        REFERENCES Booking (booking_id) ON DELETE CASCADE,
    CONSTRAINT chk_review_rating CHECK (rating BETWEEN 1 AND 5)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
