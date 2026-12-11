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
- Jinja templates, one plain CSS file and a little vanilla JavaScript (no build step)
- Flask sessions with `werkzeug` password hashes, and CSRF protection from Flask-WTF
- `.env` configuration with `python-dotenv`

## Repository layout

| Path                 | Contents                                                                                                                                              |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| `docs/`              | Milestone 2 report and the ER diagram: `PawConnect_ER.pdf`, and its source `PawConnect_ER.drawio` (opens in [diagrams.net](https://app.diagrams.net)) |
| `sql/`               | Database schema, described in [sql/README.md](sql/README.md)                                                                                          |
| `docker-compose.yml` | MySQL 8 database for development                                                                                                                      |
| `.env.example`       | Template for the database settings                                                                                                                    |
| `app.py`             | Entry point: creates the Flask app |
| `pawconnect/`        | The web app: blueprints, templates, static files and auth helpers (see [Web app](#web-app)) |
| `scripts/`           | `import_rover.py`, which builds the database from the Rover CSVs                                                                                      |
| `data/rover/`        | The six Rover CSVs that `import_rover.py` reads                                                                                                       |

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

4. Set `SECRET_KEY` in `.env` (the command to generate one is in `.env.example`).

5. Start the web app and open http://127.0.0.1:5000:

   ```powershell
   .\.venv\Scripts\flask --app app run --debug
   ```

## Loading the Rover data

The database is built from the [Rover Analytics Assessment dataset](https://github.com/Booleans/rover-analytics-assessment). The six CSVs that the import reads are committed in `data/rover/`, so a fresh clone needs no download. With the database running and the project dependencies installed, run from the repository root:

```powershell
.\.venv\Scripts\python scripts/import_rover.py
```

| Table           | Rows    | Source                                                                    |
| --------------- | ------- | ------------------------------------------------------------------------- |
| User            | 64,394  | Every Rover person, plus one administrator                                |
| Pet             | 77,730  | Every Rover pet                                                           |
| SitterProfile   | 12,600  | Every person who offers a service                                         |
| ServiceCategory | 5       | Boarding, Day Care, and Dog Walking from Rover, plus two admin categories |
| SitterService   | 21,398  | Every Rover service                                                       |
| Availability    | 134,283 | One slot per stretch of requests, plus five future openings per sitter    |
| Booking         | 80,180  | Every Rover request                                                       |
| BookingPet      | 120,188 | Every request–pet link                                                    |
| Review          | 20,559  | Owner reviews of completed bookings                                       |
| Payment         | 32,205  | Accepted, completed, and cancelled-after-acceptance bookings              |

Conversion rules:

- Source IDs, names, prices, booking totals, and owner ratings are preserved. Dog weights are converted from pounds to kilograms.
- People who offer a service become sitters; everyone else is a pet owner. Roles are exclusive: every account has exactly one role (owner, sitter, or admin), so a sitter can't own pets or book, and an owner can't offer services. Accounts use `owner-<id>@example.test`, `sitter-<id>@example.test`, or `admin@example.test` with the development-only password `PawConnectDemo302!`.
- Dates are shifted so that Rover's 2018-08-02 snapshot becomes 2026-12-03 (`--reference-date`). Bookings start and end at noon.
- A booking's status comes from Rover's `booked_at` and `cancelled_at`. Confirmations are resolved in the order they were booked: a later one that overlaps an earlier one of the same sitter or the same pet is imported as rejected (NFR-04).
- Reviews written by sitters, and reviews of bookings that are not completed, are skipped. A service's `max_pets` is raised when one of its requests has more pets.
- Sitter locations, bios, and experience are generated (`--seed`), because Rover has none. Rover messages and test segmentation are not imported.

## Web app

The app in `pawconnect/` has five areas, one per blueprint:

| Area   | URL prefix | Who can open it             |
| ------ | ---------- | --------------------------- |
| public | `/`        | Everyone                    |
| auth   | `/`        | Register and log in: guests |
| owner  | `/owner`   | Logged-in pet owners        |
| sitter | `/sitter`  | Logged-in pet sitters       |
| admin  | `/admin`   | Logged-in admins            |

Log in with any demo account from the import, for example `admin@example.test` with the password `PawConnectDemo302!`.
