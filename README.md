# PawConnect

PawConnect is a website that helps pet owners find pet sitters and dog walkers. Pet owners can look for pet sitters, see what services they offer, check their prices, and book a service.

This is the term project of team PawConnect for BBF 302E Database Systems (Fall 2026).

## What the platform does

| Role       | What this role can do                                                                                               |
| ---------- | ------------------------------------------------------------------------------------------------------------------- |
| Guest      | Search and browse pet sitter profiles, view public reviews, register, and log in.                                   |
| Pet owner  | Manage pet profiles, search for sitters, create and manage bookings, and review a sitter after a completed booking. |
| Pet sitter | Manage a sitter profile, offered services, prices, availability, and booking requests.                              |
| Admin      | Manage user accounts and service categories, moderate reviews, and view booking activity.                           |

## Technology

- MySQL 8 with the InnoDB engine
- Flask with raw SQL via `mysql-connector-python`
- `.env` configuration with `python-dotenv`

## Repository layout

| Path                 | Contents                                                                                                          |
| -------------------- | ----------------------------------------------------------------------------------------------------------------- |
| `docs/`              | Milestone 2 report and the ER diagram (`PawConnect_ER.drawio`, opens in [diagrams.net](https://app.diagrams.net)) |
| `sql/`               | Database schema, described in [sql/README.md](sql/README.md)                                                      |
| `docker-compose.yml` | MySQL 8 database for development                                                                                  |
| `.env.example`       | Template for the database settings                                                                                |
| `app.py`             | Flask welcome and database health endpoints                                                                       |
| `db.py`              | Reusable MySQL connection function                                                                                |

## Getting started

You need Python 3 and access to an existing, populated PawConnect MySQL 8 database.

1. If you already use the Compose database for PawConnect, start it from the repository root:

   ```powershell
   docker compose up -d
   ```

2. If you don't have a `.env`, copy `.env.example` to `.env`:

   ```powershell
   Copy-Item .env.example .env
   ```

   Set `DB_PASSWORD` to your local MySQL user's password and adjust `DB_HOST`, `DB_PORT`, `DB_NAME`, and `DB_USER` as needed. The example uses the Compose host and port (`127.0.0.1:3308`). For the bundled Compose setup, use the `MYSQL_PASSWORD` from `docker-compose.yml`. Flask does not initialize or seed the database.

3. Create a virtual environment and install the packages:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python -m pip install -r requirements.txt
   ```

The database settings are the ones in `.env.example`: host `127.0.0.1`, port `3308`, and `pawconnect` as the database name, user, and password.

## Demo sample data

Place the original Rover CSVs in `data/rover/data/`, or pass their directory with `--rover-dir`. That checkout is Git-ignored. With the project dependencies installed, run:

```text
python scripts/generate_sample_data.py --seed 302 --reference-date 2026-12-03
```

The generator validates the sample and writes `sql/seed/sample_data.sql` using the demo reference date in place of Rover's 2018-08-02 snapshot. The seed and reference date reproduce the selected rows and generated attributes. Werkzeug uses fresh salts for password hashes on each run. Demo accounts use `owner-<id>@example.test`, `sitter-<id>@example.test`, or `admin@example.test` with the development-only password `PawConnectDemo302!`.

Initialize a fresh, empty MySQL 8 database with all ten tables in the order listed in [the schema README](sql/README.md). **The current checkout has six placeholder schema files.** Loading is blocked until `SitterProfile`, `ServiceCategory`, `Booking`, `BookingPet`, `Review`, and `Payment` have their Section 6 definitions. Once the schema is complete, start the MySQL client from the repository root, select the empty database, and run:

```sql
SOURCE sql/seed/sample_data.sql
```

Run the seed once. A second load may fail with duplicate-key errors.

The cohort follows Rover booking, sitter, owner, and pet links. It preserves source IDs, prices, totals, and owner ratings. Dog weights are converted from pounds to kilograms. Boarding, Day Care, and Dog Walking preserve Rover's offerings and use per-night, per-day, and per-visit rates respectively. Pet Sitting and Drop-in Visit are admin categories without offers. Reviews use generated timestamps because Rover provides none. The generator covers every booking with a sitter slot, merges overlapping slots, and adds five future openings per sitter. Same-day bookings, if present in the input, start at noon and last 24 hours for boarding, eight hours for day care, or one hour for walking. Rover messages and test segmentation are outside the seed's scope.

The generator reports excluded reviews, conflicting confirmations, and any increases in service capacity. The sample adds an administrator, a cancellation before acceptance without a payment, and an unbooked pet when needed for the pet-history query. The SQL header records the transformations for each generated sample.
