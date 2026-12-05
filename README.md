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
| `pawconnect/`        | The web app: blueprints, templates, static files, DB and auth helpers (see [Web app](#web-app)) |
| `tests/`             | Auth and role tests (need the imported database) |
| `db.py`              | Re-exports `get_db_connection` for `scripts/import_rover.py` |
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
- People who offer a service become sitters; everyone else is a pet owner. Accounts use `owner-<id>@example.test`, `sitter-<id>@example.test`, or `admin@example.test` with the development-only password `PawConnectDemo302!`.
- Dates are shifted so that Rover's 2018-08-02 snapshot becomes 2026-12-03 (`--reference-date`). Bookings start and end at noon.
- A booking's status comes from Rover's `booked_at` and `cancelled_at`. Confirmations are resolved in the order they were booked: a later one that overlaps an earlier one of the same sitter or the same pet is imported as rejected (NFR-04).
- Reviews written by sitters, and reviews of bookings that are not completed, are skipped. A service's `max_pets` is raised when one of its requests has more pets.
- Sitter locations, bios, and experience are generated (`--seed`), because Rover has none. Rover messages and test segmentation are not imported.

## Web app

The app lives in `pawconnect/` and is split into five blueprints, one per area of the page plan:

| Blueprint | File                              | URL prefix | Who can open it                |
| --------- | --------------------------------- | ---------- | ------------------------------ |
| public    | `pawconnect/blueprints/public.py` | `/`        | Everyone                       |
| auth      | `pawconnect/blueprints/auth.py`   | `/`        | Register and log in are guest-only |
| owner     | `pawconnect/blueprints/owner.py`  | `/owner`   | Logged-in pet owners           |
| sitter    | `pawconnect/blueprints/sitter.py` | `/sitter`  | Logged-in pet sitters          |
| admin     | `pawconnect/blueprints/admin.py`  | `/admin`   | Logged-in admins               |

Log in with any demo account from the import, for example `admin@example.test` with the password `PawConnectDemo302!`.

### Adding a page

1. Add a route to the blueprint for its role. The owner, sitter and admin blueprints check the role before every request, so a new route there is protected without a decorator. For a page in `public`, use `@login_required` or `@role_required("owner")` from `pawconnect/auth_utils.py` when it needs a login. The logged-in user is `g.user` (`user_id`, `first_name`, `last_name`, `email`, `role`).
2. Run SQL with the helpers in `pawconnect/db.py`: `query_all`, `query_one`, `execute`, and `transaction()` for several statements that must succeed or fail together. Always pass values as parameters (`%s`), never with string formatting.
3. Make a template that extends `base.html`. Use the macros in `templates/_macros.html` (`field`, `password_field`, `error_summary`, `page_header`, `empty_state`) and icons from `templates/_icons.html`. Every POST form needs `{{ csrf_field() }}`.
4. If the page belongs in the navigation, it is already listed in `pawconnect/nav.py` under its planned endpoint name (for example `owner.pets`). The link appears as soon as a route with that name exists.

Styles are in `pawconnect/static/css/pawconnect.css`. Use its CSS variables (`--color-primary`, `--space-4`, …) and the existing classes (`btn btn-primary`, `card`, `input`) rather than new colours.

### Tests

With the database running and imported:

```powershell
.\.venv\Scripts\python -m pip install pytest
.\.venv\Scripts\python -m pytest tests
```
