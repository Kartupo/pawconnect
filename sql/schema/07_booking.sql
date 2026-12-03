-- Table 7: Booking
-- Depends on: User (01), SitterService (05)
-- Stores each booking request, its time, its status, and the price at booking time.

CREATE TABLE Booking (
    booking_id           INT           NOT NULL AUTO_INCREMENT,
    owner_id             INT           NOT NULL,
    service_id           INT           NOT NULL,
    start_at             DATETIME      NOT NULL,
    end_at               DATETIME      NOT NULL,
    total_price          DECIMAL(10,2) NOT NULL,
    status               ENUM('pending', 'accepted', 'rejected', 'cancelled', 'completed') NOT NULL DEFAULT 'pending',
    special_instructions TEXT          NULL,
    created_at           DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at           DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (booking_id),

    CONSTRAINT fk_booking_owner FOREIGN KEY (owner_id)
        REFERENCES User (user_id) ON DELETE RESTRICT,

    CONSTRAINT fk_booking_service FOREIGN KEY (service_id)
        REFERENCES SitterService (service_id) ON DELETE RESTRICT,

    CONSTRAINT chk_booking_time CHECK (end_at > start_at),
    CONSTRAINT chk_booking_total_price CHECK (total_price >= 0),

    INDEX idx_booking_owner_start (owner_id, start_at),
    INDEX idx_booking_service_status_time (service_id, status, start_at, end_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
