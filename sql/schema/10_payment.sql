-- Table 10: Payment
-- Depends on: Booking (07)

CREATE TABLE Payment (
    payment_id INT          NOT NULL AUTO_INCREMENT,
    booking_id INT          NOT NULL,
    status     ENUM('Pending', 'Paid', 'Cancelled')
                            NOT NULL DEFAULT 'Pending',
    created_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    paid_at    DATETIME     NULL,

    PRIMARY KEY (payment_id),
    CONSTRAINT uq_payment_booking UNIQUE (booking_id),
    CONSTRAINT fk_payment_booking FOREIGN KEY (booking_id)
        REFERENCES Booking (booking_id) ON DELETE CASCADE,
    CONSTRAINT chk_payment_paid_at CHECK (status <> 'Paid' OR paid_at IS NOT NULL)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
