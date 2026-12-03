# Database schema

The PawConnect database has ten tables that are connected by eleven foreign keys. Section 6 of the Milestone 2 report in [`docs/`](../docs) describes every column, and the ER diagram is in the same folder.

## Schema files

Each table has its own file in `schema/`, named `NN_table_name.sql`. The number is the creation order: a table is created after the tables it references.

| Order | File                      | Table           | Needs these tables first       |
| ----- | ------------------------- | --------------- | ------------------------------ |
| 1     | `01_user.sql`             | User            | none                           |
| 2     | `02_pet.sql`              | Pet             | User                           |
| 3     | `03_sitter_profile.sql`   | SitterProfile   | User                           |
| 4     | `04_service_category.sql` | ServiceCategory | none                           |
| 5     | `05_sitter_service.sql`   | SitterService   | SitterProfile, ServiceCategory |
| 6     | `06_availability.sql`     | Availability    | SitterProfile                  |
| 7     | `07_booking.sql`          | Booking         | User, SitterService            |
| 8     | `08_booking_pet.sql`      | BookingPet      | Booking, Pet                   |
| 9     | `09_review.sql`           | Review          | Booking                        |
| 10    | `10_payment.sql`          | Payment         | Booking                        |

## Rules

- A file contains only the `CREATE TABLE` statement of its table.
- Create the tables in the order above, and drop them in the reverse order.
- Table names are case-sensitive on Linux and in Docker. Write them as in the report (`User`, not `user`).
- Every table uses `ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci`.
- All `DATETIME` values are stored in UTC.
