-- Table 8: BookingPet
-- Depends on: Booking (07), Pet (02)
-- Junction table of the M:N relationship between Booking and Pet.

CREATE TABLE BookingPet (
    booking_id INT NOT NULL,
    pet_id     INT NOT NULL,

    PRIMARY KEY (booking_id, pet_id),

    CONSTRAINT fk_bookingpet_booking FOREIGN KEY (booking_id)
        REFERENCES Booking (booking_id) ON DELETE CASCADE,

    CONSTRAINT fk_bookingpet_pet FOREIGN KEY (pet_id)
        REFERENCES Pet (pet_id) ON DELETE RESTRICT,

    INDEX idx_bookingpet_pet (pet_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
